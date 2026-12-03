#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="${1:-$(python3 -c 'import tomllib, pathlib; print(tomllib.loads(pathlib.Path("pyproject.toml").read_text())["project"]["version"])')}"
DIST_APP="$ROOT/dist/VibePet"
STAGE="$ROOT/build/deb-stage"
OUT="$ROOT/dist/VibePet-${VERSION}-linux-x64.deb"

if [[ ! -d "$DIST_APP" ]]; then
  echo "Error: $DIST_APP not found. Run PyInstaller first." >&2
  exit 1
fi

rm -rf "$STAGE"
mkdir -p \
  "$STAGE/DEBIAN" \
  "$STAGE/opt/vibepet" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/256x256/apps"

cp -a "$DIST_APP/." "$STAGE/opt/vibepet/"
ln -s /opt/vibepet/vibepet "$STAGE/usr/bin/vibepet"
cp "$ROOT/packaging/linux/vibepet.desktop" "$STAGE/usr/share/applications/vibepet.desktop"
cp "$ROOT/assets/icon.png" "$STAGE/usr/share/icons/hicolor/256x256/apps/vibepet.png"

INSTALLED_KB=$(du -sk "$STAGE/opt/vibepet" | awk '{print $1}')

cat > "$STAGE/DEBIAN/control" <<EOF
Package: vibepet
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: amd64
Installed-Size: ${INSTALLED_KB}
Depends: ffmpeg, libxcb-cursor0 | libxcb-icccm4
Maintainer: VibePet Contributors <noreply@github.com>
Description: Cross-platform animated desktop companion
 Animated desktop companion with pluggable skins, customizable monologues,
 living behavior engine, and plugin support.
EOF

dpkg-deb --build --root-owner-group "$STAGE" "$OUT"
echo "Built: $OUT"
