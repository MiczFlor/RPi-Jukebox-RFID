import importlib
import logging
import sys
from pathlib import Path

import pytest
from ruamel.yaml import YAML

import jukebox.cfghandler
import jukebox.plugs as plugs
from jukebox.callingback import CallbackHandler
from components.recorder.feedback import EVENTS
from components.recorder.state import Policy

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope='module')
def plugin_module():
    previous = plugs.ALLOW_DIRECT_IMPORTS
    plugs.ALLOW_DIRECT_IMPORTS = True
    try:
        return sys.modules.get('components.recorder.plugin') or importlib.import_module(
            'components.recorder.plugin')
    finally:
        plugs.ALLOW_DIRECT_IMPORTS = previous


@pytest.fixture
def configure(plugin_module, monkeypatch, tmp_path):
    def apply(**settings):
        handler = jukebox.cfghandler.ConfigHandler('recorder_test')
        handler.config_dict({'recorder': {'work_dir': str(tmp_path / 'work'),
                                          'trash_dir': str(tmp_path / 'trash'), **settings}})
        monkeypatch.setattr(plugin_module, 'cfg', handler)
        monkeypatch.setattr(plugin_module.components.player, 'get_music_library_path',
                            lambda: str(tmp_path / 'library'))
        return handler

    return apply


def test_build_service_reads_the_configuration(plugin_module, configure):
    handler = configure(other_cards='interrupt', max_duration_sec=60, device='hw:1,0', arm_timeout_sec=20)

    service = plugin_module._build_service()

    assert service.config.policy is Policy.INTERRUPT
    assert service.config.max_duration_sec == 60
    assert service.config.timeouts.arm == 20
    assert service.config.check_capture_device is False
    assert handler.getn('recorder', 'sounds', 'start') == '../../resources/audio/recorder/start.wav'
    assert handler.getn('recorder', 'speech_texts', 'saved') == 'Saved'


def test_service_reports_states_and_events_to_the_callbacks(plugin_module, configure, monkeypatch):
    configure()
    calls = []
    for name in ('state_callbacks', 'event_callbacks'):
        handler = CallbackHandler(name, logging.getLogger('test.recorder'))
        handler.register(lambda value, name=name: calls.append((name, value)))
        monkeypatch.setattr(plugin_module.events, name, handler)

    service = plugin_module._build_service()
    service._on_state('armed')
    service._feedback('saved')

    assert calls == [('state_callbacks', 'armed'), ('event_callbacks', 'saved')]


def test_event_callbacks_run_before_the_sound(plugin_module, monkeypatch):
    calls = []
    handler = CallbackHandler('event_callbacks', logging.getLogger('test.recorder'))
    handler.register(lambda event: calls.append(('callback', event)))
    monkeypatch.setattr(plugin_module.events, 'event_callbacks', handler)

    feedback = plugin_module._with_event_callbacks(lambda event: calls.append(('sound', event)))
    feedback('start')

    assert calls == [('callback', 'start'), ('sound', 'start')]


def test_an_invalid_policy_falls_back_to_block(plugin_module, configure):
    configure(other_cards='sometimes')

    assert plugin_module._build_service().config.policy is Policy.BLOCK


def test_a_disabled_recorder_reports_idle_and_refuses_commands(plugin_module, monkeypatch):
    monkeypatch.setattr(plugin_module, 'service', None)

    assert plugin_module.get_state() == {
        'enabled': False, 'state': 'idle', 'card_id': None, 'elapsed_sec': 0, 'max_duration_sec': 0}
    with pytest.raises(RuntimeError, match='disabled'):
        plugin_module.arm_record()


def test_default_configuration_loads_the_plugin_and_every_sound():
    config = YAML(typ='safe').load(ROOT / 'resources' / 'default-settings' / 'jukebox.default.yaml')

    assert config['modules']['named']['recorder'] == 'recorder.plugin'
    recorder = config['recorder']
    assert set(recorder['sounds']) == set(EVENTS)
    assert set(recorder['speech_texts']) == set(EVENTS)
    for path in recorder['sounds'].values():
        assert (ROOT / 'src' / 'jukebox' / path).resolve().is_file()


def test_default_speech_texts_match_the_default_configuration(plugin_module):
    config = YAML(typ='safe').load(ROOT / 'resources' / 'default-settings' / 'jukebox.default.yaml')

    assert config['recorder']['speech_texts'] == plugin_module.DEFAULT_SPEECH_TEXTS
