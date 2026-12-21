#!/usr/bin/env bash

# Install Phoniebox and test it
# Used e.g. for tests on Docker

# Objective:
# Test for disabling features (suggestions for faststartup). Skips installing all additionals.

SOURCE="${BASH_SOURCE[0]}"
SCRIPT_DIR="$(dirname "$SOURCE")"
LOCAL_INSTALL_SCRIPT_PATH="${INSTALL_SCRIPT_PATH:-${SCRIPT_DIR}/../../installation}"
LOCAL_INSTALL_SCRIPT_PATH="${LOCAL_INSTALL_SCRIPT_PATH%/}"

ANSWER_FILE="$(mktemp)"
trap 'rm -f "${ANSWER_FILE}"' EXIT
cat > "${ANSWER_FILE}" <<'EOF'
ENABLE_STATIC_IP=true
ENABLE_AUTOHOTSPOT=false
DISABLE_BLUETOOTH=true
DISABLE_ONBOARD_AUDIO=true
SETUP_SPOTIFY=false
ENABLE_RFID_READER=false
ENABLE_SAMBA=false
ENABLE_WEBAPP=false
ENABLE_KIOSK_MODE=false
EOF

"${LOCAL_INSTALL_SCRIPT_PATH}/install-jukebox.sh" --config "${ANSWER_FILE}"
