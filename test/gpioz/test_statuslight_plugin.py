import importlib
import logging
import sys
from types import SimpleNamespace

import pytest
from gpiozero.pins.mock import MockFactory, MockPWMPin

import jukebox.cfghandler
import jukebox.plugs as plugs
from components.gpio.gpioz.core.statuslight import DEFAULTS
from jukebox.callingback import CallbackHandler

RED = (1.0, 0.0, 0.0)
GREEN = (0.0, 1.0, 0.0)
BLUE = (0.0, 0.0, 1.0)
OFF = (0.0, 0.0, 0.0)


@pytest.fixture
def plugin(monkeypatch):
    monkeypatch.setattr(plugs, 'ALLOW_DIRECT_IMPORTS', True)
    name = 'components.gpio.gpioz.plugin.statuslight'
    return sys.modules.get(name) or importlib.import_module(name)


@pytest.fixture
def hooks(plugin, monkeypatch):
    import components.gpio.gpioz.plugin as gpioz
    import components.player as player
    import components.recorder.events as recorder_events
    import components.rfid.reader as reader
    import components.volume as volume

    log = logging.getLogger('test.statuslight')
    result = SimpleNamespace(**{key: CallbackHandler(key, log)
                                for key in ('running', 'cards', 'commands', 'volume', 'states', 'events')})
    monkeypatch.setattr(gpioz, 'service_is_running_callbacks', result.running)
    monkeypatch.setattr(reader, 'rfid_card_detect_callbacks', result.cards)
    monkeypatch.setattr(player, 'playback_command_callbacks', result.commands)
    monkeypatch.setattr(volume, 'volume_control', SimpleNamespace(on_volume_change_callbacks=result.volume),
                        raising=False)
    monkeypatch.setattr(recorder_events, 'state_callbacks', result.states)
    monkeypatch.setattr(recorder_events, 'event_callbacks', result.events)
    # Render by hand instead of in a thread
    monkeypatch.setattr(plugin.StatusLight, 'start', lambda self: None)
    monkeypatch.setattr(plugin, 'lights', [])
    configure(plugin, monkeypatch, {'running': 'blue'})
    return result


def configure(plugin, monkeypatch, status_light):
    cfg = jukebox.cfghandler.ConfigHandler('test_gpioz')
    cfg.config_dict({'output_devices': {'StatusLight': {'type': 'WS2812', 'status_light': status_light}}})
    monkeypatch.setattr(plugin, 'cfg_gpio', cfg)


def ws2812():
    from components.gpio.gpioz.core.output_devices import WS2812
    return WS2812(pin_factory=MockFactory(), name='StatusLight')


def shown(light, device):
    light.render()
    return tuple(device.color)


def test_connect_function_resolves_from_the_configuration(plugin):
    import components
    from misc import getattr_hierarchical

    assert getattr_hierarchical(components, 'gpio.gpioz.plugin.statuslight.connect') is plugin.connect


def test_status_light_follows_the_phoniebox(plugin, hooks):
    from components.rfid.reader import RfidCardDetectState
    device = ws2812()
    plugin.connect(device)
    [light] = plugin.lights

    hooks.running.run_callbacks(1)
    assert shown(light, device) == BLUE

    hooks.cards.run_callbacks('0815', RfidCardDetectState.isUnkown)
    assert shown(light, device) == RED
    hooks.cards.run_callbacks('0815', RfidCardDetectState.isRegistered)
    assert shown(light, device) == GREEN

    hooks.commands.run_callbacks('next')
    assert shown(light, device) == BLUE
    hooks.volume.run_callbacks(100, False, True)
    assert shown(light, device) == DEFAULTS['volume_limit'].color

    hooks.states.run_callbacks('recording')
    hooks.events.run_callbacks('saved')
    assert shown(light, device) == GREEN

    hooks.running.run_callbacks(0)
    assert shown(light, device) == OFF


def test_received_cards_show_nothing(plugin, hooks):
    from components.rfid.reader import RfidCardDetectState
    device = ws2812()
    plugin.connect(device)
    [light] = plugin.lights

    hooks.cards.run_callbacks('0815', RfidCardDetectState.received)

    assert shown(light, device) == OFF


def test_rgbled_works_as_status_light(plugin, hooks):
    from components.gpio.gpioz.core.output_devices import RGBLED
    device = RGBLED(red=5, green=6, blue=13, pin_factory=MockFactory(pin_class=MockPWMPin), name='StatusLight')
    plugin.connect(device)
    [light] = plugin.lights

    hooks.running.run_callbacks(1)

    assert shown(light, device) == BLUE


def test_devices_without_color_are_rejected(plugin, hooks, caplog):
    from components.gpio.gpioz.core.output_devices import LED
    device = LED(pin=17, pin_factory=MockFactory(), name='StatusLED')

    with caplog.at_level(logging.ERROR):
        plugin.connect(device)

    assert plugin.lights == []
    assert 'StatusLED' in caplog.text and 'LED' in caplog.text
    hooks.running.run_callbacks(1)
    assert not device.is_lit


def test_a_missing_event_source_does_not_stop_the_others(plugin, hooks, monkeypatch, caplog):
    import components.volume as volume
    monkeypatch.delattr(volume, 'volume_control', raising=False)
    device = ws2812()

    with caplog.at_level(logging.ERROR):
        plugin.connect(device)

    [light] = plugin.lights
    assert 'volume' in caplog.text
    hooks.running.run_callbacks(1)
    assert shown(light, device) == BLUE


def test_status_light_without_configuration_uses_the_defaults(plugin, hooks, monkeypatch):
    configure(plugin, monkeypatch, None)
    device = ws2812()
    plugin.connect(device)
    [light] = plugin.lights

    hooks.running.run_callbacks(1)

    assert shown(light, device) == (1.0, 1.0, 1.0)
