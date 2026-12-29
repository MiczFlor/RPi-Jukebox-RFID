#!/usr/bin/env bash

# The interview asks for the installation choices before anything is installed.
# With 'install-jukebox.sh --config FILE' the answers come from FILE instead.

SETUP_TYPE="recommended"
AUDIO_OUTPUT="onboard"
INTERVIEW_EDITING=false
INTERVIEW_REVIEW_CHOICE=""

AUDIO_CHOICES=(
  onboard   "Headphone jack or HDMI of the Raspberry Pi"
  usb       "USB sound card or USB speaker"
  hifiberry "HiFiBerry sound card on top of the Pi"
  bluetooth "Bluetooth speaker (pair it after the installation)"
  later     "Not sure yet - set it up after the installation"
)

POWER_BUTTON_CHOICES=(
  none       "No power button"
  onoff_shim "Pimoroni OnOff SHIM (uses GPIO 4 and GPIO 17)"
)

### Detection and defaults

_detect_network() {
  # The dynamically assigned address is the best guess for a free static one
  # Reference: https://unix.stackexchange.com/a/505385
  CURRENT_ROUTE=$(ip route get 8.8.8.8)
  CURRENT_GATEWAY=$(echo "${CURRENT_ROUTE}" | awk '{ print $3; exit }')
  CURRENT_INTERFACE=$(echo "${CURRENT_ROUTE}" | awk '{ print $5; exit }')
  CURRENT_IP_ADDRESS=$(echo "${CURRENT_ROUTE}" | awk '{ print $7; exit }')
  log "CURRENT_IP_ADDRESS=${CURRENT_IP_ADDRESS} CURRENT_INTERFACE=${CURRENT_INTERFACE} CURRENT_GATEWAY=${CURRENT_GATEWAY}"
}

_default_hotspot_ssid() {
  local ssid
  ssid="${AUTOHOTSPOT_PROFILE}_$(hostname)"
  echo "${ssid:0:32}"
}

# 12 characters without look-alikes (no l, 1, 0 or o), e.g. "k7mf-q2xa-9tde"
_generate_hotspot_password() {
  local raw
  raw=$(tr -dc 'a-km-np-z2-9' </dev/urandom | head -c 12)
  printf '%s-%s-%s' "${raw:0:4}" "${raw:4:4}" "${raw:8:4}"
}

_default_wifi_country() {
  local country=""
  if command -v raspi-config >/dev/null 2>&1; then
    country=$(sudo -n raspi-config nonint get_wifi_country 2>/dev/null)
  fi
  is_valid_country_code "$country" || country="DE"
  echo "$country"
}

_mpd_config_exists() {
  [[ -f "${MPD_CONF_PATH}" || -f "${SYSTEMD_USR_PATH}/mpd.service" ]]
}

_kiosk_supported() {
  [[ "$(get_architecture)" != "armv6" ]]
}

_spotify_supported() {
  [[ "$(get_architecture)" != "armv6" && "$(is_debian_version_at_least 13)" == "true" ]]
}

### Navigation

_interview_flow() {
  if [[ "$SETUP_TYPE" == "custom" ]]; then
    echo "audio rfid power network extras review"
  else
    echo "audio rfid power review"
  fi
}

# Step before (-1) or after (+1) the given step
_interview_neighbour() {
  local flow i j
  read -r -a flow <<< "$(_interview_flow)"
  for i in "${!flow[@]}"; do
    if [[ "${flow[i]}" == "$1" ]]; then
      j=$(( i + $2 ))
      if (( j < 0 )); then echo "setup_type"; else echo "${flow[j]}"; fi
      return
    fi
  done
  echo "review"
}

_interview_section() {
  local name="$1" flow i
  local -A names=([audio]="Audio" [rfid]="RFID reader" [power]="Power button" [network]="Network" [extras]="Extras" [review]="Summary")
  read -r -a flow <<< "$(_interview_flow)"
  for i in "${!flow[@]}"; do
    if [[ "${flow[i]}" == "$name" ]]; then
      UI_BACKTITLE="Phoniebox future3  ${UI_SEPARATOR}  Step $(( i + 1 )) of ${#flow[@]}: ${names[$name]}"
      return
    fi
  done
  UI_BACKTITLE="Phoniebox future3  ${UI_SEPARATOR}  ${names[$name]}"
}

