#!/usr/bin/env bash

finish() {
  local local_hostname
  local_hostname=$(hostname)
  print_lc "####################### FINISHED ########################

Installation complete!

${FIN_MESSAGE}

In order to start, you need to reboot your Raspberry Pi.
Your SSH connection will disconnect.

After the reboot, you can access the Web App in your browser at
http://${local_hostname}.local or http://${CURRENT_IP_ADDRESS}
Don't forget to upload files.
"
  # Console only, the password stays out of the installation log
  if [[ "$ENABLE_AUTOHOTSPOT" == true ]]; then
    print_c "Without a known Wi-Fi, the Phoniebox opens the hotspot
'${AUTOHOTSPOT_SSID}' with the password: ${AUTOHOTSPOT_PASSWORD}
"
  fi

  if [[ -n "${ANSWER_FILE}" ]]; then
    print_lc "Reboot to start the Phoniebox: sudo reboot"
    log "DONE: finish"
    exit
  fi

  print_c "Your answers are saved in ${INSTALLATION_ANSWER_FILE}.
To set up another Phoniebox the same way, copy the file to it and add
'--config INSTALL-${INSTALL_ID}.conf' to the installation command.
"
  print_c "Do you want to reboot now? [Y/n]"

  read -r response
  case "$response" in
    [nN][oO]|[nN])
      print_lc "Reboot aborted"
      log "DONE: finish"
      exit
      ;;
    *)
      print_lc "Rebooting ..."
      log "DONE: finish"
      sudo reboot
      ;;
  esac
}
