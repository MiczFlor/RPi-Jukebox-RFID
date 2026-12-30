import threading
import time

import pytest

from components.recorder.service import TOPIC_RECORDINGS, TOPIC_STATE, RecorderConfig, RecorderService
from components.recorder.state import Policy, State, Timeouts
from components.recorder.storage import RecordingStore

RATE = 100
NOW = 1_800_000_000.0


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeCapture:
    def __init__(self, on_exit):
        self.on_exit = on_exit
        self.running = False
        self.starts = []
        self.seconds_per_start = 2.0
        self.fail_start = False

    def start(self, raw_path, max_seconds):
        if self.fail_start:
            raise OSError('device busy')
        self.running = True
        self.starts.append(max_seconds)
        with open(raw_path, 'ab') as raw:
            raw.write(b'\x01\x00' * int(RATE * self.seconds_per_start))

    def stop(self, timeout=2.0):
        self.running = False

    def exit_by_itself(self, reached_limit):
        self.running = False
        self.on_exit(reached_limit)


class FakeTimer:
    def __init__(self, registry, seconds, function, args=()):
        self.seconds = seconds
        self.function = function
        self.args = args
        self.cancelled = False
        self.daemon = False
        registry.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        self.function(*self.args)


class FakeHost:
    def __init__(self):
        self.cards = {
            'R': {'alias': 'recorder_start'},
            'E': {'alias': 'recorder_erase'},
            'M': {'alias': 'play_card', 'args': ['Music']},
        }
        self.calls = []
        self.published = []
        self.fail_register = False
        self.playing = False

    def card_entries(self):
        return dict(self.cards)

    def register_recording(self, card_id, folder):
        if self.fail_register:
            raise KeyError('card database is read-only')
        self.cards[card_id] = {'alias': 'play_recording', 'args': [folder]}
        self.calls.append(('register', card_id, folder))

    def delete_card(self, card_id):
        del self.cards[card_id]
        self.calls.append(('delete', card_id))

    def rescan(self, folder, wait=True):
        self.calls.append(('rescan', folder, wait))

    def play_folder(self, folder):
        self.calls.append(('play', folder))

    def pause_player_if_playing(self):
        self.calls.append(('pause_player',))
        self.playing = False

    def player_is_playing(self):
        return self.playing

    def publish(self, topic, payload):
        self.published.append((topic, payload))


class Rig:
    """A recorder service with fakes for capture, timers, threads and the jukebox"""

    def __init__(self, tmp_path, spawn=None, **config):
        self.clock = Clock()
        self.sounds = []
        self.states = []
        #: Sounds and state reports in their order
        self.timeline = []
        self.host = FakeHost()
        self.timers = []
        self.spawned = []
        self.device_available = True
        self.store = RecordingStore(tmp_path / 'library', 'Recordings', tmp_path / 'work', tmp_path / 'trash',
                                    sample_rate=RATE, min_duration_sec=1, retention_days=30,
                                    now=lambda: NOW + self.clock.now)
        settings = {'max_duration_sec': 300, 'min_free_space_mb': 0, 'policy': Policy.BLOCK,
                    'timeouts': Timeouts(arm=15, pause=120, confirm=10, min_stop_after=2),
                    'check_capture_device': False, **config}
        self.service = RecorderService(
            RecorderConfig(**settings), self.store, self._sound, self.host,
            capture_factory=self._capture, clock=self.clock,
            timer_factory=lambda *args, **kwargs: FakeTimer(self.timers, *args, **kwargs),
            spawn=spawn or self._spawn, capture_device_available=lambda: self.device_available,
            tick_seconds=None, shutdown_timeout=5, on_state=self._state)

    def _sound(self, event):
        self.sounds.append(event)
        self.timeline.append(('sound', event))

    def _state(self, state):
        self.states.append(state)
        self.timeline.append(('state', state))

    def _capture(self, on_exit):
        self.capture = FakeCapture(on_exit)
        return self.capture

    def _spawn(self, job, name):
        self.spawned.append(name)
        job()

    def swipe(self, card_id):
        """Simulate the RFID reader: the claimant first, then the card action"""
        entry = self.host.cards.get(card_id)
        if self.service.claim(card_id, entry):
            return 'claimed'
        alias = (entry or {}).get('alias')
        if alias == 'recorder_start':
            self.service.arm_record()
        elif alias == 'recorder_erase':
            self.service.arm_erase()
        elif alias == 'play_recording':
            self.service.play_recording(entry['args'][0])
        elif entry is not None:
            self.host.calls.append(('action', card_id))
        return 'action'

    def start_recording(self, card_id='C1'):
        self.swipe('R')
        self.swipe(card_id)
        self.clock.now += 3

    def record(self, card_id='C1'):
        self.start_recording(card_id)
        self.swipe(card_id)
        return self.host.cards[card_id]['args'][0]

    def fire_timer(self):
        [timer for timer in self.timers if not timer.cancelled][-1].fire()


