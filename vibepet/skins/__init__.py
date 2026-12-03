"""Skin pack discovery, import/export, and frame extraction for VibePet."""
from .extractor import extract_frames, find_ffmpeg, frames_stale
from .manager import SkinInfo, SkinManager, ThemeInfo

__all__ = ["SkinInfo", "SkinManager", "ThemeInfo", "extract_frames", "find_ffmpeg", "frames_stale"]
