"""Discovery and safe lifecycle management for VibePet plugins."""
from __future__ import annotations

import importlib.util
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .. import paths
from .base import PluginContext, VibePetPlugin


@dataclass
class LoadedPlugin:
    plugin: VibePetPlugin
    path: Path
    enabled: bool = True
    error: str | None = None


class PluginManager:
    def __init__(self, plugins_dir: Path | None = None) -> None:
        self.plugins_dir = plugins_dir or paths.user_plugins_dir()
        self.loaded: dict[str, LoadedPlugin] = {}

    def discover_and_load(self, ctx: PluginContext, enabled_map: dict[str, bool] | None = None) -> list[LoadedPlugin]:
        """Discover `.py` files and packages with `plugin.py` in plugins_dir."""
        enabled_map = enabled_map or {}
        if not self.plugins_dir.is_dir():
            return []

        candidates: list[Path] = []
        for entry in sorted(self.plugins_dir.iterdir()):
            if entry.name.startswith("_") or entry.name.startswith("."):
                continue
            if entry.is_file() and entry.suffix == ".py":
                candidates.append(entry)
            elif entry.is_dir() and (entry / "plugin.py").is_file():
                candidates.append(entry / "plugin.py")

        results: list[LoadedPlugin] = []
        for path in candidates:
            record = self._load_one(path, ctx, enabled_map)
            if record is not None:
                self.loaded[record.plugin.plugin_id] = record
                results.append(record)
        return results

    def _load_one(self, path: Path, ctx: PluginContext, enabled_map: dict[str, bool]) -> LoadedPlugin | None:
        mod_name = f"vibepet_user_plugin_{path.parent.name if path.name == 'plugin.py' else path.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, str(path))
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            plugin: VibePetPlugin | None = None
            if hasattr(module, "create_plugin") and callable(module.create_plugin):
                plugin = module.create_plugin()
            else:
                for attr in vars(module).values():
                    if isinstance(attr, type) and issubclass(attr, VibePetPlugin) and attr is not VibePetPlugin:
                        plugin = attr()
                        break

            if plugin is None:
                return None

            is_on = enabled_map.get(plugin.plugin_id, True)
            record = LoadedPlugin(plugin=plugin, path=path, enabled=is_on)
            if is_on:
                plugin.on_load(ctx)
            return record
        except Exception as exc:
            print(f"[plugin] failed to load {path}: {exc}", file=sys.stderr)
            return None

    def set_enabled(self, plugin_id: str, on: bool, ctx: PluginContext) -> bool:
        rec = self.loaded.get(plugin_id)
        if rec is None:
            return False
        if rec.enabled == on:
            return True
        try:
            if on:
                rec.plugin.on_load(ctx)
            else:
                rec.plugin.on_unload()
            rec.enabled = on
            rec.error = None
            return True
        except Exception as exc:
            rec.error = str(exc)
            return False

    def tick(self, ctx: PluginContext) -> None:
        for rec in self.loaded.values():
            if not rec.enabled:
                continue
            try:
                rec.plugin.on_tick(ctx)
            except Exception as exc:
                rec.error = str(exc)

    def notify_event(self, event: dict[str, Any], ctx: PluginContext) -> None:
        for rec in self.loaded.values():
            if not rec.enabled:
                continue
            try:
                rec.plugin.on_event(event, ctx)
            except Exception as exc:
                rec.error = str(exc)

    def unload_all(self) -> None:
        for rec in self.loaded.values():
            if rec.enabled:
                try:
                    rec.plugin.on_unload()
                except Exception:
                    pass
        self.loaded.clear()
