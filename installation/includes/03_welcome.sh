#!/usr/bin/env bash

_welcome_banner() {
  print_c "#########################################################
#                                                       #
#      ___  __ ______  _  __________ ____   __  _  _    #
#     / _ \/ // / __ \/ |/ /  _/ __/(  _ \ /  \( \/ )   #
#    / ___/ _  / /_/ /    // // _/   ) _ ((  O ))  (    #
#   /_/  /_//_/\____/_/|_/___/____/ (____/ \__/(_/\_)   #
#   future3                                             #
#                                                       #
#########################################################
"
}

_welcome_screen() {
  UI_BACKTITLE="Phoniebox future3"
  ui_yesno "Welcome! This turns your Raspberry Pi into a Phoniebox.

  1  Answer a few questions             about 2 minutes
  2  The installation runs on its own   20 to 60 minutes
  3  Restart and open the Web App

Nothing is installed before you confirm the summary.

Connected via SSH? Start the installer inside 'tmux', so a
dropped connection does not stop the installation." "Let's go" "Quit"
}

# Prints "ok|warn<TAB>text" lines for the system check
system_check_lines() {
  local os_name="unknown system" os_version="" free_gb

  if [[ -r /etc/os-release ]]; then
    # shellcheck source=/dev/null
    os_name=$(. /etc/os-release; echo "${PRETTY_NAME:-unknown system}")
    # shellcheck source=/dev/null
    os_version=$(. /etc/os-release; echo "${VERSION_ID:-}")
  fi
  if [[ "$os_version" =~ ^[0-9]+$ ]] && (( os_version >= 13 )); then
    printf 'ok\t%s\n' "$os_name"
  else
    printf 'warn\t%s - Raspberry Pi OS Lite Trixie is recommended\n' "$os_name"
  fi

  if [[ -r /proc/device-tree/model ]]; then
    printf 'ok\t%s %s %s\n' "$(tr -d '\0' </proc/device-tree/model)" "$UI_SEPARATOR" "$(uname -m)"
  else
    printf 'warn\tNot a Raspberry Pi (%s) - some options may not work\n' "$(uname -m)"
  fi

  free_gb=$(df -Pk "${HOME_PATH}" 2>/dev/null | awk 'NR == 2 { printf "%.1f", $4 / 1048576 }')
  if [[ -n "$free_gb" ]] && awk -v free="$free_gb" 'BEGIN { exit !(free >= 2) }'; then
    printf 'ok\t%s GB free on the SD card\n' "$free_gb"
  else
    printf 'warn\t%s GB free - at least 2 GB are needed\n' "${free_gb:-?}"
  fi

  if [[ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" == "yes" ]]; then
    printf 'ok\tClock is synchronized\n'
  else
    printf 'warn\tClock is not synchronized - downloads can fail, wait a minute\n'
  fi
}

_system_check_screen() {
  UI_BACKTITLE="Phoniebox future3  ${UI_SEPARATOR}  System check"
  local lines="" warnings=0 state text footer
  while IFS=$'\t' read -r state text; do
    if [[ "$state" == "ok" ]]; then
      lines+="  ${UI_MARK_OK}  ${text}"$'\n'
    else
      lines+="  ${UI_MARK_WARN}  ${text}"$'\n'
      warnings=$((warnings + 1))
    fi
  done < <(system_check_lines)
  log "System check:
${lines}"

  footer="Everything looks good."
  if (( warnings > 0 )); then
    footer="Lines marked '${UI_MARK_WARN}' may cause problems. You can continue anyway
or select Back to check again."
  fi

  ui_yesno "Checking your system:

${lines}
${footer}" "Continue" "Back"
}

welcome() {
  clear_c
  if [[ -n "${ANSWER_FILE}" ]]; then
    _welcome_banner
    print_lc "Installing with the answers from ${ANSWER_FILE}.
No questions will be asked.
"
    return
  fi

  ui_prepare || interview_abort "${UI_PREPARE_ERROR}"
  while true; do
    if ! _welcome_screen; then
      interview_confirm_quit
      continue
    fi
    _system_check_screen && break
  done
}

show_install_start_message() {
  _welcome_banner
  print_c "Installing your Phoniebox. This takes about $(estimate_install_minutes) minutes.
Keep the Raspberry Pi powered on and connected.

To follow the installation closely, run in another terminal:
tail -f ${INSTALLATION_LOGFILE}
"
}
