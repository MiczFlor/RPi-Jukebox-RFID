import stat
import subprocess
from pathlib import Path

import pytest


INSTALLATION = Path(__file__).parents[2] / 'installation'


CLIENT_ID = '0123456789abcdef0123456789abcdef'


def load(run_installer, tmp_path, content, print_keys=()):
    answers = tmp_path / 'answers.conf'
    answers.write_text(content)
    code = f'load_answer_file "{answers}"\n'
    for key in print_keys:
        code += f'printf "%s=%s\\n" {key} "${{{key}}}"\n'
    return run_installer(code, cwd=tmp_path)


def test_answer_file_sets_installer_options(run_installer, tmp_path):
    result = load(run_installer, tmp_path, '''# Phoniebox answers

ENABLE_SAMBA=true\r
ENABLE_WEBAPP=false
RFID_READER_MODULE=generic_usb
''', ['ENABLE_SAMBA', 'ENABLE_WEBAPP', 'RFID_READER_MODULE', 'ENABLE_RFID_READER'])

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        'ENABLE_SAMBA=true',
        'ENABLE_WEBAPP=false',
        'RFID_READER_MODULE=generic_usb',
        'ENABLE_RFID_READER=true',
    ]


def test_answer_file_values_are_never_executed(run_installer, tmp_path):
    result = load(run_installer, tmp_path, '''ENABLE_AUTOHOTSPOT=true
AUTOHOTSPOT_SSID=$(touch pwned)
AUTOHOTSPOT_PASSWORD=`touch pwned`; "quoted" #hash =equals
''', ['AUTOHOTSPOT_SSID', 'AUTOHOTSPOT_PASSWORD'])

    assert result.returncode == 0, result.stdout + result.stderr
    assert not (tmp_path / 'pwned').exists()
    assert result.stdout.splitlines() == [
        'AUTOHOTSPOT_SSID=$(touch pwned)',
        'AUTOHOTSPOT_PASSWORD=`touch pwned`; "quoted" #hash =equals',
    ]


def test_device_names_may_contain_an_apostrophe(run_installer, tmp_path):
    result = load(run_installer, tmp_path, f'''SETUP_SPOTIFY=true
SPOTIFY_CLIENT_ID={CLIENT_ID}
SPOTIFY_DEVICE_NAME=Maria's Phoniebox
''', ['SPOTIFY_DEVICE_NAME'])

    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == ["SPOTIFY_DEVICE_NAME=Maria's Phoniebox"]


@pytest.mark.parametrize(('content', 'message'), [
    ('PATH=/tmp\n', "unknown setting 'PATH'"),
    ('ENABLE_SAMBA = true\n', 'expected KEY=value'),
    ('export ENABLE_SAMBA=true\n', 'expected KEY=value'),
    ('ENABLE_SAMBA=yes\n', "ENABLE_SAMBA must be 'true' or 'false'"),
    ('ENABLE_AUTOHOTSPOT=true\nENABLE_STATIC_IP=true\n', 'cannot be combined'),
    ('ENABLE_AUTOHOTSPOT=true\nAUTOHOTSPOT_PASSWORD=short\n', '8 to 63 characters'),
    ('ENABLE_AUTOHOTSPOT=true\nAUTOHOTSPOT_COUNTRYCODE=de\n', '2 capital letters'),
    ('HIFIBERRY_BOARD=hifiberry-unknown\n', 'hifiberry-dacplus'),
    ('RFID_READER_MODULE=fake\n', 'rc522_spi'),
    ('ENABLE_WEBAPP=false\nENABLE_KIOSK_MODE=true\n', 'ENABLE_KIOSK_MODE needs ENABLE_WEBAPP=true'),
    ('SETUP_SPOTIFY=true\n', 'SPOTIFY_CLIENT_ID must be'),
    (f'SETUP_SPOTIFY=true\nSPOTIFY_CLIENT_ID={CLIENT_ID}\nSPOTIFY_DEVICE_NAME=Box;\n', 'SPOTIFY_DEVICE_NAME may only'),
    (f'SETUP_SPOTIFY=true\nSPOTIFY_CLIENT_ID={CLIENT_ID}\nSPOTIFY_DEVICE_NAME=Box "1"\n', 'SPOTIFY_DEVICE_NAME may only'),
    (f'SETUP_SPOTIFY=true\nSPOTIFY_CLIENT_ID={CLIENT_ID}\nSPOTIFY_SOLOIST_API_KEY_FILE=/no/such/file\n',
     'cannot be read'),
])
def test_invalid_answer_files_stop_the_installation(run_installer, tmp_path, content, message):
    result = load(run_installer, tmp_path, content)

    assert result.returncode == 1
    assert message in result.stdout


