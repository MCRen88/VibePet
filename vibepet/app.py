"""Main VibePet desktop companion application with hot-swap skins, plugins, and cross-platform IPC."""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path
from typing import Any

if sys.platform.startswith("linux"):
    os.environ.setdefault("QT_QPA_PLATFORM", os.environ.get("VIBEPET_QPA", "xcb"))

from PySide6.QtCore import QObject, Qt, QTimer, Signal  # noqa: E402
from PySide6.QtGui import QActionGroup, QCursor, QIcon  # noqa: E402
from PySide6.QtNetwork import QLocalServer  # noqa: E402
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon  # noqa: E402

from . import APP_ID, APP_NAME, __version__, config as cfg_mod, paths  # noqa: E402
from .core import ALL_POSTURES, Awareness, Engine, Phrases  # noqa: E402
from .platform import create_platform_adapter  # noqa: E402
from .plugins import PluginContext, PluginManager  # noqa: E402
from .skins import SkinInfo, SkinManager  # noqa: E402
from .ui.stage import ClipCache, Stage  # noqa: E402
from .ui.studio import SCALES, StudioDialog  # noqa: E402

MOODS = ["neutral", "happy", "playful", "flirty", "tender", "curious", "tired", "worried", "sulky"]


class _SkinSignals(QObject):
    ready = Signal(str, bool, str)  # "skin_id@theme", ok, message


