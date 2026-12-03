"""Generic Linux / X11 fallback adapter (cursor polling via QCursor + XDG autostart)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor

from .base import PlatformAdapter
from .linux_kde import xdg_autostart_enabled, xdg_set_autostart


class LinuxGenericAdapter(PlatformAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.label = "Linux (cursor)"
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._poll)

    def start(self) -> bool:
        self.ok = True
        if self.awareness_on:
            self._timer.start()
        return True

    def stop(self) -> None:
        self._timer.stop()

    def set_enabled(self, on: bool) -> None:
        self.awareness_on = bool(on)
        if self.awareness_on and self.ok:
            self._timer.start()
        else:
            self._timer.stop()

    def autostart_enabled(self) -> bool:
        return xdg_autostart_enabled()

    def set_autostart(self, on: bool, exec_cmd: str | None = None, icon: Path | None = None) -> bool:
        return xdg_set_autostart(on, exec_cmd, icon)

    def _poll(self) -> None:
        pos = QCursor.pos()
        self.sample.emit(pos.x(), pos.y(), "", False, 0, 0)
