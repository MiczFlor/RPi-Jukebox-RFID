import importlib
import sys
from types import SimpleNamespace

import pytest
from ruamel.yaml import YAML

import jukebox.cfghandler
import jukebox.plugs as plugs


@pytest.fixture
def cards(monkeypatch, tmp_path):
    monkeypatch.setattr(plugs, 'ALLOW_DIRECT_IMPORTS', True)
    module = sys.modules.get('components.rfid.cards') or importlib.import_module('components.rfid.cards')
    handler = jukebox.cfghandler.ConfigHandler('test_cards')
    path = tmp_path / 'cards.yaml'
    path.write_text(
        "'0001':\n"
        "    alias: play_card\n"
        "    args: [Music]\n"
        "    ignore_same_id_delay: true\n"
        "'0002':\n"
        "    alias: pause\n"
        "    nickname: Quiet\n"
        "'0003':\n"
        "    package: volume\n"
        "    plugin: ctrl\n"
        "    method: set_volume\n"
        "    args: [12]\n",
        encoding='utf-8')
    handler.load(str(path))
    published = []
    monkeypatch.setattr(module, 'cfg_cards', handler)
    monkeypatch.setattr(module.plugs, 'loaded_as', lambda module_name: 'cards')
    monkeypatch.setattr(module.publishing, 'get_publisher',
                        lambda: SimpleNamespace(send=lambda topic, value: published.append(topic)))
    return SimpleNamespace(module=module, published=published,
                           saved=lambda: YAML(typ='safe').load(path))


def test_list_cards_reports_only_set_nicknames(cards):
    listed = cards.module.list_cards()

    assert listed['0002']['nickname'] == 'Quiet'
    assert 'nickname' not in listed['0001']


def test_register_card_stores_a_trimmed_nickname(cards):
    cards.module.register_card('0009', 'pause', nickname='  Bedtime ')

    assert cards.saved()['0009'] == {'alias': 'pause', 'nickname': 'Bedtime'}


@pytest.mark.parametrize('nickname, expected', [
    (None, {'alias': 'play', 'nickname': 'Quiet'}),
    ('', {'alias': 'play'}),
    ('Loud', {'alias': 'play', 'nickname': 'Loud'}),
])
def test_overwriting_a_card_keeps_replaces_or_removes_the_nickname(cards, nickname, expected):
    cards.module.register_card('0002', 'play', overwrite=True, nickname=nickname)

    assert cards.saved()['0002'] == expected


@pytest.mark.parametrize('stored, expected', [
    (5, {'alias': 'play', 'nickname': '5'}),
    (None, {'alias': 'play'}),
])
def test_overwriting_a_card_accepts_hand_written_nicknames(cards, stored, expected):
    cards.module.cfg_cards['0002']['nickname'] = stored

    cards.module.register_card('0002', 'play', overwrite=True)

    assert cards.saved()['0002'] == expected


def test_set_card_nickname_leaves_the_rest_of_the_entry_unchanged(cards):
    before = cards.saved()

    cards.module.set_card_nickname('0001', 'Songs')
    cards.module.set_card_nickname('0003', 'Volume')

    after = cards.saved()
    assert after['0001'] == {**before['0001'], 'nickname': 'Songs'}
    assert after['0003'] == {**before['0003'], 'nickname': 'Volume'}
    assert cards.published == ['cards.database.has_changed'] * 2

    cards.module.set_card_nickname('0001', ' ')
    assert cards.saved()['0001'] == before['0001']


def test_set_card_nickname_requires_a_nickname(cards):
    before = cards.saved()

    with pytest.raises(TypeError):
        cards.module.set_card_nickname('0002')
    with pytest.raises(AttributeError):
        cards.module.set_card_nickname('0002', None)

    assert cards.saved() == before


def test_set_card_nickname_rejects_unknown_cards(cards):
    with pytest.raises(KeyError):
        cards.module.set_card_nickname('9999', 'Nobody')
    assert '9999' not in cards.saved()