# Removes the source download of this run, so the installer can start again
_discard_download() {
  cd "${HOME_PATH}" || return
  if [[ -n "${INSTALLATION_PATH}" && "${INSTALLATION_PATH}" == */"${GIT_REPO_NAME}" && -d "${INSTALLATION_PATH}" ]]; then
    rm -rf -- "${INSTALLATION_PATH}"
  fi
}

# Stops before anything is installed, so the installer can simply start again
interview_abort() {
  _discard_download
  log "Installation stopped: $1"
  print_c "$1"
  exit 1
}

interview_confirm_quit() {
  if ui_yesno "Quit the installer?

Nothing has been installed or changed yet." "Quit" "Continue"; then
    clear_c
    _discard_download
    log "Installation stopped in the interview."
    print_c "Installer stopped. Nothing was installed."
    exit 1
  fi
}

### Steps

_step_setup_type() {
  UI_BACKTITLE="Phoniebox future3  ${UI_SEPARATOR}  Setup type"
  ui_menu "How would you like to set up your Phoniebox?" "$SETUP_TYPE" \
    recommended "Recommended - three questions about your hardware" \
    custom      "Custom - also choose network options and extras" || return
  SETUP_TYPE=$UI_RESULT
}

_step_audio() {
  _interview_section audio
  local board
  while true; do
    ui_menu "Where should the sound come from?" "$AUDIO_OUTPUT" "${AUDIO_CHOICES[@]}" || return
    AUDIO_OUTPUT=$UI_RESULT
    if [[ "$AUDIO_OUTPUT" == "hifiberry" ]]; then
      ui_menu "Which sound card is on your Pi?

The installer adds the matching driver to the boot configuration." \
        "${HIFIBERRY_BOARD:-hifiberry-dacplus}" "${HIFIBERRY_CHOICES[@]}" \
        other "Another sound card - set it up after the installation" || continue
      board=$UI_RESULT
      [[ "$board" == "other" ]] && board=""
      HIFIBERRY_BOARD=$board
    else
      HIFIBERRY_BOARD=""
    fi
    break
  done

  case "$AUDIO_OUTPUT" in
    usb|hifiberry) DISABLE_ONBOARD_AUDIO=true ;;
    *) DISABLE_ONBOARD_AUDIO=false ;;
  esac
  if [[ "$AUDIO_OUTPUT" == "bluetooth" ]]; then
    DISABLE_BLUETOOTH=false
  fi

  if _mpd_config_exists; then
    if ui_yesno "An existing MPD installation was found.

Phoniebox runs MPD as a user service with its own configuration.
Replace the existing MPD configuration?" "Replace" "Keep"; then
      ENABLE_MPD_OVERWRITE_INSTALL=true
    else
      ENABLE_MPD_OVERWRITE_INSTALL=false
    fi
  fi
  return 0
}

_step_rfid() {
  _interview_section rfid
  local current="none"
  [[ "$ENABLE_RFID_READER" == "true" ]] && current="${RFID_READER_MODULE:-rc522_spi}"
  ui_menu "Which RFID reader is connected to your Pi?

Cards start music, playlists or actions. At the end of the
installation you can confirm the reader's pins or ports.
Enter keeps the defaults." \
    "$current" "${RFID_READER_CHOICES[@]}" \
    none "No reader - use the Web App only" || return
  if [[ "$UI_RESULT" == "none" ]]; then
    ENABLE_RFID_READER=false
    RFID_READER_MODULE=""
  else
    ENABLE_RFID_READER=true
    RFID_READER_MODULE=$UI_RESULT
  fi
}

_step_power() {
  _interview_section power
  local current="none"
  [[ "$ENABLE_ONOFF_SHIM" == "true" ]] && current="onoff_shim"
  ui_menu "Is a power button add-on connected to your Pi?

With the OnOff SHIM, a press switches the Phoniebox on.
Holding the button for 1 second shuts it down safely and
then cuts the power." \
    "$current" "${POWER_BUTTON_CHOICES[@]}" || return
  if [[ "$UI_RESULT" == "onoff_shim" ]]; then
    ENABLE_ONOFF_SHIM=true
  else
    ENABLE_ONOFF_SHIM=false
  fi
}

