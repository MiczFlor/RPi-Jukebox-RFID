import stat

import pytest


CLIENT_ID = '0123456789abcdef0123456789abcdef'

ANSWER_KEYS = [
    'DISABLE_BLUETOOTH', 'DISABLE_ONBOARD_AUDIO', 'ENABLE_AUTOHOTSPOT', 'ENABLE_KIOSK_MODE',
    'ENABLE_MPD_OVERWRITE_INSTALL', 'ENABLE_ONOFF_SHIM', 'ENABLE_RFID_READER', 'ENABLE_SAMBA', 'ENABLE_STATIC_IP',
    'ENABLE_WEBAPP', 'SETUP_SPOTIFY', 'UPDATE_RASPI_OS', 'AUTOHOTSPOT_COUNTRYCODE',
    'AUTOHOTSPOT_PASSWORD', 'AUTOHOTSPOT_SSID', 'HIFIBERRY_BOARD', 'RFID_READER_MODULE',
    'SPOTIFY_CLIENT_ID', 'SPOTIFY_DEVICE_NAME', 'SPOTIFY_SOLOIST_API_KEY',
]

INTERVIEW = r'''
CURRENT_IP_ADDRESS=192.168.1.23
_interview_run
_complete_answers
validate_answers || exit 3
write_answer_file "$HOME_PATH/answers.conf" || exit 4
for key in ''' + ' '.join(ANSWER_KEYS) + r'''; do
    printf 'ANSWER %s=%s\n' "$key" "${!key}"
done
'''


def interview(run_installer, dialogs, *answers, env=None):
    dialogs.script(*answers)
    result = run_installer(INTERVIEW, env={**dialogs.env(), **(env or {})}, path_prefix=dialogs.bin)
    assert not dialogs.exhausted(), f'The interview asked more questions than scripted: {dialogs.calls()[-1]}'
    assert result.returncode == 0, result.stdout + result.stderr
    values = dict(
        line[len('ANSWER '):].split('=', 1)
        for line in result.stdout.splitlines()
        if line.startswith('ANSWER ')
    )
    return values


def test_recommended_setup_asks_about_hardware_only(run_installer, dialogs, tmp_path):
    answers = interview(
        run_installer, dialogs,
        (0, 'recommended'),
        (0, 'usb'),
        (0, 'rc522_spi'),
        (0, 'none'),           # no power button
        (0, 'Install'),
    )

    assert answers['DISABLE_ONBOARD_AUDIO'] == 'true'
    assert answers['DISABLE_BLUETOOTH'] == 'false'
    assert answers['ENABLE_RFID_READER'] == 'true'
    assert answers['RFID_READER_MODULE'] == 'rc522_spi'
    assert answers['ENABLE_ONOFF_SHIM'] == 'false'
    assert answers['ENABLE_WEBAPP'] == 'true'
    assert answers['ENABLE_STATIC_IP'] == 'false'
    assert answers['ENABLE_AUTOHOTSPOT'] == 'false'
    assert answers['SETUP_SPOTIFY'] == 'false'
    assert answers['HIFIBERRY_BOARD'] == ''

    review = dialogs.calls()[-1]
    assert '--menu' in review
    assert 'USB sound card (on-board audio off)' in review
    assert any(item.startswith('Start now - about 20 minutes') for item in review)
    assert stat.S_IMODE((tmp_path / 'answers.conf').stat().st_mode) == 0o600


def test_custom_setup_configures_sound_card_hotspot_and_extras(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'custom'),
        (0, 'hifiberry'),
        (0, 'hifiberry-dacplus'),
        (0, 'none'),
        (0, 'none'),           # no power button
        (0, 'hotspot\\nstatic'),
        (0, ''),               # a fixed IP address cannot be combined with the hotspot
        (0, 'Kids Box'),
        (0, 'short'),
        (0, ''),               # the password is too short
        (0, 'long enough=1'),
        (0, 'gb'),
        (0, 'webapp\\nsamba\\nupdate'),
        (0, 'Install'),
    )

    assert answers['HIFIBERRY_BOARD'] == 'hifiberry-dacplus'
    assert answers['DISABLE_ONBOARD_AUDIO'] == 'true'
    assert answers['ENABLE_RFID_READER'] == 'false'
    assert answers['RFID_READER_MODULE'] == ''
    assert answers['ENABLE_AUTOHOTSPOT'] == 'true'
    assert answers['ENABLE_STATIC_IP'] == 'false'
    assert answers['AUTOHOTSPOT_SSID'] == 'Kids Box'
    assert answers['AUTOHOTSPOT_PASSWORD'] == 'long enough=1'
    assert answers['AUTOHOTSPOT_COUNTRYCODE'] == 'GB'
    assert answers['ENABLE_SAMBA'] == 'true'
    assert answers['UPDATE_RASPI_OS'] == 'true'
    assert answers['DISABLE_BLUETOOTH'] == 'false'


