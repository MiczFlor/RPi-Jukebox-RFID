"""Plugin entry point of the kid recorder (loaded as ``recorder``)

Kids record onto blank RFID cards, play recordings by tapping the card and erase them with an
Eraser card. Parents manage recordings in the Web App. See documentation/builders/recordings.md.
"""

import logging
import sys
from typing import Optional

import components.player
import jukebox.cfghandler
import jukebox.plugs as plugs
import jukebox.publishing as publishing
import jukebox.speaking_text

from . import events
from .capture import Capture
from .cardkinds import ALIAS_PLAY
from .feedback import EVENTS, Feedback
from .service import RecorderConfig, RecorderService
from .state import Policy, Timeouts
from .storage import RecordingStore

logger = logging.getLogger('jb.recorder')
cfg = jukebox.cfghandler.get_handler('jukebox')
cfg_cards = jukebox.cfghandler.get_handler('cards')

READER_MODULE = 'components.rfid.reader'
SOUND_DIR = '../../resources/audio/recorder'
DEFAULT_SPEECH_TEXTS = {
    'armed': 'Tap a free card to record',
    'start': 'Recording',
    'paused': 'Paused',
    'resumed': 'Recording',
    'saved': 'Saved',
    'cancelled': 'Cancelled',
    'nope': 'Not now',
    'card_full': 'This card already has a recording',
    'erase_armed': 'Tap the card to erase',
    'erase_confirm': 'Tap again to erase',
    'erased': 'Erased',
    'error': 'Something went wrong',
}

service: Optional[RecorderService] = None


class JukeboxHost:
    """Connects the recorder service to the other plugins"""

    @staticmethod
    def card_entries():
        with cfg_cards:
            return {str(card_id): entry for card_id, entry in cfg_cards.items()}

    @staticmethod
    def register_recording(card_id, folder):
        plugs.call('cards', 'register_card', args=[card_id, ALIAS_PLAY],
                   kwargs={'args': [folder], 'overwrite': True})

    @staticmethod
    def delete_card(card_id):
        plugs.call('cards', 'delete_card', args=[card_id])

    @staticmethod
    def rescan(folder, wait=True):
        plugs.call_ignore_errors('player', 'ctrl', 'update_wait' if wait else 'update', kwargs={'folder': folder})

    @staticmethod
    def play_folder(folder):
        plugs.call('player', 'ctrl', 'play_card', args=[folder])

    @staticmethod
    def player_is_playing():
        status = plugs.call_ignore_errors('player', 'ctrl', 'playerstatus') or {}
        return status.get('state') == 'play'

    @staticmethod
    def pause_player_if_playing():
        if JukeboxHost.player_is_playing():
            plugs.call_ignore_errors('player', 'ctrl', 'pause')

    @staticmethod
    def publish(topic, payload):
        publishing.get_publisher().send(topic, payload)


def _setting(*keys, default):
    return cfg.setndefault('recorder', *keys, value=default)


def _policy() -> Policy:
    value = _setting('other_cards', default=Policy.BLOCK.value)
    try:
        return Policy(value)
    except ValueError:
        logger.warning(f"Invalid recorder.other_cards '{value}'; using 'block'")
        return Policy.BLOCK


def _play_sound(path):
    plugs.call_ignore_errors('jingle', 'play', args=[path])


def _with_event_callbacks(feedback):
    """Run the event callbacks before *feedback* plays the sound of an event"""
    def run(event):
        events.event_callbacks.run_callbacks(event)
        feedback(event)
    return run


