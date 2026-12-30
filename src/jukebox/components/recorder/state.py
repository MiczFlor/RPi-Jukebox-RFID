"""Pure state machine of the kid recorder

The machine knows nothing about files, processes, threads or the jukebox. Every input returns the
effects the caller has to carry out, in order. The behaviour follows the tables in
docs/superpowers/specs/2026-12-21-kid-recordings-design.md.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple


class State(str, Enum):
    IDLE = 'idle'
    ARMED = 'armed'
    RECORDING = 'recording'
    PAUSED = 'paused'
    SAVING = 'saving'
    ERASE_ARMED = 'erase_armed'
    ERASE_CONFIRM = 'erase_confirm'


class CardKind(str, Enum):
    """What a tapped card means to the recorder (see :func:`cardkinds.classify`)"""
    RECORD = 'record'
    ERASER = 'eraser'
    RECORDING = 'recording'
    FREE = 'free'
    OTHER = 'other'


class Policy(str, Enum):
    """What happens to other registered cards while the recorder is active"""
    BLOCK = 'block'
    INTERRUPT = 'interrupt'


@dataclass(frozen=True)
class Sound:
    """Give audible feedback for *event*"""
    event: str


@dataclass(frozen=True)
class StartTimer:
    """(Re)start the single recorder timer. Replaces a running timer"""
    name: str
    seconds: float


@dataclass(frozen=True)
class CancelTimer:
    """Cancel the recorder timer"""


@dataclass(frozen=True)
class StartCapture:
    """Create a recording session for *card_id* and start capturing"""
    card_id: str


@dataclass(frozen=True)
class PauseCapture:
    """Stop the capture process but keep the session"""


@dataclass(frozen=True)
class ResumeCapture:
    """Continue capturing into the current session"""


@dataclass(frozen=True)
class Finalize:
    """Stop capturing and save the session

    *silent*: give no feedback. *failed*: report an error once saved."""
    silent: bool
    failed: bool = False


@dataclass(frozen=True)
class Erase:
    """Move the recording in *folder* to the trash and free its cards"""
    folder: str


@dataclass(frozen=True)
class Decision:
    """Result of a card tap. *claimed*: the card action must not run"""
    claimed: bool
    effects: Tuple = ()


@dataclass(frozen=True)
class Timeouts:
    arm: float = 15
    pause: float = 120
    confirm: float = 10
    min_stop_after: float = 2


TIMER_ARM = 'arm'
TIMER_PAUSE = 'pause'
TIMER_CONFIRM = 'confirm'

_SESSION_STATES = (State.RECORDING, State.PAUSED)
_ERASE_STATES = (State.ERASE_ARMED, State.ERASE_CONFIRM)
_ARMED_STATES = (State.ARMED, *_ERASE_STATES)

_NOPE = (Sound('nope'),)
_CANCELLED = (CancelTimer(), Sound('cancelled'))


class RecorderMachine:
    """The recorder states and transitions. Not thread-safe: the caller serializes all calls"""

    def __init__(self, policy=Policy.BLOCK, timeouts: Timeouts = Timeouts()):
        self.policy = Policy(policy)
        self.timeouts = timeouts
        self.state = State.IDLE
        #: Card being recorded, or card to erase
        self.card_id: Optional[str] = None
        #: Folder to erase
        self.folder: Optional[str] = None
        self._started_at = 0.0

    def _go(self, state: State, card_id: Optional[str] = None, folder: Optional[str] = None) -> None:
        self.state = state
        self.card_id = card_id
        self.folder = folder

    def _arm(self, state: State, event: str) -> Tuple:
        self._go(state)
        return (Sound(event), StartTimer(TIMER_ARM, self.timeouts.arm))

    # ------------------------------------------------------------------
    # Inputs

    def press_record(self) -> Tuple:
        """The Record card or a record button"""
        if self.state is State.ARMED:
            self._go(State.IDLE)
            return _CANCELLED
        if self.state is State.RECORDING:
            self._go(State.PAUSED, self.card_id)
            return (PauseCapture(), Sound('paused'), StartTimer(TIMER_PAUSE, self.timeouts.pause))
        if self.state is State.PAUSED:
            self._go(State.RECORDING, self.card_id)
            return (CancelTimer(), Sound('resumed'), ResumeCapture())
        if self.state is State.SAVING:
            return ()
        # IDLE, or switching over from erasing
        return self._arm(State.ARMED, 'armed')

    def press_eraser(self) -> Tuple:
        """The Eraser card or an erase button"""
        if self.state in _ERASE_STATES:
            self._go(State.IDLE)
            return _CANCELLED
        if self.state in _SESSION_STATES:
            return _NOPE
        if self.state is State.SAVING:
            return ()
        # IDLE, or switching over from ARMED
        return self._arm(State.ERASE_ARMED, 'erase_armed')

    def tap(self, card_id: str, kind: CardKind, folder: Optional[str], now: float) -> Decision:
        """A card tap reported by the RFID reader. *folder* is the recording of a RECORDING card"""
        if self.state is State.IDLE:
            return Decision(False)
        if self.state is State.SAVING:
            return Decision(True)
        if self.state is State.ERASE_CONFIRM:
            # Any card but the one to erase cancels, including the Record and Eraser cards
            return self._tap_erase_confirm(card_id, kind, folder, now)
        if kind is CardKind.RECORD:
            return Decision(True, self.press_record())
        if kind is CardKind.ERASER:
            return Decision(True, self.press_eraser())
        handlers = {
            State.ARMED: self._tap_armed,
            State.RECORDING: self._tap_session,
            State.PAUSED: self._tap_session,
            State.ERASE_ARMED: self._tap_erase_armed,
            State.ERASE_CONFIRM: self._tap_erase_confirm,
        }
        return handlers[self.state](card_id, kind, folder, now)

    def timer_expired(self, name: str) -> Tuple:
        if name == TIMER_ARM and self.state in (State.ARMED, State.ERASE_ARMED):
            self._go(State.IDLE)
            return (Sound('cancelled'),)
        if name == TIMER_CONFIRM and self.state is State.ERASE_CONFIRM:
            self._go(State.IDLE)
            return (Sound('cancelled'),)
        if name == TIMER_PAUSE and self.state is State.PAUSED:
            self._go(State.SAVING, self.card_id)
            return (Finalize(silent=False),)
        return ()

    def capture_ended(self, reached_limit: bool) -> Tuple:
        """The capture process ended by itself: at the length limit or because it failed"""
        if self.state is not State.RECORDING:
            return ()
        self._go(State.SAVING, self.card_id)
        return (CancelTimer(), Finalize(silent=False, failed=not reached_limit))

    def abort(self) -> Tuple:
        """A playback command or shutdown ends the session without feedback"""
        if self.state in _ARMED_STATES:
            self._go(State.IDLE)
            return (CancelTimer(),)
        if self.state in _SESSION_STATES:
            self._go(State.SAVING, self.card_id)
            return (CancelTimer(), Finalize(silent=True))
        return ()

    def cancel(self) -> Tuple:
        """Explicit cancel (RPC). An active recording is saved"""
        if self.state in _ARMED_STATES:
            self._go(State.IDLE)
            return _CANCELLED
        if self.state in _SESSION_STATES:
            self._go(State.SAVING, self.card_id)
            return (CancelTimer(), Finalize(silent=False))
        return ()

    def saved(self) -> Tuple:
        """Saving has finished"""
        if self.state is State.SAVING:
            self._go(State.IDLE)
        return ()

    # ------------------------------------------------------------------
    # Card taps per state

    def _other_card(self, interrupt_state: State, effects: Tuple) -> Decision:
        """A registered, non-recorder card: refused, or (interrupt policy) it ends the session and runs"""
        if self.policy is Policy.BLOCK:
            return Decision(True, _NOPE)
        self._go(interrupt_state, self.card_id if interrupt_state is State.SAVING else None)
        return Decision(False, effects)

    def _tap_armed(self, card_id, kind, folder, now) -> Decision:
        if kind is CardKind.FREE:
            self._go(State.RECORDING, card_id)
            self._started_at = now
            return Decision(True, (CancelTimer(), Sound('start'), StartCapture(card_id)))
        if kind is CardKind.RECORDING:
            return Decision(True, (Sound('card_full'),))
        return self._other_card(State.IDLE, (CancelTimer(),))

    def _tap_session(self, card_id, kind, folder, now) -> Decision:
        if card_id == self.card_id:
            if self.state is State.RECORDING and now - self._started_at < self.timeouts.min_stop_after:
                return Decision(True)
            self._go(State.SAVING, self.card_id)
            return Decision(True, (CancelTimer(), Finalize(silent=False)))
        if kind is CardKind.FREE:
            return Decision(True, _NOPE)
        return self._other_card(State.SAVING, (CancelTimer(), Finalize(silent=True)))

    def _tap_erase_armed(self, card_id, kind, folder, now) -> Decision:
        if kind is CardKind.RECORDING:
            self._go(State.ERASE_CONFIRM, card_id, folder)
            return Decision(True, (Sound('erase_confirm'), StartTimer(TIMER_CONFIRM, self.timeouts.confirm)))
        if kind is CardKind.FREE:
            return Decision(True, _NOPE)
        return self._other_card(State.IDLE, (CancelTimer(),))

    def _tap_erase_confirm(self, card_id, kind, folder, now) -> Decision:
        if card_id == self.card_id:
            target = self.folder
            self._go(State.IDLE)
            return Decision(True, (CancelTimer(), Erase(target)))
        self._go(State.IDLE)
        claimed = not (self.policy is Policy.INTERRUPT and kind is CardKind.OTHER)
        return Decision(claimed, _CANCELLED)
