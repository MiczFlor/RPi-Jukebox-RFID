from pathlib import Path

import pytest


INSTALLATION = Path(__file__).parents[2] / 'installation'
PROGRESS = INSTALLATION / 'includes' / '08_progress.sh'
INSTALL = INSTALLATION / 'routines' / 'install.sh'
STARS = '*' * 40

FRAME = r'''
UI_MARK_OK="${TEST_MARK:-✓}"
UI_SEPARATOR="${TEST_SEPARATOR:-·}"
HOME_PATH=/home/pi
INSTALLATION_LOGFILE=/home/pi/INSTALL-1767040000.log
PROGRESS_LABELS=("Operating system packages" "Jukebox core" "Web App")
PROGRESS_WEIGHTS=(350 190 10)
PROGRESS_DURATIONS=(347)
PROGRESS_CURRENT=${TEST_CURRENT:-1}
PROGRESS_START=1000
PROGRESS_STEP_START=1347
PROGRESS_DETAIL="${TEST_DETAIL-Install Python requirements}"
PROGRESS_TEXT_LINES=${TEST_LINES:-10}
PROGRESS_TEXT_WIDTH=60
_progress_frame "${TEST_NOW:-1508}"
'''

FOLDING = r'''
UI_MARK_OK="✓"
UI_SEPARATOR="·"
HOME_PATH=/home/pi
INSTALLATION_LOGFILE=/home/pi/INSTALL-1.log
PROGRESS_LABELS=(S0 S1 S2 S3 S4 S5 S6 S7 S8 S9)
PROGRESS_WEIGHTS=(1 1 1 1 1 1 1 1 1 1)
PROGRESS_DURATIONS=(1 1 1 1)
PROGRESS_CURRENT=$TEST_CURRENT
PROGRESS_START=0
PROGRESS_STEP_START=0
PROGRESS_DETAIL="detail"
PROGRESS_TEXT_LINES=8
PROGRESS_TEXT_WIDTH=40
_progress_frame 0
'''

# Output helpers like install-jukebox.sh: the console is fd 3. The test console
# is a file, so tee appends instead of truncating it.
CONSOLE = r'''
exec 3>>"$HOME_PATH/console"
print_lc() { echo -e "$1" | tee -a /dev/fd/3; }
print_c() { echo -e "$1" 1>&3; }
clear_c() { clear 1>&3 2>/dev/null; }
run_and_print_lc() { "$@" | tee -a /dev/fd/3; }
eval "$(sed -n '/^exit_on_error () {/,/^}/p' "$INSTALLER_SCRIPT")"
PROGRESS_TICK=0.2
'''

# Every step is a stub that reports itself
INSTALL_STUBS = r'''
customize_options() { :; }
admin_rights_start() { echo "ADMIN RIGHTS ${PROGRESS_MODE}"; }
show_install_start_message() { print_c "START MESSAGE"; }
show_slow_hardware_message() { :; }
for step in prepare_dependencies set_raspi_config setup_onoff_shim init_git_repo_from_tardir \
    setup_jukebox_core setup_mpd setup_spotify setup_samba setup_jukebox_webapp setup_kiosk_mode \
    optimize_boot_time setup_autohotspot setup_postinstall cleanup; do
  eval "${step}() { echo \"STEP ${step} \${PROGRESS_MODE}\"; }"
done
setup_rfid_reader() { echo "STEP setup_rfid_reader ${PROGRESS_MODE}"; print_c "RFID QUESTIONS"; }
'''


def row(mark, label, time='', width=60):
    return f'  {mark} {label:<{width - 12}}{time:>7}'.rstrip()


def frame(run_installer, code=FRAME, **env):
    result = run_installer(code, sources=[PROGRESS], env={key: str(value) for key, value in env.items()})
    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.split('\n')
    assert lines[0] == 'XXX' and lines[-2] == 'XXX' and lines[-1] == ''
    return int(lines[1]), lines[2:-2]


def run_install(run_installer, dialogs, tmp_path, code='install', view=True, password=False, env=None):
    terminal = '_progress_has_terminal() { true; }\n' if view else ''
    privileges = f'_progress_sudo_without_password() {{ {"false" if password else "true"}; }}\n'
    result = run_installer(
        CONSOLE + INSTALL_STUBS + terminal + privileges + code,
        extra_sources=[INSTALL],
        env={
            **dialogs.env(),
            'INSTALLER_SCRIPT': str(INSTALLATION / 'install-jukebox.sh'),
            'TERMINAL_LOCALE': '',
            'TMPDIR': str(tmp_path),
            **(env or {}),
        },
        path_prefix=dialogs.bin,
    )
    console = tmp_path / 'console'
    return result, console.read_text() if console.exists() else ''


