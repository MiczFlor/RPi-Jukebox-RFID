#!/usr/bin/env bash

# One "function|label|weight" line per step that runs with the answers.
# The weight is the usual duration of the step in seconds on a Raspberry Pi 3.
_install_steps() {
  if [[ "$UPDATE_RASPI_OS" == "true" ]]; then
    echo "prepare_dependencies|Update and prepare the operating system|1250"
  else
    echo "prepare_dependencies|Operating system packages|350"
  fi
  echo "set_raspi_config|Raspberry Pi settings|10"
  [[ "$ENABLE_ONOFF_SHIM" == "true" ]] && echo "setup_onoff_shim|OnOff SHIM|2"
  echo "init_git_repo_from_tardir|Git repository|10"
  echo "setup_jukebox_core|Jukebox core|190"
  [[ "$SETUP_MPD" == "true" && "$ENABLE_MPD_OVERWRITE_INSTALL" == "true" ]] && echo "setup_mpd|Music player (MPD)|30"
  [[ "$SETUP_SPOTIFY" == "true" ]] && echo "setup_spotify|Spotify|15"
  [[ "$ENABLE_SAMBA" == "true" ]] && echo "setup_samba|Network folder (Samba)|30"
  [[ "$ENABLE_WEBAPP" == "true" ]] && echo "setup_jukebox_webapp|Web App|10"
  [[ "$ENABLE_KIOSK_MODE" == "true" ]] && echo "setup_kiosk_mode|Kiosk mode|600"
  echo "optimize_boot_time|Boot time|30"
  [[ "$ENABLE_AUTOHOTSPOT" == "true" ]] && echo "setup_autohotspot|Wi-Fi hotspot|30"
  echo "setup_postinstall|Final settings|2"
  echo "cleanup|Clean up|2"
}

install() {
  clear_c
  customize_options
  clear_c
  admin_rights_start

  local steps=() progress=() step label weight i
  while IFS='|' read -r step label weight; do
    steps+=("$step")
    progress+=("$label" "$weight")
  done < <(_install_steps)

  progress_start "${progress[@]}"
  if [[ "$PROGRESS_MODE" == "plain" ]]; then
    show_install_start_message
    show_slow_hardware_message
  fi
  for i in "${!steps[@]}"; do
    progress_step "$i"
    "${steps[i]}"
  done
  progress_stop finished

  # The reader setup can ask for pins or ports, so it runs after the view
  setup_rfid_reader
}
