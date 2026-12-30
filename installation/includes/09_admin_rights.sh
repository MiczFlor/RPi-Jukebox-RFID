#!/usr/bin/env bash

# Most steps need administrator rights. When sudo asks for a password, the
# installer asks for it once before the unattended part and keeps the rights
# fresh until it ends. So no step stops at a password prompt, and the
# progress view can open.

ADMIN_RIGHTS_REFRESH=60
ADMIN_RIGHTS_KEEPER_PID=""

_admin_rights_available() {
  sudo -n true 2> /dev/null
}

# Refreshes the rights while the installer ($1) runs. Ends when they are gone.
_admin_rights_keep_fresh() {
  local main_pid="$1"
  while kill -0 "$main_pid" 2> /dev/null; do
    sudo -n -v 2> /dev/null || return 0
    sleep "$ADMIN_RIGHTS_REFRESH"
  done
}

admin_rights_start() {
  if ! _admin_rights_available; then
    if ! _progress_has_terminal; then
      exit_on_error "The installation needs administrator rights, but sudo asks for a password and there is no terminal to enter it."
    fi
    print_c "The installation needs administrator rights.
Enter the password of '${CURRENT_USER}' once. The installation then runs on its own.
"
    sudo -v -p "Password: " \
      || exit_on_error "Without administrator rights the Phoniebox cannot be installed."
  fi
  # Nothing may keep the console or the log open after the installer ends
  _admin_rights_keep_fresh "$$" > /dev/null 2>&1 3>&- &
  ADMIN_RIGHTS_KEEPER_PID=$!
}
