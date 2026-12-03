"""Windows native Win32 adapter: cursor, foreground window class, fullscreen check, Registry autostart."""
from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from pathlib import Path

from PySide6.QtCore import QTimer

from .. import APP_NAME, paths
from .base import PlatformAdapter

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


class _POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left", wintypes.LONG),
        ("top", wintypes.LONG),
        ("right", wintypes.LONG),
        ("bottom", wintypes.LONG),
    ]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", wintypes.DWORD),
    ]


class WindowsAdapter(PlatformAdapter):
    def __init__(self) -> None:
        super().__init__()
        self.label = "Windows (Win32)"
        self._timer = QTimer(self)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._poll)

    def start(self) -> bool:
        if sys.platform != "win32":
            return False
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
        if sys.platform != "win32":
            return False
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ) as key:
                winreg.QueryValueEx(key, APP_NAME)
                return True
        except OSError:
            return False

    def set_autostart(self, on: bool, exec_cmd: str | None = None, icon: Path | None = None) -> bool:
        if sys.platform != "win32":
            return False
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                if not on:
                    try:
                        winreg.DeleteValue(key, APP_NAME)
                    except FileNotFoundError:
                        pass
                    return True
                cmd = exec_cmd or (
                    f'"{sys.executable}"' if paths.is_frozen() else f'"{sys.executable}" -m vibepet.cli'
                )
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd)
                return True
        except OSError:
            return False

    def _poll(self) -> None:
        try:
            user32 = ctypes.windll.user32
            pt = _POINT()
            user32.GetCursorPos(ctypes.byref(pt))

            hwnd = user32.GetForegroundWindow()
            cls = ""
            fullscreen = False
            if hwnd:
                buf = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(hwnd, buf, 256)
                cls = buf.value or ""
                # Ignore desktop/shell windows for fullscreen detection
                if cls not in ("Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd"):
                    rect = _RECT()
                    if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        hmon = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
                        mi = _MONITORINFO()
                        mi.cbSize = ctypes.sizeof(_MONITORINFO)
                        if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                            m = mi.rcMonitor
                            fullscreen = (
                                rect.left <= m.left
                                and rect.top <= m.top
                                and rect.right >= m.right
                                and rect.bottom >= m.bottom
                            )
            self.sample.emit(int(pt.x), int(pt.y), cls, fullscreen, 0, 0)
        except Exception:
            pass
