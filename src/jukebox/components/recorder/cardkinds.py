"""Classify card database entries for the recorder"""

import logging
from typing import Callable, Dict, List, Mapping, Optional, Tuple

import jukebox.utils as utils

from .state import CardKind

logger = logging.getLogger('jb.recorder.cards')

ALIAS_RECORD = 'recorder_start'
ALIAS_ERASER = 'recorder_erase'
ALIAS_PLAY = 'play_recording'

_PACKAGE = 'recorder'
_PLAY_PLUGIN = 'play_recording'
_KIND_BY_PLUGIN = {
    'arm_record': CardKind.RECORD,
    'arm_erase': CardKind.ERASER,
}


def _decode(entry: Optional[Mapping]) -> Optional[dict]:
    if not entry:
        return None
    return utils.decode_rpc_command(entry, logger)


def _folder_of(action: dict) -> Optional[str]:
    kwargs = action.get('kwargs') or {}
    if 'folder' in kwargs:
        return kwargs['folder']
    args = action.get('args')
    if isinstance(args, (list, tuple)):
        return args[0] if args else None
    return args


def recording_folder(entry: Optional[Mapping]) -> Optional[str]:
    """Return the library folder of a ``play_recording`` card entry, else None"""
    action = _decode(entry)
    if action is None or action['package'] != _PACKAGE or action['plugin'] != _PLAY_PLUGIN:
        return None
    return _folder_of(action)


def classify(entry: Optional[Mapping], folder_exists: Callable[[str], bool]) -> Tuple[CardKind, Optional[str]]:
    """Return the card kind and, for recording cards, the recording folder

    A ``play_recording`` card whose folder no longer exists counts as free, so it can be recorded onto again."""
    action = _decode(entry)
    if action is None:
        return CardKind.FREE, None
    if action['package'] != _PACKAGE:
        return CardKind.OTHER, None
    if action['plugin'] in _KIND_BY_PLUGIN:
        return _KIND_BY_PLUGIN[action['plugin']], None
    if action['plugin'] == _PLAY_PLUGIN:
        folder = _folder_of(action)
        if folder and folder_exists(folder):
            return CardKind.RECORDING, folder
        return CardKind.FREE, None
    return CardKind.OTHER, None


def card_ids_by_folder(entries: Mapping) -> Dict[str, List[str]]:
    """Map every recording folder to the IDs of the cards that play it"""
    result: Dict[str, List[str]] = {}
    for card_id, entry in entries.items():
        folder = recording_folder(entry)
        if folder:
            result.setdefault(folder, []).append(str(card_id))
    return result
