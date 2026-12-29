#!/usr/bin/env bash

install() {
  clear_c
  customize_options
  clear_c
  show_install_start_message
  show_slow_hardware_message
  prepare_dependencies
  set_raspi_config
  setup_onoff_shim
  init_git_repo_from_tardir
  setup_jukebox_core
  setup_mpd
  setup_spotify
  setup_samba
  setup_jukebox_webapp
  setup_kiosk_mode
  optimize_boot_time
  setup_autohotspot
  setup_postinstall
  # The reader setup can ask for pins or ports, so it runs after the unattended part
  setup_rfid_reader
  cleanup
}
