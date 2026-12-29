#!/usr/bin/env bash

ENABLE_STATIC_IP=false
ENABLE_AUTOHOTSPOT=false
AUTOHOTSPOT_PROFILE="Phoniebox_Hotspot"
# Empty values are filled in for this Phoniebox: the SSID gets the host name
# and every installation generates its own password
AUTOHOTSPOT_SSID=""
AUTOHOTSPOT_PASSWORD=""
AUTOHOTSPOT_IP="10.0.0.1"
AUTOHOTSPOT_COUNTRYCODE=""
DISABLE_BLUETOOTH=false
DISABLE_BOOT_SCREEN=true
DISABLE_BOOT_LOGS_PRINT=true
SETUP_MPD=true
ENABLE_MPD_OVERWRITE_INSTALL=true
SETUP_SPOTIFY=${SETUP_SPOTIFY:-"false"}
SPOTIFY_CLIENT_ID=${SPOTIFY_CLIENT_ID:-""}
SPOTIFY_DEFAULT_REDIRECT_URI="http://127.0.0.1:3000/api/v1/spotify/oauth/callback"
SPOTIFY_REDIRECT_URI=${SPOTIFY_REDIRECT_URI:-"$SPOTIFY_DEFAULT_REDIRECT_URI"}
SPOTIFY_DEVICE_NAME=${SPOTIFY_DEVICE_NAME:-"Phoniebox"}
# The Soloist API key is entered in the interview or read from this file.
# It is never written to the answer file or the installation log.
SPOTIFY_SOLOIST_API_KEY=""
SPOTIFY_SOLOIST_API_KEY_FILE=${SPOTIFY_SOLOIST_API_KEY_FILE:-""}
UPDATE_RASPI_OS=${UPDATE_RASPI_OS:-"false"}
ENABLE_RFID_READER=true
# Reader module preselected for the RFID reader setup, e.g. rc522_spi
RFID_READER_MODULE=""
ENABLE_SAMBA=false
ENABLE_WEBAPP=true
ENABLE_KIOSK_MODE=false
DISABLE_ONBOARD_AUDIO=false
# Device tree overlay of a HiFiBerry sound card, e.g. hifiberry-dacplus
HIFIBERRY_BOARD=""
# Pimoroni OnOff SHIM: GPIO 17 shuts down, GPIO 4 cuts the power afterwards
ENABLE_ONOFF_SHIM=false
# HTTPS works without repository credentials. Developers can explicitly opt in
# to SSH; a failed SSH fetch still falls back to HTTPS.
GIT_USE_SSH=${GIT_USE_SSH:-"false"}

# Valid values
# - release-only: download an exact-commit release bundle
# - true: download an exact-commit development or release bundle
# - false: unsupported legacy setting; installation will fail
ENABLE_WEBAPP_PROD_DOWNLOAD=${ENABLE_WEBAPP_PROD_DOWNLOAD:-"release-only"}
