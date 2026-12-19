#!/bin/sh
set -eu

if [ "$(uname -s)" != "Darwin" ]; then
  echo "The macOS app bundle must be built on macOS." >&2
  exit 1
fi
command -v ffmpeg >/dev/null
command -v ffprobe >/dev/null
# File providers can add Finder metadata between bundling and codesign.
stage=$(mktemp -d "${TMPDIR:-/tmp}/clipmind-dmg.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p dist "$stage/image"
uv run --frozen --extra build pyinstaller --clean --noconfirm --distpath "$stage/build" packaging/clipmind.spec
mv "$stage/build/ClipMind.app" "$stage/image/ClipMind.app"
app="$stage/image/ClipMind.app"
if [ -n "${CODE_SIGN_IDENTITY:-}" ]; then
  codesign --deep --force --options runtime --sign "$CODE_SIGN_IDENTITY" "$app"
else
  codesign --deep --force --sign - "$app"
  echo "Local ad-hoc signature only. Public distribution requires signing, notarization and third-party notices." >&2
fi
codesign --verify --deep --strict "$app"
ln -s /Applications "$stage/image/Applications"
hdiutil create -volname ClipMind -srcfolder "$stage/image" -ov -format UDZO dist/ClipMind.dmg
hdiutil verify dist/ClipMind.dmg
ditto "$app" dist/ClipMind.app
echo "Built dist/ClipMind.dmg"
