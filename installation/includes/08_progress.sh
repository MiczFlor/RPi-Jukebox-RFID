#!/usr/bin/env bash

# Progress view of the installation: a whiptail gauge on the console (fd 3)
# with one row per step. The installer only updates a state file and a
# renderer in the background draws a new frame every second, so the clock
# also ticks while a long step runs. While the view is open, the console
# output of the installer becomes the line under the current step.
# Without a terminal, every step is announced with a plain "[n/N] label" line.

PROGRESS_MODE="off"
PROGRESS_LABELS=()
PROGRESS_WEIGHTS=()
PROGRESS_DURATIONS=()
PROGRESS_CURRENT=-1
PROGRESS_START=0
PROGRESS_STEP_START=0
PROGRESS_DETAIL=""
PROGRESS_TEXT_LINES=0
PROGRESS_TEXT_WIDTH=0
PROGRESS_TICK=1
PROGRESS_STATE_DIR=""
PROGRESS_GAUGE_FD=""
PROGRESS_CONSOLE_FD=""
PROGRESS_GAUGE_PID=""
PROGRESS_RENDERER_PID=""
PROGRESS_SINK_PID=""
# Sent through the console when a step starts, so its line starts empty
PROGRESS_STEP_MARK=$'\x1e'

_progress_has_terminal() {
  [[ -t 3 ]]
}

_progress_now() {
  date +%s
}

# Stores the duration $2 (seconds) as m:ss in the variable named $1
_progress_clock() {
  printf -v "$1" '%d:%02d' $(( $2 / 60 )) $(( $2 % 60 ))
}

