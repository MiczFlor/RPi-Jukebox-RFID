import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[2]
DEFAULTS = ROOT / 'installation' / 'includes' / '01_default_config.sh'
OPTIONS = ROOT / 'installation' / 'routines' / 'customize_options.sh'
SETUP = ROOT / 'installation' / 'routines' / 'setup_spotify.sh'
PREPARE_DEPENDENCIES = ROOT / 'installation' / 'routines' / 'prepare_dependencies.sh'
DEFAULT_REDIRECT_URI = (
    'http://127.0.0.1:3000/api/v1/spotify/oauth/callback'
)


def _run_spotify_options(user_input, redirect_uri=None):
    harness = r'''
DEFAULTS_PATH="$1"
OPTIONS_PATH="$2"

clear_c() {
    :
}

print_c() {
    printf '%s\n' "$1"
}

log() {
    :
}

source "${DEFAULTS_PATH}"
source "${OPTIONS_PATH}"
_option_spotify
printf '%s\n' "${SPOTIFY_REDIRECT_URI}"
'''
    env = os.environ.copy()
    if redirect_uri is not None:
        env['SPOTIFY_REDIRECT_URI'] = redirect_uri
    else:
        env.pop('SPOTIFY_REDIRECT_URI', None)

    return subprocess.run(
        [
            'bash',
            '-c',
            harness,
            'test-spotify-options',
            str(DEFAULTS),
            str(OPTIONS),
        ],
        input=user_input,
        check=False,
        capture_output=True,
        env=env,
        text=True,
    )


def test_spotify_options_use_standard_redirect_uri_by_default():
    result = _run_spotify_options('y\n\nclient-id\n\n')

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == DEFAULT_REDIRECT_URI
    assert 'https://developer.spotify.com/dashboard' in result.stdout
    assert f'   {DEFAULT_REDIRECT_URI}' in result.stdout
    assert 'Settings > Spotify > Connect' in result.stdout
    assert "Copy that page's address" in result.stdout
    assert 'ssh -L' not in result.stdout


def test_spotify_options_accept_custom_redirect_uri():
    redirect_uri = 'https://phoniebox.example/api/v1/spotify/oauth/callback'
    result = _run_spotify_options(f'y\n{redirect_uri}\nclient-id\n\n')

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == redirect_uri
    assert f'   {redirect_uri}' in result.stdout
    assert "Copy that page's address" not in result.stdout


def test_spotify_options_preserve_preconfigured_redirect_uri():
    redirect_uri = 'https://configured.example/api/v1/spotify/oauth/callback'
    result = _run_spotify_options(
        'y\nclient-id\n\n',
        redirect_uri=redirect_uri,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == redirect_uri
    assert f'   {redirect_uri}' in result.stdout


def _spotify_finish_message(redirect_uri):
    harness = r'''
DEFAULTS_PATH="$1"
SETUP_PATH="$2"

source "${DEFAULTS_PATH}"
source "${SETUP_PATH}"

CURRENT_USER=pi
SPOTIFY_DEVICE_NAME="Test Phoniebox"
SPOTIFY_REDIRECT_URI="$3"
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


def test_armv6_option_warns_and_disables_spotify_without_prompting():
    harness = r'''
source "$1"
source "$2"

get_architecture() {
    printf '%s\n' armv6
}
clear_c() {
    :
}
print_c() {
    printf '%s\n' "$1"
}
log() {
    :
}

SETUP_SPOTIFY=true
_option_spotify
printf 'SETUP_SPOTIFY=%s\n' "${SETUP_SPOTIFY}"
'''
    result = subprocess.run(
        [
            'bash',
            '-c',
            harness,
            'test-armv6-option',
            str(DEFAULTS),
            str(OPTIONS),
        ],
        input='y\nunexpected-input\n',
        check=True,
        capture_output=True,
        text=True,
    )

    assert 'Spotify is not yet supported on ARMv6' in result.stdout
    assert 'SETUP_SPOTIFY=false' in result.stdout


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
