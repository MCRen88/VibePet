"""The on-screen window: a frameless, translucent, always-on-top widget that paints WebP frame sequences."""
import threading
import time
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QWidget

from .snow import SnowField

BUBBLE_ROOM = 68   # transparent strip above the figure for the speech bubble (up to three lines)
XFADE = 0.16       # seconds of cross-dissolve when one clip hands over to another (a clip's "xfade" overrides it)
HURRY = 0.45       # seconds she may take to reach a rest frame before an interrupting clip starts
HURRY_MIN, HURRY_MAX = 3.0, 6.0  # playback speed limits for that
BUBBLE_W = 240     # the window is at least this wide so phrases fit; the input mask keeps the empty sides click-through
SNOW_IDLE_STEP = 1 / 15  # snow steps with each new clip frame; on a held frame at least this often


class ClipCache:
    """Decoded, pre-scaled frames per clip. Loading is lazy; warm() fills the cache from a background thread."""

    def __init__(self, frames_dir, manifest):
        self.dir = Path(frames_dir)
        self.manifest = manifest["clips"]
        self.scale = 1.0
        self.dpr = 1.0
        self._frames = {}
        self._lock = threading.Lock()
        self._rest = {}

    def configure(self, scale, dpr):
        with self._lock:
            self.scale, self.dpr = scale, dpr
            self._frames.clear()

    def get(self, name):
        with self._lock:
            hit = self._frames.get(name)
            scale, dpr = self.scale, self.dpr
        if hit is not None:
            return hit
        # Decoded outside the lock: the warm-up thread must not make the window wait for a whole other clip.
        frames = self._load(name, scale, dpr)
        with self._lock:
            if (scale, dpr) != (self.scale, self.dpr):  # resized meanwhile: these are the wrong size
                return self._frames.get(name) or []
            return self._frames.setdefault(name, frames)

    def warm(self):
        threading.Thread(target=lambda: [self.get(n) for n in list(self.manifest)], daemon=True).start()

    def rest(self, name):
        """Frame indices where the clip is in its rest pose (manifest "rest" ranges): safe places to leave it."""
        if name not in self._rest:
            clip = self.manifest.get(name) or {}
            self._rest[name] = sorted({i for a, b in clip.get("rest") or [] for i in range(a, b + 1)})
        return self._rest[name]

    def _load(self, name, scale, dpr):
        clip = self.manifest.get(name)
        if not clip:
            return []
        tw, th = round(clip["w"] * scale * dpr), round(clip["h"] * scale * dpr)
        out = []
        for path in sorted((self.dir / name).glob("*.webp")):
            img = QImage(str(path))
            if img.isNull():
                continue
            img = img.scaled(tw, th, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            img = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
            img.setDevicePixelRatio(dpr)
            out.append(img)
        return out


_SPRITES = {}


def _sprite(kind, r, dpr, alpha=1.0):
    """A soft snow dot ("flake") or a flat snow cap ("cap"), cached. Radius is quantised to 0.25 px and the
    opacity to steps of 0.1 and baked in: painting with QPainter.setOpacity per sprite is much slower."""
    rq = max(0.5, round(r * 4) / 4)
    aq = max(0.1, round(alpha * 10) / 10)
    key = (kind, rq, aq, dpr)
    img = _SPRITES.get(key)
    if img is None:
        rx, ry = (rq * 1.35, rq * 0.65) if kind == "cap" else (rq, rq)
        pad = 1.5
        w, h = 2 * (rx + pad), 2 * (ry + pad)
        img = QImage(max(1, round(w * dpr)), max(1, round(h * dpr)), QImage.Format_ARGB32_Premultiplied)
        img.setDevicePixelRatio(dpr)
        img.fill(0)
        sp = QPainter(img)
        sp.setRenderHint(QPainter.Antialiasing)
        sp.setPen(Qt.NoPen)
        sp.setOpacity(aq)
        c = QPointF(w / 2, h / 2)
        # A cool rim (a shade under a cap) keeps white snow visible over light windows.
        sp.setBrush(QColor(130, 150, 182, 75))
        sp.drawEllipse(c + QPointF(0, 0.7 if kind == "cap" else 0), rx + 0.5, ry + 0.5)
        sp.setBrush(QColor(253, 254, 255))
        sp.drawEllipse(c, rx, ry)
        sp.end()
        _SPRITES[key] = img
    return img


class Stage(QWidget):
    ended = Signal(str)          # a one-shot clip finished (or failed to load)
    poked = Signal()             # click without drag
    menu_requested = Signal(QPoint)
    dragged = Signal(int)        # horizontal movement in px, to pick drag.left / drag.right
    drag_finished = Signal()

    def __init__(self, cache, manifest, scale):
        super().__init__()
        self.cache = cache
        self.stage_w, self.stage_h = manifest["stage"]["w"], manifest["stage"]["h"]
        self.scale = scale
        self.clip_name = None
        self.frames = []
        self.fps = 24.0
        self.loop = True
        self.t0 = 0.0
        self.frame_idx = -1
        self.finished = False
        self.bubble_text = ""
        self.bubble_alpha = 0.0
        self.bubble_on = False
        self.press = None
        self.moved = False
        self.prev_img = None     # last frame of the clip that just ended, dissolved into the new one
        self.xfade_t0 = 0.0
        self.xfade = XFADE
        self.hurry = None        # dict while she hurries to a rest frame: pos, target, step, t, then (name, loop)
        self.snow = None         # SnowField while a theme with the "snow" effect is on
        self.snow_t = 0.0
        self.floor_cache = {}    # clip name -> foot line (logical px from the figure top)

        # Tool + stay-on-top: KWin keeps it above normal windows and out of the taskbar.
        # WindowDoesNotAcceptFocus: she must never steal focus from the terminal or editor.
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setCursor(Qt.OpenHandCursor)
        self.setWindowTitle("VibePet")

        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._tick)
        self.bubble_timer = QTimer(self)
        self.bubble_timer.setSingleShot(True)
        self.bubble_timer.timeout.connect(lambda: self._fade(0.0))
        self.fade = QVariantAnimation(self)
        self.fade.setDuration(180)
        self.fade.valueChanged.connect(self._set_bubble_alpha)
        self.apply_scale(scale)  # after the timers: it builds the input mask

    # ---- layout ----------------------------------------------------------------------------

    def apply_scale(self, scale):
        self.scale = scale
        self.setFixedSize(max(round(self.stage_w * scale), BUBBLE_W), round(self.stage_h * scale) + BUBBLE_ROOM)
        self.floor_cache.clear()
        if self.snow is not None:
            self.snow.resize(round(self.stage_w * scale), round(self.stage_h * scale), scale)
        self._update_mask()

    def set_snow(self, on):
        """Falling snow that settles on her and under her feet (a theme effect)."""
        if not on:
            self.snow = None
        elif self.snow is None:
            self.snow = SnowField(round(self.stage_w * self.scale), round(self.stage_h * self.scale), self.scale)
            self.snow_t = time.monotonic()
        self.floor_cache.clear()
        self.update()

    def set_flag(self, flag, on):
        """Changing a window flag hides the window, so show it again (without taking focus)."""
        was_visible = self.isVisible()
        self.setWindowFlag(flag, on)
        if was_visible:
            self.show()

    # ---- playback --------------------------------------------------------------------------

    def play(self, name, loop):
        """Start a clip. If another one is in mid-motion, she first hurries to its nearest rest frame, so the
        handover joins two matching poses instead of dissolving out of an arbitrary one."""
        if self.hurry and name == self.clip_name and loop == self.loop:
            self.hurry = None  # asked back into the clip she is leaving: just carry on
            self.t0 = time.monotonic() - self.frame_idx / self.fps
            return
        target = self._rest_target(name)
        if target is None:
            self.hurry = None
            return self._start(name, loop)
        dist = abs(target - self.frame_idx)
        speed = min(HURRY_MAX, max(HURRY_MIN, dist / (HURRY * self.fps)))
        self.hurry = {"pos": float(self.frame_idx), "target": target, "t": time.monotonic(),
                      "step": speed * self.fps * (1 if target > self.frame_idx else -1), "next": (name, loop)}

    def _rest_target(self, name):
        """The rest frame to reach before `name` may start, or None when it can start right away."""
        n = len(self.frames)
        if not n or name == self.clip_name or name.startswith("drag.") or (self.clip_name or "").startswith("drag."):
            return None  # dragging is immediate in both directions
        if self.finished or not 0 <= self.frame_idx < n:
            return None
        rest = self.cache.rest(self.clip_name)
        if not rest or self.frame_idx in rest:
            return None
        if self.loop:  # a loop may be left through its seam: frame n is frame 0 again
            cands = rest + [r + n for r in rest] + [r - n for r in rest]
        else:
            cands = rest
        return min(cands, key=lambda r: abs(r - self.frame_idx))

    def _start(self, name, loop):
        frames = self.cache.get(name)
        if not frames:  # a broken or missing clip must not freeze her
            QTimer.singleShot(0, lambda: self.ended.emit(name))
            return
        if self.frames and 0 <= self.frame_idx < len(self.frames) and name != self.clip_name:
            self.prev_img, self.xfade_t0 = self.frames[self.frame_idx], time.monotonic()
            self.xfade = (self.cache.manifest[name].get("xfade") or XFADE * 1000) / 1000
        self.clip_name, self.frames, self.loop = name, frames, loop
        self.fps = float(self.cache.manifest[name].get("fps", 24))
        self.t0 = time.monotonic()
        self.frame_idx = 0
        self.finished = False
        if not self.timer.isActive():
            self.timer.start()
        self._update_mask()
        self.update()

    def _tick(self):
        before = (self.clip_name, self.frame_idx)
        self._tick_clip()
        if self.snow is not None and self.frames:
            # Step the snow together with the clip's own frame changes, so both share one repaint.
            self._snow_tick(force=(self.clip_name, self.frame_idx) != before)

    def _tick_clip(self):
        if not self.frames:
            return
        n = len(self.frames)
        if self.hurry:
            h, now = self.hurry, time.monotonic()
            h["pos"] += h["step"] * (now - h["t"])
            h["t"] = now
            if (h["pos"] - h["target"]) * h["step"] >= 0:  # reached (or passed) the rest frame
                self.frame_idx = h["target"] % n
                self.hurry = None
                return self._start(*h["next"])
            self.frame_idx = int(h["pos"]) % n
            return self.update()
        idx = int((time.monotonic() - self.t0) * self.fps)
        if self.loop:
            idx %= n
        elif idx >= n:
            idx = n - 1
            if not self.finished:  # hold the last frame until the engine picks the next clip
                self.finished = True
                self.update()
                self.ended.emit(self.clip_name)
                return
        if idx != self.frame_idx or self._fading():
            self.frame_idx = idx
            self.update()

    def _current_img(self):
        if self.frames and 0 <= self.frame_idx < len(self.frames):
            return self.frames[self.frame_idx]
        return None

    def _snow_origin(self):
        """Top-left of the figure in window coordinates (logical px), as paintEvent places it."""
        img = self._current_img()
        if img is None:
            return 0.0, 0.0
        w, h = img.width() / self.cache.dpr, img.height() / self.cache.dpr
        return (self.width() - w) / 2, self.height() - h

    def _floor_y(self):
        """Lowest opaque row of the clip's first frame: where her boots touch the ground."""
        name = self.clip_name
        if name not in self.floor_cache:
            img, dpr = self.frames[0], self.cache.dpr
            floor = img.height()
            for y in range(img.height() - 1, -1, -1):
                if any(img.pixel(x, y) >> 24 > 140 for x in range(0, img.width(), 2)):
                    floor = y
                    break
            self.floor_cache[name] = floor / dpr
        return self.floor_cache[name]

    def _snow_tick(self, force=False):
        now = time.monotonic()
        if not force and now - self.snow_t < SNOW_IDLE_STEP:
            return
        dt, self.snow_t = now - self.snow_t, now
        img, dpr = self._current_img(), self.cache.dpr
        if img is None:
            return
        iw, ih = img.width(), img.height()

        def alpha_at(x, y):
            px, py = int(x * dpr), int(y * dpr)
            if 0 <= px < iw and 0 <= py < ih:
                return img.pixel(px, py) >> 24
            return 0

        self.snow.step(dt, alpha_at, self._floor_y())
        self.update()

    def _stuck_layer(self):
        """Snow resting on her and the drift at her feet, cached as one image: it changes a few times a second,
        not every frame. Rebuilt when a flake lands, falls off or melts, and once a second for the melt fade."""
        snow, dpr, now = self.snow, self.cache.dpr, time.monotonic()
        layer = getattr(self, "_layer", None)
        if layer is not None and self._layer_key == (snow.version, dpr) and now - self._layer_t < 1.0:
            return layer
        layer = QImage(max(1, round(snow.w * dpr)), max(1, round(snow.h * dpr)), QImage.Format_ARGB32_Premultiplied)
        layer.setDevicePixelRatio(dpr)
        layer.fill(0)
        lp = QPainter(layer)
        if self.frames and any(d > 0.2 for d in snow.drift):
            # Drift under her feet: a soft white mound with a cool shadow edge, in front of the boots.
            floor = self._floor_y()
            path = QPainterPath()
            path.moveTo(0, floor + 2)
            for i, d in enumerate(snow.drift):
                path.lineTo(i * 2 + 1, floor - d)
            path.lineTo(snow.cols * 2, floor + 2)
            path.closeSubpath()
            lp.setRenderHint(QPainter.Antialiasing)
            lp.setPen(Qt.NoPen)
            lp.setBrush(QColor(150, 170, 200, 90))
            lp.drawPath(path.translated(0, 1.2))
            lp.setBrush(QColor(250, 252, 255, 235))
            lp.drawPath(path)
        for s in snow.stuck:
            a = s.opacity()
            if a <= 0.02:
                continue
            spr = _sprite("cap", s.r, dpr)
            lp.setOpacity(a)
            lp.drawImage(QPoint(round(s.x - spr.width() / (2 * dpr)), round(s.y - spr.height() / (2 * dpr))), spr)
        lp.end()
        self._layer, self._layer_key, self._layer_t = layer, (snow.version, dpr), now
        return layer

    def _paint_snow(self, p):
        ox, oy = self._snow_origin()
        snow = self.snow
        p.save()
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        # Flakes and caps are pre-rendered sprites blitted at whole pixels: hundreds of antialiased ellipses,
        # or sprites at fractional positions (smooth-transform path), cost several times more CPU.
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        dpr = self.cache.dpr
        p.drawImage(QPoint(round(ox), round(oy)), self._stuck_layer())
        for f in snow.flakes:
            spr = _sprite("flake", f.r, dpr, f.a)
            p.drawImage(QPoint(round(ox + f.x - spr.width() / (2 * dpr)), round(oy + f.y - spr.height() / (2 * dpr))), spr)
        p.restore()

    def _fading(self):
        return self.prev_img is not None and time.monotonic() - self.xfade_t0 < self.xfade

    # ---- bubble ----------------------------------------------------------------------------

    def show_bubble(self, text, ms=4000):
        if not text:
            return
        self.bubble_text = text
        self.bubble_on = True
        self._update_mask()
        self._fade(1.0)
        self.bubble_timer.start(ms or 1800)

    def _fade(self, target):
        self.fade.stop()
        self.fade.setStartValue(self.bubble_alpha)
        self.fade.setEndValue(target)
        self.fade.start()

    def _set_bubble_alpha(self, v):
        self.bubble_alpha = float(v)
        if self.bubble_alpha <= 0.01 and self.fade.endValue() == 0.0:
            self.bubble_on = False
            self._update_mask()  # fully faded: give the area back to the windows underneath
        self.update()

    def _bubble_rect(self):
        font = QFont(self.font())
        font.setPixelSize(13)
        font.setBold(True)
        inner = self.width() - 28
        box = QFontMetrics(font).boundingRect(QRect(0, 0, inner, 1000), Qt.TextWordWrap, self.bubble_text)
        w = min(max(box.width() + 20, 28), self.width() - 8)
        h = min(box.height() + 12, BUBBLE_ROOM - 4)
        return QRectF((self.width() - w) / 2, 2, w, h), font

    def _figure_rect(self):
        if not self.frames:
            return QRect()
        img = self.frames[0]
        w, h = round(img.width() / self.cache.dpr), round(img.height() / self.cache.dpr)
        return QRect((self.width() - w) // 2, self.height() - h, w, h)

    def _update_mask(self):
        """Only the figure and the visible bubble take mouse input; the rest of the window is transparent to it."""
        region = QRegion(self._figure_rect())
        if self.bubble_on:
            region += QRegion(self._bubble_rect()[0].toAlignedRect())
        self.setMask(region if not region.isEmpty() else QRegion(0, 0, 1, 1))

    # ---- painting --------------------------------------------------------------------------

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self.frames and 0 <= self.frame_idx < len(self.frames):
            img = self.frames[self.frame_idx]
            w, h = img.width() / self.cache.dpr, img.height() / self.cache.dpr
            target = QRectF((self.width() - w) / 2, self.height() - h, w, h)
            if self._fading():
                # A true cross-dissolve: old * (1 - k) + new * k. Painting both with plain alpha blending
                # instead made her up to 25% see-through in the middle of every handover.
                k = (time.monotonic() - self.xfade_t0) / self.xfade
                k = k * k * (3 - 2 * k)  # ease in and out
                # (Plus with an opacity clamps before it scales, so the new frame is faded into a buffer first.)
                part = QImage(img.size(), QImage.Format_ARGB32_Premultiplied)
                part.setDevicePixelRatio(img.devicePixelRatio())
                part.fill(0)
                bp = QPainter(part)
                bp.setOpacity(k)
                bp.drawImage(0, 0, img)
                bp.end()
                p.setOpacity(1 - k)
                p.drawImage(target, self.prev_img)
                p.setOpacity(1.0)
                p.setCompositionMode(QPainter.CompositionMode_Plus)
                p.drawImage(target, part)
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            else:
                self.prev_img = None
                p.drawImage(target, img)
        if self.snow is not None:
            self._paint_snow(p)
        if self.bubble_alpha > 0.01 and self.bubble_text:
            self._paint_bubble(p)

    def _paint_bubble(self, p):
        rect, font = self._bubble_rect()
        p.setOpacity(self.bubble_alpha)
        p.setFont(font)
        p.setBrush(QColor(24, 24, 30, 220))
        p.setPen(QPen(QColor(190, 160, 255, 140), 1))
        p.drawRoundedRect(rect, 14, 14)
        p.setPen(QColor("#f1ecff"))
        p.drawText(rect.adjusted(6, 0, -6, 0), Qt.AlignCenter | Qt.TextWordWrap, self.bubble_text)

    # ---- pointer ---------------------------------------------------------------------------

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.menu_requested.emit(e.globalPosition().toPoint())
        elif e.button() == Qt.LeftButton:
            self.press = e.globalPosition().toPoint()
            self.moved = False

    def mouseMoveEvent(self, e):
        if self.press is None:
            return
        pos = e.globalPosition().toPoint()
        delta = pos - self.press
        if not self.moved and delta.manhattanLength() < 4:
            return
        if not self.moved:
            self.moved = True
            self.setCursor(Qt.ClosedHandCursor)
        self.press = pos
        self.move(self.pos() + delta)
        if abs(delta.x()) > 1:
            self.dragged.emit(delta.x())

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.LeftButton or self.press is None:
            return
        self.press = None
        self.setCursor(Qt.OpenHandCursor)
        if self.moved:
            self.drag_finished.emit()
        else:
            self.poked.emit()
