#!/usr/bin/env bash

# Answer files hold the installation choices as KEY=value lines.
# The interview writes one for every installation and
# 'install-jukebox.sh --config FILE' installs from one without asking.
# Values are read as plain text. Nothing in the file is executed.

ANSWER_BOOLEAN_KEYS=(
  DISABLE_BLUETOOTH
  DISABLE_BOOT_LOGS_PRINT
  DISABLE_BOOT_SCREEN
  DISABLE_ONBOARD_AUDIO
  ENABLE_AUTOHOTSPOT
  ENABLE_KIOSK_MODE
  ENABLE_MPD_OVERWRITE_INSTALL
  ENABLE_ONOFF_SHIM
  ENABLE_RFID_READER
  ENABLE_SAMBA
  ENABLE_STATIC_IP
  ENABLE_WEBAPP
  SETUP_SPOTIFY
  UPDATE_RASPI_OS
)

ANSWER_TEXT_KEYS=(
  AUTOHOTSPOT_COUNTRYCODE
  AUTOHOTSPOT_PASSWORD
  AUTOHOTSPOT_SSID
  HIFIBERRY_BOARD
  RFID_READER_MODULE
  SPOTIFY_CLIENT_ID
  SPOTIFY_DEVICE_NAME
  SPOTIFY_REDIRECT_URI
  SPOTIFY_SOLOIST_API_KEY_FILE
)

# Choices as "value label" pairs, shared by the interview and the validation
HIFIBERRY_CHOICES=(
  hifiberry-dac           "HiFiBerry DAC (MiniAmp, PCM5102A boards)"
  hifiberry-dacplus       "HiFiBerry DAC+ Standard / Pro / Amp2"
  hifiberry-dacplushd     "HiFiBerry DAC2 HD"
  hifiberry-dacplusadc    "HiFiBerry DAC+ ADC"
  hifiberry-dacplusadcpro "HiFiBerry DAC+ ADC Pro"
  hifiberry-digi          "HiFiBerry Digi+"
  hifiberry-digi-pro      "HiFiBerry Digi+ Pro"
  hifiberry-amp           "HiFiBerry Amp+ (not Amp2)"
  hifiberry-amp3          "HiFiBerry Amp3"
)

RFID_READER_CHOICES=(
  rc522_spi       "RC522 on the GPIO pins (SPI) - the most common one"
  generic_usb     "USB reader (works like a keyboard)"
  pn532_i2c_py532 "PN532 (I2C)"
  mfrc522_i2c     "MFRC522 (I2C)"
  rdm6300_serial  "RDM6300 (serial, 125 kHz cards)"
  generic_nfcpy   "NFC reader supported by nfcpy (USB)"
)

SPOTIFY_DEVICE_NAME_PATTERN="^[A-Za-z0-9._ '-]+\$"
SPOTIFY_CLIENT_ID_PATTERN='^[0-9a-fA-F]{32}$'

_answer_in_list() {
  local needle="$1" item
  shift
  for item in "$@"; do
    [[ "$item" == "$needle" ]] && return 0
  done
  return 1
}

