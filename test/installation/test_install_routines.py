import os
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).parents[2]
ROUTINES = ROOT / 'installation' / 'routines'

HARNESS = r'''
source "$1"
log() { :; }
print_verify_installation() { :; }
print_c() { printf '%s\n' "$1"; }
print_lc() { printf '%s\n' "$1"; }
exit_on_error() { printf 'ERROR: %s\n' "$1"; exit 1; }
run_with_log_frame() { "$1"; }
run_and_print_lc() { printf 'RUN'; printf ' %s' "$@"; printf '\n'; }
# Root rights are not needed for the test files
sudo() { if [[ "$1" == "chmod" ]]; then return 0; fi; "$@"; }
get_boot_config_path() { printf '%s\n' "$BOOT_CONFIG"; }
'''


def run(routine, code, tmp_path, env=None):
    return subprocess.run(
        ['bash', '-c', HARNESS + code, 'test-routine', str(ROUTINES / routine)],
        capture_output=True,
        env={**os.environ, 'BOOT_CONFIG': str(tmp_path / 'config.txt'), **(env or {})},
        text=True,
        check=False,
    )


def test_hifiberry_overlay_replaces_an_earlier_board(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('dtparam=audio=off\ndtoverlay=hifiberry-dac\n')

    result = run('set_raspi_config.sh', '_set_hifiberry_overlay hifiberry-dacplus', tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == 'dtparam=audio=off\ndtoverlay=hifiberry-dacplus\n'
    backups = list(tmp_path.glob('config.txt.backup.hifiberry_*'))
    assert len(backups) == 1
    assert 'dtoverlay=hifiberry-dac\n' in backups[0].read_text()


def test_hifiberry_overlay_is_added_once(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('dtparam=audio=on\n')

    code = '_set_hifiberry_overlay hifiberry-amp3\n_set_hifiberry_overlay hifiberry-amp3'
    result = run('set_raspi_config.sh', code, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == 'dtparam=audio=on\ndtoverlay=hifiberry-amp3\n'
    assert not list(tmp_path.glob('config.txt.backup.*'))


def test_rfid_reader_setup_uses_the_chosen_reader(tmp_path):
    code = '''
INSTALLATION_PATH=/home/pi/RPi-Jukebox-RFID
ENABLE_RFID_READER=true
RFID_READER_MODULE=rc522_spi
ANSWER_FILE=""
setup_rfid_reader
'''
    result = run('setup_rfid_reader.sh', code, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert ('RUN /home/pi/RPi-Jukebox-RFID/installation/components/setup_rfid_reader.sh '
            '--deps auto --reader rc522_spi') in result.stdout


def test_rfid_reader_setup_is_postponed_for_answer_file_installs(tmp_path):
    code = '''
INSTALLATION_PATH=/home/pi/RPi-Jukebox-RFID
ENABLE_RFID_READER=true
RFID_READER_MODULE=generic_usb
ANSWER_FILE=/home/pi/phoniebox.conf
FIN_MESSAGE=""
setup_rfid_reader
printf '%b\n' "$FIN_MESSAGE"
'''
    result = run('setup_rfid_reader.sh', code, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert 'RUN' not in result.stdout
    assert 'systemctl --user stop jukebox-daemon' in result.stdout
    assert ('/home/pi/RPi-Jukebox-RFID/installation/components/setup_rfid_reader.sh '
            '--reader generic_usb') in result.stdout


ONOFF_SHIM_LINES = (
    '\n[all]\n'
    '# Phoniebox: Pimoroni OnOff SHIM\n'
    'dtoverlay=gpio-shutdown,gpio_pin=17,active_low=1,gpio_pull=up,debounce=1000\n'
    'dtoverlay=gpio-poweroff,gpiopin=4,active_low=1,input=1\n'
)


ONOFF_SHIM_HOOK = ROOT / 'resources' / 'system' / 'onoff-shim-poweroff'


def run_onoff_shim(code, tmp_path):
    env = {'INSTALLATION_PATH': str(ROOT),
           'ONOFF_SHIM_HOOK_PATH': str(tmp_path / 'system-shutdown' / 'onoff-shim-poweroff')}
    return run('setup_onoff_shim.sh', code, tmp_path, env=env)


def installed_hook(tmp_path):
    return tmp_path / 'system-shutdown' / 'onoff-shim-poweroff'


def test_onoff_shim_overlays_are_added_once(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('dtparam=audio=on\n[cm4]\notg_mode=1\n')

    code = 'ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim\nsetup_onoff_shim\nprintf "FIN=%s\\n" "$FIN_MESSAGE"'
    result = run_onoff_shim(code, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == 'dtparam=audio=on\n[cm4]\notg_mode=1\n' + ONOFF_SHIM_LINES
    assert 'FIN=\n' in result.stdout


def test_onoff_shim_installs_the_shutdown_hook(tmp_path):
    (tmp_path / 'config.txt').write_text('dtparam=audio=on\n')

    result = run_onoff_shim('ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim', tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    hook = installed_hook(tmp_path)
    assert hook.read_bytes() == ONOFF_SHIM_HOOK.read_bytes()
    assert os.access(hook, os.X_OK)


def test_onoff_shim_adds_the_hook_to_an_existing_setup(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('dtparam=audio=on\n' + ONOFF_SHIM_LINES)

    result = run_onoff_shim('ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim', tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == 'dtparam=audio=on\n' + ONOFF_SHIM_LINES
    assert installed_hook(tmp_path).read_bytes() == ONOFF_SHIM_HOOK.read_bytes()


def test_onoff_shim_is_skipped_unless_chosen(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('dtparam=audio=on\n')

    result = run_onoff_shim('ENABLE_ONOFF_SHIM=false\nsetup_onoff_shim', tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == 'dtparam=audio=on\n'
    assert not installed_hook(tmp_path).exists()


@pytest.mark.parametrize('existing', [
    'dtoverlay=gpio-shutdown',
    'dtoverlay=gpio-shutdown,gpio_pin=3',
    'dtoverlay=gpio-poweroff,gpiopin=26',
    'dtoverlay=w1-gpio',
    'dtoverlay=w1-gpio,gpiopin=4',
    'dtoverlay=w1-gpio-pullup,pullup=1,gpiopin=4',
])
def test_onoff_shim_leaves_conflicting_overlays_alone(tmp_path, existing):
    config = tmp_path / 'config.txt'
    config.write_text(f'dtparam=audio=on\n{existing}\n')

    code = 'ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim\nprintf "FIN=%s\\n" "$FIN_MESSAGE"'
    result = run_onoff_shim(code, tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == f'dtparam=audio=on\n{existing}\n'
    assert f"FIN=The OnOff SHIM was not set up: '{existing}'" in result.stdout
    assert not installed_hook(tmp_path).exists()


@pytest.mark.parametrize('other_pin', [
    'dtoverlay=w1-gpio,gpiopin=14',
    'dtoverlay=w1-gpio,gpiopin=44',
    '#dtoverlay=gpio-shutdown',
    'dtoverlay=gpio-ir,gpio_pin=18',
])
def test_onoff_shim_ignores_other_pins_and_comments(tmp_path, other_pin):
    config = tmp_path / 'config.txt'
    config.write_text(f'{other_pin}\n')

    result = run_onoff_shim('ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim', tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    assert config.read_text() == f'{other_pin}\n' + ONOFF_SHIM_LINES


def test_onoff_shim_stops_on_a_damaged_configuration(tmp_path):
    config = tmp_path / 'config.txt'
    config.write_text('# Phoniebox: Pimoroni OnOff SHIM\n')

    result = run_onoff_shim('ENABLE_ONOFF_SHIM=true\nsetup_onoff_shim', tmp_path)

    assert result.returncode == 1
    assert 'dtoverlay=gpio-shutdown' in result.stdout
    assert 'is missing or set more than once' in result.stdout
