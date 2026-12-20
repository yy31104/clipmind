#!/bin/sh
set -eu

if [ "$(uname -s)" != "Darwin" ]; then
  echo "The macOS app bundle must be built on macOS." >&2
  exit 1
fi
# File providers can add Finder metadata between bundling and codesign.
stage=$(mktemp -d "${TMPDIR:-/tmp}/clipmind-dmg.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
mkdir -p dist "$stage/image"
# Keep the preview's build environment separate from normal CLI installs.
unset PYTHONPATH VIRTUAL_ENV
export UV_PROJECT_ENVIRONMENT="$stage/venv"
export CLIPMIND_FFMPEG_BUILD="$stage/ffmpeg"
uv sync --frozen --python 3.12 --no-dev --extra build --no-install-package opencv-python-headless
python="$UV_PROJECT_ENVIRONMENT/bin/python"
"$python" scripts/build_macos_opencv.py "$stage/opencv"
./scripts/build_macos_ffmpeg.sh "$CLIPMIND_FFMPEG_BUILD"
"$UV_PROJECT_ENVIRONMENT/bin/pyinstaller" --clean --noconfirm --workpath "$stage/work" --distpath "$stage/build" packaging/clipmind.spec
mv "$stage/build/ClipMind.app" "$stage/image/ClipMind.app"
app="$stage/image/ClipMind.app"
if [ -n "${CODE_SIGN_IDENTITY:-}" ]; then
  codesign --deep --force --options runtime --sign "$CODE_SIGN_IDENTITY" "$app"
else
  codesign --deep --force --sign - "$app"
  echo "Local ad-hoc signature only. Public distribution requires signing, notarization and third-party notices." >&2
fi
codesign --verify --deep --strict "$app"
"$python" scripts/check_macos_bundle.py "$app"
cp packaging/FFMPEG.txt "$stage/image/FFmpeg Notices.txt"
cp "$CLIPMIND_FFMPEG_BUILD/COPYING.LGPLv2.1" "$stage/image/FFmpeg License.txt"
ln -s /Applications "$stage/image/Applications"
hdiutil create -volname ClipMind -srcfolder "$stage/image" -ov -format UDZO dist/ClipMind.dmg
hdiutil verify dist/ClipMind.dmg
# Do not overlay files left in a previous app (it can still contain old codecs).
if [ -e dist/ClipMind.app ]; then
  backup=$(mktemp -d "dist/previous.XXXXXXXX")
  mv dist/ClipMind.app "$backup/"
  echo "Previous app saved in $backup" >&2
fi
ditto "$app" dist/ClipMind.app
echo "Built dist/ClipMind.dmg"
