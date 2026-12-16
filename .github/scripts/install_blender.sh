#!/usr/bin/env bash
# Install a pinned, checksum-verified Blender build on the CI runner.
#
# Usage: install_blender.sh [version]
# Env:   BLENDER_VERSION, BLENDER_CACHE_DIR (tarball cache), BLENDER_HOME (extract dir)
set -euo pipefail

VERSION="${1:-${BLENDER_VERSION:-4.5.17}}"
CACHE_DIR="${BLENDER_CACHE_DIR:-${RUNNER_TEMP:-/tmp}/blender-cache}"
BLENDER_HOME="${BLENDER_HOME:-${RUNNER_TEMP:-/tmp}/blender}"

ARCH="linux-x64"
BASE="https://download.blender.org/release/Blender${VERSION%.*}"
TARBALL="blender-${VERSION}-${ARCH}.tar.xz"
URL="${BASE}/${TARBALL}"
SHA_URL="${BASE}/blender-${VERSION}.sha256"

mkdir -p "$CACHE_DIR" "$BLENDER_HOME"

if [[ ! -f "$CACHE_DIR/$TARBALL" ]]; then
  echo "Downloading Blender ${VERSION} from ${URL}"
  curl -fL --retry 6 --retry-all-errors --retry-delay 8 --connect-timeout 30 \
    -o "$CACHE_DIR/$TARBALL.part" "$URL"
  mv "$CACHE_DIR/$TARBALL.part" "$CACHE_DIR/$TARBALL"
fi

echo "Verifying checksum"
if [[ ! -f "$CACHE_DIR/$TARBALL.sha256" ]]; then
  curl -fsSL --retry 4 --retry-delay 5 "$SHA_URL" -o "$CACHE_DIR/$TARBALL.sha256"
fi
EXPECTED="$(awk -v f="$TARBALL" '$2 == f {print $1; exit}' "$CACHE_DIR/$TARBALL.sha256")"
if [[ -z "${EXPECTED}" ]]; then
  echo "Could not read checksum for ${TARBALL}" >&2
  exit 1
fi
echo "${EXPECTED}  ${CACHE_DIR}/${TARBALL}" | sha256sum -c -

if [[ ! -x "$BLENDER_HOME/blender-${VERSION}-${ARCH}/blender" ]]; then
  echo "Extracting Blender"
  tar -xJf "$CACHE_DIR/$TARBALL" -C "$BLENDER_HOME"
fi

BLENDER_BIN="$BLENDER_HOME/blender-${VERSION}-${ARCH}/blender"
echo "BLENDER_BIN=${BLENDER_BIN}" >> "${GITHUB_ENV:-/dev/null}"
"$BLENDER_BIN" --version | head -3
