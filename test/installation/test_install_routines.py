import os
import subprocess
from pathlib import Path


ROOT = Path(__file__).parents[2]
ROUTINES = ROOT / 'installation' / 'routines'

HARNESS = r'''
source "$1"
log() { :; }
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
