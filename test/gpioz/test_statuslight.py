import logging
import time

import pytest

from components.gpio.gpioz.core.statuslight import DEFAULTS, OFF, Pattern, StatusLight, parse_config

WHITE = (1.0, 1.0, 1.0)
RED = (1.0, 0.0, 0.0)
GREEN = (0.0, 1.0, 0.0)
BLUE = (0.0, 0.0, 1.0)
ORANGE = DEFAULTS['pause'].color


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class FakeDevice:
    name = 'StatusLight'

    def __init__(self):
        self.writes = []

    @property
    def color(self):
        return self.writes[-1] if self.writes else OFF

    @color.setter
    def color(self, value):
        self.writes.append(tuple(value))

    def off(self):
        self.color = OFF


class Rig:
    def __init__(self, config=None):
        self.clock = Clock()
        self.device = FakeDevice()
        self.light = StatusLight(self.device, parse_config(config, 'StatusLight'), clock=self.clock)

    def at(self, seconds):
        """Colour shown *seconds* after the rig's start time"""
        self.clock.now = 100.0 + seconds
        self.light.render()
        return self.device.color


@pytest.fixture
def rig():
    return Rig()


def test_dark_until_the_phoniebox_runs(rig):
    assert rig.at(0) == OFF
    assert rig.light.render() is None

    rig.light.set_running(True)

    assert rig.at(0) == WHITE
    assert rig.light.render() is None


def test_recorder_states_override_the_running_color(rig):
    rig.light.set_running(True)

    rig.light.set_recorder_state('recording')
    assert rig.at(0) == RED

    rig.light.set_recorder_state('saving')
    assert rig.at(0) == WHITE


def test_armed_flashes_red(rig):
    rig.light.set_running(True)
    rig.light.set_recorder_state('armed')

    assert rig.at(0) == RED
    assert rig.light.render() == pytest.approx(0.25)
    assert rig.at(0.25) == OFF
    assert rig.at(0.5) == RED
    assert rig.at(0.8) == OFF


def test_paused_and_erase_states_flash(rig):
    rig.light.set_recorder_state('paused')
    assert [rig.at(t) for t in (0, 0.3)] == [RED, OFF]

    rig.clock.now = 100.0
    rig.light.set_recorder_state('erase_confirm')
    assert [rig.at(t) for t in (0, 0.3)] == [ORANGE, OFF]


def test_repeated_state_keeps_the_flash_rhythm(rig):
    rig.light.set_recorder_state('armed')
    rig.at(0)

    rig.clock.now = 100.3
    rig.light.set_recorder_state('armed')

    assert rig.at(0.3) == OFF


def test_signal_shows_on_top_and_returns_to_the_mode(rig):
    rig.light.set_running(True)
    rig.at(0)

    rig.light.signal('card_known')

    assert rig.at(0) == GREEN
    assert rig.at(0.25) == OFF
    assert rig.at(0.5) == WHITE


def test_new_signal_replaces_the_running_one(rig):
    rig.light.set_running(True)
    rig.light.signal('card_unknown')
    assert rig.at(0) == RED

    rig.clock.now = 100.1
    rig.light.signal('next')

    assert rig.at(0.1) == BLUE
    assert rig.at(0.4) == OFF
    assert rig.at(0.6) == WHITE


def test_saved_holds_green_then_returns_to_white(rig):
    rig.light.set_running(True)
    rig.light.set_recorder_state('recording')

    rig.light.on_recorder_event('saved')
    rig.light.set_recorder_state('idle')

    assert rig.at(0) == GREEN
    assert rig.at(1.4) == GREEN
    assert rig.at(1.5) == WHITE


def test_recorder_events(rig):
    rig.light.on_recorder_event('start')
    assert rig.at(0) == OFF

    rig.light.on_recorder_event('card_full')
    assert [rig.at(t) for t in (0, 0.25, 0.5, 0.75, 1.0)] == [RED, OFF, RED, OFF, OFF]

    rig.clock.now = 100.0
    rig.light.on_recorder_event('error')
    assert [rig.at(t) for t in (1.0, 1.25)] == [RED, OFF]


def test_playback_commands(rig):
    rig.light.on_playback_command('play_card')
    assert rig.at(0) == OFF

    for command, color in (('play', GREEN), ('resume', GREEN), ('pause', ORANGE), ('stop', ORANGE),
                           ('toggle', BLUE), ('next', BLUE), ('prev', BLUE)):
        rig.clock.now = 100.0
        rig.light.on_playback_command(command)
        assert rig.at(0) == color, command


def test_volume_blinks_only_at_the_limits(rig):
    rig.light.on_volume_change(50, False, False)
    assert rig.at(0) == OFF

    rig.light.on_volume_change(100, False, True)
    assert [rig.at(t) for t in (0, 0.25, 0.5, 0.75)] == [ORANGE, OFF, ORANGE, OFF]


