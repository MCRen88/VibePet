"""Configuration schema, defaults, and persistence for VibePet."""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path
from typing import Any

from . import paths

DEFAULT_CONFIG: dict[str, Any] = {
    "skin": "default",
    "theme": "",                # clip theme of the active skin (e.g. "winter"); empty = base clips
    "companionName": "",        # empty = use active skin's display name
    "language": "en",           # "en" | "uk"
    "flirt": True,
    "autonomy": True,
    "scale": 0.75,
    "ghost": False,
    "onTop": True,
    "awareness": True,
    "chatter": 1,               # 0 = off, 1 = rare, 2 = often
    "x": None,
    "y": None,
    "behavior": {
        "awayMinutes": 5,
        "breakMinutes": 90,
        "lateGapHours": 3,
        "hoverCooldownSeconds": 300,
        "windowCooldownSeconds": 12,
    },
    "plugins": {},              # plugin_id -> bool (enabled/disabled)
}


def default_config() -> dict[str, Any]:
    return copy.deepcopy(DEFAULT_CONFIG)


def merge_config(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge incoming dict into a copy of base."""
    out = copy.deepcopy(base)
    for k, v in incoming.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = merge_config(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_config(path: Path | None = None) -> dict[str, Any]:
    target = path or paths.config_file()
    cfg = default_config()
    try:
        raw = json.loads(target.read_text("utf-8"))
        if isinstance(raw, dict):
            cfg = merge_config(cfg, raw)
    except (OSError, ValueError):
        pass
    return cfg


def save_config(cfg: dict[str, Any], path: Path | None = None) -> bool:
    target = path or paths.config_file()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return True
    except OSError as exc:
        print(f"config not saved: {exc}", file=sys.stderr)
        return False