def test_extras_can_disable_bluetooth(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'custom'), (0, 'onboard'), (0, 'none'), (0, 'none'),
        (0, ''),
        (0, 'webapp\\ndisable_bluetooth'),
        (0, 'Install'),
    )

    extras = dialogs.calls()[5]
    assert 'Disable Bluetooth' in extras
    assert extras[extras.index('Disable Bluetooth') + 1] == 'OFF'
    assert answers['DISABLE_BLUETOOTH'] == 'true'
    assert any('Bluetooth off' in item for item in dialogs.calls()[-1])


def test_a_bluetooth_speaker_keeps_bluetooth_on(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'custom'), (0, 'bluetooth'), (0, 'none'), (0, 'none'),
        (0, ''),
        (0, 'webapp\\ndisable_bluetooth'),
        (0, ''),               # the speaker needs Bluetooth
        (0, 'Install'),
    )

    assert any('Bluetooth speaker needs Bluetooth' in arg for arg in dialogs.calls()[6])
    assert answers['DISABLE_BLUETOOTH'] == 'false'


def test_hotspot_gets_a_generated_password_and_host_name(run_installer, dialogs):
    interview(
        run_installer, dialogs,
        (0, 'custom'), (0, 'onboard'), (0, 'none'), (0, 'none'),
        (0, 'hotspot'),
        (0, 'Phoniebox_Hotspot_test-box'),
        (0, 'keep-the-default'),
        (0, 'DE'),
        (0, 'webapp'),
        (0, 'Install'),
    )

    ssid_prompt, password_prompt = dialogs.calls()[5], dialogs.calls()[6]
    assert ssid_prompt[-1] == 'Phoniebox_Hotspot_test-box'
    generated = password_prompt[-1]
    assert generated != 'PlayItLoud!'
    assert len(generated) == 14 and generated.count('-') == 2


def test_spotify_guides_through_both_credentials(run_installer, dialogs, tmp_path):
    answers = interview(
        run_installer, dialogs,
        (0, 'custom'), (0, 'onboard'), (0, 'none'), (0, 'none'),
        (0, ''),
        (0, 'spotify'),
        (0, ''),               # Spotify needs the Web App
        (0, ''),               # what Spotify needs
        (0, 'secret-soloist-key'),
        (0, ''),               # developer app steps
        (0, 'not-a-client-id'),
        (0, ''),               # invalid Client ID
        (0, CLIENT_ID),
        (0, "Maria's Phoniebox"),
        (0, 'Install'),
    )

    assert answers['SETUP_SPOTIFY'] == 'true'
    assert answers['ENABLE_WEBAPP'] == 'true'
    assert answers['SPOTIFY_CLIENT_ID'] == CLIENT_ID
    assert answers['SPOTIFY_DEVICE_NAME'] == "Maria's Phoniebox"
    assert any('for example "Maria\'s Phoniebox":' in arg for arg in dialogs.calls()[-2])
    assert any('Spotify "Maria\'s Phoniebox"' in item for item in dialogs.calls()[-1])
    assert answers['SPOTIFY_SOLOIST_API_KEY'] == 'secret-soloist-key'

    key_prompt = dialogs.calls()[8]
    assert '--passwordbox' in key_prompt
    developer_app = dialogs.calls()[9]
    assert any('http://127.0.0.1:3000/api/v1/spotify/oauth/callback' in arg for arg in developer_app)

    saved = (tmp_path / 'answers.conf').read_text()
    assert 'secret-soloist-key' not in saved
    assert 'SPOTIFY_SOLOIST_API_KEY=' not in saved
    assert f'SPOTIFY_CLIENT_ID={CLIENT_ID}' in saved


@pytest.mark.parametrize('environment', [
    {'TEST_ARCHITECTURE': 'armv6'},
    {'TEST_DEBIAN_13': 'false'},
])
def test_unsupported_extras_are_not_offered(run_installer, dialogs, environment):
    interview(
        run_installer, dialogs,
        (0, 'custom'), (0, 'onboard'), (0, 'none'), (0, 'none'), (0, ''),
        (0, 'webapp'),
        (0, 'Install'),
        env=environment,
    )

    extras = dialogs.calls()[5]
    assert '--checklist' in extras
    assert 'spotify' not in extras
    if environment.get('TEST_ARCHITECTURE') == 'armv6':
        assert 'kiosk' not in extras