def test_writes_only_when_the_color_changes(rig):
    rig.light.set_running(True)

    rig.at(0)
    rig.at(1)
    rig.at(2)

    assert rig.device.writes == [WHITE]


def test_stop_switches_off_and_ignores_later_events(rig):
    rig.light.set_running(True)
    rig.at(0)

    rig.light.set_running(False)
    rig.light.signal('card_known')

    assert rig.device.color == OFF
    assert rig.at(0) == OFF


def test_render_thread_follows_the_events():
    device = FakeDevice()
    light = StatusLight(device, parse_config(None, 'StatusLight'))
    light.start()
    try:
        light.set_running(True)
        assert _wait_for(lambda: device.color == WHITE)
        light.on_recorder_event('saved')
        assert _wait_for(lambda: device.color == GREEN)
    finally:
        light.stop()

    assert device.color == OFF
    assert not light.is_alive


def _wait_for(condition, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(0.005)
    return False


# ---------------------------------------------------------------------------
# Configuration

def test_no_configuration_uses_the_defaults():
    assert parse_config(None, 'Light') == DEFAULTS
    assert DEFAULTS['running'] == Pattern(WHITE)
    assert DEFAULTS['recorder_saved'] == Pattern(GREEN, 'hold', seconds=1.5)


def test_a_color_keeps_the_default_pattern():
    patterns = parse_config({'running': 'blue', 'card_unknown': [255, 0, 255], 'recorder_armed': 'Yellow'}, 'Light')

    assert patterns['running'] == Pattern(BLUE)
    assert patterns['card_unknown'] == Pattern((1.0, 0.0, 1.0), 'blink', times=2)
    assert patterns['recorder_armed'].kind == 'flashing'


def test_a_mapping_changes_single_settings():
    patterns = parse_config({
        'card_unknown': {'color': 'purple', 'times': 3},
        'recorder_saved': {'seconds': 2},
        'play': {'pattern': 'hold', 'seconds': 0.5},
        'recorder_paused': {'pattern': 'solid'},
        'recorder_armed': {'on_time': 0.1, 'off_time': 0.4},
    }, 'Light')

    assert patterns['card_unknown'].times == 3
    assert patterns['card_unknown'].kind == 'blink'
    assert patterns['recorder_saved'] == Pattern(GREEN, 'hold', seconds=2.0)
    assert patterns['play'] == Pattern(GREEN, 'hold', seconds=0.5)
    assert patterns['recorder_paused'] == Pattern(RED)
    assert (patterns['recorder_armed'].on_time, patterns['recorder_armed'].off_time) == (0.1, 0.4)


@pytest.mark.parametrize('value', ['off', 'OFF', False, None])
def test_off_disables_an_event(value):
    patterns = parse_config({'volume_limit': value, 'running': value}, 'Light')

    assert patterns['volume_limit'] is None
    assert patterns['running'] is None


def test_disabled_events_show_nothing():
    rig = Rig({'running': 'off', 'card_known': 'off'})
    rig.light.set_running(True)
    rig.light.signal('card_known')
    assert rig.at(0) == OFF

    rig.light.set_recorder_state('recording')
    assert rig.at(0) == RED


@pytest.mark.parametrize('event, value', [
    ('running', 'pink'),
    ('running', [300, 0, 0]),
    ('running', [255, 0]),
    ('running', {'pattern': 'blink'}),
    ('card_known', {'pattern': 'solid'}),
    ('card_known', {'pattern': 'sparkle'}),
    ('card_known', {'times': 0}),
    ('card_known', {'times': 'twice'}),
    ('recorder_saved', {'seconds': -1}),
    ('recorder_armed', {'on_time': 0}),
    ('card_known', {'colour': 'red'}),
    ('card_known', 42),
])
def test_invalid_values_keep_the_default(event, value, caplog):
    with caplog.at_level(logging.ERROR):
        patterns = parse_config({event: value}, 'Light')

    assert patterns[event] == DEFAULTS[event]
    assert f"'{event}'" in caplog.text
    assert 'Light' in caplog.text


def test_unknown_events_are_logged(caplog):
    with caplog.at_level(logging.ERROR):
        patterns = parse_config({'card_swiped': 'red'}, 'Light')

    assert patterns == DEFAULTS
    assert "'card_swiped'" in caplog.text


def test_a_configuration_that_is_not_a_mapping_is_logged(caplog):
    with caplog.at_level(logging.ERROR):
        patterns = parse_config(['running', 'white'], 'Light')

    assert patterns == DEFAULTS
    assert 'status_light' in caplog.text