def started(tmp_path, **config):
    rig = Rig(tmp_path, **config)
    rig.service.start()
    return rig


@pytest.fixture
def rig(tmp_path):
    return started(tmp_path)


def test_records_onto_a_free_card(rig, tmp_path):
    assert rig.swipe('R') == 'action'
    assert rig.service.state is State.ARMED
    assert rig.host.calls == [('pause_player',)]

    assert rig.swipe('C1') == 'claimed'
    assert rig.capture.running
    assert rig.capture.starts == [300]

    rig.clock.now += 3
    assert rig.swipe('C1') == 'claimed'

    folder = rig.host.cards['C1']['args'][0]
    assert rig.sounds == ['armed', 'start', 'saved']
    assert rig.service.state is State.IDLE
    assert (tmp_path / 'library' / folder / 'recording.wav').is_file()
    assert ('rescan', 'Recordings', True) in rig.host.calls
    assert any(topic == TOPIC_RECORDINGS for topic, _ in rig.host.published)
    assert rig.spawned == ['RecorderFinalize']


def test_state_changes_are_published(rig):
    rig.swipe('R')
    rig.swipe('C1')

    states = [payload['state'] for topic, payload in rig.host.published if topic == TOPIC_STATE]
    assert states == ['idle', 'armed', 'recording']


def test_each_state_is_reported_once_before_its_sound(rig):
    rig.record()

    assert rig.timeline == [
        ('state', 'idle'),
        ('state', 'armed'), ('sound', 'armed'),
        ('state', 'recording'), ('sound', 'start'),
        ('state', 'saving'), ('sound', 'saved'),
        ('state', 'idle'),
    ]


def test_pausing_is_reported_before_the_pause_sound(rig):
    rig.start_recording()

    rig.swipe('R')

    assert rig.timeline[-2:] == [('state', 'paused'), ('sound', 'paused')]


def test_a_failing_state_callback_does_not_stop_the_recorder(rig, monkeypatch):
    def fail(state):
        raise RuntimeError('LED gone')

    monkeypatch.setattr(rig.service, '_on_state', fail)

    rig.swipe('R')

    assert rig.service.state is State.ARMED
    assert rig.sounds == ['armed']


def test_recording_card_plays_when_idle(rig):
    folder = rig.record()

    rig.swipe('C1')

    assert rig.host.calls[-1] == ('play', folder)


def test_double_read_right_after_start_is_ignored(rig):
    rig.swipe('R')
    rig.swipe('C1')
    rig.clock.now += 1

    assert rig.swipe('C1') == 'claimed'
    assert rig.service.state is State.RECORDING


def test_record_card_pauses_and_resumes(rig):
    rig.start_recording()

    rig.swipe('R')
    assert rig.service.state is State.PAUSED
    assert not rig.capture.running

    rig.swipe('R')
    assert rig.capture.running
    assert rig.capture.starts == [300, 298]

    rig.swipe('C1')
    [item] = rig.service.list_recordings()
    assert item['duration_sec'] == 4.0
    assert rig.sounds == ['armed', 'start', 'paused', 'resumed', 'saved']


def test_pause_timeout_saves(rig):
    rig.start_recording()
    rig.swipe('R')

    rig.fire_timer()

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'saved'


def test_arm_timeout_cancels(rig):
    rig.swipe('R')

    rig.fire_timer()

    assert rig.service.state is State.IDLE
    assert rig.sounds == ['armed', 'cancelled']


def test_card_with_a_recording_is_full(rig):
    rig.record()
    rig.swipe('R')

    assert rig.swipe('C1') == 'claimed'
    assert rig.sounds[-1] == 'card_full'
    assert rig.service.state is State.ARMED


def test_music_card_is_blocked_while_armed(rig):
    rig.swipe('R')

    assert rig.swipe('M') == 'claimed'
    assert ('action', 'M') not in rig.host.calls
    assert rig.sounds[-1] == 'nope'


def test_music_card_interrupts_and_saves_silently(tmp_path):
    rig = started(tmp_path, policy=Policy.INTERRUPT)
    rig.start_recording()

    assert rig.swipe('M') == 'action'

    assert rig.host.calls[-1] == ('action', 'M')
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds == ['armed', 'start']


