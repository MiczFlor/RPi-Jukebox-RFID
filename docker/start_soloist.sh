#!/usr/bin/env bash
set -euo pipefail
umask 077

# Spotify distributes Soloist directly to each user. The image only contains the installer.
binary="$HOME/.local/opt/spotify-soloist/soloist"
if [[ ! -x "$binary" ]]; then
  /usr/local/lib/soloist/install_soloist.sh
fi
exec "$binary" "$@"
