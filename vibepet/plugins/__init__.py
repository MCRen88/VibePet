"""Plugin system for VibePet (allows private/community extensions without forking core)."""
from .base import PluginContext, VibePetPlugin
from .manager import PluginManager

__all__ = ["PluginContext", "PluginManager", "VibePetPlugin"]