class VibePetApp:
    def __init__(self, app: QApplication, *, skin_override: str | None = None) -> None:
        self.app = app
        self.config = cfg_mod.load_config()
        self.skins = SkinManager()
        self.plugins = PluginManager()
        self.platform = create_platform_adapter()
        self.studio: StudioDialog | None = None
        self._skin_signals = _SkinSignals()
        self._skin_signals.ready.connect(self._finish_skin_switch)
        self._switching_skin: str | None = None

        preferred_skin = skin_override or os.environ.get("VIBEPET_SKIN") or self.config.get("skin")
        skin = self.skins.resolve(preferred_skin)
        if skin is None:
            raise RuntimeError(
                f"No valid skins found in {self.skins.bundled_dir} or {self.skins.user_dir}. "
                "Import a skin pack to start VibePet."
            )
        self.active_skin: SkinInfo = skin
        self.config["skin"] = skin.skin_id
        self.manifest = self._load_manifest(skin)

        ok, msg = self.skins.ensure_frames(skin, self.manifest)
        if not ok:
            raise RuntimeError(f"Could not prepare frames for skin '{skin.skin_id}': {msg}")

        self.cache = ClipCache(self.skins.manifest_frames_dir(skin, self.manifest), self.manifest)
        self.cache.configure(self.config["scale"], app.devicePixelRatio())
        self.stage = Stage(self.cache, self.manifest, self.config["scale"])
        self.stage.set_snow("snow" in (self.manifest.get("effects") or []))
        self.stage.setWindowTitle(self.display_name())

        self.engine = Engine(
            manifest=self.manifest,
            config=self.config,
            play=self.stage.play,
            bubble=self.stage.show_bubble,
            phrases=self._load_phrases(skin),
        )
        self.awareness = Awareness()
        self.awareness.configure(self.config.get("behavior"))
        self.cursor: tuple[float, float] | None = None

        self.stage.ended.connect(self.engine.on_ended)
        self.stage.poked.connect(lambda: self.dispatch_event({"type": "poke"}))
        self.stage.dragged.connect(lambda dx: self.dispatch_event({"type": "drag", "dir": "right" if dx > 0 else "left"}))
        self.stage.drag_finished.connect(self.on_drag_end)
        self.stage.menu_requested.connect(lambda pos: self.menu.popup(pos))

        self.menu = QMenu()
        self.menu.aboutToShow.connect(self.fill_menu)
        self.tray = QSystemTrayIcon(self._resolve_icon(skin))
        self.tray.setToolTip(self.display_name())
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda r: self.menu.popup(QCursor.pos()) if r == QSystemTrayIcon.Trigger else None)
        self.tray.show()

        self.server: QLocalServer | None = None
        self.start_ipc()

        self.place()
        self.stage.set_flag(Qt.WindowTransparentForInput, bool(self.config["ghost"]))
        self.stage.set_flag(Qt.WindowStaysOnTopHint, bool(self.config["onTop"]))
        self.stage.show()
        self.cache.warm()
        self.engine.settle()

        self.ticker = QTimer()
        self.ticker.timeout.connect(self.engine.tick)
        self.ticker.start(5000)

        self.platform.sample.connect(self.on_sample)
        if self.platform.start() and not self.config["awareness"]:
            self.platform.set_enabled(False)

        self.plugin_ctx = PluginContext(
            emit=self.dispatch_event,
            say=self.stage.show_bubble,
            get_config=lambda: dict(self.config),
            app_version=__version__,
        )
        self.plugins.discover_and_load(self.plugin_ctx, self.config.get("plugins"))

        self.second = QTimer()
        self.second.timeout.connect(self.every_second)
        self.second.start(1000)

        app.aboutToQuit.connect(self.cleanup)
        if not os.environ.get("VIBEPET_NO_GREETING"):
            QTimer.singleShot(1500, lambda: self.dispatch_event({"type": "startup"}))

    # ---- helpers ---------------------------------------------------------------------------

    def display_name(self) -> str:
        custom = (self.config.get("companionName") or "").strip()
        if custom:
            return custom
        return self.active_skin.name if self.active_skin else APP_NAME

    def _resolve_icon(self, skin: SkinInfo) -> QIcon:
        for candidate in (skin.icon_path, paths.bundled_assets_dir() / "icon.png"):
            if candidate and candidate.is_file():
                return QIcon(str(candidate))
        return QIcon()

    def _load_phrases(self, skin: SkinInfo) -> Phrases:
        return Phrases.load_layered(
            language=self.config.get("language", "en"),
            skin_phrases_path=skin.phrases_path,
        )

    # ---- hot-swap skin switching -----------------------------------------------------------

    def _load_manifest(self, skin: SkinInfo) -> dict:
        """Skin manifest with the configured theme; a broken theme falls back to the base clips."""
        theme = self.config.get("theme") or None
        if theme:
            try:
                return self.skins.load_manifest(skin, theme)
            except Exception as exc:
                print(f"theme '{theme}' not loaded: {exc}", file=sys.stderr)
        return self.skins.load_manifest(skin)

    def active_theme(self) -> str:
        return str(self.manifest.get("theme") or "")

    def set_theme(self, theme_id: str) -> tuple[bool, str]:
        """Turn a clip theme of the active skin on ("" = off) and reload the skin."""
        self.config["theme"] = theme_id or ""
        cfg_mod.save_config(self.config)
        return self.switch_skin(self.active_skin.skin_id)

    def switch_skin(self, skin_id: str) -> tuple[bool, str]:
        target = self.skins.get(skin_id)
        if target is None:
            return False, f"Skin '{skin_id}' not found"
        try:
            manifest = self._load_manifest(target)
        except Exception as exc:
            return False, f"Invalid skin manifest: {exc}"

        if self.skins.needs_extract(target, manifest):
            key = f"{target.skin_id}@{manifest.get('theme') or ''}"
            if self._switching_skin == key:
                return True, f"Preparing {target.name}..."
            self._switching_skin = key
            self.stage.show_bubble(f"Preparing {target.name}...")

            def _worker() -> None:
                ok, msg = self.skins.ensure_frames(target, manifest)
                self._skin_signals.ready.emit(key, ok, msg)

            threading.Thread(target=_worker, daemon=True).start()
            return True, f"Preparing {target.name} in background..."

        return self._apply_loaded_skin(target, manifest)

    def _finish_skin_switch(self, key: str, ok: bool, msg: str) -> None:
        if self._switching_skin == key:
            self._switching_skin = None
        if not ok:
            self.stage.show_bubble(f"Skin error: {msg}")
            return
        target = self.skins.get(key.split("@", 1)[0])
        if target is None:
            return
        try:
            manifest = self._load_manifest(target)
        except Exception as exc:
            self.stage.show_bubble(f"Skin error: {exc}")
            return
        self._apply_loaded_skin(target, manifest)
        if self.studio and self.studio.isVisible():
            self.studio.refresh_all()

    def _apply_loaded_skin(self, target: SkinInfo, manifest: dict) -> tuple[bool, str]:
        self.active_skin = target
        self.manifest = manifest
        self.config["skin"] = target.skin_id

        old_bottom_right = self.stage.frameGeometry().bottomRight()
        self.cache = ClipCache(self.skins.manifest_frames_dir(target, manifest), manifest)
        self.cache.configure(self.config["scale"], self.app.devicePixelRatio())

        self.stage.cache = self.cache
        self.stage.stage_w = manifest["stage"]["w"]
        self.stage.stage_h = manifest["stage"]["h"]
        self.stage.apply_scale(self.config["scale"])
        self.stage.set_snow("snow" in (manifest.get("effects") or []))
        self.stage.move(old_bottom_right.x() - self.stage.width() + 1, old_bottom_right.y() - self.stage.height() + 1)
        self.stage.setWindowTitle(self.display_name())

        self.engine.manifest = manifest
        self.engine.clips = manifest["clips"]
        self.engine.phrases = self._load_phrases(target)
        self.engine.current = None
        self.engine.queue.clear()
        self.engine.posture = "stand"

        icon = self._resolve_icon(target)
        self.tray.setIcon(icon)
        self.tray.setToolTip(self.display_name())
        self.app.setWindowIcon(icon)

        self.cache.warm()
        self.engine.settle()
        cfg_mod.save_config(self.config)
        return True, f"Switched to {target.name}"

    def update_user_phrases(self, packs: dict[str, list[str]]) -> None:
        phrases = Phrases(packs)
        phrases.save()
        self.engine.phrases = self._load_phrases(self.active_skin)

    def set_plugin_enabled(self, plugin_id: str, on: bool) -> None:
        self.config.setdefault("plugins", {})[plugin_id] = bool(on)
        self.plugins.set_enabled(plugin_id, bool(on), self.plugin_ctx)
        cfg_mod.save_config(self.config)

    # ---- config & placement ----------------------------------------------------------------

    def apply_config(self, patch: dict[str, Any]) -> None:
        self.config = cfg_mod.merge_config(self.config, patch)
        self.engine.config["flirt"] = self.config["flirt"]
        self.engine.config["autonomy"] = self.config["autonomy"]
        self.engine.config["chatter"] = self.config["chatter"]

        if "companionName" in patch:
            self.stage.setWindowTitle(self.display_name())
            self.tray.setToolTip(self.display_name())

        if "language" in patch:
            self.engine.phrases = self._load_phrases(self.active_skin)

        if "behavior" in patch:
            self.awareness.configure(self.config.get("behavior"))

        if "awareness" in patch:
            self.platform.set_enabled(bool(self.config["awareness"]))
            if not self.config["awareness"]:
                self.engine.away = self.engine.quiet = False
                self.awareness = Awareness()
                self.awareness.configure(self.config.get("behavior"))

        if "ghost" in patch:
            self.stage.set_flag(Qt.WindowTransparentForInput, bool(self.config["ghost"]))

        if "onTop" in patch:
            self.stage.set_flag(Qt.WindowStaysOnTopHint, bool(self.config["onTop"]))

        if "scale" in patch:
            old = self.stage.frameGeometry().bottomRight()
            self.cache.configure(self.config["scale"], self.app.devicePixelRatio())
            self.stage.apply_scale(self.config["scale"])
            self.stage.move(old.x() - self.stage.width() + 1, old.y() - self.stage.height() + 1)
            self.cache.warm()
            if self.engine.current:
                self.stage.play(self.engine.current["name"], self.engine.current["loop"])

        cfg_mod.save_config(self.config)

    def place(self) -> None:
        screen = self.app.primaryScreen().availableGeometry()
        x, y = self.config.get("x"), self.config.get("y")
        if x is None or y is None:
            x, y = screen.right() - self.stage.width() - 24, screen.bottom() - self.stage.height() + 1
        if not any(s.availableGeometry().contains(int(x) + 10, int(y) + 10) for s in self.app.screens()):
            x, y = screen.right() - self.stage.width() - 24, screen.bottom() - self.stage.height() + 1
        self.stage.move(int(x), int(y))

    def on_drag_end(self) -> None:
        pos = self.stage.pos()
        self.config["x"], self.config["y"] = pos.x(), pos.y()
        cfg_mod.save_config(self.config)
        self.dispatch_event({"type": "dragend"})

    def every_second(self) -> None:
        self.plugins.tick(self.plugin_ctx)
        if self.config["awareness"]:
            for ev in self.awareness.tick(time.monotonic() * 1000):
                self.dispatch_event(ev)

    def on_sample(self, x: int, y: int, cls: str, fullscreen: bool, vw: int, vh: int) -> None:
        if not self.config["awareness"]:
            return
        ratio = self.app.primaryScreen().virtualGeometry().width() / vw if vw else 1.0
        px, py = x * ratio, y * ratio
        self.cursor = (px, py)
        her = None
        if self.stage.press is None and not self.config["ghost"] and self.stage.isVisible():
            f = self.stage._figure_rect().translated(self.stage.pos())
            her = (f.left(), f.top(), f.right(), f.bottom())
        for ev in self.awareness.sample(time.monotonic() * 1000, px, py, cls, fullscreen, her):
            self.dispatch_event(ev)

    # ---- events & IPC ----------------------------------------------------------------------

    def dispatch_event(self, ev: dict[str, Any]) -> dict[str, Any]:
        res = self.engine.handle(ev)
        self.plugins.notify_event(ev, self.plugin_ctx)
        return res

    def start_ipc(self) -> None:
        name = paths.ipc_server_name()
        QLocalServer.removeServer(name)
        self.server = QLocalServer()
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._on_connection)
        if not self.server.listen(name):
            print("IPC server unavailable:", self.server.errorString(), file=sys.stderr)

    def _on_connection(self) -> None:
        assert self.server is not None
        while self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            conn.buf = b""  # type: ignore[attr-defined]
            conn.readyRead.connect(lambda c=conn: self._on_data(c))
            conn.disconnected.connect(conn.deleteLater)

    def _on_data(self, conn) -> None:
        conn.buf += bytes(conn.readAll())
        if len(conn.buf) > 65536:
            return conn.disconnectFromServer()
        while b"\n" in conn.buf:
            line, conn.buf = conn.buf.split(b"\n", 1)
            reply = self._dispatch_ipc(line.decode("utf-8", "replace"))
            conn.write(json.dumps(reply, ensure_ascii=False).encode("utf-8") + b"\n")
            conn.flush()

    def _dispatch_ipc(self, line: str) -> dict[str, Any]:
        try:
            ev = json.loads(line)
        except ValueError:
            return {"ok": False, "error": "bad json"}
        if not isinstance(ev, dict) or not isinstance(ev.get("type"), str):
            return {"ok": False, "error": "missing type"}
        t = ev["type"]
        if t == "status":
            return {
                "ok": True,
                "skin": self.active_skin.skin_id,
                "theme": self.active_theme(),
                "name": self.display_name(),
                **self.engine.status(),
                "clipNames": list(self.manifest["clips"]),
            }
        if t == "quit":
            QTimer.singleShot(50, self.app.quit)
            return {"ok": True}
        if t == "skin" and isinstance(ev.get("skin"), str):
            ok, msg = self.switch_skin(ev["skin"])
            return {"ok": ok, "message": msg}
        if t == "theme" and isinstance(ev.get("theme"), str):
            ok, msg = self.set_theme(ev["theme"])
            return {"ok": ok, "message": msg}
        if t == "config":
            self.apply_config(ev.get("config") or {})
        return {"ok": True, **self.dispatch_event(ev)}

    # ---- tray menu & Studio ----------------------------------------------------------------

    def open_studio(self) -> None:
        if self.studio is None:
            self.studio = StudioDialog(self)
        else:
            self.studio.refresh_all()
        self.studio.show()
        self.studio.raise_()
        self.studio.activateWindow()

    def toggle_visible(self) -> None:
        self.stage.setVisible(not self.stage.isVisible())

    def reset_position(self) -> None:
        self.config["x"] = self.config["y"] = None
        self.place()
        cfg_mod.save_config(self.config)

    def fill_menu(self) -> None:
        m = self.menu
        m.clear()
        st = self.engine.status()

        head = m.addAction(f"{self.display_name()} · {st['posture']} · {st['mood']}")
        head.setEnabled(False)
        m.addAction("Open Studio...").triggered.connect(self.open_studio)
        m.addAction("Hide" if self.stage.isVisible() else "Show").triggered.connect(self.toggle_visible)

        skin_menu = m.addMenu("Skin")
        sgroup = QActionGroup(skin_menu)
        for sk in self.skins.discover():
            a = skin_menu.addAction(sk.name)
            a.setCheckable(True)
            a.setChecked(self.active_skin.skin_id == sk.skin_id)
            sgroup.addAction(a)
            a.triggered.connect(lambda _=False, sid=sk.skin_id: self.switch_skin(sid))
        for theme in self.skins.themes(self.active_skin):
            a = skin_menu.addAction(f"{theme.name} theme")
            a.setCheckable(True)
            a.setChecked(self.active_theme() == theme.theme_id)
            a.triggered.connect(lambda on, tid=theme.theme_id: self.set_theme(tid if on else ""))
        m.addSeparator()

        def check(menu, label, on, fn):
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(bool(on))
            a.toggled.connect(fn)

        check(m, "Flirt mode", self.config["flirt"], lambda on: self.apply_config({"flirt": on}))
        check(m, "Free will (idle behaviour)", self.config["autonomy"], lambda on: self.apply_config({"autonomy": on}))

        life = m.addMenu("Life")
        check(
            life,
            f"Desk awareness ({self.platform.label})",
            self.config["awareness"] and self.platform.ok,
            lambda on: self.apply_config({"awareness": on}),
        )
        talk = life.addMenu("Speech bubbles")
        grp = QActionGroup(talk)
        for level, label in ((0, "Off"), (1, "Rare"), (2, "Often")):
            act = talk.addAction(label)
            act.setCheckable(True)
            act.setChecked(self.config["chatter"] == level)
            grp.addAction(act)
            act.triggered.connect(lambda _=False, lvl=level: self.apply_config({"chatter": lvl}))

        win = m.addMenu("Window")
        check(win, "Always on top", self.config["onTop"], lambda on: self.apply_config({"onTop": on}))
        check(win, "Click-through", self.config["ghost"], lambda on: self.apply_config({"ghost": on}))
        size = win.addMenu("Size")
        group = QActionGroup(size)
        for s in SCALES:
            a = size.addAction(f"{round(s * 100)}%")
            a.setCheckable(True)
            a.setChecked(self.config["scale"] == s)
            group.addAction(a)
            a.triggered.connect(lambda _=False, sc=s: self.apply_config({"scale": sc}))
        win.addAction("Reset position").triggered.connect(self.reset_position)
        m.addSeparator()

        sub = m.addMenu("Posture")
        for p in ALL_POSTURES:
            a = sub.addAction(p)
            a.setEnabled(self.engine.posture_available(p))
            a.triggered.connect(lambda _=False, pos=p: self.dispatch_event({"type": "posture", "posture": pos}))

        sub = m.addMenu("Mood")
        for mood in MOODS:
            sub.addAction(mood).triggered.connect(
                lambda _=False, md=mood: self.dispatch_event({"type": "mood", "mood": md, "seconds": 900})
            )

        sub = m.addMenu("Play reaction")
        reactions = sorted(
            {n.split(".")[1] for n in self.manifest["clips"] if n.split(".")[0] in ALL_POSTURES and "." in n}
        )
        for r in reactions:
            sub.addAction(r).triggered.connect(lambda _=False, rx=r: self.dispatch_event({"type": "do", "reaction": rx}))
        m.addSeparator()

        check(m, "Start at login", self.platform.autostart_enabled(), self.platform.set_autostart)
        m.addAction("Quit").triggered.connect(self.app.quit)

    def cleanup(self) -> None:
        self.plugins.unload_all()
        self.platform.stop()
        if self.server:
            self.server.close()
            QLocalServer.removeServer(paths.ipc_server_name())


def run_gui(*, skin_override: str | None = None) -> int:
    app = QApplication([APP_ID])
    app.setApplicationName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    companion = VibePetApp(app, skin_override=skin_override)  # noqa: F841
    return app.exec()