# Appends a line, shortened to the dialog width and without trailing spaces,
# to the array named $1
_progress_add() {
  local -n _progress_lines="$1"
  local line="$2"
  if (( ${#line} > PROGRESS_TEXT_WIDTH )); then
    line="${line:0:PROGRESS_TEXT_WIDTH-3}..."
  fi
  _progress_lines+=("${line%"${line##*[! ]}"}")
}

# Appends a step row: mark (2 columns), label and time
_progress_add_row() {
  local label_width=$(( PROGRESS_TEXT_WIDTH - 12 )) row
  printf -v row '  %s %-*s%7s' "$2" "$label_width" "${3:0:label_width}" "$4"
  _progress_add "$1" "$row"
}

# Percentage of the installation, from the weights of the finished steps and
# the elapsed part of the current one (at most 95 % of its weight)
_progress_percent() {
  local now="$1" count=${#PROGRESS_WEIGHTS[@]} total=0 finished=0 i weight part
  if (( PROGRESS_CURRENT >= count )); then
    echo 100
    return
  fi
  for i in "${!PROGRESS_WEIGHTS[@]}"; do
    (( total += PROGRESS_WEIGHTS[i] ))
    if (( i < PROGRESS_CURRENT )); then
      (( finished += PROGRESS_WEIGHTS[i] ))
    fi
  done
  if (( total == 0 || PROGRESS_CURRENT < 0 )); then
    echo 0
    return
  fi
  weight=${PROGRESS_WEIGHTS[PROGRESS_CURRENT]}
  part=$(( (now - PROGRESS_STEP_START) * 100 ))
  (( part > 95 * weight )) && part=$(( 95 * weight ))
  echo $(( (finished * 100 + part) / total ))
}

# Prints one gauge update for the time $1 (seconds):
# XXX, the percentage, the text and XXX again
_progress_frame() {
  local now="$1" count=${#PROGRESS_LABELS[@]} current=$PROGRESS_CURRENT
  local mark_done="✓ " mark_current="▸ " more="…"
  if [[ "$UI_MARK_OK" == "ok" ]]; then
    mark_done="ok" mark_current="> " more="..."
  fi

  local lines=() capacity=$(( PROGRESS_TEXT_LINES - 3 )) first=0 last=$count hidden=0 finished=$current
  (( finished < 0 )) && finished=0
  (( finished > count )) && finished=$count
  # Too many rows: the finished steps share one row, then the last ones are cut
  if (( count > capacity && finished > 0 )); then
    local steps="steps"
    (( finished == 1 )) && steps="step"
    _progress_add lines "  ${mark_done} ${finished} ${steps} done"
    first=$finished
  fi
  if (( count - first > capacity - ${#lines[@]} )); then
    hidden=$(( count - first - (capacity - ${#lines[@]}) + 1 ))
    last=$(( count - hidden ))
  fi

  local i clock detail_shown=false
  for (( i = first; i < last; i++ )); do
    if (( i < current )); then
      clock=""
      [[ -n "${PROGRESS_DURATIONS[i]:-}" ]] && _progress_clock clock "${PROGRESS_DURATIONS[i]}"
      _progress_add_row lines "$mark_done" "${PROGRESS_LABELS[i]}" "$clock"
    elif (( i == current )); then
      _progress_clock clock $(( now - PROGRESS_STEP_START ))
      _progress_add_row lines "$mark_current" "${PROGRESS_LABELS[i]}" "$clock"
      _progress_add lines "       ${PROGRESS_DETAIL}"
      detail_shown=true
    else
      _progress_add_row lines "  " "${PROGRESS_LABELS[i]}" ""
    fi
  done
  (( hidden > 0 )) && _progress_add lines "     ${more} ${hidden} more"
  # The line under the current step is always there, so the layout does not jump
  [[ "$detail_shown" == "true" ]] || lines+=("")

  local log="${INSTALLATION_LOGFILE}"
  # shellcheck disable=SC2088 # Shown to the user, not expanded
  [[ -n "${HOME_PATH}" && "$log" == "${HOME_PATH}/"* ]] && log="~/${log#"${HOME_PATH}/"}"
  _progress_clock clock $(( now - PROGRESS_START ))
  lines+=("")
  _progress_add lines "  ${clock} elapsed ${UI_SEPARATOR} Log: ${log}"

  printf 'XXX\n%d\n' "$(_progress_percent "$now")"
  printf '%s\n' "${lines[@]}"
  printf 'XXX\n'
}

_progress_save() {
  [[ "$PROGRESS_MODE" == "view" ]] || return 0
  declare -p PROGRESS_DURATIONS PROGRESS_CURRENT PROGRESS_STEP_START > "${PROGRESS_STATE_DIR}/state.new" \
    && mv -f "${PROGRESS_STATE_DIR}/state.new" "${PROGRESS_STATE_DIR}/state"
}

# Draws a frame every PROGRESS_TICK seconds while the installer ($1) runs
_progress_render() {
  local main_pid="$1" PROGRESS_DETAIL=""
  exec {PROGRESS_GAUGE_FD}>&-
  while kill -0 "$main_pid" 2>/dev/null; do
    # shellcheck source=/dev/null
    source "${PROGRESS_STATE_DIR}/state"
    IFS= read -r PROGRESS_DETAIL < "${PROGRESS_STATE_DIR}/detail" || PROGRESS_DETAIL=""
    _progress_frame "$(_progress_now)" || return
    # whiptail turns off Ctrl-C, but it should still stop the installation
    stty intr '^C' <&3 2> /dev/null
    sleep "$PROGRESS_TICK" > /dev/null 2>&1
  done
}

# Reads the console output while the view is open. The last line that is not
# empty becomes the line under the current step.
_progress_detail_sink() {
  local line pattern=$'\e''\[[0-9;?]*[A-Za-z]'
  exec {PROGRESS_GAUGE_FD}>&-
  while IFS= read -r line; do
    if [[ "$line" == "$PROGRESS_STEP_MARK" ]]; then
      line=""
    else
      while [[ "$line" =~ $pattern ]]; do
        line="${line/"${BASH_REMATCH[0]}"/}"
      done
      line="${line//[$'\e\r']/}"
      line="${line#"${line%%[![:space:]]*}"}"
      [[ -n "$line" ]] || continue
    fi
    printf '%s\n' "$line" > "${PROGRESS_STATE_DIR}/detail.new" \
      && mv -f "${PROGRESS_STATE_DIR}/detail.new" "${PROGRESS_STATE_DIR}/detail"
  done
}

# A password prompt of sudo could not be answered inside the view
_progress_sudo_without_password() {
  sudo -n true 2> /dev/null
}

_progress_view_possible() {
  [[ "${CI_RUNNING:-false}" != "true" ]] || return 1
  _progress_has_terminal || return 1
  command -v whiptail > /dev/null 2>&1 || return 1
  _progress_sudo_without_password || return 1
  ui_prepare
}

_progress_open() {
  PROGRESS_STATE_DIR=$(mktemp -d -t progress-state.XXXXXX) || return 1
  : > "${PROGRESS_STATE_DIR}/detail"

  local text_lines=$(( ${#PROGRESS_LABELS[@]} + 3 )) placeholder=" " i
  (( text_lines > UI_MAX_HEIGHT - 5 )) && text_lines=$(( UI_MAX_HEIGHT - 5 ))
  PROGRESS_TEXT_LINES=$text_lines
  PROGRESS_TEXT_WIDTH=$(( UI_WIDTH - 4 ))
  # The gauge text is only as high as the text it starts with
  for (( i = 1; i < text_lines; i++ )); do
    placeholder+=$'\n '
  done

  PROGRESS_MODE="view"
  _progress_save
  exec {PROGRESS_GAUGE_FD}> >(LC_ALL="$UI_LOCALE" exec whiptail --title " Installing your Phoniebox " \
    --backtitle "Phoniebox future3  ${UI_SEPARATOR}  Installing" \
    --gauge "$placeholder" $(( text_lines + 5 )) "$UI_WIDTH" 0 >&3 2>&3)
  PROGRESS_GAUGE_PID=$!
  _progress_render "$$" 1>&"$PROGRESS_GAUGE_FD" &
  PROGRESS_RENDERER_PID=$!

  # The console output goes to the line under the current step
  exec {PROGRESS_CONSOLE_FD}>&3
  exec 3> >(_progress_detail_sink)
  PROGRESS_SINK_PID=$!

  trap 'progress_stop' EXIT
  trap 'progress_stop; exit 130' INT
  trap 'progress_stop; exit 143' TERM
}

# Arguments: label and weight of every step. The weight is the usual
# duration of the step in seconds.
progress_start() {
  PROGRESS_LABELS=()
  PROGRESS_WEIGHTS=()
  PROGRESS_DURATIONS=()
  while (( $# >= 2 )); do
    PROGRESS_LABELS+=("$1")
    PROGRESS_WEIGHTS+=("$2")
    shift 2
  done
  PROGRESS_CURRENT=-1
  PROGRESS_START=$(_progress_now)
  PROGRESS_STEP_START=$PROGRESS_START

  if ! { _progress_view_possible && _progress_open; }; then
    PROGRESS_MODE="plain"
  fi
  log "Installation progress: ${PROGRESS_MODE}"
}

# Starts the step with the given index (from 0)
progress_step() {
  local index="$1" now
  now=$(_progress_now)
  if (( PROGRESS_CURRENT >= 0 && PROGRESS_CURRENT < ${#PROGRESS_LABELS[@]} )); then
    PROGRESS_DURATIONS[PROGRESS_CURRENT]=$(( now - PROGRESS_STEP_START ))
  fi
  PROGRESS_CURRENT=$index
  PROGRESS_STEP_START=$now

  case "$PROGRESS_MODE" in
    view)
      printf '%s\n' "$PROGRESS_STEP_MARK" >&3
      _progress_save
      ;;
    plain)
      print_lc "[$(( index + 1 ))/${#PROGRESS_LABELS[@]}] ${PROGRESS_LABELS[index]}"
      ;;
  esac
}

# Closes the view and gives the console back. With "finished", the view
# first shows every step as finished. Safe to call more than once.
progress_stop() {
  if [[ "$PROGRESS_MODE" != "view" ]]; then
    PROGRESS_MODE="off"
    return 0
  fi
  PROGRESS_MODE="off"
  trap - EXIT INT TERM

  kill "$PROGRESS_RENDERER_PID" "$PROGRESS_SINK_PID" 2> /dev/null
  wait "$PROGRESS_RENDERER_PID" 2> /dev/null
  exec 3>&"$PROGRESS_CONSOLE_FD" {PROGRESS_CONSOLE_FD}>&-

  if [[ "${1:-}" == "finished" ]]; then
    local now
    now=$(_progress_now)
    if (( PROGRESS_CURRENT >= 0 && PROGRESS_CURRENT < ${#PROGRESS_LABELS[@]} )); then
      PROGRESS_DURATIONS[PROGRESS_CURRENT]=$(( now - PROGRESS_STEP_START ))
    fi
    PROGRESS_CURRENT=${#PROGRESS_LABELS[@]}
    PROGRESS_DETAIL=""
    _progress_frame "$now" 1>&"$PROGRESS_GAUGE_FD" 2> /dev/null
    sleep 1
  fi
  exec {PROGRESS_GAUGE_FD}>&-

  # whiptail ends when its input ends
  local i
  for (( i = 0; i < 20; i++ )); do
    kill -0 "$PROGRESS_GAUGE_PID" 2> /dev/null || break
    sleep 0.1
  done
  kill "$PROGRESS_GAUGE_PID" 2> /dev/null
  stty sane <&3 2> /dev/null
  tput cnorm >&3 2> /dev/null
  clear >&3 2> /dev/null
  rm -rf -- "${PROGRESS_STATE_DIR}"
}
