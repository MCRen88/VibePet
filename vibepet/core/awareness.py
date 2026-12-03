"""Desk awareness: turns a stream of (cursor, active window class, fullscreen) samples into engine events.

Pure logic with an injected clock, so it is fully unit-tested. Only the cursor position, the window CLASS and the
fullscreen flag are ever seen here: no window titles, no keystrokes, nothing is stored or logged.
"""
from __future__ import annotations

import math
from datetime import datetime

AWAY_MS = 5 * 60_000
HOVER_MS = 1_200
HOVER_COOLDOWN_MS = 300_000
HOVER_MARGIN = 25          # px around figure rectangle that still counts as "on her"
WINDOW_COOLDOWN_MS = 12_000
BREAK_MS = 90 * 60_000
LATE_GAP_MS = 3 * 3_600_000
MOVE_PX = 3                # smaller cursor jitter is not activity


class Awareness:
    def __init__(
        self,
        hour=lambda: datetime.now().hour,
        *,
        away_ms: int = AWAY_MS,
        break_ms: int = BREAK_MS,
        late_gap_ms: int = LATE_GAP_MS,
        hover_cooldown_ms: int = HOVER_COOLDOWN_MS,
        window_cooldown_ms: int = WINDOW_COOLDOWN_MS,
    ):
        self.hour = hour
        self.away_ms = away_ms
        self.break_ms = break_ms
        self.late_gap_ms = late_gap_ms
        self.hover_cooldown_ms = hover_cooldown_ms
        self.window_cooldown_ms = window_cooldown_ms

        self.pos = None
        self.cls = None
        self.fullscreen = False
        self.last_active = None
        self.away = False
        self.away_since = 0
        self.active_since = None
        self.last_break = None
        self.last_late = None
        self.hover_since = None
        self.last_hover = None
        self.last_window = None

    def configure(self, behavior: dict | None = None) -> None:
        if not behavior:
            return
        if "awayMinutes" in behavior:
            self.away_ms = max(1, int(behavior["awayMinutes"])) * 60_000
        if "breakMinutes" in behavior:
            self.break_ms = max(5, int(behavior["breakMinutes"])) * 60_000
        if "lateGapHours" in behavior:
            self.late_gap_ms = max(1, int(behavior["lateGapHours"])) * 3_600_000
        if "hoverCooldownSeconds" in behavior:
            self.hover_cooldown_ms = max(5, int(behavior["hoverCooldownSeconds"])) * 1_000
        if "windowCooldownSeconds" in behavior:
            self.window_cooldown_ms = max(1, int(behavior["windowCooldownSeconds"])) * 1_000

    def sample(self, t, x, y, cls, fullscreen, rect=None):
        """t: ms (monotonic). rect: window (l, t, r, b) in the same pixels as x, y; None while dragging."""
        out = []
        if self.pos is None:
            self.pos, self.cls = (x, y), cls
            self.last_active = self.active_since = t
            self.fullscreen = fullscreen
            return out

        was_fullscreen = self.fullscreen
        win_changed = bool(cls) and cls != self.cls
        moved = math.hypot(x - self.pos[0], y - self.pos[1]) >= MOVE_PX or cls != self.cls
        if moved:
            self.pos, self.cls = (x, y), cls
            if self.away:
                self.away = False
                self.active_since = t
                out.append({"type": "back", "seconds": round((t - self.away_since) / 1000)})
            self.last_active = t

        if fullscreen != self.fullscreen:
            self.fullscreen = fullscreen
            out.append({"type": "quiet", "on": fullscreen})

        if (
            win_changed
            and not fullscreen
            and not was_fullscreen
            and (self.last_window is None or t - self.last_window >= self.window_cooldown_ms)
        ):
            self.last_window = t
            out.append({"type": "window"})

        out += self._hover(t, x, y, rect)
        return out

    def tick(self, t):
        """Time-driven checks; call about once a second."""
        out = []
        if self.last_active is None:
            return out
        if not self.away and t - self.last_active >= self.away_ms:
            self.away = True
            self.away_since = self.last_active
            out.append({"type": "away"})
        if not self.away:
            if t - self.active_since >= self.break_ms and (self.last_break is None or t - self.last_break >= self.break_ms):
                self.last_break = t
                out.append({"type": "break"})
            if 1 <= self.hour() < 5 and (self.last_late is None or t - self.last_late >= self.late_gap_ms):
                self.last_late = t
                out.append({"type": "late"})
        return out

    def _hover(self, t, x, y, rect):
        inside = bool(rect) and rect[0] - HOVER_MARGIN <= x <= rect[2] + HOVER_MARGIN and rect[1] - HOVER_MARGIN <= y <= rect[3] + HOVER_MARGIN
        if not inside or self.fullscreen:
            self.hover_since = None
            return []
        if self.hover_since is None:
            self.hover_since = t
            return []
        if t - self.hover_since >= HOVER_MS and (self.last_hover is None or t - self.last_hover >= self.hover_cooldown_ms):
            self.last_hover = t
            return [{"type": "hover"}]
        return []
