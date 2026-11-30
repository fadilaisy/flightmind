#!/usr/bin/env bash
# Build the Croatia Control ASTERIX command-line decoder from source and install it.
# Usage: build_asterix.sh <install-dir>
# Result: <install-dir>/asterix and <install-dir>/config/asterix.ini (plus the other config files).
# Needs: git, make, g++, libexpat1-dev (Debian/Ubuntu) or expat-devel. Builds natively on
# linux/amd64 and linux/arm64; there are no architecture flags.
set -euo pipefail

ASTERIX_TAG="v2.8.10"
ASTERIX_COMMIT="eb4a96338006389caa12cc78caf0f068853a482d"
ASTERIX_REPO="https://github.com/CroatiaControlLtd/asterix.git"

if [ "$#" -ne 1 ]; then
    echo "usage: $0 <install-dir>" >&2
    exit 2
fi
dest="$1"
mkdir -p "$dest"
dest="$(cd "$dest" && pwd)"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

git clone --quiet --depth 1 --branch "$ASTERIX_TAG" "$ASTERIX_REPO" "$work/asterix"
actual="$(git -C "$work/asterix" rev-parse HEAD)"
if [ "$actual" != "$ASTERIX_COMMIT" ]; then
    echo "tag $ASTERIX_TAG points to $actual, expected $ASTERIX_COMMIT" >&2
    exit 1
fi

# Upstream README: "cd asterix/src && make install"; it writes asterix/install/asterix.
make -C "$work/asterix/src" -j"$(nproc)" install

cp "$work/asterix/install/asterix" "$dest/asterix"
rm -rf "$dest/config"
cp -r "$work/asterix/install/config" "$dest/config"
cp "$work/asterix/COPYING" "$dest/COPYING"
chmod +x "$dest/asterix"
test -f "$dest/config/asterix.ini"
echo "installed $ASTERIX_TAG to $dest"