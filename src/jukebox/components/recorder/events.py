"""Recorder callbacks for other plugins, e.g. the GPIO status light

Both handlers catch and log exceptions of their callbacks, so a callback never disturbs the recorder.
Callbacks run on recorder threads and must return quickly.
"""

import logging
import threading

from jukebox.callingback import CallbackHandler

logger = logging.getLogger('jb.recorder')

#: Run with the state name (``idle``, ``armed``, ``recording``, ``paused``, ``saving``, ``erase_armed``,
#: ``erase_confirm``) when the state changes, before the sound of the change plays.
#: Signature: ``func(state: str)``
state_callbacks = CallbackHandler('recorder_state_callbacks', logger, context=threading.RLock())

#: Run with the feedback event name (see :data:`feedback.EVENTS`) right before its sound plays.
#: Signature: ``func(event: str)``
event_callbacks = CallbackHandler('recorder_event_callbacks', logger, context=threading.RLock())
