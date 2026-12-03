"""Abstract base for OS-specific awareness, window management, and autostart."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QObject, Signal


class PlatformAdapter(QObject):
    """Emits desk-awareness samples and manages OS autostart."""

    # cursor x, y, window class, fullscreen, virtual w, h (logical px; 0,0 = physical/direct)
    sample = Signal(int, int, str, bool, int, int)

    def __init__(self) -> None:
        super().__init__()
        self.ok: bool = False
        self.awareness_on: bool = True
        self.label: str = "generic"

    def start(self) -> bool:
        return False

    def stop(self) -> None:
        pass

    def set_enabled(self, on: bool) -> None:
        self.awareness_on = bool(on)

    def autostart_enabled(self) -> bool:
        return False

    def set_autostart(self, on: bool, exec_cmd: str | None = None, icon: Path | None = None) -> bool:
        return False

    @staticmethod
    def has_display() -> bool:
        if sys.platform == "win32" or sys.platform == "darwin":
            return True
        wayland = os.environ.get("WAYLAND_DISPLAY")
        x11 = os.environ.get("DISPLAY")
        runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or "")
        return bool((wayland and (runtime / wayland).exists()) or x11)