_hotspot_details() {
  [[ -n "$AUTOHOTSPOT_SSID" ]] || AUTOHOTSPOT_SSID=$(_default_hotspot_ssid)
  [[ -n "$AUTOHOTSPOT_PASSWORD" ]] || AUTOHOTSPOT_PASSWORD=$(_generate_hotspot_password)
  [[ -n "$AUTOHOTSPOT_COUNTRYCODE" ]] || AUTOHOTSPOT_COUNTRYCODE=$(_default_wifi_country)

  local field=0
  while (( field < 3 )); do
    case $field in
      0)
        ui_input "Name of the hotspot (1 to 32 characters):" "$AUTOHOTSPOT_SSID" || return 1
        if ! is_valid_hotspot_ssid "$UI_RESULT"; then
          ui_msg "The name must have 1 to 32 characters."
          continue
        fi
        AUTOHOTSPOT_SSID=$UI_RESULT
        ;;
      1)
        if ! ui_input "Hotspot password (8 to 63 characters).

This password was generated for this Phoniebox.
Write it down or choose your own:" "$AUTOHOTSPOT_PASSWORD"; then
          field=0
          continue
        fi
        if ! is_valid_hotspot_password "$UI_RESULT"; then
          ui_msg "The password must have 8 to 63 characters."
          continue
        fi
        AUTOHOTSPOT_PASSWORD=$UI_RESULT
        ;;
      2)
        if ! ui_input "Wi-Fi country code (2 letters, for example DE, GB or US):" "$AUTOHOTSPOT_COUNTRYCODE"; then
          field=1
          continue
        fi
        UI_RESULT=${UI_RESULT^^}
        if ! is_valid_country_code "$UI_RESULT"; then
          ui_msg "Please enter a country code with 2 letters."
          continue
        fi
        AUTOHOTSPOT_COUNTRYCODE=$UI_RESULT
        ;;
    esac
    field=$((field + 1))
  done
}

_step_network() {
  _interview_section network
  local address="the current IP address"
  [[ -n "${CURRENT_IP_ADDRESS}" ]] && address="the IP address ${CURRENT_IP_ADDRESS}"
  while true; do
    ui_checklist "Network options. Space selects a line, Enter continues.

The hotspot needs your home Wi-Fi to be set up already." \
      hotspot "Open a Wi-Fi hotspot when no known Wi-Fi is around" "$(ui_onoff "$ENABLE_AUTOHOTSPOT")" \
      static  "Keep ${address} fixed (boots faster)" "$(ui_onoff "$ENABLE_STATIC_IP")" || return
    ENABLE_AUTOHOTSPOT=false
    ENABLE_STATIC_IP=false
    ui_selected hotspot && ENABLE_AUTOHOTSPOT=true
    ui_selected static && ENABLE_STATIC_IP=true

    if [[ "$ENABLE_AUTOHOTSPOT" == "true" && "$ENABLE_STATIC_IP" == "true" ]]; then
      ENABLE_STATIC_IP=false
      ui_msg "A fixed IP address cannot be combined with the hotspot.

The hotspot stays on and the IP address stays dynamic."
    fi
    if [[ "$ENABLE_AUTOHOTSPOT" == "true" ]]; then
      _hotspot_details || continue
    fi
    return 0
  done
}

_spotify_details() {
  local field=0
  while (( field < 5 )); do
    case $field in
      0)
        ui_yesno "Spotify needs two things from your Spotify Premium account:

  1  A Soloist API key
     lets the Phoniebox play music as a Spotify speaker
  2  A Spotify developer app
     lets the Web App show your albums and playlists and
     send playback commands to the Phoniebox

Both are free. Keep a computer or phone at hand: the next
screens show where to get them." "Next" "Back" || return 1
        ;;
      1)
        if ! ui_password "Part 1 of 2: Soloist API key

  1. Open https://developer.spotify.com/dashboard/soloist
  2. Sign in with the Premium account for this Phoniebox
  3. Create a key and copy it

