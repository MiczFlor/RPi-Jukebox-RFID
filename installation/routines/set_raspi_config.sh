#!/usr/bin/env bash

_run_set_raspi_config() {
  # Source: https://raspberrypi.stackexchange.com/a/66939

  # Autologin
  log "  Enable Autologin for user"
  sudo raspi-config nonint do_boot_behaviour B2

  # Wait for network at boot
  # log "  Enable 'Wait for network at boot'"
  # sudo raspi-config nonint do_boot_wait 1

  # power management of wifi: switch off to avoid disconnecting
  log "  Disable Wifi power management to avoid disconnecting"
  sudo iwconfig wlan0 power off

  # On-board audio
  if [ "$DISABLE_ONBOARD_AUDIO" == true ]; then
    local configFile=$(get_boot_config_path)
    log "  Disable on-chip BCM audio"
    if grep -q -E "^dtparam=([^,]*,)*audio=(on|true|yes|1).*" "${configFile}" ; then
      local configFile_backup="${configFile}.backup.audio_on_$(date +%d.%m.%y_%H.%M.%S)"
      log "    Backup ${configFile} --> ${configFile_backup}"
      sudo cp "${configFile}" "${configFile_backup}"
      sudo sed -i "s/^\(dtparam=\([^,]*,\)*\)audio=\(on\|true\|yes\|1\)\(.*\)/\1audio=off\4/g" "${configFile}"
    else
      log "    On board audio seems to be off already. Not touching ${configFile}"
    fi
  fi

  if [[ -n "$HIFIBERRY_BOARD" ]]; then
    _set_hifiberry_overlay "$HIFIBERRY_BOARD"
  fi
}

# Follows https://www.hifiberry.com/docs/software/configuring-linux-3-18-x/
_set_hifiberry_overlay() {
  local board="$1" configFile configFile_backup
  configFile=$(get_boot_config_path)
  log "  Enable HiFiBerry sound card '${board}'"
  if grep -qxF "dtoverlay=${board}" "${configFile}"; then
    log "    Overlay already set. Not touching ${configFile}"
    return
  fi
  if grep -q "^dtoverlay=hifiberry-" "${configFile}"; then
    configFile_backup="${configFile}.backup.hifiberry_$(date +%d.%m.%y_%H.%M.%S)"
    log "    Backup ${configFile} --> ${configFile_backup}"
    sudo cp "${configFile}" "${configFile_backup}"
    sudo sed -i '/^dtoverlay=hifiberry-/d' "${configFile}"
  fi
  echo "dtoverlay=${board}" | sudo tee -a "${configFile}" > /dev/null \
    || exit_on_error "Failed to add the HiFiBerry overlay to ${configFile}."
}

set_raspi_config() {
    run_with_log_frame _run_set_raspi_config "Set default raspi-config"
}
