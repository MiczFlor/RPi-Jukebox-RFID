# Copyright (c) See file LICENSE in project root folder
"""
Status light: one RGB LED or LED strip shows the state of the Phoniebox

Two layers decide the colour:

* The mode is the steady state: the recorder state if the recorder is active, else the running colour.
* A signal is a short sequence on top of the mode, e.g. a green blink for a known card. A new signal
  replaces the running one. When a signal ends, the mode shows again.

This module has no plugin side effects. :mod:`components.gpio.gpioz.plugin.statuslight` connects it
to the Phoniebox events. See [Status light](../../builders/status-light.md).
"""

import logging
import threading
import time
from dataclasses import dataclass, replace
from typing import Any, Callable, Dict, Mapping, Optional, Tuple

logger = logging.getLogger('jb.gpioz.statuslight')

Color = Tuple[float, float, float]
OFF: Color = (0.0, 0.0, 0.0)

#: Colour names for the configuration, as red, green and blue from 0 to 255
COLORS: Dict[str, Tuple[int, int, int]] = {
    'off': (0, 0, 0),
    'white': (255, 255, 255),
    'red': (255, 0, 0),
    'green': (0, 255, 0),
    'blue': (0, 0, 255),
    'orange': (255, 80, 0),
    'yellow': (255, 200, 0),
    'purple': (160, 0, 255),
    'cyan': (0, 255, 255),
}

SOLID, FLASHING, BLINK, HOLD = 'solid', 'flashing', 'blink', 'hold'
#: Modes last until the next event, signals end by themselves
MODE_PATTERNS = (SOLID, FLASHING)
SIGNAL_PATTERNS = (BLINK, HOLD)


def _rgb(name: str) -> Color:
    return tuple(value / 255 for value in COLORS[name])


@dataclass(frozen=True)
class Pattern:
    """How an event shows: a colour and a pattern"""
    color: Color
    #: ``solid`` or ``flashing`` for modes, ``blink`` or ``hold`` for signals
    kind: str = SOLID
    #: Number of blinks of a ``blink`` pattern
    times: int = 1
    #: Duration of a ``hold`` pattern
    seconds: float = 1.5
    #: Seconds on and off of ``flashing`` and ``blink`` patterns
    on_time: float = 0.25
    off_time: float = 0.25

    @property
    def duration(self) -> Optional[float]:
        """Seconds until a signal ends. None for modes"""
        if self.kind == BLINK:
            return self.times * (self.on_time + self.off_time)
        if self.kind == HOLD:
            return self.seconds
        return None

    def at(self, elapsed: float) -> Tuple[Color, Optional[float]]:
        """The colour *elapsed* seconds after the start, and the seconds until it changes (None: never)"""
        if self.kind in (SOLID, HOLD):
            return self.color, None
        period = self.on_time + self.off_time
        phase = elapsed % period
        if phase < self.on_time:
            return self.color, self.on_time - phase
        return OFF, period - phase


#: Modes and signals with their default look. The keys are the event names of the configuration
DEFAULTS: Dict[str, Pattern] = {
    'running': Pattern(_rgb('white')),
    'recorder_armed': Pattern(_rgb('red'), FLASHING),
    'recorder_recording': Pattern(_rgb('red')),
    'recorder_paused': Pattern(_rgb('red'), FLASHING),
    'recorder_erase': Pattern(_rgb('orange'), FLASHING),
    'card_known': Pattern(_rgb('green'), BLINK, times=1),
    'card_unknown': Pattern(_rgb('red'), BLINK, times=2),
    'play': Pattern(_rgb('green'), BLINK, times=1),
    'resume': Pattern(_rgb('green'), BLINK, times=1),
    'pause': Pattern(_rgb('orange'), BLINK, times=1),
    'stop': Pattern(_rgb('orange'), BLINK, times=1),
    'toggle': Pattern(_rgb('blue'), BLINK, times=1),
    'next': Pattern(_rgb('blue'), BLINK, times=1),
    'prev': Pattern(_rgb('blue'), BLINK, times=1),
    'volume_limit': Pattern(_rgb('orange'), BLINK, times=2),
    'recorder_saved': Pattern(_rgb('green'), HOLD, seconds=1.5),
    'recorder_nope': Pattern(_rgb('red'), BLINK, times=2),
    'recorder_error': Pattern(_rgb('red'), BLINK, times=3),
}

