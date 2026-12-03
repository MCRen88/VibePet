"""Unpack VP9-with-alpha WebM clips into per-clip WebP frame sequences for Qt rendering."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .. import paths


def find_ffmpeg() -> str | None:
    """Locate ffmpeg: prefer bundled binary inside frozen app, then system PATH."""
    exe = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    for candidate in (
        paths.bundle_root() / "bin" / exe,
        paths.bundle_root() / exe,
    ):
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")


def frames_stale(manifest: dict, frames_dir: Path) -> list[str]:
    """Return clip names whose cached WebP frames are missing or out of date."""
    out: list[str] = []
    for name, clip in (manifest.get("clips") or {}).items():
        sig = frames_dir / name / ".sig"
        expected = str(clip.get("sig") or "")
        if not sig.exists() or sig.read_text("utf-8") != expected:
            out.append(name)
    return out


def extract_frames(skin_dir: Path, manifest: dict, frames_dir: Path, progress_cb=None) -> tuple[bool, str]:
    """Extract stale WebM clips in skin_dir into frames_dir as WebP sequences.

    Returns (ok, message).
    """
    stale = frames_stale(manifest, frames_dir)
    if not stale:
        return True, "frame cache up to date"

    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        missing_idle = "stand.idle" in stale
        return (not missing_idle), f"ffmpeg not found; {len(stale)} clip(s) could not be unpacked"

    frames_dir.mkdir(parents=True, exist_ok=True)
    clips = manifest.get("clips") or {}
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

    def _unpack_one(name: str) -> tuple[str, str | None]:
        clip = clips.get(name) or {}
        src = skin_dir / clip.get("file", "")
        if not src.is_file():
            return name, None
        dst = frames_dir / name
        shutil.rmtree(dst, ignore_errors=True)
        dst.mkdir(parents=True, exist_ok=True)
        # -c:v libvpx-vp9 preserves the alpha channel; ffmpeg's built-in vp9 decoder drops it.
        cmd = [
            ffmpeg, "-v", "error", "-y",
            "-c:v", "libvpx-vp9", "-i", str(src),
            "-pix_fmt", "yuva420p", "-c:v", "libwebp",
            "-quality", "92", "-compression_level", "4",
            str(dst / "%04d.webp"),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True, creationflags=creationflags)
        if r.returncode != 0:
            return name, f"ffmpeg failed on {name}: {r.stderr.strip()}"
        (dst / ".sig").write_text(str(clip.get("sig") or ""), encoding="utf-8")
        return name, None

    workers = max(1, min(4, os.cpu_count() or 2, len(stale)))
    unpacked = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_unpack_one, name): name for name in stale}
        for idx, fut in enumerate(as_completed(futures), 1):
            name, err = fut.result()
            if err:
                return False, err
            unpacked += 1
            if progress_cb:
                progress_cb(idx, len(stale), name)
    return True, f"unpacked {unpacked} clip(s)"
