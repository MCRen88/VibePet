"""Tests for VibePet skin pack discovery, import/export, and zip-slip safety."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from vibepet.skins.manager import SkinManager, sanitize_skin_id


def _make_skin_dir(root: Path, skin_id: str, name: str = "Test Skin") -> Path:
    d = root / skin_id
    (d / "clips").mkdir(parents=True, exist_ok=True)
    (d / "clips" / "stand.idle.webm").write_bytes(b"fake-webm")
    (d / "skin.json").write_text(
        json.dumps({"id": skin_id, "name": name, "author": "Tester", "version": "1.0.0"}),
        encoding="utf-8",
    )
    (d / "manifest.json").write_text(
        json.dumps({
            "stage": {"w": 252, "h": 448},
            "clips": {
                "stand.idle": {"file": "clips/stand.idle.webm", "w": 252, "h": 448, "fps": 24, "sig": "abc123"}
            },
        }),
        encoding="utf-8",
    )
    return d


def test_sanitize_skin_id():
    assert sanitize_skin_id("My Cool Skin!!") == "my-cool-skin"
    assert sanitize_skin_id("   ") == "custom-skin"


def test_discover_and_user_override(tmp_path: Path):
    bundled = tmp_path / "bundled"
    user = tmp_path / "user"
    _make_skin_dir(bundled, "default", "Built-in Default")
    _make_skin_dir(user, "custom", "User Waifu")
    _make_skin_dir(user, "default", "Overridden Default")

    mgr = SkinManager(bundled_dir=bundled, user_dir=user, cache_root=tmp_path / "cache")
    skins = mgr.discover()
    ids = {s.skin_id: s for s in skins}
    assert set(ids.keys()) == {"default", "custom"}
    assert ids["default"].name == "Overridden Default"
    assert ids["default"].bundled is False
    assert ids["custom"].bundled is False


def test_import_export_roundtrip(tmp_path: Path):
    src_root = tmp_path / "src"
    skin_dir = _make_skin_dir(src_root, "neon-girl", "Neon Girl")

    mgr = SkinManager(bundled_dir=tmp_path / "b", user_dir=tmp_path / "u", cache_root=tmp_path / "c")
    imported = mgr.import_skin(skin_dir)
    assert imported.skin_id == "neon-girl"
    assert imported.name == "Neon Girl"
    assert mgr.get("neon-girl") is not None

    archive = tmp_path / "exported.vibepet-skin"
    mgr.export_skin("neon-girl", archive)
    assert archive.is_file()

    # Import archive into a clean manager
    mgr2 = SkinManager(bundled_dir=tmp_path / "b2", user_dir=tmp_path / "u2", cache_root=tmp_path / "c2")
    imported2 = mgr2.import_skin(archive)
    assert imported2.skin_id == "neon-girl"
    assert (imported2.root_dir / "manifest.json").is_file()


def test_import_rejects_zip_slip(tmp_path: Path):
    bad_zip = tmp_path / "evil.vibepet-skin"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../evil.txt", "boom")

    mgr = SkinManager(bundled_dir=tmp_path / "b", user_dir=tmp_path / "u", cache_root=tmp_path / "c")
    with pytest.raises(ValueError, match="Unsafe path"):
        mgr.import_skin(bad_zip)


def test_delete_refuses_bundled_skin(tmp_path: Path):
    bundled = tmp_path / "bundled"
    user = tmp_path / "user"
    _make_skin_dir(bundled, "default", "Default")
    _make_skin_dir(user, "extra", "Extra")
    mgr = SkinManager(bundled_dir=bundled, user_dir=user, cache_root=tmp_path / "c")

    assert mgr.delete_skin("default") is False
    assert mgr.delete_skin("extra") is True
    assert mgr.get("extra") is None


def _add_theme(skin_dir: Path, theme_id: str, clips: dict, meta: dict | None = None) -> Path:
    t = skin_dir / "themes" / theme_id
    (t / "clips").mkdir(parents=True, exist_ok=True)
    entries = {}
    for name, size in clips.items():
        (t / "clips" / f"{name}.webm").write_bytes(b"fake-webm")
        entries[name] = {"file": f"clips/{name}.webm", "w": size[0], "h": size[1], "fps": 24, "sig": f"t-{name}"}
    (t / "manifest.json").write_text(json.dumps({"stage": {"w": 0, "h": 0}, "clips": entries}), encoding="utf-8")
    if meta is not None:
        (t / "theme.json").write_text(json.dumps(meta), encoding="utf-8")
    return t


def test_theme_discovery_and_merge(tmp_path: Path):
    skin_dir = _make_skin_dir(tmp_path / "u", "wen")
    _add_theme(skin_dir, "winter", {"stand.idle": (260, 450), "stand.snowball": (260, 450)},
               {"name": "Winter Holidays", "ambient": ["snowball"]})
    mgr = SkinManager(bundled_dir=tmp_path / "b", user_dir=tmp_path / "u", cache_root=tmp_path / "c")
    skin = mgr.get("wen")

    [theme] = mgr.themes(skin)
    assert (theme.theme_id, theme.name, theme.exclusive, theme.ambient) == ("winter", "Winter Holidays", False, ("snowball",))

    base = mgr.load_manifest(skin)
    assert "theme" not in base and set(base["clips"]) == {"stand.idle"}

    mf = mgr.load_manifest(skin, "winter")
    assert mf["theme"] == "winter" and mf["ambient"] == ["snowball"]
    assert mf["clips"]["stand.idle"]["file"] == "themes/winter/clips/stand.idle.webm"
    assert mf["stage"] == {"w": 260, "h": 450}
    # Themed frames get their own cache, so toggling never re-extracts the base frames.
    assert mgr.manifest_frames_dir(skin, mf) == tmp_path / "c" / "wen@winter"
    assert mgr.manifest_frames_dir(skin, base) == tmp_path / "c" / "wen"
    assert mgr.load_manifest(skin, "missing") == base


def test_exclusive_theme_replaces_clip_set(tmp_path: Path):
    skin_dir = _make_skin_dir(tmp_path / "u", "wen")
    mf_path = skin_dir / "manifest.json"
    data = json.loads(mf_path.read_text())
    data["clips"]["sit.idle"] = {"file": "clips/sit.idle.webm", "w": 252, "h": 448, "fps": 24, "sig": "s"}
    mf_path.write_text(json.dumps(data))
    _add_theme(skin_dir, "winter", {"stand.idle": (252, 448)}, {"exclusive": True})
    _add_theme(skin_dir, "broken", {"stand.wave": (252, 448)}, {"exclusive": True})
    mgr = SkinManager(bundled_dir=tmp_path / "b", user_dir=tmp_path / "u", cache_root=tmp_path / "c")
    skin = mgr.get("wen")

    assert set(mgr.load_manifest(skin, "winter")["clips"]) == {"stand.idle"}
    with pytest.raises(ValueError):
        mgr.load_manifest(skin, "broken")


def test_bundled_skins_are_complete(tmp_path: Path):
    """Every skin shipped in assets/skins loads and has all clip files its manifest names."""
    bundled = Path(__file__).resolve().parents[1] / "assets" / "skins"
    mgr = SkinManager(bundled_dir=bundled, user_dir=tmp_path / "none")
    skins = {s.skin_id: s for s in mgr.discover()}
    assert {"default", "nova"} <= skins.keys()
    for skin in skins.values():
        manifest = mgr.load_manifest(skin)
        for name, clip in manifest["clips"].items():
            assert (skin.root_dir / clip["file"]).is_file(), f"{skin.skin_id}: missing {name}"
