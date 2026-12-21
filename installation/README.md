# Jukebox Installation Routines

## Logging - Bash Script output rules

```bash
run_and_print_lc "Run a command and log its output to both console and logfile"
print_lc         "This message will be logged to both console and logfile"
print_c          "This message will only be logged to the console"
log              "This message will only be logged to the logfile"
clear_c          "Clears the console screen"
```

[Learn more about bash script outputs](https://stackoverflow.com/questions/18460186/writing-outputs-to-log-file-and-console)

## Installation questions

The installer asks its questions in whiptail dialogs before anything is installed.

* `routines/customize_options.sh` holds the questions and the summary.
* `includes/07_dialogs.sh` draws the dialogs on the console (fd 3), so they never reach the log.
* `includes/06_answer_file.sh` lists every setting an answer file may contain and validates the answers.
  A new setting must be added there to be saved and loaded.

`install-jukebox.sh --config FILE` skips the questions and installs with the answers in `FILE`.
The CI installation tests in `ci/installation` use this.

## Installation

[Install Phoniebox software](../documentation/builders/installation.md#install-phoniebox-software)
