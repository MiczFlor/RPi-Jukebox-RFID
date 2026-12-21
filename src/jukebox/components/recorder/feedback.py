"""Audible feedback for recorder events: a sound, optionally followed by speech"""

import logging
import os
from typing import Any, Callable, Mapping, Optional

logger = logging.getLogger('jb.recorder.feedback')

#: All feedback events. Each has a sound file and a speech text in the configuration
EVENTS = ('armed', 'start', 'paused', 'resumed', 'saved', 'cancelled', 'nope', 'card_full',
          'erase_armed', 'erase_confirm', 'erased', 'error')

_SPEECH_TIMEOUT_SEC = 10


class Feedback:
    """Callable: ``feedback(event)`` plays the event sound and, if enabled, speaks its text

    Both run synchronously, so a sound is finished before the microphone starts capturing.
    """

    def __init__(self, sounds: Mapping[str, str], speech_texts: Mapping[str, str], *,
                 speech_enabled: bool, play_sound: Optional[Callable[[str], Any]],
                 say: Optional[Callable[[str], Any]]):
        self._sounds = dict(sounds)
        self._speech_texts = dict(speech_texts)
        self._speech_enabled = speech_enabled
        self._play_sound = play_sound
        self._say = say
        self._missing_logged = set()

    def __call__(self, event: str) -> None:
        path = self._sounds.get(event)
        if path and os.path.isfile(path):
            self._play_sound(path)
        elif event not in self._missing_logged:
            self._missing_logged.add(event)
            logger.warning(f"No sound file for recorder event '{event}': {path!r}")
        if self._speech_enabled and self._speech_texts.get(event):
            self._speak(self._speech_texts[event])

    def _speak(self, text: str) -> None:
        try:
            process = self._say(text)
        except Exception as error:
            logger.error(f"Speech failed: {error.__class__.__name__}: {error}")
            return
        wait = getattr(process, 'wait', None)
        if callable(wait):
            try:
                wait(timeout=_SPEECH_TIMEOUT_SEC)
            except Exception as error:
                logger.warning(f"Speech did not finish: {error}")