def _build_service() -> RecorderService:
    library_root = components.player.get_music_library_path()
    if library_root is None:
        raise RuntimeError('Cannot determine the music library path, which the recorder needs')
    device = _setting('device', default='default')
    sample_rate = int(_setting('sample_rate', default=22050))
    store = RecordingStore(
        library_root,
        _setting('library_folder', default='Recordings'),
        _setting('work_dir', default='../../shared/recordings/work'),
        _setting('trash_dir', default='../../shared/recordings/trash'),
        sample_rate=sample_rate,
        min_duration_sec=float(_setting('min_duration_sec', default=1)),
        retention_days=int(_setting('trash_retention_days', default=30)))
    feedback = Feedback(
        {event: _setting('sounds', event, default=f'{SOUND_DIR}/{event}.wav') for event in EVENTS},
        {event: _setting('speech_texts', event, default=DEFAULT_SPEECH_TEXTS[event]) for event in EVENTS},
        speech_enabled=bool(_setting('speech', default=False)),
        play_sound=_play_sound,
        say=jukebox.speaking_text.say)
    timeouts = Timeouts(
        arm=float(_setting('arm_timeout_sec', default=15)),
        pause=float(_setting('pause_timeout_sec', default=120)),
        confirm=float(_setting('erase_confirm_timeout_sec', default=10)),
        min_stop_after=float(_setting('min_stop_after_sec', default=2)))
    config = RecorderConfig(
        max_duration_sec=int(_setting('max_duration_sec', default=300)),
        min_free_space_mb=float(_setting('min_free_space_mb', default=50)),
        policy=_policy(),
        timeouts=timeouts,
        check_capture_device=(device == 'default'))
    return RecorderService(config, store, _with_event_callbacks(feedback), JukeboxHost(),
                           capture_factory=lambda on_exit: Capture(device, sample_rate, on_exit=on_exit),
                           on_state=events.state_callbacks.run_callbacks)


def _reader():
    return sys.modules.get(READER_MODULE)


def _service() -> RecorderService:
    if service is None:
        raise RuntimeError('The recorder is disabled (recorder.enable: false) or failed to start')
    return service


@plugs.initialize
def initialize():
    global service
    if not _setting('enable', default=True):
        logger.info('The recorder is disabled (recorder.enable: false)')
        return
    service = _build_service()
    components.player.playback_command_callbacks.register(service.on_playback_command)


@plugs.finalize
def finalize():
    if service is None:
        return
    reader = _reader()
    if reader is None:
        logger.warning('The RFID reader is not loaded, so recorder cards cannot be used')
    else:
        reader.set_card_claimant(service.claim)
    service.start()


@plugs.atexit
def atexit(**ignored_kwargs):
    if service is None:
        return
    reader = _reader()
    if reader is not None:
        reader.set_card_claimant(None)
    service.shutdown()


@plugs.register
def arm_record():
    """Record card: arm the recorder, then tap a free card to record onto it

    While armed, tap again to cancel. While recording, tap to pause or resume."""
    _service().arm_record()


@plugs.register
def arm_erase():
    """Eraser card: tap a recording card next, then tap it again to erase the recording"""
    _service().arm_erase()


@plugs.register
def cancel():
    """Cancel the recorder session. An active recording is saved"""
    _service().cancel()


@plugs.register
def play_recording(folder: str):
    """Play a recording

    :param folder: Recording folder relative to the music library, e.g. Recordings/2026-12-21_153012"""
    _service().play_recording(folder)


@plugs.register
def get_state():
    """Get the recorder state: enabled, state, card_id, elapsed_sec, max_duration_sec"""
    if service is None:
        return {'enabled': False, 'state': 'idle', 'card_id': None, 'elapsed_sec': 0, 'max_duration_sec': 0}
    return service.get_state()


@plugs.register
def list_recordings():
    """List all recordings, including the trash, newest first"""
    return _service().list_recordings()


@plugs.register
def delete_recording(recording_id: str):
    """Move a recording to the trash and free all cards that play it"""
    _service().delete_recording(recording_id)


@plugs.register
def restore_recording(recording_id: str):
    """Restore a recording from the trash as unassigned recording. Returns its folder"""
    return _service().restore_recording(recording_id)


@plugs.register
def purge_recording(recording_id: str):
    """Delete a recording from the trash permanently"""
    _service().purge_recording(recording_id)
