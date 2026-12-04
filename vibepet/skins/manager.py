"""Skin pack discovery, validation, import (.vibepet-skin / .zip / folder), and export."""
from __future__ import annotations

import json
import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .. import paths
from .extractor import extract_frames, frames_stale

SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,47}$")


def sanitize_skin_id(raw: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", (raw or "").strip().lower()).strip("-_")
    return slug[:48] or "custom-skin"


@dataclass(frozen=True)
class SkinInfo:
    skin_id: str
    name: str
    author: str
    version: str
    description: str
    root_dir: Path
    bundled: bool

    @property
    def manifest_path(self) -> Path:
        return self.root_dir / "manifest.json"

    @property
    def phrases_path(self) -> Path | None:
        p = self.root_dir / "phrases.json"
        return p if p.is_file() else None

    @property
    def behavior_path(self) -> Path | None:
        p = self.root_dir / "behavior.json"
        return p if p.is_file() else None

    @property
    def icon_path(self) -> Path | None:
        for name in ("icon.png", "preview.png"):
            p = self.root_dir / name
            if p.is_file():
                return p
        return None

    @property
    def preview_path(self) -> Path | None:
        for name in ("preview.png", "preview.jpg", "icon.png"):
            p = self.root_dir / name
            if p.is_file():
                return p
        return None


@dataclass(frozen=True)
class ThemeInfo:
    theme_id: str
    name: str
    exclusive: bool
    ambient: tuple[str, ...]
    root_dir: Path
    effects: tuple[str, ...] = ()


class SkinManager:
    def __init__(
        self,
        *,
        bundled_dir: Path | None = None,
        user_dir: Path | None = None,
        cache_root: Path | None = None,
    ) -> None:
        self.bundled_dir = bundled_dir or paths.bundled_skins_dir()
        self.user_dir = user_dir or paths.user_skins_dir()
        self.cache_root = cache_root

    def frames_dir(self, skin_id: str, theme: str | None = None) -> Path:
        # A theme gets its own cache: its clips reuse base clip names (stand.idle...) with other frames.
        key = f"{skin_id}@{theme}" if theme else skin_id
        if self.cache_root is not None:
            return self.cache_root / key
        return paths.frames_cache_dir(key)

    def _read_skin_dir(self, folder: Path, *, bundled: bool) -> SkinInfo | None:
        manifest_path = folder / "manifest.json"
        if not manifest_path.is_file():
            return None
        meta: dict = {}
        meta_path = folder / "skin.json"
        if meta_path.is_file():
            try:
                raw = json.loads(meta_path.read_text("utf-8"))
                if isinstance(raw, dict):
                    meta = raw
            except (OSError, ValueError):
                pass
        skin_id = sanitize_skin_id(meta.get("id") or folder.name)
        return SkinInfo(
            skin_id=skin_id,
            name=str(meta.get("name") or folder.name.replace("-", " ").title()),
            author=str(meta.get("author") or ("VibePet" if bundled else "Custom")),
            version=str(meta.get("version") or "1.0.0"),
            description=str(meta.get("description") or ""),
            root_dir=folder,
            bundled=bundled,
        )

    def discover(self) -> list[SkinInfo]:
        """List all valid skins (user skins override bundled skins with the same ID)."""
        found: dict[str, SkinInfo] = {}
        for directory, is_bundled in ((self.bundled_dir, True), (self.user_dir, False)):
            if not directory.is_dir():
                continue
            for child in sorted(directory.iterdir()):
                if not child.is_dir():
                    continue
                info = self._read_skin_dir(child, bundled=is_bundled)
                if info is not None:
                    found[info.skin_id] = info
        return sorted(found.values(), key=lambda s: (not s.bundled, s.name.lower()))

    def get(self, skin_id: str) -> SkinInfo | None:
        target = sanitize_skin_id(skin_id)
        for skin in self.discover():
            if skin.skin_id == target:
                return skin
        return None

    def resolve(self, preferred_id: str | None = None) -> SkinInfo | None:
        skins = self.discover()
        if not skins:
            return None
        if preferred_id:
            hit = self.get(preferred_id)
            if hit is not None:
                return hit
        return skins[0]

    @staticmethod
    def themes(skin: SkinInfo) -> list[ThemeInfo]:
        """Optional clip themes of a skin: themes/<id>/manifest.json (+ theme.json metadata)."""
        root = skin.root_dir / "themes"
        out: list[ThemeInfo] = []
        if not root.is_dir():
            return out
        for child in sorted(root.iterdir()):
            if not (child / "manifest.json").is_file() or not SAFE_ID_RE.match(child.name):
                continue
            meta: dict = {}
            try:
                raw = json.loads((child / "theme.json").read_text("utf-8"))
                if isinstance(raw, dict):
                    meta = raw
            except (OSError, ValueError):
                pass
            ambient = meta.get("ambient")
            effects = meta.get("effects")
            out.append(ThemeInfo(
                theme_id=child.name,
                name=str(meta.get("name") or child.name.replace("-", " ").title()),
                exclusive=bool(meta.get("exclusive", False)),
                ambient=tuple(str(a) for a in ambient) if isinstance(ambient, list) else (),
                root_dir=child,
                effects=tuple(str(e) for e in effects) if isinstance(effects, list) else (),
            ))
        return out

    @classmethod
    def load_manifest(cls, skin: SkinInfo, theme: str | None = None) -> dict:
        """Base manifest, or with `theme` the base merged with that theme's clips.

        An exclusive theme replaces the whole clip set (e.g. a different outfit that has no sit/lie clips);
        otherwise theme clips override base clips of the same name. An unknown theme is ignored.
        """
        data = json.loads(skin.manifest_path.read_text("utf-8"))
        clips = data.get("clips")
        if not isinstance(clips, dict) or "stand.idle" not in clips:
            raise ValueError("manifest.json must contain a 'stand.idle' clip")
        info = next((t for t in cls.themes(skin) if t.theme_id == theme), None) if theme else None
        if info is None:
            return data
        tmf = json.loads((info.root_dir / "manifest.json").read_text("utf-8"))
        tclips = {
            name: {**clip, "file": f"themes/{info.theme_id}/{clip['file']}"}
            for name, clip in (tmf.get("clips") or {}).items()
            if isinstance(clip, dict) and clip.get("file")
        }
        if info.exclusive and "stand.idle" not in tclips:
            raise ValueError(f"exclusive theme '{info.theme_id}' must contain a 'stand.idle' clip")
        merged_clips = tclips if info.exclusive else {**clips, **tclips}
        stage = dict(
            w=max(c["w"] for c in merged_clips.values()),
            h=max(c["h"] for c in merged_clips.values()),
        )
        return {**data, "stage": stage, "clips": merged_clips, "theme": info.theme_id, "ambient": list(info.ambient),
                "effects": list(info.effects)}

    def manifest_frames_dir(self, skin: SkinInfo, manifest: dict) -> Path:
        return self.frames_dir(skin.skin_id, manifest.get("theme"))

    def ensure_frames(self, skin: SkinInfo, manifest: dict | None = None, progress_cb=None) -> tuple[bool, str]:
        mf = manifest or self.load_manifest(skin)
        return extract_frames(skin.root_dir, mf, self.manifest_frames_dir(skin, mf), progress_cb=progress_cb)

    def needs_extract(self, skin: SkinInfo, manifest: dict | None = None) -> bool:
        mf = manifest or self.load_manifest(skin)
        return bool(frames_stale(mf, self.manifest_frames_dir(skin, mf)))

    def import_skin(self, source: Path, *, skin_id: str | None = None, overwrite: bool = True) -> SkinInfo:
        """Import a skin from a .vibepet-skin / .zip archive or a directory into user_dir."""
        source = Path(source).resolve()
        if not source.exists():
            raise FileNotFoundError(f"Skin source not found: {source}")

        self.user_dir.mkdir(parents=True, exist_ok=True)
        staging = self.user_dir / ".staging-import"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)

        try:
            if source.is_dir():
                shutil.copytree(source, staging, dirs_exist_ok=True)
            elif zipfile.is_zipfile(source):
                with zipfile.ZipFile(source, "r") as zf:
                    for member in zf.infolist():
                        # Guard against zip-slip path traversal
                        dest = (staging / member.filename).resolve()
                        if not str(dest).startswith(str(staging.resolve())):
                            raise ValueError(f"Unsafe path in skin archive: {member.filename}")
                        zf.extract(member, staging)
            else:
                raise ValueError("Skin source must be a directory or a .vibepet-skin / .zip archive")

            # Support archives that wrap files in a single top-level folder
            root = staging
            if not (root / "manifest.json").is_file():
                subdirs = [p for p in staging.iterdir() if p.is_dir() and not p.name.startswith(".")]
                if len(subdirs) == 1 and (subdirs[0] / "manifest.json").is_file():
                    root = subdirs[0]
                else:
                    raise ValueError("Skin package is missing manifest.json")

            # Validate manifest
            mf = json.loads((root / "manifest.json").read_text("utf-8"))
            if not isinstance(mf.get("clips"), dict) or "stand.idle" not in mf["clips"]:
                raise ValueError("Skin manifest.json must contain a 'stand.idle' clip")

            meta_path = root / "skin.json"
            meta = {}
            if meta_path.is_file():
                try:
                    meta = json.loads(meta_path.read_text("utf-8"))
                except (OSError, ValueError):
                    meta = {}

            resolved_id = sanitize_skin_id(skin_id or meta.get("id") or source.stem)
            if not meta.get("id"):
                meta["id"] = resolved_id
            if not meta.get("name"):
                meta["name"] = resolved_id.replace("-", " ").title()
            meta.setdefault("version", "1.0.0")
            meta.setdefault("author", "Custom")
            meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            target = self.user_dir / resolved_id
            if target.exists():
                if not overwrite:
                    raise FileExistsError(f"Skin '{resolved_id}' already exists")
                shutil.rmtree(target)
            shutil.move(str(root), str(target))
            info = self._read_skin_dir(target, bundled=False)
            if info is None:
                raise ValueError("Imported skin could not be read back")
            return info
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def export_skin(self, skin_id: str, dest_archive: Path) -> Path:
        skin = self.get(skin_id)
        if skin is None:
            raise KeyError(f"Skin not found: {skin_id}")
        dest = Path(dest_archive)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(skin.root_dir.rglob("*")):
                if file_path.is_file():
                    arcname = f"{skin.skin_id}/{file_path.relative_to(skin.root_dir)}"
                    zf.write(file_path, arcname)
        return dest

    def delete_skin(self, skin_id: str) -> bool:
        skin = self.get(skin_id)
        if skin is None or skin.bundled:
            return False
        for theme in self.themes(skin):
            shutil.rmtree(self.frames_dir(skin.skin_id, theme.theme_id), ignore_errors=True)
        shutil.rmtree(skin.root_dir, ignore_errors=True)
        shutil.rmtree(self.frames_dir(skin.skin_id), ignore_errors=True)
        return True
