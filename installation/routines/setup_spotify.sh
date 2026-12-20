#!/usr/bin/env bash

_spotify_validate_configuration() {
  if [[ -z "${SPOTIFY_CLIENT_ID}" || -z "${SPOTIFY_REDIRECT_URI}" ]]; then
    exit_on_error "Spotify requires a client ID and OAuth redirect URI."
  fi
  if [[ ! "${SPOTIFY_DEVICE_NAME}" =~ ^[A-Za-z0-9._\ -]+$ ]]; then
    exit_on_error "Spotify device names may only contain letters, numbers, spaces, '.', '_', and '-'."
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
  local message="Generate your personal Soloist API key at https://developer.spotify.com/dashboard/soloist.
After reboot, run these commands as ${CURRENT_USER:-the installing user} on the Pi:
(umask 077 && ~/.local/opt/spotify-soloist/soloist setup-api-key --data-dir ~/.local/share/soloist) &&
  systemctl --user start soloist.service
Paste the key at the hidden prompt. Then select '${SPOTIFY_DEVICE_NAME}'
once in an official Spotify app."

  if [[ "${SPOTIFY_REDIRECT_URI}" == "${SPOTIFY_DEFAULT_REDIRECT_URI}" ]]; then
    message="${message}

To connect the Spotify Web API, run this on the computer where you
will open the Phoniebox Web App:
ssh -L 3000:127.0.0.1:80 ${CURRENT_USER:-USER}@$(hostname).local
Keep the SSH session open, browse to http://127.0.0.1:3000, then
select Settings > Spotify > Connect."
  else
    message="${message}
Then open the Web App at the origin configured for
${SPOTIFY_REDIRECT_URI}
and select Settings > Spotify > Connect."
  fi

  FIN_MESSAGE="${FIN_MESSAGE:+$FIN_MESSAGE\n}${message}"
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