# Values of a "value label value label ..." array
_choice_values() {
  local -n _choices="$1"
  local i
  for (( i = 0; i < ${#_choices[@]}; i += 2 )); do
    printf '%s\n' "${_choices[i]}"
  done
}

# Label of a value in a "value label value label ..." array
choice_label() {
  local -n _choices="$1"
  local i
  for (( i = 0; i < ${#_choices[@]}; i += 2 )); do
    if [[ "${_choices[i]}" == "$2" ]]; then
      printf '%s' "${_choices[i + 1]}"
      return
    fi
  done
  printf '%s' "$2"
}

is_valid_choice() {
  local choices
  mapfile -t choices < <(_choice_values "$1")
  _answer_in_list "$2" "${choices[@]}"
}

is_valid_hotspot_ssid() {
  (( ${#1} >= 1 && ${#1} <= 32 ))
}

is_valid_hotspot_password() {
  (( ${#1} >= 8 && ${#1} <= 63 ))
}

is_valid_country_code() {
  [[ "$1" =~ ^[A-Z]{2}$ ]]
}

is_valid_spotify_client_id() {
  [[ "$1" =~ $SPOTIFY_CLIENT_ID_PATTERN ]]
}

is_valid_spotify_device_name() {
  [[ "$1" =~ $SPOTIFY_DEVICE_NAME_PATTERN ]]
}

is_valid_soloist_api_key() {
  [[ -n "$1" && ! "$1" =~ [[:space:]] ]]
}

# Prints one line per problem and fails if the answers cannot be installed
validate_answers() {
  local key problems=()

  for key in "${ANSWER_BOOLEAN_KEYS[@]}"; do
    if [[ "${!key}" != "true" && "${!key}" != "false" ]]; then
      problems+=("${key} must be 'true' or 'false'.")
    fi
  done

  if [[ "$ENABLE_AUTOHOTSPOT" == "true" ]]; then
    if [[ -n "$AUTOHOTSPOT_SSID" ]] && ! is_valid_hotspot_ssid "$AUTOHOTSPOT_SSID"; then
      problems+=("AUTOHOTSPOT_SSID must have 1 to 32 characters.")
    fi
    if [[ -n "$AUTOHOTSPOT_PASSWORD" ]] && ! is_valid_hotspot_password "$AUTOHOTSPOT_PASSWORD"; then
      problems+=("AUTOHOTSPOT_PASSWORD must have 8 to 63 characters.")
    fi
    if [[ -n "$AUTOHOTSPOT_COUNTRYCODE" ]] && ! is_valid_country_code "$AUTOHOTSPOT_COUNTRYCODE"; then
      problems+=("AUTOHOTSPOT_COUNTRYCODE must be 2 capital letters, for example DE.")
    fi
    if [[ "$ENABLE_STATIC_IP" == "true" ]]; then
      problems+=("ENABLE_STATIC_IP cannot be combined with ENABLE_AUTOHOTSPOT.")
    fi
  fi

  if [[ -n "$HIFIBERRY_BOARD" ]] && ! is_valid_choice HIFIBERRY_CHOICES "$HIFIBERRY_BOARD"; then
    problems+=("HIFIBERRY_BOARD '${HIFIBERRY_BOARD}' is unknown. Use one of: $(_choice_values HIFIBERRY_CHOICES | paste -sd ' ' -).")
  fi
  if [[ -n "$RFID_READER_MODULE" ]] && ! is_valid_choice RFID_READER_CHOICES "$RFID_READER_MODULE"; then
    problems+=("RFID_READER_MODULE '${RFID_READER_MODULE}' is unknown. Use one of: $(_choice_values RFID_READER_CHOICES | paste -sd ' ' -).")
  fi

  if [[ "$ENABLE_KIOSK_MODE" == "true" && "$ENABLE_WEBAPP" != "true" ]]; then
    problems+=("ENABLE_KIOSK_MODE needs ENABLE_WEBAPP=true.")
  fi

  if [[ "$SETUP_SPOTIFY" == "true" ]]; then
    if [[ "$ENABLE_WEBAPP" != "true" ]]; then
      problems+=("SETUP_SPOTIFY needs ENABLE_WEBAPP=true.")
    fi
    if ! is_valid_spotify_client_id "$SPOTIFY_CLIENT_ID"; then
      problems+=("SPOTIFY_CLIENT_ID must be the 32 character Client ID of a Spotify developer app.")
    fi
    if [[ ! "$SPOTIFY_REDIRECT_URI" =~ ^https?://[^[:space:]]+$ ]]; then
      problems+=("SPOTIFY_REDIRECT_URI must be an http:// or https:// address.")
    fi
    if ! is_valid_spotify_device_name "$SPOTIFY_DEVICE_NAME"; then
      problems+=("SPOTIFY_DEVICE_NAME may only contain letters, digits, spaces and the characters ' . _ -")
    fi
    if [[ -n "$SPOTIFY_SOLOIST_API_KEY_FILE" && ! -r "$SPOTIFY_SOLOIST_API_KEY_FILE" ]]; then
      problems+=("SPOTIFY_SOLOIST_API_KEY_FILE '${SPOTIFY_SOLOIST_API_KEY_FILE}' cannot be read.")
    fi
  fi

  if (( ${#problems[@]} > 0 )); then
    printf '%s\n' "${problems[@]}"
    return 1
  fi
}

load_answer_file() {
  local file="$1" line key number=0 problems

  while IFS= read -r line || [[ -n "$line" ]]; do
    number=$((number + 1))
    line="${line%$'\r'}"
    [[ "$line" =~ ^[[:space:]]*(#.*)?$ ]] && continue
    if [[ ! "$line" =~ ^([A-Z][A-Z0-9_]*)=(.*)$ ]]; then
      exit_on_error "Answer file ${file}, line ${number}: expected KEY=value."
    fi
    key="${BASH_REMATCH[1]}"
    if ! _answer_in_list "$key" "${ANSWER_BOOLEAN_KEYS[@]}" "${ANSWER_TEXT_KEYS[@]}"; then
      exit_on_error "Answer file ${file}, line ${number}: unknown setting '${key}'."
    fi
    printf -v "$key" '%s' "${BASH_REMATCH[2]}"
  done < "$file"

  if ! problems=$(validate_answers); then
    exit_on_error "Answer file ${file} cannot be installed:
${problems}"
  fi
}

_answer_line() {
  if [[ "$2" == *$'\n'* ]]; then
    echo "ERROR: ${1} contains a line break." >&2
    return 1
  fi
  printf '%s=%s\n' "$1" "$2"
}

# The file can contain the hotspot password, so only the owner may read it
write_answer_file() {
  local file="$1" key value
  (
    umask 077
    {
      echo "# Phoniebox installation answers, written $(date '+%Y-%m-%d %H:%M')"
      echo "# Install another Phoniebox the same way:"
      echo "#   install-jukebox.sh --config ${file}"
      echo "# The Soloist API key is never saved here. To install it without"
      echo "# questions, add SPOTIFY_SOLOIST_API_KEY_FILE=/path/to/a/file/with/the/key"
      for key in "${ANSWER_BOOLEAN_KEYS[@]}" "${ANSWER_TEXT_KEYS[@]}"; do
        [[ "$key" == "SPOTIFY_SOLOIST_API_KEY_FILE" && -z "${!key}" ]] && continue
        value="${!key}"
        # Another Phoniebox names its hotspot after its own host name
        [[ "$key" == "AUTOHOTSPOT_SSID" && "$value" == "$(_default_hotspot_ssid)" ]] && value=""
        _answer_line "$key" "$value" || exit 1
      done
    } > "$file"
  )
}

# Logs the answers without secrets
log_answers() {
  local key
  for key in "${ANSWER_BOOLEAN_KEYS[@]}" "${ANSWER_TEXT_KEYS[@]}"; do
    if [[ "$key" == "AUTOHOTSPOT_PASSWORD" ]]; then
      log "${key}=(hidden)"
    else
      log "${key}=${!key}"
    fi
  done
  if [[ -n "$SPOTIFY_SOLOIST_API_KEY" ]]; then
    log "SPOTIFY_SOLOIST_API_KEY=(entered, hidden)"
  fi
}
