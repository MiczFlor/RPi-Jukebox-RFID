from components.recorder.cardkinds import card_ids_by_folder, classify, recording_folder
from components.recorder.state import CardKind
from components.rpc_command_alias import cmd_alias_definitions


def exists(*folders):
    return lambda folder: folder in folders


def test_recorder_aliases_point_to_the_plugin():
    assert {alias: (cmd_alias_definitions[alias]['package'], cmd_alias_definitions[alias]['plugin'])
            for alias in ('recorder_start', 'recorder_erase', 'play_recording')} == {
        'recorder_start': ('recorder', 'arm_record'),
        'recorder_erase': ('recorder', 'arm_erase'),
        'play_recording': ('recorder', 'play_recording'),
    }


def test_unknown_card_is_free():
    assert classify(None, exists()) == (CardKind.FREE, None)


def test_recorder_command_cards():
    assert classify({'alias': 'recorder_start'}, exists()) == (CardKind.RECORD, None)
    assert classify({'alias': 'recorder_erase'}, exists()) == (CardKind.ERASER, None)


def test_recording_card_with_an_existing_folder():
    entry = {'alias': 'play_recording', 'args': ['Recordings/2026-12-21_153012']}
    assert classify(entry, exists('Recordings/2026-12-21_153012')) == (
        CardKind.RECORDING, 'Recordings/2026-12-21_153012')


def test_recording_card_with_a_missing_folder_is_free():
    entry = {'alias': 'play_recording', 'args': ['Recordings/gone']}
    assert classify(entry, exists()) == (CardKind.FREE, None)


def test_full_rpc_specifications_are_recognised():
    entry = {'package': 'recorder', 'plugin': 'play_recording', 'kwargs': {'folder': 'Recordings/a'}}
    assert recording_folder(entry) == 'Recordings/a'
    assert classify({'package': 'recorder', 'plugin': 'arm_record'}, exists()) == (CardKind.RECORD, None)


def test_scalar_args_are_accepted():
    assert recording_folder({'alias': 'play_recording', 'args': 'Recordings/a'}) == 'Recordings/a'


def test_music_and_other_cards():
    assert classify({'alias': 'play_card', 'args': ['Music']}, exists('Music')) == (CardKind.OTHER, None)
    assert classify({'package': 'recorder', 'plugin': 'get_state'}, exists()) == (CardKind.OTHER, None)
    assert recording_folder({'alias': 'play_card', 'args': ['Music']}) is None


def test_card_ids_by_folder():
    entries = {
        '1': {'alias': 'play_recording', 'args': ['Recordings/a']},
        '2': {'alias': 'play_card', 'args': ['Music']},
        3: {'alias': 'play_recording', 'args': ['Recordings/a']},
    }
    assert card_ids_by_folder(entries) == {'Recordings/a': ['1', '3']}
