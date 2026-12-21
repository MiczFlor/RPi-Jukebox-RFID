#!/usr/bin/env bash

_rfid_reader_command() {
    local command="${INSTALLATION_PATH}/installation/components/setup_rfid_reader.sh"
    if [[ -n "${RFID_READER_MODULE}" ]]; then
        command="${command} --reader ${RFID_READER_MODULE}"
    fi
    echo "$command"
}

_run_setup_rfid_reader() {
    local script="${INSTALLATION_PATH}"/installation/components/setup_rfid_reader.sh
    local args=(--deps auto)
    if [[ -n "${RFID_READER_MODULE}" ]]; then
        args+=(--reader "${RFID_READER_MODULE}")
    fi
    sudo chmod +x "$script"
    print_c "
The RFID reader needs a few details. Enter keeps the default values,
which match the wiring in the Phoniebox documentation.
"
    run_and_print_lc "$script" "${args[@]}"
}

_rfid_reader_finish_message() {
    local message
    message="To set up the RFID reader, run these commands after the reboot:
systemctl --user stop jukebox-daemon
$(_rfid_reader_command)
systemctl --user start jukebox-daemon"
    FIN_MESSAGE="${FIN_MESSAGE:+$FIN_MESSAGE\n}${message}"
}

setup_rfid_reader() {
    if [ "$ENABLE_RFID_READER" != true ] ; then
        return
    fi
    # Installations from an answer file ask no questions
    if [[ -n "${ANSWER_FILE}" ]]; then
        _rfid_reader_finish_message
        return
    fi
    run_with_log_frame _run_setup_rfid_reader "Install RFID Reader"
}
