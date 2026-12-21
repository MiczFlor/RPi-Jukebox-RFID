"""Capture microphone audio with arecord into a raw PCM file

Raw PCM (signed 16 bit, mono) stays valid after a power loss: there is no header to finalize.
:mod:`storage` turns it into a WAV file when the recording is saved.
"""

import logging
import signal
import subprocess
import threading
from typing import Callable, List, Optional, Sequence

logger = logging.getLogger('jb.recorder.capture')


def has_capture_device(run=subprocess.run) -> bool:
    """Return whether ALSA lists at least one capture device (``arecord -l``)"""
    try:
        result = run(['arecord', '-l'], capture_output=True, text=True, timeout=5, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        logger.error(f"Cannot list capture devices: {error}")
        return False
    return 'card ' in (result.stdout or '')


class Capture:
    """One arecord process at a time, appending to a raw file

    *on_exit(reached_limit)* is called from a watcher thread when the process ends by itself:
    ``True`` when it reached its ``-d`` limit, ``False`` when it failed. It is not called after
    :meth:`stop`.
    """

    def __init__(self, device: str = 'default', sample_rate: int = 22050, *,
                 on_exit: Optional[Callable[[bool], None]] = None,
                 command: Sequence[str] = ('arecord',),
                 popen=subprocess.Popen):
        self._device = device
        self._sample_rate = int(sample_rate)
        self._on_exit = on_exit
        self._command = list(command)
        self._popen = popen
        self._lock = threading.Lock()
        self._process = None
        self._output = None
        self._stopped = set()

    def argv(self, max_seconds: int) -> List[str]:
        return [*self._command, '-q', '-t', 'raw', '-f', 'S16_LE', '-c', '1',
                '-r', str(self._sample_rate), '-D', self._device, '-d', str(max(1, int(max_seconds)))]

    @property
    def running(self) -> bool:
        with self._lock:
            return self._process is not None

    def start(self, raw_path, max_seconds: int) -> None:
        """Start capturing, appending to *raw_path*, for at most *max_seconds*"""
        with self._lock:
            if self._process is not None:
                raise RuntimeError('Capture is already running')
            output = open(raw_path, 'ab')
            try:
                # Own session: a Ctrl-C or SIGTERM to the jukebox must not end the capture behind our back
                process = self._popen(self.argv(max_seconds), stdout=output, stderr=subprocess.DEVNULL,
                                      start_new_session=True)
            except Exception:
                output.close()
                raise
            self._process = process
            self._output = output
        logger.debug(f"Capturing into '{raw_path}' for at most {max_seconds} s")
        threading.Thread(target=self._watch, args=(process,), name='RecorderCapture', daemon=True).start()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop capturing and wait for arecord to flush its data. No-op when not running"""
        with self._lock:
            process = self._process
            if process is None:
                return
            self._stopped.add(process)
        process.send_signal(signal.SIGINT)
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            logger.warning('arecord did not stop in time; killing it')
            process.kill()
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                # Never block the jukebox on a process stuck in the kernel, e.g. after unplugging the microphone
                logger.error('arecord does not exit; giving up on it')
        self._release(process)

    def _release(self, process) -> None:
        with self._lock:
            if self._process is process:
                self._output.close()
                self._process = None
                self._output = None

    def _watch(self, process) -> None:
        returncode = process.wait()
        with self._lock:
            stopped_by_us = process in self._stopped
            self._stopped.discard(process)
        self._release(process)
        if not stopped_by_us:
            if returncode != 0:
                logger.error(f"arecord exited with code {returncode}")
            if self._on_exit is not None:
                self._on_exit(returncode == 0)
