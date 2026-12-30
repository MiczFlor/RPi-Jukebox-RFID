"""Recorder orchestration: ties the state machine to capture, storage, feedback and the jukebox

Threading rules. The plugs module serializes all plugin calls with one global lock, and card
actions, RPC calls and the playback-command callbacks run while a thread holds it.

* ``self._lock`` guards the state machine, the capture process and the current session.
* Never call into the jukebox (host or feedback) while holding ``self._lock``. Capture start and
  stop and file operations are fine under the lock.
* Never wait for another thread from :meth:`on_playback_command`: the finalize worker needs the
  plugs lock to register the card.
"""

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from .capture import has_capture_device
from .cardkinds import card_ids_by_folder, classify
from .state import (CancelTimer, CardKind, Decision, Erase, Finalize, PauseCapture, Policy, RecorderMachine,
                    ResumeCapture, Sound, StartCapture, StartTimer, State, Timeouts)
from .storage import RecordingStore, Session

logger = logging.getLogger('jb.recorder')

TOPIC_STATE = 'recorder.state'
TOPIC_RECORDINGS = 'recorder.recordings.has_changed'

#: States in which the Record card arms the recorder
_ARMING_STATES = (State.IDLE, State.ERASE_ARMED, State.ERASE_CONFIRM)
#: Commands that change nothing while the player is not playing. They only end a session during playback
_PASSIVE_COMMANDS = ('pause', 'stop')


@dataclass(frozen=True)
class RecorderConfig:
    max_duration_sec: int = 300
    min_free_space_mb: float = 50
    policy: Policy = Policy.BLOCK
    timeouts: Timeouts = field(default_factory=Timeouts)
    #: Check ``arecord -l`` before arming. Only meaningful for the 'default' capture device
    check_capture_device: bool = True


def _spawn_thread(job: Callable[[], None], name: str) -> None:
    threading.Thread(target=job, name=name, daemon=True).start()


