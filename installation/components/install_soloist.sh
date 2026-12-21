#!/usr/bin/env bash
# Install or update the receiver from Spotify on the device that will run it.
set -euo pipefail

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

# Spotify publishes the current build of each platform under one address and
# replaces it with every release, so the download relies on HTTPS to Spotify.
archive="soloist_release_${arch}.tar.gz"

mkdir -p "$destination"
stage=$(mktemp -d "$destination/.install.XXXXXX")
trap 'rm -rf "$stage"' EXIT
cd "$stage"
wget --no-verbose --https-only --timeout=30 --tries=3 -O "$archive" "https://soloist-builds.spotifycdn.com/$archive"
tar -xzf "$archive" soloist
if [[ -L soloist || ! -f soloist ]]; then
  echo "$archive does not contain the soloist program." >&2
  exit 1
fi
version=$(./soloist --version)
digest=$(sha256sum "$archive")
echo "Installing ${version} from ${archive} (SHA-256 ${digest%% *})"
mv -f soloist "$destination/soloist"
