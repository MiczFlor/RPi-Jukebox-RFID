from configparser import ConfigParser
from pathlib import Path


SERVICES = Path(__file__).parents[2] / 'resources' / 'default-services'


def test_soloist_uses_stored_key_and_waits_for_audio():
    service = ConfigParser(interpolation=None)
    service.read(SERVICES / 'soloist.service')

    unit = service['Unit']
    assert 'pipewire-pulse.service' in unit['Requires'].split()
    assert 'pipewire-pulse.service' in unit['After'].split()

    command = service['Service']['ExecStart']
    assert '--device-name "%%SPOTIFY_DEVICE_NAME%%"' in command
    assert '--data-dir %h/.local/share/soloist' in command
    assert unit['ConditionPathExists'] == '%h/.local/share/soloist/credentials/api_key'
    assert '--api-key' not in command
    assert service['Service']['RestartPreventExitStatus'] == '10'
    assert service['Service']['UMask'] == '0077'


def test_spotify_dropin_only_adds_optional_jukebox_dependency():
    dropin = ConfigParser(interpolation=None)
    dropin.read(SERVICES / 'jukebox-spotify.conf')

    unit = dropin['Unit']
    assert unit['Wants'] == 'soloist.service'
    assert unit['After'] == 'soloist.service'
