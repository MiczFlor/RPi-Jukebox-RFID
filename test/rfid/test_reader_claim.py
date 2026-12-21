import importlib
import logging
import sys
import types
from types import SimpleNamespace

import pytest

import jukebox.cfghandler
import jukebox.plugs as plugs


class FakeReader:
    card_ids = []

    def __init__(self, reader_cfg_key):
        self._card_ids = list(type(self).card_ids)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._card_ids)

    def stop(self):
        pass


@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr(plugs, 'ALLOW_DIRECT_IMPORTS', True)
    module = sys.modules.get('components.rfid.reader') or importlib.import_module('components.rfid.reader')
    yield module
    module.set_card_claimant(None)


@pytest.fixture
def rig(reader, monkeypatch):
    hardware = types.ModuleType('components.rfid.hardware.fake_claim.fake_claim')
    hardware.ReaderClass = FakeReader
    monkeypatch.setitem(sys.modules, 'components.rfid.hardware.fake_claim.fake_claim', hardware)
    cfg_rfid = jukebox.cfghandler.ConfigHandler('test_rfid')
    cfg_rfid.config_dict({'rfid': {'readers': {'test': {
        'module': 'fake_claim', 'same_id_delay': 0,
        'place_not_swipe': {'enabled': False, 'card_removal_action': {'alias': 'pause'}}}}}})
    monkeypatch.setattr(reader, 'cfg_rfid', cfg_rfid)

    result = SimpleNamespace(actions=[], published=[], callbacks=[])
    monkeypatch.setattr(reader.plugs, 'loaded_as', lambda module_name: 'rfid')
    monkeypatch.setattr(reader.plugs, 'call_ignore_errors',
                        lambda *args, **kwargs: result.actions.append(args[:3]))
    monkeypatch.setattr(reader.publishing, 'get_publisher',
                        lambda: SimpleNamespace(send=lambda topic, value: result.published.append(value)))
    monkeypatch.setattr(reader.rfid_card_detect_callbacks, 'run_callbacks',
                        lambda card_id, state: result.callbacks.append((card_id, state.name)))

    def run(cards, card_ids):
        cfg_cards = jukebox.cfghandler.ConfigHandler('test_cards')
        cfg_cards.config_dict(cards)
        monkeypatch.setattr(reader, 'cfg_cards', cfg_cards)
        FakeReader.card_ids = card_ids
        runner = reader.ReaderRunner('test')
        runner._cancel.wait = lambda timeout=None: False
        runner.run()
        return result

    result.run = run
    return result


CARDS = {'music': {'alias': 'play_card', 'args': ['Music']}}


def test_without_claimant_cards_act_normally(rig):
    result = rig.run(CARDS, ['music', 'blank'])

    assert result.actions == [('player', 'ctrl', 'play_card')]
    assert result.callbacks == [
        ('music', 'received'), ('music', 'isRegistered'), ('blank', 'received'), ('blank', 'isUnkown')]
    assert result.published == ['music', 'blank']


def test_claimed_taps_skip_the_card_action(rig, reader):
    seen = []
    reader.set_card_claimant(lambda card_id, entry: seen.append((card_id, entry)) or True)

    result = rig.run(CARDS, ['music', 'blank'])

    assert seen == [('music', {'alias': 'play_card', 'args': ['Music']}), ('blank', None)]
    assert result.actions == []
    assert result.callbacks == [('music', 'received'), ('blank', 'received')]
    assert result.published == ['music', 'blank']


def test_declined_taps_act_normally(rig, reader):
    reader.set_card_claimant(lambda card_id, entry: False)

    result = rig.run(CARDS, ['music'])

    assert result.actions == [('player', 'ctrl', 'play_card')]


def test_failing_claimant_is_logged_and_ignored(rig, reader, caplog):
    def broken(card_id, entry):
        raise RuntimeError('boom')

    reader.set_card_claimant(broken)

    with caplog.at_level(logging.ERROR):
        result = rig.run(CARDS, ['music'])

    assert result.actions == [('player', 'ctrl', 'play_card')]
    assert 'Card claimant failed' in caplog.text
