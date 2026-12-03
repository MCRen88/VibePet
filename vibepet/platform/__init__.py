"""Platform abstraction layer for VibePet (Linux KDE, Linux X11/generic, Windows)."""
from __future__ import annotations

import os
import sys

from .base import PlatformAdapter
from .linux_x11 import LinuxGenericAdapter


def create_platform_adapter() -> PlatformAdapter:
    """Create the best available platform adapter for the current OS/desktop."""
    if sys.platform == "win32":
        from .windows import WindowsAdapter
        return WindowsAdapter()

    if sys.platform.startswith("linux") and not os.environ.get("VIBEPET_NO_KWIN"):
        try:
            from .linux_kde import LinuxKDEAdapter
            adapter = LinuxKDEAdapter()
            if adapter.is_kwin_available():
                return adapter
        except Exception:
            pass

    return LinuxGenericAdapter()


__all__ = ["PlatformAdapter", "create_platform_adapter"]