def test_frame_shows_finished_current_and_pending_steps(run_installer):
    percent, lines = frame(run_installer)

    assert lines == [
        row('✓ ', 'Operating system packages', '5:47'),
        row('▸ ', 'Jukebox core', '2:41'),
        '       Install Python requirements',
        '     Web App',
        '',
        '  8:28 elapsed · Log: ~/INSTALL-1767040000.log',
    ]
    # 350 finished and 161 s of the 190 s step, of 550
    assert percent == (350 * 100 + 161 * 100) // 550


def test_frame_never_reaches_the_next_step_early(run_installer):
    percent, _ = frame(run_installer, TEST_NOW=1347 + 600)

    assert percent == (350 * 100 + 95 * 190) // 550


def test_frame_reserves_the_detail_line(run_installer):
    _, lines = frame(run_installer, TEST_DETAIL='')

    assert lines[2] == ''
    assert len(lines) == 6


def test_frame_is_complete_after_the_last_step(run_installer):
    percent, lines = frame(run_installer, TEST_CURRENT=3)

    assert percent == 100
    assert lines[:4] == [
        row('✓ ', 'Operating system packages', '5:47'),
        row('✓ ', 'Jukebox core'),
        row('✓ ', 'Web App'),
        '',
    ]


def test_frame_before_the_first_step(run_installer):
    percent, lines = frame(run_installer, TEST_CURRENT=-1)

    assert percent == 0
    assert lines[:4] == ['     Operating system packages', '     Jukebox core', '     Web App', '']


def test_frame_uses_ascii_marks_without_utf8(run_installer):
    _, lines = frame(run_installer, TEST_MARK='ok', TEST_SEPARATOR='|')

    assert lines[0] == row('ok', 'Operating system packages', '5:47')
    assert lines[1] == row('> ', 'Jukebox core', '2:41')
    assert lines[-1] == '  8:28 elapsed | Log: ~/INSTALL-1767040000.log'


def test_frame_folds_finished_steps_when_space_is_short(run_installer):
    _, folded = frame(run_installer, FOLDING, TEST_CURRENT=4)
    assert folded == [
        '  ✓  4 steps done',
        row('▸ ', 'S4', '0:00', width=40),
        '       detail',
        '     S5',
        '     S6',
        '     … 3 more',
        '',
        '  0:00 elapsed · Log: ~/INSTALL-1.log',
    ]

    _, first = frame(run_installer, FOLDING, TEST_CURRENT=0)
    assert first[:2] == [row('▸ ', 'S0', '0:00', width=40), '       detail']
    assert first[5] == '     … 6 more'
    assert len(first) == 8

    _, done = frame(run_installer, FOLDING, TEST_CURRENT=10)
    assert done[:2] == ['  ✓  10 steps done', '']


def test_frame_shortens_long_lines(run_installer):
    _, lines = frame(run_installer, TEST_DETAIL='x' * 100)

    assert lines[2] == '       ' + 'x' * 50 + '...'
    assert all(len(line) <= 60 for line in lines)


def test_steps_follow_the_answers(run_installer):
    code = 'source "$INSTALL"\n_install_steps'
    recommended = run_installer(code, env={'INSTALL': str(INSTALL)}).stdout.splitlines()
    assert [line.split('|')[0] for line in recommended] == [
        'prepare_dependencies', 'set_raspi_config', 'init_git_repo_from_tardir', 'setup_jukebox_core',
        'setup_mpd', 'setup_jukebox_webapp', 'optimize_boot_time', 'setup_postinstall', 'cleanup',
    ]
    assert recommended[0] == 'prepare_dependencies|Operating system packages|350'

    everything = run_installer(
        'UPDATE_RASPI_OS=true ENABLE_ONOFF_SHIM=true SETUP_SPOTIFY=true ENABLE_SAMBA=true '
        'ENABLE_KIOSK_MODE=true ENABLE_AUTOHOTSPOT=true ENABLE_MPD_OVERWRITE_INSTALL=false\n' + code,
        env={'INSTALL': str(INSTALL)},
    ).stdout.splitlines()
    assert [line.split('|')[1] for line in everything] == [
        'Update and prepare the operating system', 'Raspberry Pi settings', 'OnOff SHIM', 'Git repository',
        'Jukebox core', 'Spotify', 'Network folder (Samba)', 'Web App', 'Kiosk mode', 'Boot time',
        'Wi-Fi hotspot', 'Final settings', 'Clean up',
    ]
    assert everything[0].endswith('|1250')