Paste the key below. It stays hidden and is not written to
the install log. Leave it empty to add it after installing."; then
          field=0
          continue
        fi
        if [[ -n "$UI_RESULT" ]] && ! is_valid_soloist_api_key "$UI_RESULT"; then
          ui_msg "The key must not contain spaces. Please paste it again."
          continue
        fi
        SPOTIFY_SOLOIST_API_KEY=$UI_RESULT
        ;;
      2)
        if ! ui_yesno "Part 2 of 2: Spotify developer app

  1. Open https://developer.spotify.com/dashboard
  2. Click 'Create app', enter any name and description
     and select 'Web API'
  3. Add exactly this Redirect URI:
     ${SPOTIFY_REDIRECT_URI}
  4. Save the app and copy the Client ID from its
     'Basic Information' page

Do you have the Client ID?" "Next" "Back"; then
          field=1
          continue
        fi
        ;;
      3)
        if ! ui_input "Client ID of your Spotify developer app:" "$SPOTIFY_CLIENT_ID"; then
          field=2
          continue
        fi
        if ! is_valid_spotify_client_id "$UI_RESULT"; then
          ui_msg "A Client ID has 32 characters (digits 0-9 and letters a-f)."
          continue
        fi
        SPOTIFY_CLIENT_ID=$UI_RESULT
        ;;
      4)
        if ! ui_input "Name of this Phoniebox in the Spotify app.

Give every Phoniebox its own name, for example \"Maria's Phoniebox\":" "$SPOTIFY_DEVICE_NAME"; then
          field=3
          continue
        fi
        if ! is_valid_spotify_device_name "$UI_RESULT"; then
          ui_msg "Please use letters, digits, spaces, apostrophes, dots, dashes or underscores."
          continue
        fi
        SPOTIFY_DEVICE_NAME=$UI_RESULT
        ;;
    esac
    field=$((field + 1))
  done
}

_step_extras() {
  _interview_section extras
  while true; do
    local items=(webapp "Web App - control the Phoniebox from a phone or computer" "$(ui_onoff "$ENABLE_WEBAPP")")
    if _kiosk_supported; then
      items+=(kiosk "Show the Web App on a screen connected to the Pi" "$(ui_onoff "$ENABLE_KIOSK_MODE")")
    fi
    if _spotify_supported; then
      items+=(spotify "Spotify (Premium account, the next screens guide you)" "$(ui_onoff "$SETUP_SPOTIFY")")
    fi
    items+=(samba "Network folder to copy music from your computer" "$(ui_onoff "$ENABLE_SAMBA")")
    items+=(disable_bluetooth "Disable Bluetooth" "$(ui_onoff "$DISABLE_BLUETOOTH")")
    items+=(update "Update the operating system first (adds 10-30 minutes)" "$(ui_onoff "$UPDATE_RASPI_OS")")

    ui_checklist "Extras. Space selects a line, Enter continues." "${items[@]}" || return
    ENABLE_WEBAPP=false
    ENABLE_KIOSK_MODE=false
    SETUP_SPOTIFY=false
    ENABLE_SAMBA=false
    DISABLE_BLUETOOTH=false
    UPDATE_RASPI_OS=false
    ui_selected webapp && ENABLE_WEBAPP=true
    ui_selected kiosk && ENABLE_KIOSK_MODE=true
    ui_selected spotify && SETUP_SPOTIFY=true
    ui_selected samba && ENABLE_SAMBA=true
    ui_selected disable_bluetooth && DISABLE_BLUETOOTH=true
    ui_selected update && UPDATE_RASPI_OS=true

    if [[ "$ENABLE_KIOSK_MODE" == "true" && "$ENABLE_WEBAPP" != "true" ]]; then
      ENABLE_WEBAPP=true
      ui_msg "The kiosk mode shows the Web App, so the Web App stays on."
    fi
    if [[ "$SETUP_SPOTIFY" == "true" && "$ENABLE_WEBAPP" != "true" ]]; then
      ENABLE_WEBAPP=true
      ui_msg "Spotify is connected and browsed in the Web App, so the Web App stays on."
    fi
    if [[ "$DISABLE_BLUETOOTH" == "true" && "$AUDIO_OUTPUT" == "bluetooth" ]]; then
      DISABLE_BLUETOOTH=false
      ui_msg "The Bluetooth speaker needs Bluetooth, so Bluetooth stays on."
    fi
    if [[ "$SETUP_SPOTIFY" == "true" ]]; then
      _spotify_details || continue
    else
      SPOTIFY_SOLOIST_API_KEY=""
    fi
    return 0
  done
}

