#!/usr/bin/env bash

# Dialogs for the interview, drawn with whiptail (part of Raspberry Pi OS).
# The dialogs use the console (fd 3). The installation log never sees them.

UI_BACKTITLE="Phoniebox future3"
UI_RESULT=""
UI_LOCALE="C"
UI_MARK_OK="ok"
UI_MARK_WARN="!!"
UI_SEPARATOR="|"
UI_MAX_HEIGHT=20
UI_WIDTH=70
UI_PREPARE_ERROR=""

# Prints "lines columns"
_ui_terminal_size() {
  stty size 2>/dev/null </dev/tty
}

# Fails with UI_PREPARE_ERROR if the dialogs cannot be shown
ui_prepare() {
  if ! command -v whiptail >/dev/null 2>&1; then
    print_lc "Installing whiptail for the installer dialogs ..."
    if ! { sudo apt-get -qq -y update && sudo apt-get -qq -y install whiptail; }; then
      UI_PREPARE_ERROR="Failed to install whiptail for the installer dialogs. Check the internet connection and start the installation again."
      return 1
    fi
  fi

  local size lines cols
  size=$(_ui_terminal_size) || size="24 80"
  lines=${size% *}
  cols=${size#* }
  if (( lines < 20 || cols < 64 )); then
    UI_PREPARE_ERROR="The terminal is too small (${cols}x${lines}). Enlarge it to at least 64x20 and start the installation again."
    return 1
  fi
  UI_MAX_HEIGHT=$(( lines - 4 > 24 ? 24 : lines - 4 ))
  UI_WIDTH=$(( cols - 6 > 76 ? 76 : cols - 6 ))

  case "${TERMINAL_LOCALE:-}" in
    *[Uu][Tt][Ff]-8*|*[Uu][Tt][Ff]8*)
      UI_LOCALE="C.UTF-8"
      UI_MARK_OK="✓"
      UI_MARK_WARN="!"
      UI_SEPARATOR="·"
      ;;
  esac

  # PHONIEBOX_THEME=classic keeps the colours of raspi-config
  if [[ "${PHONIEBOX_THEME:-phoniebox}" != "classic" ]]; then
    export NEWT_COLORS='
      root=lightgray,black
      roottext=lightgray,black
      helpline=lightgray,black
      border=black,lightgray
      window=black,lightgray
      shadow=black,gray
      title=blue,lightgray
      textbox=black,lightgray
      acttextbox=black,lightgray
      label=black,lightgray
      listbox=black,lightgray
      actlistbox=white,blue
      sellistbox=black,lightgray
      actsellistbox=white,blue
      checkbox=black,lightgray
      actcheckbox=white,blue
      entry=black,white
      disentry=gray,lightgray
      button=black,cyan
      actbutton=white,blue
      compactbutton=black,lightgray
      emptyscale=,gray
      fullscale=,blue
    '
  fi
}

_ui_text_lines() {
  printf '%s\n' "$1" | wc -l
}

_ui_box_height() {
  local height=$(( $1 + 7 ))
  (( height > UI_MAX_HEIGHT )) && height=$UI_MAX_HEIGHT
  echo "$height"
}

# Runs whiptail on the console and stores the selection in UI_RESULT
_ui() {
  UI_RESULT=$(LC_ALL="$UI_LOCALE" whiptail --title " Phoniebox Installer " \
    --backtitle "$UI_BACKTITLE" "$@" 2>&1 1>&3)
}

ui_msg() {
  local text="$1" button="${2:-OK}"
  _ui --ok-button "$button" --msgbox "$text" \
    "$(_ui_box_height "$(_ui_text_lines "$text")")" "$UI_WIDTH"
}

ui_yesno() {
  local text="$1" yes="${2:-Yes}" no="${3:-No}"
  _ui --yes-button "$yes" --no-button "$no" --yesno "$text" \
    "$(_ui_box_height "$(_ui_text_lines "$text")")" "$UI_WIDTH"
}

ui_input() {
  local text="$1" default="$2"
  _ui --ok-button "Next" --cancel-button "Back" --inputbox "$text" \
    "$(_ui_box_height "$(_ui_text_lines "$text")")" "$UI_WIDTH" "$default"
}

ui_password() {
  local text="$1"
  _ui --ok-button "Next" --cancel-button "Back" --passwordbox "$text" \
    "$(_ui_box_height "$(_ui_text_lines "$text")")" "$UI_WIDTH"
}

# Single choice from "value label" pairs. Enter picks the highlighted line.
ui_menu() {
  local text="$1" default="$2"
  shift 2
  local text_lines list_height=$(( $# / 2 ))
  text_lines=$(_ui_text_lines "$text")
  (( list_height > UI_MAX_HEIGHT - text_lines - 8 )) && list_height=$(( UI_MAX_HEIGHT - text_lines - 8 ))
  _ui --notags --ok-button "Next" --cancel-button "Back" --default-item "$default" \
    --menu "$text" "$(_ui_box_height $(( text_lines + list_height + 1 )))" "$UI_WIDTH" \
    "$list_height" "$@"
}

# Multiple choice from "value label ON|OFF" triples. Space toggles a line.
ui_checklist() {
  local text="$1"
  shift
  local text_lines count=$(( $# / 3 ))
  text_lines=$(_ui_text_lines "$text")
  _ui --notags --separate-output --ok-button "Next" --cancel-button "Back" \
    --checklist "$text" "$(_ui_box_height $(( text_lines + count - 1 )))" "$UI_WIDTH" \
    "$count" "$@"
}

ui_selected() {
  printf '%s\n' "$UI_RESULT" | grep -qx -- "$1"
}

ui_onoff() {
  if [[ "$1" == "true" ]]; then echo ON; else echo OFF; fi
}