def test_install_shows_the_steps_in_the_view(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, code=r'''
setup_jukebox_core() {
  print_c "only on the console"
  sleep 1
  print_lc "  Install Python requirements"
  sleep 1
}
install
''')

    assert result.returncode == 0, result.stdout + result.stderr
    # The password is asked before the view opens
    assert result.stdout.index('ADMIN RIGHTS off') < result.stdout.index('STEP prepare_dependencies')
    steps = [line.split()[1:] for line in result.stdout.splitlines() if line.startswith('STEP ')]
    assert steps == [
        ['prepare_dependencies', 'view'], ['set_raspi_config', 'view'], ['init_git_repo_from_tardir', 'view'],
        ['setup_mpd', 'view'], ['setup_jukebox_webapp', 'view'], ['optimize_boot_time', 'view'],
        ['setup_postinstall', 'view'], ['cleanup', 'view'], ['setup_rfid_reader', 'off'],
    ]
    gauge = dialogs.calls()[-1]
    assert '--gauge' in gauge
    # 9 steps, the detail line, a blank line and the footer
    assert gauge[gauge.index('--gauge') + 1].count('\n') == 12 - 1
    assert 'Installing' in gauge[gauge.index('--backtitle') + 1]

    frames = dialogs.gauge_frames()
    running = [lines for _, lines in frames if lines[3].startswith('  >  Jukebox core')]
    assert any(lines[4] == '       only on the console' for lines in running)
    assert any(lines[4] == '       Install Python requirements' for lines in running)
    percent, lines = frames[-1]
    assert percent == 100
    assert lines[0].startswith('  ok Operating system packages')
    assert lines[8].startswith('  ok Clean up')

    # The console sees nothing while the view is open, and the reader questions after it
    assert 'START MESSAGE' not in console
    assert 'Install Python requirements' not in console
    assert 'only on the console' not in console
    assert console.strip() == 'RFID QUESTIONS'
    assert not dialogs.gauge_running()
    assert not list(tmp_path.glob('progress-state*'))


def test_errors_close_the_view_first(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, code=r'''
setup_jukebox_core() { print_lc "  Install Python requirements"; exit_on_error "pip failed"; }
install
''')

    assert result.returncode == 1
    assert 'STEP setup_mpd' not in result.stdout
    assert 'ERROR OCCURRED!' in console
    assert console.rstrip().endswith(f'pip failed\n{STARS}')
    assert 'Install Python requirements' not in console
    assert dialogs.gauge_frames()[-1][0] < 100
    assert not dialogs.gauge_running()


@pytest.mark.parametrize('code, returncode', [
    ('exit 3', 3),
    ('kill -TERM $$; sleep 5', 143),
    ('kill -INT $$; sleep 5', 130),
])
def test_the_view_never_outlives_the_installer(run_installer, dialogs, tmp_path, code, returncode):
    result, _ = run_install(run_installer, dialogs, tmp_path, code=f'setup_mpd() {{ {code}; }}\ninstall')

    assert result.returncode == returncode, result.stdout + result.stderr
    assert 'STEP setup_jukebox_webapp' not in result.stdout
    assert not dialogs.gauge_running()
    assert not list(tmp_path.glob('progress-state*'))


def test_plain_output_without_a_terminal(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, view=False)

    assert result.returncode == 0, result.stdout + result.stderr
    assert dialogs.calls() == []
    assert console.startswith('START MESSAGE\n[1/9] Operating system packages\n[2/9] Raspberry Pi settings\n')
    assert '[9/9] Clean up\nRFID QUESTIONS' in console
    assert 'STEP cleanup plain' in result.stdout


def test_plain_output_shows_each_step_title_once(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, view=False, code=r'''
prepare_dependencies() { run_with_log_frame : "Prepare OS dependencies"; }
setup_rfid_reader() { run_with_log_frame : "Install RFID Reader"; }
install
''')

    assert result.returncode == 0, result.stdout + result.stderr
    assert '[1/9] Operating system packages\n[2/9]' in console
    assert 'Prepare OS dependencies' not in console
    # Outside the steps, titles show as before
    assert console.endswith('Install RFID Reader\n')


def test_plain_output_when_sudo_asks_for_a_password(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, password=True)

    assert result.returncode == 0, result.stdout + result.stderr
    assert dialogs.calls() == []
    assert '[1/9] Operating system packages' in console


def test_plain_output_in_ci(run_installer, dialogs, tmp_path):
    result, console = run_install(run_installer, dialogs, tmp_path, env={'CI_RUNNING': 'true'})

    assert result.returncode == 0, result.stdout + result.stderr
    assert dialogs.calls() == []
    assert '[1/9] Operating system packages' in console


def test_exit_on_error_closes_the_view():
    script = (INSTALLATION / 'install-jukebox.sh').read_text()
    body = script.split('exit_on_error () {', 1)[1].split('\n}', 1)[0]

    assert body.index('progress_stop') < body.index('print_lc')