### Summary

estimate_install_minutes() {
  local minutes
  case "$(get_architecture)" in
    armv6) minutes=60 ;;
    armv7) minutes=30 ;;
    *) minutes=20 ;;
  esac
  [[ "$UPDATE_RASPI_OS" == "true" ]] && (( minutes += 15 ))
  [[ "$ENABLE_KIOSK_MODE" == "true" ]] && (( minutes += 10 ))
  [[ "$ENABLE_SAMBA" == "true" ]] && (( minutes += 2 ))
  [[ "$SETUP_SPOTIFY" == "true" ]] && (( minutes += 2 ))
  echo "$minutes"
}

_audio_summary() {
  case "$AUDIO_OUTPUT" in
    onboard) echo "Headphone jack or HDMI" ;;
    usb) echo "USB sound card (on-board audio off)" ;;
    hifiberry)
      if [[ -z "$HIFIBERRY_BOARD" ]]; then
        echo "Sound card, set up later (on-board audio off)"
      else
        echo "$(choice_label HIFIBERRY_CHOICES "$HIFIBERRY_BOARD") (on-board audio off)"
      fi
      ;;
    bluetooth) echo "Bluetooth speaker" ;;
    *) echo "Set up after the installation" ;;
  esac
}

_rfid_summary() {
  if [[ "$ENABLE_RFID_READER" != "true" ]]; then
    echo "No reader"
  else
    local label
    label=$(choice_label RFID_READER_CHOICES "$RFID_READER_MODULE")
    echo "${label%% - *}"
  fi
}

_power_summary() {
  if [[ "$ENABLE_ONOFF_SHIM" == "true" ]]; then
    echo "Pimoroni OnOff SHIM"
  else
    echo "No power button"
  fi
}

_network_summary() {
  local hotspot="No hotspot" address="dynamic IP address"
  [[ "$ENABLE_AUTOHOTSPOT" == "true" ]] && hotspot="Hotspot '${AUTOHOTSPOT_SSID}'"
  [[ "$ENABLE_STATIC_IP" == "true" ]] && address="fixed IP address"
  echo "${hotspot}, ${address}"
}

