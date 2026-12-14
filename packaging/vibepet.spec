# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for VibePet (Windows + Linux onedir bundle)."""
from pathlib import Path
import sys

ROOT = Path(SPECPATH).resolve().parent
IS_WIN = sys.platform == "win32"

datas = [
    (str(ROOT / "assets" / "icon.png"), "assets"),
    (str(ROOT / "assets" / "default_phrases_en.json"), "assets"),
    (str(ROOT / "assets" / "default_phrases_uk.json"), "assets"),
    (str(ROOT / "vibepet" / "platform" / "kwin"), "vibepet/platform/kwin"),
]

# Include runtime files of every bundled skin only (skip raw source/, concepts/, refs/)
for skin_dir in sorted((ROOT / "assets" / "skins").iterdir()):
    if not (skin_dir / "manifest.json").is_file():
        continue
    dest = f"assets/skins/{skin_dir.name}"
    for rel in ("skin.json", "manifest.json", "icon.png", "preview.jpg", "phrases.json", "behavior.json"):
        p = skin_dir / rel
        if p.is_file():
            datas.append((str(p), dest))
    for sub in ("clips", "themes"):
        if (skin_dir / sub).is_dir():
            datas.append((str(skin_dir / sub), f"{dest}/{sub}"))

# Include bundled ffmpeg binary when placed in packaging/bin/ by CI
binaries = []
bin_dir = ROOT / "packaging" / "bin"
if bin_dir.is_dir():
    for f in bin_dir.iterdir():
        if f.is_file():
            binaries.append((str(f), "bin"))

icon_file = str(ROOT / "assets" / "icon.ico") if IS_WIN and (ROOT / "assets" / "icon.ico").is_file() else str(ROOT / "assets" / "icon.png")

a = Analysis(
    [str(ROOT / "packaging" / "entry.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=[
        "vibepet.platform.windows",
        "vibepet.platform.linux_kde",
        "vibepet.platform.linux_x11",
        "sqlite3",
        "urllib.request",
        "http.client",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "unittest", "test", "pytest"],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VibePet" if IS_WIN else "vibepet",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="VibePet",
)
