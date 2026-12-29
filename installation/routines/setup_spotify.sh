#!/usr/bin/env bash

_spotify_validate_configuration() {
  if [[ -z "${SPOTIFY_CLIENT_ID}" || -z "${SPOTIFY_REDIRECT_URI}" ]]; then
    exit_on_error "Spotify requires a client ID and OAuth redirect URI."
  fi
  if ! is_valid_spotify_device_name "${SPOTIFY_DEVICE_NAME}"; then
    exit_on_error "Spotify device names may only contain letters, digits, spaces and the characters ' . _ -"
  fi
}

_spotify_enable_ipv6() {
  local cmdline_file
  local updated_cmdline
  cmdline_file=$(get_boot_cmdline_path)
  [[ -f "${cmdline_file}" ]] || return

  if grep -Eq '(^|[[:space:]])ipv6\.disable=1([[:space:]]|$)' "${cmdline_file}"; then
    print_lc "  Re-enable IPv6 for Spotify Connect discovery"
    updated_cmdline=$(sed -E \
      -e 's/(^|[[:space:]])ipv6\.disable=1([[:space:]]|$)/ /g' \
      -e 's/[[:space:]]+/ /g' \
      -e 's/^ //; s/ $//' \
      "${cmdline_file}") \
      || exit_on_error "Failed to remove ipv6.disable=1 from ${cmdline_file}."
    printf '%s\n' "${updated_cmdline}" | sudo tee "${cmdline_file}" >/dev/null \
      || exit_on_error "Failed to update ${cmdline_file}."
  fi
}

_spotify_append_finish_message() {
  local message
  if [[ "${SPOTIFY_SOLOIST_API_KEY_STORED:-false}" == true ]]; then
    message="After reboot, select \"${SPOTIFY_DEVICE_NAME}\" once as speaker in an
official Spotify app on the same network to pair it."
  else
    message="Generate your personal Soloist API key at https://developer.spotify.com/dashboard/soloist.
After reboot, run these commands as ${CURRENT_USER:-the installing user} on the Pi:
(umask 077 && ~/.local/opt/spotify-soloist/soloist setup-api-key --data-dir ~/.local/share/soloist) &&
  systemctl --user start soloist.service
Paste the key at the hidden prompt. Then select \"${SPOTIFY_DEVICE_NAME}\"
once in an official Spotify app."
  fi

  if [[ "${SPOTIFY_REDIRECT_URI}" == "${SPOTIFY_DEFAULT_REDIRECT_URI}" ]]; then
    message="${message}

To connect the Spotify Web API, open http://$(hostname).local in a
browser and select Settings > Spotify > Connect. Spotify's sign-in
ends on a page that cannot be reached. Copy that page's address
into the Web App to finish connecting."
  else
    message="${message}
Then open the Web App at the origin configured for
${SPOTIFY_REDIRECT_URI}
and select Settings > Spotify > Connect."
  fi

  FIN_MESSAGE="${FIN_MESSAGE:+$FIN_MESSAGE\n}${message}"
}

# Stores the key from the interview or from SPOTIFY_SOLOIST_API_KEY_FILE.
# The key goes to Soloist on stdin, so it never shows up in the log or in 'ps'.
_spotify_store_api_key() {
  local key="${SPOTIFY_SOLOIST_API_KEY}"
  if [[ -z "$key" && -n "${SPOTIFY_SOLOIST_API_KEY_FILE}" ]]; then
    IFS= read -r key < "${SPOTIFY_SOLOIST_API_KEY_FILE}"
    key="${key%$'\r'}"
    [[ -n "$key" ]] || exit_on_error "The file ${SPOTIFY_SOLOIST_API_KEY_FILE} does not contain a Soloist API key."
  fi
  if [[ -z "$key" ]]; then
    return
  fi
  is_valid_soloist_api_key "$key" || exit_on_error "The Soloist API key must not contain spaces."

  print_lc "  Store the Soloist API key"
  local data_dir="${HOME_PATH}/.local/share/soloist"
  # Soloist locks its data directory while it runs
  systemctl --user stop soloist.service
  ( umask 077 && mkdir -p "$data_dir" && printf '%s\n' "$key" \
      | "${HOME_PATH}/.local/opt/spotify-soloist/soloist" setup-api-key --data-dir "$data_dir" ) \
    || exit_on_error "Failed to store the Soloist API key."
  systemctl --user restart soloist.service || exit_on_error "Failed to start the Spotify Soloist receiver."
  SPOTIFY_SOLOIST_API_KEY=""
  SPOTIFY_SOLOIST_API_KEY_STORED=true
}

_spotify_configure() {
  print_lc "  Configure Spotify services"

  python "${INSTALLATION_PATH}/installation/components/configure_spotify.py" \
    "${SETTINGS_PATH}/jukebox.yaml" \
    --client-id "${SPOTIFY_CLIENT_ID}" \
    --redirect-uri "${SPOTIFY_REDIRECT_URI}" \
    --device-name "${SPOTIFY_DEVICE_NAME}" \
    || exit_on_error "Failed to configure the Spotify player."

  "${INSTALLATION_PATH}/installation/components/setup_soloist_service.sh" "${SPOTIFY_DEVICE_NAME}" \
    || exit_on_error "Failed to install the Spotify Soloist receiver."

  _spotify_store_api_key
  _spotify_append_finish_message
}

_spotify_check() {
  print_verify_installation

  verify_apt_packages ca-certificates libatomic1 libpulse0
  verify_files_chown "${CURRENT_USER}" "${CURRENT_USER_GROUP}" \
    "${HOME_PATH}/.local/opt/spotify-soloist/soloist"
  local units="${XDG_CONFIG_HOME:-$HOME_PATH/.config}/systemd/user"
  verify_files_chown "${CURRENT_USER}" "${CURRENT_USER_GROUP}" \
    "${units}/soloist.service" \
    "${units}/jukebox-daemon.service.d/spotify.conf"
  verify_file_contains_string "enabled: true" "${SETTINGS_PATH}/jukebox.yaml"
  verify_service_enablement soloist.service enabled --user
}

_run_setup_spotify() {
  _spotify_validate_configuration
  _spotify_enable_ipv6
  _spotify_configure
  _spotify_check
}

setup_spotify() {
  if [[ "${SETUP_SPOTIFY}" != true ]]; then
    return
  fi
  if [[ "$(get_architecture)" == "armv6" ]]; then
    print_lc "Spotify is not yet supported on ARMv6; continuing without Spotify support."
    SETUP_SPOTIFY=false
    return
  fi
  run_with_log_frame _run_setup_spotify "Install Spotify support"
}
