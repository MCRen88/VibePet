"""Cross-platform filesystem paths for VibePet (Linux XDG, Windows APPDATA/LOCALAPPDATA, PyInstaller)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_ID, APP_NAME


def is_frozen() -> bool:
    """Return True when running inside a PyInstaller / Nuitka bundle."""
    return bool(getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"))


def bundle_root() -> Path:
    """Root directory containing bundled assets (works in dev checkout and frozen executable)."""
    if is_frozen():
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    return Path(__file__).resolve().parents[1]


def bundled_assets_dir() -> Path:
    return bundle_root() / "assets"


def bundled_skins_dir() -> Path:
    return bundled_assets_dir() / "skins"


def config_dir() -> Path:
    override = os.environ.get("VIBEPET_CONFIG_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / APP_NAME
    base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / APP_ID


def data_dir() -> Path:
    override = os.environ.get("VIBEPET_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / APP_NAME
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_ID


def cache_dir() -> Path:
    override = os.environ.get("VIBEPET_CACHE_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return data_dir() / "cache"
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / APP_ID


def state_dir() -> Path:
    if sys.platform == "win32":
        return data_dir() / "state"
    base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
    return base / APP_ID


def config_file() -> Path:
    return config_dir() / "config.json"


def user_skins_dir() -> Path:
    return data_dir() / "skins"


def user_plugins_dir() -> Path:
    return data_dir() / "plugins"


def user_phrases_file() -> Path:
    return config_dir() / "phrases.json"


def frames_cache_dir(skin_id: str) -> Path:
    return cache_dir() / "frames" / skin_id


def log_file() -> Path:
    return state_dir() / "vibepet.log"


def ipc_server_name() -> str:
    """Server name for QLocalServer / QLocalSocket.

    On Windows Qt maps a plain name to a named pipe (\\\\.\\pipe\\<name>).
    On Linux Qt creates a Unix domain socket; using XDG_RUNTIME_DIR keeps it per-user.
    """
    override = os.environ.get("VIBEPET_SOCKET")
    if override:
        return override
    if sys.platform == "win32":
        return f"{APP_ID}-ipc"
    runtime = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    return str(Path(runtime) / f"{APP_ID}.sock")
