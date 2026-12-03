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
