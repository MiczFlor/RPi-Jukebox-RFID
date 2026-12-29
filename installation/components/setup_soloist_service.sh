#!/usr/bin/env bash
# Called by the installer. Existing installations can migrate just the receiver.
set -euo pipefail
scripts=$(cd "$(dirname "$0")" && pwd)
templates="$scripts/../../resources/default-services"
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
device_name=${1:-}
device_name_pattern="^[A-Za-z0-9._ '-]+\$"
if [[ $# -ne 1 || ! "$device_name" =~ $device_name_pattern ]]; then
  echo "Pass the Spotify device_name from jukebox.yaml (letters, digits, spaces and the characters ' . _ -)." >&2
  exit 1
fi

"$scripts/install_soloist.sh"
# Recognize the Phoniebox unit even if the user has a local Soloist drop-in.
if legacy_unit=$(systemctl --user show librespot.service -p FragmentPath --value) &&
    [[ -f "$legacy_unit" ]] && grep -qxF 'Description=Phoniebox Spotify Connect receiver' "$legacy_unit"; then
  if [[ ! -s "$HOME/.local/share/soloist/credentials/api_key" ]]; then
    echo "Before switching receivers, enter your personal key from https://developer.spotify.com/dashboard/soloist"
    (umask 077 && "$HOME/.local/opt/spotify-soloist/soloist" setup-api-key --data-dir "$HOME/.local/share/soloist")
  fi
else
  legacy_unit=""
fi

mkdir -p "$units/jukebox-daemon.service.d"
stage=$(mktemp -d "$units/.soloist.XXXXXX")
trap 'rm -rf "$stage"' EXIT
sed "s|%%SPOTIFY_DEVICE_NAME%%|$device_name|g" "$templates/soloist.service" > "$stage/soloist.service"
cp "$templates/jukebox-spotify.conf" "$stage/spotify.conf"
mv -f "$stage/soloist.service" "$units/soloist.service"
mv -f "$stage/spotify.conf" "$units/jukebox-daemon.service.d/spotify.conf"
systemctl --user daemon-reload
# An earlier receiver may already be Soloist and hold the data-directory lock.
restart_legacy=false
if [[ -n "$legacy_unit" ]] && systemctl --user is-active --quiet librespot.service; then
  systemctl --user stop librespot.service
  restart_legacy=true
fi
if ! systemctl --user restart soloist.service; then
  if [[ "$restart_legacy" == true ]]; then
    systemctl --user start librespot.service
  fi
  exit 1
fi
systemctl --user enable soloist.service
if [[ -n "$legacy_unit" ]]; then
  systemctl --user disable librespot.service
fi
