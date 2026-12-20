#!/usr/bin/env bash
# Install or update the receiver from Spotify on the device that will run it.
set -euo pipefail

scripts=$(cd "$(dirname "$0")" && pwd)
destination="$HOME/.local/opt/spotify-soloist"
case "$(dpkg --print-architecture)" in
  arm64) arch=arm64 ;;
  armhf)
    if [[ "$(uname -m)" == armv6* ]]; then
      echo "Soloist requires ARMv7 or later." >&2
      exit 1
    fi
    arch=arm32 ;;
  amd64) arch=x86_64 ;;
  *) echo "No Spotify Soloist build for $(dpkg --print-architecture)." >&2; exit 1 ;;
esac

archive="soloist_release_${arch}.tar.gz"
checksum=$(awk -v name="$archive" '$2 == name {print $1}' "$scripts/soloist-checksums.sha256")
[[ "$checksum" =~ ^[0-9a-f]{64}$ ]] || { echo "Missing checksum for $archive." >&2; exit 1; }

mkdir -p "$destination"
stage=$(mktemp -d "$destination/.install.XXXXXX")
trap 'rm -rf "$stage"' EXIT
cd "$stage"
wget --no-verbose --https-only --timeout=30 --tries=3 -O "$archive" "https://soloist-builds.spotifycdn.com/$archive"
echo "$checksum  $archive" | sha256sum --check
tar -xzf "$archive" soloist
./soloist --version
mv -f soloist "$destination/soloist"
