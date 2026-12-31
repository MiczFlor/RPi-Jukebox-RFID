#!/usr/bin/env bash

# Pimoroni OnOff SHIM with the device tree overlays of the Raspberry Pi
# firmware, so no extra service is needed:
# - pressing the button switches the Pi on (done by the SHIM itself)
# - holding it for 1 second pulls GPIO 17 low and starts a clean shutdown
# - after the shutdown, GPIO 4 goes low and the SHIM cuts the power
# The shutdown hook pulls GPIO 4 low as the last step of a power-off, once the
# button is released. The gpio-poweroff overlay alone misses the cut when the
# button is held at that moment or another kernel handler halts the Pi first.
# Reference: https://github.com/raspberrypi/firmware/blob/master/boot/overlays/README

ONOFF_SHIM_CONFIG_MARKER="# Phoniebox: Pimoroni OnOff SHIM"
ONOFF_SHIM_SHUTDOWN_OVERLAY="dtoverlay=gpio-shutdown,gpio_pin=17,active_low=1,gpio_pull=up,debounce=1000"
# input=1 leaves GPIO 4 on its pull-up until the power-off, so the SHIM keeps the power on
ONOFF_SHIM_POWEROFF_OVERLAY="dtoverlay=gpio-poweroff,gpiopin=4,active_low=1,input=1"
ONOFF_SHIM_HOOK_PATH="${ONOFF_SHIM_HOOK_PATH:-/usr/lib/systemd/system-shutdown/onoff-shim-poweroff}"

# Prints the first line that already uses a shutdown or power-off overlay or GPIO 4
_onoff_shim_conflict() {
  local line
  while IFS= read -r line || [[ -n "$line" ]]; do
    case "$line" in
      dtoverlay=gpio-shutdown|dtoverlay=gpio-shutdown,*|dtoverlay=gpio-poweroff|dtoverlay=gpio-poweroff,*)
        printf '%s\n' "$line"
        return 0
        ;;
      dtoverlay=w1-gpio|dtoverlay=w1-gpio,*|dtoverlay=w1-gpio-pullup|dtoverlay=w1-gpio-pullup,*)
        # 1-Wire uses GPIO 4 unless another pin is set
        if [[ "$line" != *gpiopin=* || "$line" =~ ,gpiopin=4(,|$) ]]; then
          printf '%s\n' "$line"
          return 0
        fi
        ;;
    esac
  done < "$1"
  return 1
}

_onoff_shim_check() {
  local config_file="$1" expected
  print_verify_installation
  for expected in "${ONOFF_SHIM_CONFIG_MARKER}" "${ONOFF_SHIM_SHUTDOWN_OVERLAY}" "${ONOFF_SHIM_POWEROFF_OVERLAY}"; do
    log "  Verify '${expected}' is set once in '${config_file}'"
    if [[ $(grep -cxF -- "${expected}" "${config_file}") -ne 1 ]]; then
      exit_on_error "ERROR: '${expected}' is missing or set more than once in '${config_file}'"
    fi
  done
  log "  Verify the shutdown hook '${ONOFF_SHIM_HOOK_PATH}' is executable"
  [[ -x "${ONOFF_SHIM_HOOK_PATH}" ]] || exit_on_error "ERROR: '${ONOFF_SHIM_HOOK_PATH}' is missing or not executable"
  log "  CHECK"
}

_run_setup_onoff_shim() {
  local config_file conflict
  config_file=$(get_boot_config_path)
  [[ -f "${config_file}" ]] || exit_on_error "ERROR: ${config_file} was not found."

  if grep -qxF -- "${ONOFF_SHIM_CONFIG_MARKER}" "${config_file}"; then
    log "    OnOff SHIM is already set up. Not touching ${config_file}"
  elif conflict=$(_onoff_shim_conflict "${config_file}"); then
    log "    '${conflict}' conflicts with the OnOff SHIM. Not touching ${config_file}"
    FIN_MESSAGE="${FIN_MESSAGE:+$FIN_MESSAGE\n}The OnOff SHIM was not set up: '${conflict}' in ${config_file}
already uses a shutdown or power-off overlay or GPIO 4. See the OnOff SHIM
page of the Phoniebox documentation to set it up by hand."
    return 0
  else
    log "    Add the OnOff SHIM overlays to ${config_file}"
    printf '\n[all]\n%s\n%s\n%s\n' \
      "${ONOFF_SHIM_CONFIG_MARKER}" "${ONOFF_SHIM_SHUTDOWN_OVERLAY}" "${ONOFF_SHIM_POWEROFF_OVERLAY}" \
      | sudo tee -a "${config_file}" > /dev/null \
      || exit_on_error "Failed to add the OnOff SHIM overlays to ${config_file}."
  fi

  log "    Install the shutdown hook ${ONOFF_SHIM_HOOK_PATH}"
  sudo install -D -m 755 "${INSTALLATION_PATH}/resources/system/onoff-shim-poweroff" "${ONOFF_SHIM_HOOK_PATH}" \
    || exit_on_error "Failed to install the OnOff SHIM shutdown hook ${ONOFF_SHIM_HOOK_PATH}."

  _onoff_shim_check "${config_file}"
}

setup_onoff_shim() {
  if [[ "${ENABLE_ONOFF_SHIM}" == "true" ]]; then
    run_with_log_frame _run_setup_onoff_shim "Configure the Pimoroni OnOff SHIM"
  fi
}
