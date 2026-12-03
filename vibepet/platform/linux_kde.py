"""Linux KDE Plasma adapter: KWin D-Bus scripting bridge + XDG autostart."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import ClassInfo, QTimer, Slot
from PySide6.QtDBus import QDBusConnection, QDBusInterface

from .. import APP_ID, APP_NAME, paths
from .base import PlatformAdapter

SERVICE = "org.vibepet.Companion"
OBJECT = "/Awareness"
KWIN_DIR = Path(__file__).resolve().parent / "kwin"
AWARENESS = ("vibepet-awareness", KWIN_DIR / "awareness" / "main.qml")
WINDOW = ("vibepet-window", KWIN_DIR / "shell" / "main.qml")
STALE_S = 10

XDG_ENTRY = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{APP_ID}.desktop"
XDG_TEMPLATE = """[Desktop Entry]
Type=Application
Name={name}
Comment=Animated desktop companion
Exec={exec}
Icon={icon}
Terminal=false
X-KDE-autostart-after=panel
X-GNOME-Autostart-enabled=true
"""


def xdg_autostart_enabled() -> bool:
    return XDG_ENTRY.exists()


def xdg_set_autostart(on: bool, exec_cmd: str | None = None, icon: Path | None = None) -> bool:
    try:
        if not on:
            XDG_ENTRY.unlink(missing_ok=True)
            return True
        XDG_ENTRY.parent.mkdir(parents=True, exist_ok=True)
        appimage = os.environ.get("APPIMAGE")
        if exec_cmd:
            cmd = exec_cmd
        elif appimage:
            cmd = f'"{appimage}"'
        elif paths.is_frozen():
            cmd = f'"{sys.executable}"'
        else:
            cmd = f'"{sys.executable}" -m vibepet.cli'
        ico = icon or (APP_ID if appimage else (paths.bundled_assets_dir() / "icon.png"))
        XDG_ENTRY.write_text(XDG_TEMPLATE.format(name=APP_NAME, exec=cmd, icon=ico), encoding="utf-8")
        return True
    except OSError:
        return False


@ClassInfo({"D-Bus Interface": "org.vibepet.Awareness"})
class LinuxKDEAdapter(PlatformAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.label = "KDE KWin"
        self.bus = QDBusConnection.sessionBus()
        self.kwin = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self.bus)
        self.received = 0.0
        self.loaded_at = 0.0
        self.watchdog = QTimer(self)
        self.watchdog.timeout.connect(self._check)

    def is_kwin_available(self) -> bool:
        return (
            not os.environ.get("VIBEPET_NO_KWIN")
            and self.bus.isConnected()
            and self.kwin.isValid()
            and all(p.exists() for _, p in (AWARENESS, WINDOW))
        )

    @Slot(float, float, str, bool, float, float)
    def Report(self, x, y, cls, fullscreen, vw, vh):  # noqa: N802
        self.received = time.monotonic()
        self.sample.emit(round(x), round(y), cls, fullscreen, round(vw), round(vh))

    def start(self) -> bool:
        if not self.is_kwin_available():
            return False
        if not self.bus.registerService(SERVICE) or not self.bus.registerObject(
            OBJECT, self, QDBusConnection.ExportAllSlots
        ):
            return False
        self.ok = True
        self._load_all()
        self.watchdog.start(5000)
        return True

    def stop(self) -> None:
        self.watchdog.stop()
        if self.kwin.isValid():
            for name, _ in (AWARENESS, WINDOW):
                self.kwin.call("unloadScript", name)

    def set_enabled(self, on: bool) -> None:
        self.awareness_on = bool(on)
        if self.ok:
            self._load_all()

    def autostart_enabled(self) -> bool:
        return xdg_autostart_enabled()

    def set_autostart(self, on: bool, exec_cmd: str | None = None, icon: Path | None = None) -> bool:
        return xdg_set_autostart(on, exec_cmd, icon)

    def _load(self, plugin) -> None:
        name, path = plugin
        self.kwin.call("unloadScript", name)
        self.kwin.call("loadDeclarativeScript", str(path), name)

    def _load_all(self) -> None:
        self._load(WINDOW)
        if self.awareness_on:
            self._load(AWARENESS)
        else:
            self.kwin.call("unloadScript", AWARENESS[0])
        self.kwin.call("start")
        self.loaded_at = time.monotonic()

    def _check(self) -> None:
        window_alive = self.kwin.call("isScriptLoaded", WINDOW[0]).arguments()
        stale = self.awareness_on and time.monotonic() - max(self.received, self.loaded_at) > STALE_S
        if not (window_alive and window_alive[0]) or stale:
            self._load_all()