def test_invalid_password_is_not_echoed(run_installer, tmp_path):
    result = load(run_installer, tmp_path, 'ENABLE_AUTOHOTSPOT=true\nAUTOHOTSPOT_PASSWORD=tiny\n')

    assert result.returncode == 1
    assert 'tiny' not in result.stdout


def test_written_answers_load_again(run_installer, tmp_path):
    answers = tmp_path / 'saved.conf'
    result = run_installer(f'''
ENABLE_AUTOHOTSPOT=true
AUTOHOTSPOT_SSID="$(_default_hotspot_ssid)"
AUTOHOTSPOT_PASSWORD='p@ss "word" = #1'
AUTOHOTSPOT_COUNTRYCODE=GB
SETUP_SPOTIFY=true
SPOTIFY_CLIENT_ID={CLIENT_ID}
SPOTIFY_DEVICE_NAME="Kids Room"
SPOTIFY_SOLOIST_API_KEY=secret-key
write_answer_file "{answers}" || exit 9
AUTOHOTSPOT_PASSWORD=changed
SPOTIFY_DEVICE_NAME=changed
load_answer_file "{answers}"
printf 'PASSWORD=%s\\n' "$AUTOHOTSPOT_PASSWORD"
printf 'DEVICE=%s\\n' "$SPOTIFY_DEVICE_NAME"
printf 'SSID=%s\\n' "$AUTOHOTSPOT_SSID"
''')

    assert result.returncode == 0, result.stdout + result.stderr
    assert 'PASSWORD=p@ss "word" = #1' in result.stdout
    assert 'DEVICE=Kids Room' in result.stdout
    # The SSID names this host, another Phoniebox gets its own
    assert 'SSID=\n' in result.stdout
    saved = answers.read_text()
    assert 'secret-key' not in saved
    assert stat.S_IMODE(answers.stat().st_mode) == 0o600


def test_line_breaks_cannot_be_saved(run_installer, tmp_path):
    answers = tmp_path / 'saved.conf'
    result = run_installer(f'''
SPOTIFY_DEVICE_NAME=$'Box\\nENABLE_SAMBA=true'
write_answer_file "{answers}" && echo written
''')

    assert 'written' not in result.stdout
    assert 'line break' in result.stderr


def test_installer_rejects_unknown_options():
    result = subprocess.run(
        ['bash', str(INSTALLATION / 'install-jukebox.sh'), '--yes'],
        capture_output=True, text=True, timeout=30,
    )

    assert result.returncode == 2
    assert "Unknown option '--yes'" in result.stderr
    assert '--config FILE' in result.stderr


def test_installer_needs_a_readable_answer_file(tmp_path):
    result = subprocess.run(
        ['bash', str(INSTALLATION / 'install-jukebox.sh'), '--config', str(tmp_path / 'missing.conf')],
        capture_output=True, text=True, timeout=30,
    )

    assert result.returncode == 2
    assert 'Cannot read the answer file' in result.stderr


def test_installer_without_terminal_asks_for_an_answer_file():
    result = subprocess.run(
        ['bash', str(INSTALLATION / 'install-jukebox.sh')],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30,
    )

    assert result.returncode == 2
    assert '--config FILE' in result.stderr


def test_installer_help():
    result = subprocess.run(
        ['bash', str(INSTALLATION / 'install-jukebox.sh'), '--help'],
        capture_output=True, text=True, timeout=30,
    )

    assert result.returncode == 0
    assert 'Usage: install-jukebox.sh [--config FILE]' in result.stdout
