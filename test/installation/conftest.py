import os
import stat
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[2]
INSTALLATION = ROOT / 'installation'

# Sourced in this order, like install-jukebox.sh does
INSTALLER_SOURCES = [
    INSTALLATION / 'includes' / '01_default_config.sh',
    INSTALLATION / 'includes' / '02_helpers.sh',
    INSTALLATION / 'includes' / '03_welcome.sh',
    INSTALLATION / 'includes' / '06_answer_file.sh',
    INSTALLATION / 'includes' / '07_dialogs.sh',
    INSTALLATION / 'includes' / '08_progress.sh',
    INSTALLATION / 'includes' / '09_admin_rights.sh',
    INSTALLATION / 'routines' / 'customize_options.sh',
]

# Output helpers of install-jukebox.sh. Dialogs draw on fd 3.
INSTALLER_PRELUDE = r'''
exec 3>/dev/null
for source_file in "$@"; do
    source "$source_file"
done
log() { :; }
print_c() { printf '%s\n' "$1"; }
print_lc() { printf '%s\n' "$1"; }
clear_c() { :; }
exit_on_error() { printf 'ERROR: %s\n' "$1"; exit 1; }
hostname() { printf '%s\n' test-box; }
get_architecture() { printf '%s\n' "${TEST_ARCHITECTURE:-arm64}"; }
is_debian_version_at_least() { printf '%s\n' "${TEST_DEBIAN_13:-true}"; }
'''

FAKE_WHIPTAIL = r'''#!/usr/bin/env bash
# A gauge records what it reads. Other dialogs play back one
# "exit_code|selection" line of $FAKE_WHIPTAIL_ANSWERS per call.
if [[ " $* " == *" --gauge "* ]]; then
    {
        printf 'CALL'
        printf '\x1f%s' "$@"
        printf '\x1e'
    } >> "${FAKE_WHIPTAIL_LOG}"
    echo "$$" >> "${FAKE_WHIPTAIL_LOG}.gauge-pids"
    cat >> "${FAKE_WHIPTAIL_LOG}.gauge"
    exit 0
fi
count_file="${FAKE_WHIPTAIL_ANSWERS}.count"
count=$(cat "$count_file" 2>/dev/null || echo 0)
count=$(( count + 1 ))
echo "$count" > "$count_file"
{
    printf 'CALL'
    printf '\x1f%s' "$@"
    printf '\x1e'
} >> "${FAKE_WHIPTAIL_LOG}"
answer=$(sed -n "${count}p" "${FAKE_WHIPTAIL_ANSWERS}")
if [[ -z "$answer" ]]; then
    printf 'EXHAUSTED\x1e' >> "${FAKE_WHIPTAIL_LOG}"
    kill -TERM "${FAKE_WHIPTAIL_MAIN_PID}"
    exit 99
fi
printf '%b' "${answer#*|}" >&2
exit "${answer%%|*}"
'''


class Dialogs:
    """A fake whiptail that answers the interview from a script"""

    def __init__(self, directory: Path):
        self.directory = directory
        self.answers = directory / 'answers'
        self.log = directory / 'whiptail.log'
        binary = directory / 'bin' / 'whiptail'
        binary.parent.mkdir()
        binary.write_text(FAKE_WHIPTAIL)
        binary.chmod(binary.stat().st_mode | stat.S_IXUSR)
        self.bin = binary.parent

    def script(self, *answers):
        """Each answer is (exit_code, selection). 0 means OK/Yes, 1 means Back/No."""
        self.answers.write_text(''.join(f'{code}|{value}\n' for code, value in answers))

    def calls(self):
        if not self.log.exists():
            return []
        return [
            call.split('\x1f')[1:]
            for call in self.log.read_text().split('\x1e')
            if call.startswith('CALL')
        ]

    def env(self):
        return {
            'FAKE_WHIPTAIL_ANSWERS': str(self.answers),
            'FAKE_WHIPTAIL_LOG': str(self.log),
        }

    def gauge_frames(self):
        """(percent, lines) of every update a gauge received"""
        gauge = Path(f'{self.log}.gauge')
        if not gauge.exists():
            return []
        frames = []
        lines = gauge.read_text().split('\n')
        while 'XXX' in lines:
            start = lines.index('XXX')
            end = lines.index('XXX', start + 1)
            frames.append((int(lines[start + 1]), lines[start + 2:end]))
            lines = lines[end + 1:]
        return frames

    def gauge_running(self):
        pids = Path(f'{self.log}.gauge-pids')
        for pid in pids.read_text().split() if pids.exists() else []:
            try:
                state = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[0]
            except (FileNotFoundError, ProcessLookupError):
                continue
            if state != 'Z':
                return True
        return False

    def exhausted(self):
        return self.log.exists() and 'EXHAUSTED' in self.log.read_text()


@pytest.fixture
def dialogs(tmp_path):
    return Dialogs(tmp_path)


@pytest.fixture
def run_installer(tmp_path):
    """Runs bash code with the installer functions loaded"""

    def run(code, env=None, sources=None, extra_sources=(), path_prefix=None, **kwargs):
        script = INSTALLER_PRELUDE + 'export FAKE_WHIPTAIL_MAIN_PID=$$\n' + code
        environment = {
            key: value for key, value in os.environ.items()
            if not key.startswith(('SPOTIFY_', 'SETUP_SPOTIFY', 'UPDATE_RASPI_OS'))
        }
        environment.update({
            'HOME_PATH': str(tmp_path),
            'INSTALLATION_PATH': str(tmp_path / 'RPi-Jukebox-RFID'),
            'GIT_REPO_NAME': 'RPi-Jukebox-RFID',
            'MPD_CONF_PATH': str(tmp_path / 'no-mpd.conf'),
            'SYSTEMD_USR_PATH': str(tmp_path / 'no-systemd'),
        })
        if path_prefix is not None:
            environment['PATH'] = f'{path_prefix}{os.pathsep}{environment["PATH"]}'
        environment.update(env or {})
        files = [str(path) for path in (sources or INSTALLER_SOURCES)]
        files += [str(path) for path in extra_sources]
        return subprocess.run(
            ['bash', '-c', script, 'installer-test', *files],
            capture_output=True,
            text=True,
            env=environment,
            timeout=30,
            **kwargs,
        )

    return run