def test_review_returns_to_the_summary_after_a_change(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'recommended'), (0, 'onboard'), (0, 'none'), (0, 'none'),
        (0, 'Audio'),
        (0, 'bluetooth'),
        (0, 'Install'),
    )

    assert answers['DISABLE_BLUETOOTH'] == 'false'
    assert answers['DISABLE_ONBOARD_AUDIO'] == 'false'
    assert len(dialogs.calls()) == 7


def test_back_returns_to_the_previous_question(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'recommended'),
        (0, 'usb'),
        (1, ''),               # Back from the RFID question
        (0, 'onboard'),
        (0, 'generic_usb'),
        (0, 'none'),
        (0, 'Install'),
    )

    assert answers['DISABLE_ONBOARD_AUDIO'] == 'false'
    assert answers['RFID_READER_MODULE'] == 'generic_usb'


@pytest.mark.parametrize('setup_type, steps', [
    ('recommended', 4),
    ('custom', 6),
])
def test_both_setups_ask_for_the_power_button(run_installer, dialogs, setup_type, steps):
    answers = [(0, setup_type), (0, 'onboard'), (0, 'none'), (0, 'onoff_shim')]
    if setup_type == 'custom':
        answers += [(0, ''), (0, 'webapp')]
    answers.append((0, 'Install'))

    values = interview(run_installer, dialogs, *answers)

    assert values['ENABLE_ONOFF_SHIM'] == 'true'
    power = dialogs.calls()[3]
    assert f'Step 3 of {steps}: Power button' in ' '.join(power)
    assert 'onoff_shim' in power and 'none' in power
    assert 'Pimoroni OnOff SHIM' in dialogs.calls()[-1]


def test_power_button_can_be_changed_in_the_summary(run_installer, dialogs):
    answers = interview(
        run_installer, dialogs,
        (0, 'recommended'), (0, 'onboard'), (0, 'none'),
        (1, ''),               # Back from the power button question
        (0, 'none'),
        (0, 'onoff_shim'),
        (0, 'Power'),
        (0, 'none'),
        (0, 'Install'),
    )

    assert answers['ENABLE_ONOFF_SHIM'] == 'false'
    review = dialogs.calls()[-1]
    assert 'Power' in review and 'No power button' in review
    assert dialogs.calls()[-2][dialogs.calls()[-2].index('--default-item') + 1] == 'onoff_shim'


def test_existing_mpd_configuration_can_be_kept(run_installer, dialogs, tmp_path):
    (tmp_path / 'mpd.conf').write_text('')
    answers = interview(
        run_installer, dialogs,
        (0, 'recommended'), (0, 'onboard'),
        (1, ''),               # keep the existing MPD configuration
        (0, 'none'),
        (0, 'none'),
        (0, 'Install'),
        env={'MPD_CONF_PATH': str(tmp_path / 'mpd.conf')},
    )

    assert answers['ENABLE_MPD_OVERWRITE_INSTALL'] == 'false'


def test_quitting_removes_the_download(run_installer, dialogs, tmp_path):
    download = tmp_path / 'RPi-Jukebox-RFID'
    download.mkdir()
    (download / 'README.md').write_text('')
    dialogs.script(
        (1, ''),               # Back on the first question
        (0, ''),               # Quit
    )

    result = run_installer(INTERVIEW, env=dialogs.env(), path_prefix=dialogs.bin)

    assert result.returncode == 1
    assert 'Nothing was installed' in result.stdout
    assert not download.exists()
    assert tmp_path.exists()


def test_system_check_reports_problems(run_installer):
    result = run_installer(
        'system_check_lines',
        env={'PATH': '/usr/bin:/bin'},
    )

    assert result.returncode == 0, result.stderr
    states = [line.split('\t', 1)[0] for line in result.stdout.splitlines()]
    assert states and set(states) <= {'ok', 'warn'}
    assert len(states) == 4


def test_small_terminal_stops_before_installing(run_installer, dialogs, tmp_path):
    download = tmp_path / 'RPi-Jukebox-RFID'
    download.mkdir()
    dialogs.script()

    result = run_installer(
        '_ui_terminal_size() { echo "18 60"; }\nANSWER_FILE=""\nwelcome',
        env=dialogs.env(),
        path_prefix=dialogs.bin,
    )

    assert result.returncode == 1
    assert 'The terminal is too small (60x18)' in result.stdout
    assert not download.exists()
    assert dialogs.calls() == []