#: Recorder states that show as a mode
RECORDER_MODES = {
    'armed': 'recorder_armed',
    'recording': 'recorder_recording',
    'paused': 'recorder_paused',
    'erase_armed': 'recorder_erase',
    'erase_confirm': 'recorder_erase',
}
#: Recorder feedback events that show as a signal
RECORDER_SIGNALS = {
    'saved': 'recorder_saved',
    'nope': 'recorder_nope',
    'card_full': 'recorder_nope',
    'error': 'recorder_error',
}
#: Player commands that show as a signal. Others (e.g. play_card) show nothing: the card already blinks
PLAYBACK_SIGNALS = ('play', 'resume', 'pause', 'stop', 'toggle', 'next', 'prev')

_SETTINGS = ('color', 'pattern', 'times', 'seconds', 'on_time', 'off_time')


# ---------------------------------------------------------------------------
# Configuration

def parse_config(config: Any, name: str) -> Dict[str, Optional[Pattern]]:
    """Patterns for all events from the ``status_light`` section of a device. None disables an event

    Invalid entries are logged and keep their default.
    """
    patterns: Dict[str, Optional[Pattern]] = dict(DEFAULTS)
    if config is None:
        return patterns
    if not isinstance(config, Mapping):
        logger.error(f"({name}) The status_light section must map events to colours. Using the defaults")
        return patterns
    for event, value in config.items():
        if event not in DEFAULTS:
            logger.error(f"({name}) Unknown status light event '{event}'. Known events: {', '.join(DEFAULTS)}")
            continue
        try:
            patterns[event] = _parse_event(event, value)
        except (TypeError, ValueError) as error:
            logger.error(f"({name}) Invalid status light setting for '{event}': {error}. Using the default")
    return patterns


def _parse_event(event: str, value: Any) -> Optional[Pattern]:
    default = DEFAULTS[event]
    if value is None or value is False or (isinstance(value, str) and value.lower() == 'off'):
        return None
    if not isinstance(value, Mapping):
        return replace(default, color=_parse_color(value))
    unknown = [key for key in value if key not in _SETTINGS]
    if unknown:
        raise ValueError(f"unknown setting {unknown[0]!r}, use {', '.join(_SETTINGS)}")
    changes: Dict[str, Any] = {}
    if 'color' in value:
        changes['color'] = _parse_color(value['color'])
    if 'pattern' in value:
        changes['kind'] = value['pattern']
    allowed = MODE_PATTERNS if default.duration is None else SIGNAL_PATTERNS
    if changes.get('kind', default.kind) not in allowed:
        kind = 'a mode' if default.duration is None else 'a signal'
        raise ValueError(f"pattern {changes['kind']!r} does not work for {kind}, use {' or '.join(allowed)}")
    if 'times' in value:
        changes['times'] = _number(value['times'], 'times', integer=True)
    for key in ('seconds', 'on_time', 'off_time'):
        if key in value:
            changes[key] = _number(value[key], key)
    return replace(default, **changes)


def _parse_color(value: Any) -> Color:
    if isinstance(value, str):
        if value.lower() not in COLORS:
            raise ValueError(f"unknown colour {value!r}, use {', '.join(COLORS)} or [red, green, blue]")
        return _rgb(value.lower())
    if (isinstance(value, (list, tuple)) and len(value) == 3
            and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 255 for v in value)):
        return tuple(v / 255 for v in value)
    raise ValueError(f"a colour is a name or [red, green, blue] with values from 0 to 255, not {value!r}")


def _number(value: Any, key: str, integer: bool = False):
    valid = isinstance(value, int) if integer else isinstance(value, (int, float))
    if not valid or isinstance(value, bool) or value <= 0:
        kind = 'whole number' if integer else 'number'
        raise ValueError(f"{key} must be a {kind} above 0, not {value!r}")
    return int(value) if integer else float(value)