_extras_summary() {
  local parts=() joined
  [[ "$ENABLE_WEBAPP" == "true" ]] && parts+=("Web App")
  [[ "$ENABLE_KIOSK_MODE" == "true" ]] && parts+=("Kiosk")
  [[ "$SETUP_SPOTIFY" == "true" ]] && parts+=("Spotify \"${SPOTIFY_DEVICE_NAME}\"")
  [[ "$ENABLE_SAMBA" == "true" ]] && parts+=("Samba")
  [[ "$DISABLE_BLUETOOTH" == "true" ]] && parts+=("Bluetooth off")
  [[ "$UPDATE_RASPI_OS" == "true" ]] && parts+=("OS update")
  if (( ${#parts[@]} == 0 )); then
    echo "None"
    return
  fi
  printf -v joined '%s, ' "${parts[@]}"
  echo "${joined%, }"
}

_step_review() {
  _interview_section review
  local text="Ready to install. Select a line to change it."
  local items=(
    Audio   "$(_audio_summary)"
    RFID    "$(_rfid_summary)"
    Power   "$(_power_summary)"
    Network "$(_network_summary)"
    Extras  "$(_extras_summary)"
    Install "Start now - about $(estimate_install_minutes) minutes, no more questions"
  )
  _ui --ok-button "Select" --cancel-button "Quit" --default-item "Install" \
    --menu "$text" "$(_ui_box_height $(( $(_ui_text_lines "$text") + 7 )))" "$UI_WIDTH" 6 "${items[@]}" || return
  INTERVIEW_REVIEW_CHOICE=$UI_RESULT
}

_interview_run() {
  local step="setup_type" direction
  while true; do
    case "$step" in
      setup_type)
        if _step_setup_type; then step="audio"; else interview_confirm_quit; fi
        ;;
      audio|rfid|power|network|extras)
        direction=1
        "_step_${step}" || direction=-1
        if [[ "$INTERVIEW_EDITING" == "true" ]]; then
          INTERVIEW_EDITING=false
          step="review"
        else
          step=$(_interview_neighbour "$step" "$direction")
        fi
        ;;
      review)
        if ! _step_review; then
          interview_confirm_quit
          continue
        fi
        case "$INTERVIEW_REVIEW_CHOICE" in
          Audio) step="audio"; INTERVIEW_EDITING=true ;;
          RFID) step="rfid"; INTERVIEW_EDITING=true ;;
          Power) step="power"; INTERVIEW_EDITING=true ;;
          Network) step="network"; INTERVIEW_EDITING=true ;;
          Extras) step="extras"; INTERVIEW_EDITING=true ;;
          Install) break ;;
        esac
        ;;
    esac
  done
  UI_BACKTITLE="Phoniebox future3"
}

### Answers

# Fills in the values that depend on this Phoniebox
_complete_answers() {
  if [[ "$ENABLE_AUTOHOTSPOT" == "true" ]]; then
    [[ -n "$AUTOHOTSPOT_SSID" ]] || AUTOHOTSPOT_SSID=$(_default_hotspot_ssid)
    [[ -n "$AUTOHOTSPOT_PASSWORD" ]] || AUTOHOTSPOT_PASSWORD=$(_generate_hotspot_password)
    [[ -n "$AUTOHOTSPOT_COUNTRYCODE" ]] || AUTOHOTSPOT_COUNTRYCODE=$(_default_wifi_country)
  fi
  if [[ "$ENABLE_KIOSK_MODE" == "true" ]] && ! _kiosk_supported; then
    print_lc "The kiosk mode is not supported on ARMv6 models and will not be installed."
    ENABLE_KIOSK_MODE=false
  fi
}

_configure_webapp_bundle_download() {
  # Let's detect if we are on the official release branch
  if [[ "$GIT_BRANCH" != "${GIT_BRANCH_RELEASE}" && "$GIT_BRANCH" != "${GIT_BRANCH_DEVELOP}" ]] || [[ "$GIT_USER" != "$GIT_UPSTREAM_USER" ]] || [[ "$CI_RUNNING" == "true" ]] ; then
    # Development branches use their commit-addressed development bundle.
    if [[ "$ENABLE_WEBAPP_PROD_DOWNLOAD" == "release-only" ]]; then
      ENABLE_WEBAPP_PROD_DOWNLOAD=true
    fi
  fi

  log "ENABLE_WEBAPP_PROD_DOWNLOAD=${ENABLE_WEBAPP_PROD_DOWNLOAD}"
}

_run_customize_options() {
  _detect_network
  if [[ -n "${ANSWER_FILE}" ]]; then
    log "Using the answers from ${ANSWER_FILE}"
    load_answer_file "${ANSWER_FILE}"
  else
    _interview_run
  fi
  _complete_answers
  local problems
  if ! problems=$(validate_answers); then
    exit_on_error "The answers cannot be installed:
${problems}"
  fi
  if [[ -z "${ANSWER_FILE}" ]]; then
    write_answer_file "${INSTALLATION_ANSWER_FILE}" \
      || exit_on_error "Failed to save the answers to ${INSTALLATION_ANSWER_FILE}."
    log "Answers saved to ${INSTALLATION_ANSWER_FILE}"
  fi
  log_answers
  if [[ "$ENABLE_WEBAPP" == "true" ]]; then
    _configure_webapp_bundle_download
  fi
}

customize_options() {
  run_with_log_frame _run_customize_options "Customize Options"
}
