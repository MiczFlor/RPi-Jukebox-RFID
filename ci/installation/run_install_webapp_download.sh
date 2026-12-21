#!/usr/bin/env bash

# Install Phoniebox and test it
# Used e.g. for tests on Docker

# Objective:
# Test for the Web App (download) and dependent features path.

SOURCE="${BASH_SOURCE[0]}"
SCRIPT_DIR="$(dirname "$SOURCE")"
LOCAL_INSTALL_SCRIPT_PATH="${INSTALL_SCRIPT_PATH:-${SCRIPT_DIR}/../../installation}"
LOCAL_INSTALL_SCRIPT_PATH="${LOCAL_INSTALL_SCRIPT_PATH%/}"

export ENABLE_WEBAPP_PROD_DOWNLOAD=true

ANSWER_FILE="$(mktemp)"
trap 'rm -f "${ANSWER_FILE}"' EXIT
cat > "${ANSWER_FILE}" <<'EOF'
ENABLE_STATIC_IP=false
ENABLE_AUTOHOTSPOT=false
DISABLE_BLUETOOTH=false
DISABLE_ONBOARD_AUDIO=false
SETUP_SPOTIFY=false
ENABLE_RFID_READER=false
ENABLE_SAMBA=false
ENABLE_WEBAPP=true
ENABLE_KIOSK_MODE=true
EOF

"${LOCAL_INSTALL_SCRIPT_PATH}/install-jukebox.sh" --config "${ANSWER_FILE}"