# ---------------------------------------------------------------------------
# Engine

class StatusLight:
    """Shows modes and signals on *device*, which needs a ``color`` property and ``off()``

    The event methods are safe to call from any thread. :meth:`start` runs a thread that renders the
    colours. Without it, :meth:`render` shows the colour for the current time.
    """

    def __init__(self, device, patterns: Mapping[str, Optional[Pattern]], *,
                 clock: Callable[[], float] = time.monotonic):
        self._device = device
        self._patterns = dict(patterns)
        self._clock = clock
        self._cond = threading.Condition()
        self._running = False
        self._recorder_mode: Optional[str] = None
        self._mode: Optional[str] = None
        self._mode_since = 0.0
        self._signal: Optional[Tuple[Pattern, float]] = None
        self._shown: Optional[Color] = None
        self._stopped = False
        self._thread: Optional[threading.Thread] = None

    # Events

    def set_running(self, running: bool) -> None:
        """The Phoniebox runs. When it stops, the light switches off and ignores all later events"""
        if not running:
            self.stop()
            return
        with self._cond:
            self._running = True
            self._update_mode()

    def set_recorder_state(self, state: str) -> None:
        with self._cond:
            self._recorder_mode = RECORDER_MODES.get(state)
            self._update_mode()

    def signal(self, event: str) -> None:
        """Show the signal *event*. Disabled events show nothing"""
        with self._cond:
            pattern = self._patterns.get(event)
            if self._stopped or pattern is None:
                return
            self._signal = (pattern, self._clock())
            self._cond.notify()

    def on_recorder_event(self, event: str) -> None:
        if event in RECORDER_SIGNALS:
            self.signal(RECORDER_SIGNALS[event])

    def on_playback_command(self, command: str) -> None:
        if command in PLAYBACK_SIGNALS:
            self.signal(command)

    def on_volume_change(self, volume, is_min: bool, is_max: bool) -> None:
        if is_min or is_max:
            self.signal('volume_limit')

    # Rendering

    def _update_mode(self) -> None:
        """Pick the mode. Call with the lock held"""
        if self._recorder_mode and self._patterns.get(self._recorder_mode):
            mode = self._recorder_mode
        elif self._running and self._patterns.get('running'):
            mode = 'running'
        else:
            mode = None
        if mode != self._mode:
            self._mode = mode
            self._mode_since = self._clock()
        self._cond.notify()

    def _frame(self, now: float) -> Tuple[Color, Optional[float]]:
        """The colour at *now* and the seconds until it changes (None: not before the next event)"""
        if self._signal is not None:
            pattern, since = self._signal
            elapsed = now - since
            if elapsed < pattern.duration:
                color, change = pattern.at(elapsed)
                remaining = pattern.duration - elapsed
                return color, remaining if change is None else min(change, remaining)
            self._signal = None
        if self._mode is None:
            return OFF, None
        return self._patterns[self._mode].at(now - self._mode_since)

    def render(self) -> Optional[float]:
        """Show the colour for the current time. Returns the seconds until it changes"""
        with self._cond:
            if self._stopped:
                return None
            color, wait = self._frame(self._clock())
            if color != self._shown:
                self._shown = color
                self._device.color = color
            return wait

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name=f'StatusLight-{self._device.name}', daemon=True)
        self._thread.start()

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def _run(self) -> None:
        with self._cond:
            while not self._stopped:
                try:
                    wait = self.render()
                except Exception:
                    logger.exception(f"({self._device.name}) Showing the status failed")
                    wait = 1.0
                self._cond.wait(wait)

    def stop(self) -> None:
        """Stop rendering and switch the light off"""
        with self._cond:
            if self._stopped:
                return
            self._stopped = True
            self._cond.notify()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout=2.0)
        try:
            self._device.off()
        except Exception as error:
            logger.error(f"({self._device.name}) Switching the status light off failed: {error}")
