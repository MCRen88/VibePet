# VibePet

A lightweight, cross-platform desktop companion for **Windows** and **Linux** built with Python and PySide6.

## Highlights

- **Pluggable Skins (`.vibepet-skin`):** Switch skins on the fly, import community packs, or build your own from transparent WebM clips or green-screen MP4 videos.
- **Customizable Monologues & Phrases:** Edit built-in speech bubble lines or add your own categories and overrides per skin.
- **Living Behavior Engine:** Configurable moods, autonomy (free will), poke/hover/window-switch reactions, break reminders, late-night rhythm, and fullscreen quiet mode.
- **Plugin System:** Extend VibePet with local plugins (e.g., Pomodoro timers, IDE/agent hooks, custom triggers) without modifying the core app.
- **Cross-Platform:** Native desktop awareness and autostart adapters for Linux (KDE Wayland / X11) and Windows (Win32).

## Quick Start (Development)

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
.venv/bin/vibepet
```

## Architecture

- `vibepet/core/` — Pure, GUI-free state machine (`engine`), local intent classifier (`brain`), desk awareness (`awareness`), and layered phrase loader (`phrases`).
- `vibepet/skins/` — Skin pack discovery, `.vibepet-skin` import/export, manifest validation, and WebM-to-WebP frame cache extraction.
- `vibepet/plugins/` — Safe plugin discovery and lifecycle hooks.
- `vibepet/platform/` — OS-specific adapters (`linux_kde`, `linux_x11`, `windows`).
- `vibepet/ui/` — Frameless translucent `Stage`, system tray menu, and Studio settings window.

## Bundled Skins

- `default` — **Nyx**, the default anime companion.
- `nova` — **Nova**, a cyber-fantasy AI companion with mechanical wings and a holographic console (22 clips, stand/sit/back postures).

Pick one in Studio -> **Skins**, or start with `vibepet --skin nova`. Bundled skins live in `assets/skins/<id>/`; the packaging spec ships each skin's runtime files (`skin.json`, `manifest.json`, `icon.png`, `preview.jpg`, `clips/`, `themes/`).

## Skin Themes

A skin can ship optional clip themes (seasonal outfits, holiday sets) in `themes/<id>/`:

```
my-skin/
  manifest.json
  clips/...
  themes/winter/
    manifest.json   # same format as the skin manifest (build with tools/build_clips.py --src ... --out themes/winter)
    theme.json      # {"name": "Winter Holidays", "exclusive": true, "ambient": ["snowball", "cocoa"], "effects": ["snow"]}
    clips/*.webm
```

- Theme clips override base clips with the same name. With `"exclusive": true` they replace the whole clip set
  (use it when the outfit changes and the base sit/lie clips would not match); the theme then needs `stand.idle`.
- `ambient` lists extra reactions (`stand.<reaction>` clips) that join the idle behaviour pool while the theme is on.
- `effects` adds code-drawn overlays. `"snow"`: slow snowfall that settles on top surfaces of the figure (head, shoulders, hands), slides off when she moves and melts after a few minutes, and builds a drift under her feet.
- Switch themes in Studio → **Skins** → **Theme**, in the tray **Skin** menu, or with
  `vibepet --send '{"type": "theme", "theme": "winter"}'` (`""` turns it off). The choice is saved as `theme` in the config.
- Themed frames are cached separately (`frames/<skin>@<theme>`), so toggling a theme never re-extracts the base clips.
