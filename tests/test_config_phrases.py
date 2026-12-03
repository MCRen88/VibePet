"""Tests for VibePet config persistence, layered phrases, and configurable awareness."""
from __future__ import annotations

import json
from pathlib import Path

from vibepet import config as cfg_mod
from vibepet.core.awareness import Awareness
from vibepet.core.phrases import Phrases


def test_config_roundtrip(tmp_path: Path):
    path = tmp_path / "config.json"
    cfg = cfg_mod.default_config()
    cfg["skin"] = "waifu"
    cfg["behavior"]["awayMinutes"] = 10
    assert cfg_mod.save_config(cfg, path) is True

    loaded = cfg_mod.load_config(path)
    assert loaded["skin"] == "waifu"
    assert loaded["behavior"]["awayMinutes"] == 10
    assert loaded["behavior"]["breakMinutes"] == 90  # default preserved


def test_layered_phrases(tmp_path: Path):
    skin_phrases = tmp_path / "skin_phrases.json"
    user_phrases = tmp_path / "user_phrases.json"
    skin_phrases.write_text(json.dumps({"hello": ["Skin hello!"], "poke": ["Skin poke!"]}), encoding="utf-8")
    user_phrases.write_text(json.dumps({"poke": ["User custom poke!"]}), encoding="utf-8")

    p = Phrases.load_layered(
        language="en",
        skin_phrases_path=skin_phrases,
        user_phrases_path=user_phrases,
        rand=lambda: 0.0,
    )
    assert p.pick("hello") == "Skin hello!"
    assert p.pick("poke") == "User custom poke!"
    assert p.pick("done") is not None  # fell back to built-in default_phrases_en.json


def test_awareness_custom_timers():
    aw = Awareness(hour=lambda: 12)
    aw.configure({"awayMinutes": 2, "breakMinutes": 10})
    aw.sample(0, 100, 100, "code", False)
    assert aw.tick(60_000) == []
    assert aw.tick(120_000) == [{"type": "away"}]
