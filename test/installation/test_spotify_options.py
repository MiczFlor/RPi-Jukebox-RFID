import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[2]
DEFAULTS = ROOT / 'installation' / 'includes' / '01_default_config.sh'
SETUP = ROOT / 'installation' / 'routines' / 'setup_spotify.sh'
PREPARE_DEPENDENCIES = ROOT / 'installation' / 'routines' / 'prepare_dependencies.sh'
DEFAULT_REDIRECT_URI = (
    'http://127.0.0.1:3000/api/v1/spotify/oauth/callback'
)


def _spotify_finish_message(redirect_uri, key_stored=False):
    harness = r'''
DEFAULTS_PATH="$1"
SETUP_PATH="$2"

source "${DEFAULTS_PATH}"
source "${SETUP_PATH}"

CURRENT_USER=pi
SPOTIFY_DEVICE_NAME="Test Phoniebox"
SPOTIFY_REDIRECT_URI="$3"
SPOTIFY_SOLOIST_API_KEY_STORED="$4"
FIN_MESSAGE=""
hostname() {
    printf '%s\n' test-phoniebox
}

_spotify_append_finish_message
printf '%b\n' "${FIN_MESSAGE}"
'''
    return subprocess.run(
        [
            'bash',
            '-c',
            harness,
            'test-spotify-finish-message',
            str(DEFAULTS),
            str(SETUP),
            redirect_uri,
            'true' if key_stored else 'false',
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def test_spotify_finish_message_explains_pasting_default_redirect():
    result = _spotify_finish_message(DEFAULT_REDIRECT_URI)

    assert result.returncode == 0, result.stderr
    assert 'https://developer.spotify.com/dashboard/soloist' in result.stdout
    assert 'umask 077' in result.stdout
    assert 'setup-api-key' in result.stdout
    assert 'systemctl --user start soloist.service' in result.stdout
    assert 'open http://test-phoniebox.local in a' in result.stdout
    assert 'Settings > Spotify > Connect' in result.stdout
    assert "Copy that page's address" in result.stdout
    assert 'ssh -L' not in result.stdout


def test_spotify_finish_message_uses_custom_redirect_origin():
    redirect_uri = 'https://phoniebox.example/api/v1/spotify/oauth/callback'
    result = _spotify_finish_message(redirect_uri)

    assert result.returncode == 0, result.stderr
    assert redirect_uri in result.stdout
    assert "Copy that page's address" not in result.stdout


def test_spotify_finish_message_skips_the_key_step_once_stored():
    result = _spotify_finish_message(DEFAULT_REDIRECT_URI, key_stored=True)

    assert result.returncode == 0, result.stderr
    assert 'setup-api-key' not in result.stdout
    assert "select 'Test Phoniebox' once as speaker" in result.stdout
    assert 'Settings > Spotify > Connect' in result.stdout


FAKE_SOLOIST = r'''#!/usr/bin/env bash
printf '%s\n' "$@" > "$HOME_PATH/soloist-args"
cat > "$3/received-key"
'''

STORE_KEY = r'''
source "$1"
source "$2"
source "$3"
exit_on_error() { printf 'ERROR: %s\n' "$1"; exit 1; }
print_lc() { printf '%s\n' "$1"; }
systemctl() { printf 'systemctl %s\n' "$*"; }
SPOTIFY_SOLOIST_API_KEY="$4"
SPOTIFY_SOLOIST_API_KEY_FILE="$5"
_spotify_store_api_key
printf 'STORED=%s\n' "${SPOTIFY_SOLOIST_API_KEY_STORED:-false}"
printf 'KEY_LEFT=%s\n' "${SPOTIFY_SOLOIST_API_KEY}"
'''


def _store_key(tmp_path, key='', key_file=''):
    soloist = tmp_path / '.local/opt/spotify-soloist/soloist'
    soloist.parent.mkdir(parents=True)
    soloist.write_text(FAKE_SOLOIST)
    soloist.chmod(0o755)
    return subprocess.run(
        ['bash', '-c', STORE_KEY, 'test-store-key', str(DEFAULTS),
         str(ROOT / 'installation' / 'includes' / '06_answer_file.sh'), str(SETUP), key, key_file],
        capture_output=True,
        env={**os.environ, 'HOME_PATH': str(tmp_path)},
        text=True,
        check=False,
    )


def test_soloist_key_from_the_interview_is_passed_on_stdin(tmp_path):
    result = _store_key(tmp_path, key='interview-key')

    assert result.returncode == 0, result.stdout + result.stderr
    data_dir = tmp_path / '.local/share/soloist'
    assert (data_dir / 'received-key').read_text() == 'interview-key\n'
    assert oct((data_dir / 'received-key').stat().st_mode & 0o777) == oct(0o600)
    args = (tmp_path / 'soloist-args').read_text().splitlines()
    assert args == ['setup-api-key', '--data-dir', str(data_dir)]
    assert 'interview-key' not in result.stdout
    assert 'systemctl --user stop soloist.service' in result.stdout
    assert 'systemctl --user restart soloist.service' in result.stdout
    assert 'STORED=true' in result.stdout
    assert 'KEY_LEFT=\n' in result.stdout


def test_soloist_key_file_is_used_for_answer_file_installs(tmp_path):
    key_file = tmp_path / 'soloist.key'
    key_file.write_text('file-key\r\n')

    result = _store_key(tmp_path, key_file=str(key_file))

    assert result.returncode == 0, result.stdout + result.stderr
    assert (tmp_path / '.local/share/soloist/received-key').read_text() == 'file-key\n'


def test_installation_without_key_leaves_soloist_untouched(tmp_path):
    result = _store_key(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert 'STORED=false' in result.stdout
    assert not (tmp_path / 'soloist-args').exists()


def test_empty_soloist_key_file_stops_the_installation(tmp_path):
    key_file = tmp_path / 'soloist.key'
    key_file.write_text('')

    result = _store_key(tmp_path, key_file=str(key_file))

    assert result.returncode == 1
    assert 'does not contain a Soloist API key' in result.stdout


def test_preconfigured_armv6_setup_warns_and_continues():
    harness = r'''
INSTALLATION_PATH="$1"
SYSTEMD_USR_PATH=/tmp/systemd
source "$2"

get_architecture() {
    printf '%s\n' armv6
}
print_lc() {
    printf '%s\n' "$1"
}

SETUP_SPOTIFY=true
setup_spotify
printf 'SETUP_SPOTIFY=%s\n' "${SETUP_SPOTIFY}"
'''
    result = subprocess.run(
        ['bash', '-c', harness, 'test-armv6-setup', str(ROOT), str(SETUP)],
        check=True,
        capture_output=True,
        text=True,
    )

    assert 'continuing without Spotify support' in result.stdout
    assert 'SETUP_SPOTIFY=false' in result.stdout


def test_spotify_dependency_selection_uses_only_trixie_runtime_packages():
    harness = r'''
INSTALLATION_PATH="$1"
source "$2"

get_args_from_file() {
    :
}
get_architecture() {
    printf '%s\n' amd64
}

SETUP_MPD=false
SETUP_SPOTIFY=true
ENABLE_SAMBA=false
ENABLE_WEBAPP=false
ENABLE_KIOSK_MODE=false
ENABLE_AUTOHOTSPOT=false
_collect_apt_packages
printf '%s\n' "${APT_PACKAGES[@]}"
'''
    result = subprocess.run(
        [
            'bash',
            '-c',
            harness,
            'test-runtime-dependencies',
            str(ROOT),
            str(PREPARE_DEPENDENCIES),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    packages = result.stdout.splitlines()
    assert packages == ['git', 'ca-certificates', 'libatomic1', 'libpulse0']
    assert not {'cargo', 'libpulse-dev', 'libssl-dev', 'pkg-config'} & set(
        packages
    )
