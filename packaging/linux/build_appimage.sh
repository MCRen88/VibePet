#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${1:-$(python3 -c 'import tomllib, pathlib; print(tomllib.loads(pathlib.Path("pyproject.toml").read_text())["project"]["version"])')}"
DIST_APP="$ROOT/dist/VibePet"
APPDIR="$ROOT/build/VibePet.AppDir"
OUT="$ROOT/dist/VibePet-${VERSION}-linux-x64.AppImage"

if [[ ! -d "$DIST_APP" ]]; then
  echo "Error: $DIST_APP not found. Run PyInstaller first." >&2
  exit 1
fi

rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/icons/hicolor/256x256/apps"

cp -a "$DIST_APP/." "$APPDIR/usr/bin/"
cp "$ROOT/packaging/linux/vibepet.desktop" "$APPDIR/vibepet.desktop"
cp "$ROOT/assets/icon.png" "$APPDIR/vibepet.png"
cp "$ROOT/assets/icon.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/vibepet.png"

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/vibepet" "$@"
EOF
chmod +x "$APPDIR/AppRun"

APPIMAGETOOL="${APPIMAGETOOL:-$(command -v appimagetool || true)}"
if [[ -z "$APPIMAGETOOL" ]]; then
  echo "Error: appimagetool not found in PATH (set APPIMAGETOOL=/path/to/appimagetool)." >&2
  exit 1
fi

ARCH=x86_64 "$APPIMAGETOOL" --no-appstream "$APPDIR" "$OUT"
echo "Built: $OUT"