def test_player_command_ends_the_session_silently(rig):
    rig.start_recording()

    rig.service.on_playback_command('next')

    assert rig.service.state is State.IDLE
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds == ['armed', 'start']


def test_player_command_cancels_arming(rig):
    rig.swipe('R')

    rig.service.on_playback_command('play')

    assert rig.service.state is State.IDLE
    assert rig.sounds == ['armed']


def test_too_short_recording_is_discarded(rig):
    rig.capture.seconds_per_start = 0.5
    rig.start_recording()

    rig.swipe('C1')

    assert 'C1' not in rig.host.cards
    assert rig.sounds[-1] == 'cancelled'
    assert rig.service.list_recordings() == []


def test_capture_start_failure_reports_an_error(rig, tmp_path):
    rig.capture.fail_start = True

    rig.swipe('R')
    rig.swipe('C1')

    assert rig.sounds == ['armed', 'start', 'error']
    assert rig.service.state is State.IDLE
    assert list((tmp_path / 'work').iterdir()) == []


def test_reaching_the_limit_saves(rig):
    rig.swipe('R')
    rig.swipe('C1')

    rig.capture.exit_by_itself(reached_limit=True)

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'saved'


def test_capture_crash_keeps_the_audio_and_reports(rig):
    rig.swipe('R')
    rig.swipe('C1')

    rig.capture.exit_by_itself(reached_limit=False)

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'error'


def test_resuming_at_the_limit_saves(tmp_path):
    rig = started(tmp_path, max_duration_sec=2)
    rig.start_recording()
    rig.swipe('R')

    rig.swipe('R')

    assert rig.capture.starts == [2]
    assert rig.sounds[-1] == 'saved'


def test_erase_with_confirmation(rig):
    rig.record()

    rig.swipe('E')
    assert rig.swipe('C1') == 'claimed'
    assert rig.sounds[-1] == 'erase_confirm'
    rig.swipe('C1')

    assert rig.sounds[-1] == 'erased'
    assert 'C1' not in rig.host.cards
    [item] = rig.service.list_recordings()
    assert item['status'] == 'trash'


def test_other_card_cancels_the_erase_confirmation(rig):
    rig.record()
    rig.swipe('E')
    rig.swipe('C1')

    rig.swipe('M')

    assert rig.sounds[-1] == 'cancelled'
    assert rig.host.cards['C1']['alias'] == 'play_recording'


def test_arming_needs_a_capture_device(tmp_path):
    rig = started(tmp_path, check_capture_device=True)
    rig.device_available = False

    rig.swipe('R')

    assert rig.sounds == ['error']
    assert rig.service.state is State.IDLE
    assert rig.host.calls == []


def test_arming_needs_free_space(tmp_path):
    rig = started(tmp_path, min_free_space_mb=10 ** 12)

    rig.swipe('R')

    assert rig.sounds == ['error']
    assert rig.service.state is State.IDLE


def test_stale_recording_card_is_recorded_onto(rig):
    rig.host.cards['C1'] = {'alias': 'play_recording', 'args': ['Recordings/gone']}
    rig.swipe('R')

    assert rig.swipe('C1') == 'claimed'
    assert rig.service.state is State.RECORDING
    rig.clock.now += 3
    rig.swipe('C1')

    assert rig.host.cards['C1']['args'][0] != 'Recordings/gone'


def test_card_taken_meanwhile_keeps_the_recording_unassigned(rig):
    rig.start_recording()
    rig.host.cards['C1'] = {'alias': 'play_card', 'args': ['Music']}

    rig.service.cancel()

    assert rig.host.cards['C1']['alias'] == 'play_card'
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'
    assert rig.sounds[-1] == 'saved'


def test_register_failure_keeps_the_recording_and_reports(rig):
    rig.host.fail_register = True
    rig.start_recording()

    rig.swipe('C1')

    assert rig.sounds[-1] == 'error'
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'


def test_playing_a_missing_recording_reports_an_error(rig):
    with pytest.raises(FileNotFoundError):
        rig.service.play_recording('Recordings/gone')

    assert rig.sounds == ['error']


def test_web_app_delete_restore_and_purge(rig):
    folder = rig.record()
    rig.host.cards['C2'] = {'alias': 'play_recording', 'args': [folder]}
    recording_id = folder.split('/')[1]

    rig.service.delete_recording(recording_id)
    assert 'C1' not in rig.host.cards
    assert 'C2' not in rig.host.cards

    assert rig.service.restore_recording(recording_id) == folder
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'

    rig.service.delete_recording(recording_id)
    rig.service.purge_recording(recording_id)
    assert rig.service.list_recordings() == []


