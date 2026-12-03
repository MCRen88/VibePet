"""Base contract for VibePet plugins."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class PluginContext:
    """Safe facade passed to plugins during lifecycle callbacks."""

    emit: Callable[[dict[str, Any]], dict[str, Any]]
    say: Callable[[str], None]
    get_config: Callable[[], dict[str, Any]]
    app_version: str


class VibePetPlugin:
    """Subclass this (or provide a `create_plugin()` factory) in a user plugin module."""

    plugin_id: str = "unnamed"
    name: str = "Unnamed Plugin"
    version: str = "0.1.0"
    description: str = ""

    def on_load(self, ctx: PluginContext) -> None:
        pass

    def on_tick(self, ctx: PluginContext) -> None:
        """Called approximately once per second."""
        pass

    def on_event(self, event: dict[str, Any], ctx: PluginContext) -> None:
        """Called after an event is dispatched to the engine."""
        pass

    def on_unload(self) -> None:
        pass
