#!/bin/sh
# Build the two command-line tools and their shared libraries from upstream source.
set -eu
[ "$(uname -s)" = Darwin ] || { echo "macOS is required." >&2; exit 1; }
version=9.0.1
archive="ffmpeg-$version.tar.xz"
sha256=cf38e0e28c7e5605942c4a77755349b0145804a397af37eb1fb4c77cb237f635
if [ "$#" != 1 ]; then
  echo "Usage: $0 EMPTY_BUILD_DIRECTORY" >&2
  exit 2
fi
mkdir -p "$1"
dest=$(cd "$1" && pwd)
[ -z "$(ls -A "$dest")" ] || { echo "Use an empty build directory." >&2; exit 1; }
if [ -n "${CLIPMIND_FFMPEG_ARCHIVE:-}" ]; then
  cp "$CLIPMIND_FFMPEG_ARCHIVE" "$dest/$archive"
else
  curl -fLSs --proto '=https' --proto-redir '=https' --retry 2 \
    "https://ffmpeg.org/releases/$archive" -o "$dest/$archive"
fi
cp "$0" "$dest/build_macos_ffmpeg.sh"
cd "$dest"
printf '%s  %s\n' "$sha256" "$archive" > SHA256SUMS
shasum -a 256 -c SHA256SUMS
tar -xf "$archive"
cd "ffmpeg-$version"
cp COPYING.LGPLv2.1 LICENSE.md "$dest"
# No Homebrew codec discovery. Only operating system frameworks and zlib.
./configure --prefix=/clipmind-ffmpeg --install-name-dir=@rpath \
  --extra-ldflags=-Wl,-rpath,@loader_path/../lib \
  --disable-autodetect --disable-gpl --disable-nonfree --disable-version3 \
  --disable-libx264 --disable-libx265 --disable-static --enable-shared \
  --disable-debug --disable-doc --disable-ffplay --enable-zlib \
  --enable-videotoolbox --enable-audiotoolbox --enable-securetransport
make -j "${CLIPMIND_BUILD_JOBS:-6}"
make DESTDIR="$dest" install
for tool in ffmpeg ffprobe; do
  binary="$dest/clipmind-ffmpeg/bin/$tool"
  "$binary" -L > "$dest/$tool-license.txt" 2>&1
  tr '\n' ' ' < "$dest/$tool-license.txt" | grep -q 'GNU Lesser General Public License'
  grep -q 'version 2.1 of the License' "$dest/$tool-license.txt"
  "$binary" -buildconf > "$dest/$tool-buildconf.txt" 2>&1
done
