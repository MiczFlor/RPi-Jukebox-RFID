import os
import subprocess
import sys
import threading
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from components.recorder.capture import Capture, has_capture_device

FAKE = [sys.executable, str(Path(__file__).with_name('fake_arecord.py'))]
RATE = 1000


def popen_with(**env):
    return partial(subprocess.Popen, env={**os.environ, **env})


def wait_for(condition, timeout=10.0):
    """Poll *condition*: the fake arecord can start slowly, e.g. under CPU emulation in CI"""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, 'condition not met in time'
        time.sleep(0.02)


def test_argv_requests_raw_mono_pcm():
    capture = Capture('hw:1,0', 22050)
    assert capture.argv(42) == [
        'arecord', '-q', '-t', 'raw', '-f', 'S16_LE', '-c', '1', '-r', '22050', '-D', 'hw:1,0', '-d', '42']
    assert capture.argv(0)[-1] == '1'


def test_stop_keeps_the_audio_and_reports_no_exit(tmp_path):
    exits = []
    capture = Capture('default', RATE, on_exit=exits.append, command=FAKE)
    raw = tmp_path / 'audio.raw'

    capture.start(raw, 10)
    assert capture.running
    wait_for(lambda: raw.stat().st_size > 0)
    capture.stop()

    assert not capture.running
    time.sleep(0.2)
    assert exits == []
    assert raw.stat().st_size > 0


@pytest.mark.parametrize('start_delay', ['0', '0.5'], ids=['fast start', 'slow start'])
def test_resume_appends_to_the_same_file(tmp_path, start_delay):
    capture = Capture('default', RATE, command=FAKE, popen=popen_with(FAKE_ARECORD_START_DELAY=start_delay))
    raw = tmp_path / 'audio.raw'

    capture.start(raw, 10)
    wait_for(lambda: raw.stat().st_size > 0)
    capture.stop()
    first = raw.stat().st_size

    capture.start(raw, 10)
    assert raw.stat().st_size >= first
    wait_for(lambda: raw.stat().st_size > first)
    capture.stop()

    assert raw.stat().st_size > first


def test_reaching_the_limit_is_reported(tmp_path):
    done = threading.Event()
    exits = []

    def on_exit(reached_limit):
        exits.append(reached_limit)
        done.set()

    capture = Capture('default', RATE, on_exit=on_exit, command=FAKE)
    capture.start(tmp_path / 'audio.raw', 1)

    assert done.wait(5)
    assert exits == [True]
    assert not capture.running


def test_a_failing_process_is_reported(tmp_path):
    done = threading.Event()
    exits = []

    def on_exit(reached_limit):
        exits.append(reached_limit)
        done.set()

    failing = partial(subprocess.Popen, env={**os.environ, 'FAKE_ARECORD_EXIT': '1'})
    capture = Capture('default', RATE, on_exit=on_exit, command=FAKE, popen=failing)
    capture.start(tmp_path / 'audio.raw', 10)

    assert done.wait(5)
    assert exits == [False]


def test_starting_twice_is_rejected(tmp_path):
    capture = Capture('default', RATE, command=FAKE)
    capture.start(tmp_path / 'audio.raw', 10)
    try:
        with pytest.raises(RuntimeError, match='already running'):
            capture.start(tmp_path / 'audio.raw', 10)
    finally:
        capture.stop()


def test_stop_without_a_process_does_nothing():
    Capture('default', RATE, command=FAKE).stop()


def test_has_capture_device():
    listing = 'card 1: Device [USB Audio Device], device 0: USB Audio [USB Audio]\n'
    assert has_capture_device(run=lambda *args, **kwargs: SimpleNamespace(stdout=listing))
    assert not has_capture_device(run=lambda *args, **kwargs: SimpleNamespace(stdout=''))

    def missing(*args, **kwargs):
        raise OSError('arecord not installed')

    assert not has_capture_device(run=missing)


class HungProcess:
    """A process that ignores SIGINT and SIGKILL"""

    def __init__(self, *args, **kwargs):
        self.released = threading.Event()
        HungProcess.last = self

    def send_signal(self, signum):
        pass

    def kill(self):
        pass

    def wait(self, timeout=None):
        if timeout is None:
            self.released.wait()
            return -9
        raise subprocess.TimeoutExpired('arecord', timeout)


def test_stop_gives_up_on_a_hung_process(tmp_path):
    capture = Capture('default', RATE, command=FAKE, popen=HungProcess)
    capture.start(tmp_path / 'audio.raw', 10)

    started = time.monotonic()
    capture.stop(timeout=0.1)

    assert time.monotonic() - started < 1
    assert not capture.running
    HungProcess.last.released.set()


def test_arecord_runs_in_its_own_session(tmp_path):
    seen = {}

    def popen(*args, **kwargs):
        seen.update(kwargs)
        return HungProcess()

    capture = Capture('default', RATE, command=FAKE, popen=popen)
    capture.start(tmp_path / 'audio.raw', 10)
    capture.stop(timeout=0.1)
    HungProcess.last.released.set()

    assert seen['start_new_session'] is True
