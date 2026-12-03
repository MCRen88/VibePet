"""Tests for VibePet plugin discovery, lifecycle, and fault isolation."""
from __future__ import annotations

from pathlib import Path

from vibepet.plugins import PluginContext, PluginManager


def _make_ctx(events: list, bubbles: list) -> PluginContext:
    return PluginContext(
        emit=lambda ev: (events.append(ev) or {"ok": True}),
        say=lambda txt: bubbles.append(txt),
        get_config=lambda: {},
        app_version="0.1.0",
    )


def test_plugin_lifecycle_and_toggle(tmp_path: Path):
    (tmp_path / "demo_plugin.py").write_text(
        """
from vibepet.plugins import VibePetPlugin

class DemoPlugin(VibePetPlugin):
    plugin_id = "demo"
    name = "Demo"
    version = "1.0.0"

    def __init__(self):
        self.ticks = 0
        self.unloaded = False

    def on_load(self, ctx):
        ctx.say("loaded!")

    def on_tick(self, ctx):
        self.ticks += 1
        ctx.emit({"type": "do", "reaction": "wave"})

    def on_unload(self):
        self.unloaded = True
""",
        encoding="utf-8",
    )

    events, bubbles = [], []
    ctx = _make_ctx(events, bubbles)
    mgr = PluginManager(plugins_dir=tmp_path)
    loaded = mgr.discover_and_load(ctx)

    assert len(loaded) == 1
    assert bubbles == ["loaded!"]

    mgr.tick(ctx)
    assert len(events) == 1
    assert events[0]["type"] == "do"

    assert mgr.set_enabled("demo", False, ctx) is True
    assert loaded[0].plugin.unloaded is True
    mgr.tick(ctx)
    assert len(events) == 1  # disabled plugin does not tick


def test_broken_plugin_is_isolated(tmp_path: Path):
    (tmp_path / "broken.py").write_text("raise RuntimeError('kaboom')\n", encoding="utf-8")
    events, bubbles = [], []
    mgr = PluginManager(plugins_dir=tmp_path)
    loaded = mgr.discover_and_load(_make_ctx(events, bubbles))
    assert loaded == []