class RecorderService:
    """Runs the recorder. See the module docstring for the threading rules

    *host* connects to the rest of the jukebox: ``card_entries()``, ``register_recording(card_id, folder)``,
    ``delete_card(card_id)``, ``rescan(folder, wait)``, ``play_folder(folder)``,
    ``player_is_playing()``, ``pause_player_if_playing()`` and ``publish(topic, payload)``.
    *feedback* is called with an event name from :data:`feedback.EVENTS`.
    *capture_factory* is called with the capture exit callback and returns a :class:`capture.Capture`.
    *on_state* is called with the state name whenever the state changes, before the sound of the change.
    """

    def __init__(self, config: RecorderConfig, store: RecordingStore, feedback: Callable[[str], None], host,
                 *, capture_factory, clock: Callable[[], float] = time.monotonic,
                 timer_factory=threading.Timer, spawn=_spawn_thread,
                 capture_device_available: Callable[[], bool] = has_capture_device,
                 tick_seconds: Optional[float] = 1.0, shutdown_timeout: float = 10.0,
                 on_state: Optional[Callable[[str], None]] = None):
        self.config = config
        self._store = store
        self._feedback = feedback
        self._host = host
        self._clock = clock
        self._timer_factory = timer_factory
        self._spawn = spawn
        self._capture_device_available = capture_device_available
        self._tick_seconds = tick_seconds
        self._shutdown_timeout = shutdown_timeout
        self._on_state = on_state
        #: Serializes the state reports, so they arrive in order and each state once
        self._notify_lock = threading.RLock()
        self._notified_state: Optional[State] = None
        self._lock = threading.RLock()
        self._machine = RecorderMachine(config.policy, config.timeouts)
        self._capture = capture_factory(self._on_capture_exit)
        self._session: Optional[Session] = None
        self._timer = None
        self._timer_token = 0
        self._shutting_down = False
        #: Cleared while a recording is being saved
        self._saved = threading.Event()
        self._saved.set()
        self._stop_ticker = threading.Event()
        self._handlers = {
            Sound: self._do_sound,
            StartTimer: self._do_start_timer,
            CancelTimer: self._do_cancel_timer,
            StartCapture: self._do_start_capture,
            PauseCapture: self._do_pause_capture,
            ResumeCapture: self._do_resume_capture,
            Finalize: self._do_finalize,
            Erase: self._do_erase,
        }

    # ------------------------------------------------------------------
    # Lifecycle

    def start(self) -> None:
        """Create the folders, recover sessions interrupted by a power loss and purge old trash"""
        self._store.ensure_dirs()
        for session in self._store.pending_sessions():
            logger.info(f"Recovering the unfinished recording '{session.id}'")
            try:
                self._save_session(session, wait=True)
            except Exception:
                logger.exception(f"Recovering the recording '{session.id}' failed")
        self._store.purge_expired()
        if self._tick_seconds:
            _spawn_thread(self._tick, 'RecorderTicker')
        self._publish_state()

    def shutdown(self) -> None:
        """Save an active recording and stop the workers

        Saves silently and synchronously, and waits for a save already in progress (e.g. started by the
        player stop that precedes the plugin shutdown), while the cards and player plugins are still loaded.
        """
        self._stop_ticker.set()
        with self._lock:
            self._shutting_down = True
            effects = self._machine.abort()
        self._execute(effects)
        self._do_cancel_timer()
        if not self._saved.wait(self._shutdown_timeout):
            logger.error(f"Saving the recording did not finish within {self._shutdown_timeout} s")

    # ------------------------------------------------------------------
    # Cards, buttons and the player

    @property
    def state(self) -> State:
        with self._lock:
            return self._machine.state

    def arm_record(self) -> None:
        """Record card or button: arm, cancel, pause or resume, depending on the state"""
        state = self.state
        if state in _ARMING_STATES:
            problem = self._arm_problem()
            if problem is not None:
                logger.error(f"Cannot start the recorder: {problem}")
                self._feedback('error')
                return
        if state is State.IDLE:
            self._pause_player()
        self._transition(self._machine.press_record)

    def arm_erase(self) -> None:
        """Eraser card or button"""
        if self.state is State.IDLE:
            self._pause_player()
        self._transition(self._machine.press_eraser)

    def _pause_player(self) -> None:
        # Pause while still IDLE, so this player command does not end our own session.
        # Later playback commands end the session, so the player stays paused while it is active.
        self._host.pause_player_if_playing()

    def cancel(self) -> None:
        """Cancel the session. An active recording is saved"""
        self._transition(self._machine.cancel)

    def claim(self, card_id, card_entry) -> bool:
        """Card claimant for the RFID reader. Returns True if the tap is consumed"""
        if self.state is State.IDLE:
            return False
        kind, folder = classify(card_entry, self._store.folder_exists)
        if kind is CardKind.RECORD and self.state is State.ERASE_ARMED:
            # Switching from erasing to recording runs the same checks as arming from IDLE
            self.arm_record()
            return True
        decision = self._transition(lambda: self._machine.tap(str(card_id), kind, folder, self._clock()))
        return decision.claimed

    def on_playback_command(self, command: str) -> None:
        """Playback-command callback of the player: anything that plays ends the session"""
        if self.state in (State.IDLE, State.SAVING):
            return
        if command in _PASSIVE_COMMANDS and not self._host.player_is_playing():
            # e.g. the card removal action of a card that was on the reader before the Record card
            logger.debug(f"Ignoring player command '{command}': nothing is playing")
            return
        logger.info(f"Player command '{command}' ends the recorder session")
        self._transition(self._machine.abort)

    def play_recording(self, folder: str) -> None:
        if not self._store.folder_exists(folder):
            logger.error(f"Recording not found: '{folder}'")
            self._feedback('error')
            raise FileNotFoundError(f"Recording not found: '{folder}'")
        self._host.play_folder(folder)

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            state = self._machine.state
            card_id = self._machine.card_id
            session = self._session
        elapsed = self._store.recorded_seconds(session) if session is not None else 0.0
        return {'enabled': True, 'state': state.value, 'card_id': card_id, 'elapsed_sec': round(elapsed, 1),
                'max_duration_sec': self.config.max_duration_sec}

    # ------------------------------------------------------------------
    # Recordings management (Web App)

    def list_recordings(self):
        self._store.purge_expired()
        return self._store.list_recordings(card_ids_by_folder(self._host.card_entries()))

    def delete_recording(self, recording_id: str) -> None:
        self._trash(self._store.folder_of(recording_id))

    def restore_recording(self, recording_id: str) -> str:
        folder = self._store.restore(recording_id)
        self._rescan(wait=False)
        self._recordings_changed()
        return folder

    def purge_recording(self, recording_id: str) -> None:
        self._store.purge(recording_id)
        self._recordings_changed()

    # ------------------------------------------------------------------
    # Transitions and effects

    def _arm_problem(self) -> Optional[str]:
        if self.config.check_capture_device and not self._capture_device_available():
            return 'no capture device found'
        free_mb = self._store.free_space_mb()
        if free_mb < self.config.min_free_space_mb:
            return f'only {free_mb:.0f} MB of free space left'
        return None

    def _transition(self, step):
        with self._lock:
            before = self._machine.state
            result = step()
            after = self._machine.state
        effects = result.effects if isinstance(result, Decision) else (result or ())
        if after is not before:
            # Before the effects, so a status light changes together with the sound
            self._notify_state()
        self._execute(effects)
        if effects or after is not before:
            self._publish_state()
        return result

    def _execute(self, effects) -> None:
        for effect in effects:
            self._handlers[type(effect)](effect)

    def _publish_state(self) -> None:
        self._notify_state()
        self._host.publish(TOPIC_STATE, self.get_state())

    def _notify_state(self) -> None:
        """Report the current state to *on_state*, unless it has been reported already"""
        if self._on_state is None:
            return
        with self._notify_lock:
            state = self.state
            if state is self._notified_state:
                return
            self._notified_state = state
            try:
                self._on_state(state.value)
            except Exception:
                logger.exception('A recorder state callback failed')

    def _recordings_changed(self) -> None:
        self._host.publish(TOPIC_RECORDINGS, time.time())

    def _tick(self) -> None:
        while not self._stop_ticker.wait(self._tick_seconds):
            if self.state is State.RECORDING:
                self._publish_state()

    def _do_sound(self, effect: Sound) -> None:
        self._feedback(effect.event)

    def _do_start_timer(self, effect: StartTimer) -> None:
        with self._lock:
            self._cancel_timer_locked()
            timer = self._timer_factory(effect.seconds, self._on_timer, args=(effect.name, self._timer_token))
            timer.daemon = True
            self._timer = timer
        timer.start()

    def _do_cancel_timer(self, effect: Optional[CancelTimer] = None) -> None:
        with self._lock:
            self._cancel_timer_locked()

    def _cancel_timer_locked(self) -> None:
        self._timer_token += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self, name: str, token: int) -> None:
        def step():
            # Checked under the lock, so a timer that expires during a transition cannot cancel its result
            if token != self._timer_token:
                return ()
            self._timer = None
            return self._machine.timer_expired(name)

        self._transition(step)

    def _do_start_capture(self, effect: StartCapture) -> None:
        self._start_capture(effect.card_id)

    def _do_resume_capture(self, effect: ResumeCapture) -> None:
        self._start_capture(None)

    def _start_capture(self, card_id: Optional[str]) -> None:
        """Start or resume capturing, unless the session has moved on in the meantime

        The session is created on the first start. That may be a resume, if the Record card paused the
        recorder while the start sound was playing."""
        with self._lock:
            if self._machine.state is not State.RECORDING or self._capture.running:
                return
            if card_id is not None and card_id != self._machine.card_id:
                return
            effects = self._start_capture_locked(self._machine.card_id)
        self._run_follow_up(effects)

    def _start_capture_locked(self, card_id: str):
        """Start capturing. Returns follow-up effects when the capture cannot run"""
        try:
            if self._session is None:
                self._session = self._store.new_session(card_id)
            session = self._session
            remaining = self.config.max_duration_sec - self._store.recorded_seconds(session)
            if remaining < 1:
                return self._machine.capture_ended(reached_limit=True)
            self._capture.start(session.raw_path, math.ceil(remaining))
            return ()
        except Exception as error:
            logger.error(f"Cannot record: {error.__class__.__name__}: {error}")
            return self._machine.capture_ended(reached_limit=False)

    def _run_follow_up(self, effects) -> None:
        if effects:
            self._execute(effects)
            self._publish_state()

    def _do_pause_capture(self, effect: PauseCapture) -> None:
        with self._lock:
            self._capture.stop()

    def _on_capture_exit(self, reached_limit: bool) -> None:
        if not reached_limit:
            logger.error('The recording stopped unexpectedly')
        self._transition(lambda: self._machine.capture_ended(reached_limit))

    def _do_finalize(self, effect: Finalize) -> None:
        with self._lock:
            self._capture.stop()
            session, self._session = self._session, None
            synchronous = self._shutting_down
            self._saved.clear()

        def job():
            try:
                outcome = 'error'
                try:
                    outcome = 'cancelled' if session is None else self._save_session(session, wait=True)
                except Exception:
                    logger.exception('Saving the recording failed')
                if not effect.silent and not self._shutting_down:
                    self._feedback('error' if effect.failed else outcome)
                self._transition(self._machine.saved)
            finally:
                self._saved.set()

        if synchronous:
            job()
        else:
            self._spawn(job, 'RecorderFinalize')

    def _save_session(self, session: Session, *, wait: bool) -> str:
        """Finalize *session* into the library and assign it to its card. Returns the feedback event"""
        folder = self._store.finalize(session)
        if folder is None:
            logger.info(f"Recording '{session.id}' was too short and has been discarded")
            return 'cancelled'
        outcome = 'saved' if session.card_id is None else self._assign(session.card_id, folder)
        # Waiting lets the card play right away. Saving runs on a worker thread or at startup
        self._rescan(wait=wait)
        self._recordings_changed()
        logger.info(f"Saved the recording '{folder}'")
        return outcome

    def _assign(self, card_id: str, folder: str) -> str:
        kind, _ = classify(self._host.card_entries().get(card_id), self._store.folder_exists)
        if kind is not CardKind.FREE:
            logger.warning(f"Card '{card_id}' is in use; keeping '{folder}' unassigned")
            return 'saved'
        try:
            self._host.register_recording(card_id, folder)
        except Exception as error:
            logger.error(f"Could not assign '{folder}' to card '{card_id}': {error}")
            return 'error'
        return 'saved'

    def _do_erase(self, effect: Erase) -> None:
        try:
            self._trash(effect.folder)
        except Exception as error:
            logger.error(f"Erasing '{effect.folder}' failed: {error}")
            self._feedback('error')
            return
        self._feedback('erased')

    def _trash(self, folder: str) -> None:
        recording_id = self._store.id_of(folder)
        if recording_id is None:
            raise ValueError(f"Not a recording folder: '{folder}'")
        card_ids = card_ids_by_folder(self._host.card_entries()).get(folder, [])
        self._store.trash(recording_id, card_ids)
        for card_id in card_ids:
            try:
                self._host.delete_card(card_id)
            except Exception as error:
                logger.error(f"Could not free card '{card_id}': {error}")
        self._store.purge_expired()
        # Do not wait: erasing runs on the reader or RPC thread
        self._rescan(wait=False)
        self._recordings_changed()

    def _rescan(self, *, wait: bool) -> None:
        """Rescan the recordings folder. Never waits for MPD while shutting down"""
        self._host.rescan(self._store.library_folder, wait=wait and not self._shutting_down)
