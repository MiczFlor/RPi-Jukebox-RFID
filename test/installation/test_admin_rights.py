import os
import time
from pathlib import Path

import pytest


INSTALLATION = Path(__file__).parents[2] / 'installation'
ADMIN_RIGHTS = INSTALLATION / 'includes' / '09_admin_rights.sh'
PROGRESS = INSTALLATION / 'includes' / '08_progress.sh'

# Rights are cached while the file "cached" exists. "-v" asks for the password,
# which is correct with FAKE_SUDO_PASSWORD_OK=true.
FAKE_SUDO = r'''#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FAKE_SUDO_DIR/calls"
if [[ "$1" == "-n" ]]; then
    [[ -e "$FAKE_SUDO_DIR/cached" ]]
    exit
fi
if [[ "$1" == "-v" ]]; then
    if [[ "${FAKE_SUDO_PASSWORD_OK:-false}" == "true" ]]; then
        touch "$FAKE_SUDO_DIR/cached"
        exit 0
    fi
    exit 1
fi
exit 2
'''

START = r'''
CURRENT_USER=pi
ADMIN_RIGHTS_REFRESH=0.1
_progress_has_terminal() { ${TEST_TERMINAL:-true}; }
admin_rights_start
echo "KEEPER $ADMIN_RIGHTS_KEEPER_PID"
sleep "${TEST_WAIT:-0}"
'''


@pytest.fixture
def fake_sudo(tmp_path):
    directory = tmp_path / 'fake-sudo'
    directory.mkdir()
    script = directory / 'sudo'
    script.write_text(FAKE_SUDO)
    script.chmod(0o755)
    return directory


def start(run_installer, fake_sudo, cached=False, password_ok=False, terminal=True, wait=0):
    if cached:
        (fake_sudo / 'cached').touch()
    result = run_installer(
        START,
        sources=[PROGRESS, ADMIN_RIGHTS],
        env={
            'FAKE_SUDO_DIR': str(fake_sudo),
            'FAKE_SUDO_PASSWORD_OK': 'true' if password_ok else 'false',
            'TEST_TERMINAL': 'true' if terminal else 'false',
            'TEST_WAIT': str(wait),
        },
        path_prefix=str(fake_sudo),
    )
    calls = (fake_sudo / 'calls').read_text().splitlines() if (fake_sudo / 'calls').exists() else []
    return result, calls


def keeper_pid(result):
    lines = [line for line in result.stdout.splitlines() if line.startswith('KEEPER ')]
    assert lines, result.stdout + result.stderr
    return int(lines[0].split()[1])


def process_ends(pid, seconds=3):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def test_no_password_prompt_when_rights_are_available(run_installer, fake_sudo):
    result, calls = start(run_installer, fake_sudo, cached=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert not any(call.startswith('-v') for call in calls)
    assert 'administrator rights' not in result.stdout


def test_password_is_asked_once_and_kept_alive(run_installer, fake_sudo):
    result, calls = start(run_installer, fake_sudo, password_ok=True, wait=0.5)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "Enter the password of 'pi' once" in result.stdout
    assert [call for call in calls if call.startswith('-v')] == ['-v -p Password: ']
    assert calls.count('-n -v') >= 2
    assert process_ends(keeper_pid(result))


def test_wrong_password_stops_before_installing(run_installer, fake_sudo):
    result, calls = start(run_installer, fake_sudo, password_ok=False)

    assert result.returncode == 1
    assert 'ERROR: Without administrator rights' in result.stdout
    assert 'KEEPER' not in result.stdout


def test_no_terminal_for_the_password_stops_with_a_clear_error(run_installer, fake_sudo):
    result, calls = start(run_installer, fake_sudo, terminal=False)

    assert result.returncode == 1
    assert 'there is no terminal to enter it' in result.stdout
    assert not any(call.startswith('-v') for call in calls)


def test_keeper_ends_with_the_installer(run_installer, fake_sudo):
    result, calls = start(run_installer, fake_sudo, cached=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert process_ends(keeper_pid(result))


def test_keeper_ends_when_the_rights_expire(run_installer, fake_sudo):
    code = START + (
        'sleep 0.3\n'
        'kill -0 "$ADMIN_RIGHTS_KEEPER_PID" && echo RUNNING\n'
        'rm -f "$FAKE_SUDO_DIR/cached"\n'
        'sleep 0.5\n'
        'kill -0 "$ADMIN_RIGHTS_KEEPER_PID" && echo ALIVE || echo ENDED\n'
    )
    (fake_sudo / 'cached').touch()

    result = run_installer(
        code,
        sources=[PROGRESS, ADMIN_RIGHTS],
        env={'FAKE_SUDO_DIR': str(fake_sudo)},
        path_prefix=str(fake_sudo),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert 'RUNNING' in result.stdout
    assert 'ENDED' in result.stdout