def test_web_app_rejects_invalid_ids(rig):
    with pytest.raises(ValueError):
        rig.service.delete_recording('../../settings')


def test_interrupted_session_is_recovered_on_start(tmp_path):
    rig = Rig(tmp_path)
    session = rig.store.new_session('C9')
    session.raw_path.write_bytes(b'\x01\x00' * RATE * 3)

    rig.service.start()

    assert rig.host.cards['C9']['alias'] == 'play_recording'
    assert rig.sounds == []


def test_shutdown_saves_synchronously_without_waiting_for_mpd(rig):
    rig.start_recording()

    rig.service.shutdown()

    assert rig.spawned == []
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert ('rescan', 'Recordings', False) in rig.host.calls
    assert rig.sounds == ['armed', 'start']


def test_get_state_reports_the_elapsed_time(rig):
    rig.swipe('R')
    rig.swipe('C1')

    assert rig.service.get_state() == {
        'enabled': True, 'state': 'recording', 'card_id': 'C1', 'elapsed_sec': 2.0, 'max_duration_sec': 300}


def test_eraser_pauses_the_player(rig):
    rig.swipe('E')

    assert rig.host.calls == [('pause_player',)]
    assert rig.service.state is State.ERASE_ARMED


def test_record_card_switches_from_erasing_to_arming(rig):
    rig.swipe('E')

    assert rig.swipe('R') == 'claimed'

    assert rig.service.state is State.ARMED
    assert rig.sounds == ['erase_armed', 'armed']


def test_record_card_after_the_eraser_runs_the_pre_checks(tmp_path):
    rig = started(tmp_path, check_capture_device=True)
    rig.swipe('E')
    rig.device_available = False

    rig.swipe('R')

    assert rig.sounds == ['erase_armed', 'error']
    assert rig.service.state is State.ERASE_ARMED


@pytest.mark.parametrize('command', ['pause', 'stop'])
def test_pause_or_stop_while_nothing_plays_keeps_the_session(rig, command):
    rig.start_recording()

    rig.service.on_playback_command(command)

    assert rig.service.state is State.RECORDING


@pytest.mark.parametrize('command', ['pause', 'stop'])
def test_pause_or_stop_while_music_plays_ends_the_session(rig, command):
    rig.swipe('R')
    rig.host.playing = True

    rig.service.on_playback_command(command)

    assert rig.service.state is State.IDLE


def test_shutdown_waits_for_a_save_in_progress(tmp_path):
    def slow_spawn(job, name):
        def run():
            time.sleep(0.3)
            job()
        threading.Thread(target=run, daemon=True).start()

    rig = Rig(tmp_path, spawn=slow_spawn)
    rig.service.start()
    rig.start_recording()
    rig.service.on_playback_command('next')
    assert rig.service.state is State.SAVING

    rig.service.shutdown()

    assert rig.service.state is State.IDLE
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert ('rescan', 'Recordings', False) in rig.host.calls


def test_feedback_is_silent_once_shutting_down(rig):
    rig.start_recording()
    rig.service.shutdown()

    rig.capture.exit_by_itself(reached_limit=False)

    assert rig.sounds == ['armed', 'start']


def test_pausing_during_the_start_sound_still_records(rig):
    rig.swipe('R')
    original = rig.sounds.append

    def pause_during_start(event):
        original(event)
        if event == 'start':
            rig.service.arm_record()

    rig.service._feedback = pause_during_start
    rig.swipe('C1')
    assert rig.service.state is State.PAUSED
    assert not rig.capture.running

    rig.swipe('R')

    assert rig.service.state is State.RECORDING
    assert rig.capture.running
    rig.clock.now += 3
    rig.swipe('C1')
    assert rig.host.cards['C1']['alias'] == 'play_recording'


def test_a_stale_timer_does_not_cancel_the_next_state(rig):
    rig.swipe('R')
    stale = rig.timers[-1]
    rig.swipe('E')

    stale.fire()

    assert rig.service.state is State.ERASE_ARMED


def test_erasing_does_not_wait_for_the_rescan(rig):
    rig.record()
    rig.swipe('E')
    rig.swipe('C1')
    rig.swipe('C1')

    assert rig.host.calls[-1] == ('rescan', 'Recordings', False)
