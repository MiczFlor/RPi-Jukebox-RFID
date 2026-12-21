import importlib.util
import logging
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import sentinel

import jukebox.speaking_text as speaking_text
from components.recorder.feedback import EVENTS, Feedback

ROOT = Path(__file__).parents[2]


def sound_file(tmp_path, name='saved'):
    path = tmp_path / f'{name}.wav'
    path.write_bytes(b'RIFF')
    return str(path)


def test_plays_the_sound_of_an_event(tmp_path):
    played = []
    feedback = Feedback({'saved': sound_file(tmp_path)}, {'saved': 'Saved'},
                        speech_enabled=False, play_sound=played.append, say=None)

    feedback('saved')

    assert played == [sound_file(tmp_path)]


def test_missing_sound_is_skipped_and_logged_once(tmp_path, caplog):
    played = []
    feedback = Feedback({'saved': str(tmp_path / 'missing.wav')}, {}, speech_enabled=False,
                        play_sound=played.append, say=None)

    with caplog.at_level(logging.WARNING):
        feedback('saved')
        feedback('saved')

    assert played == []
    assert caplog.text.count("No sound file for recorder event 'saved'") == 1


def test_speech_follows_the_sound_and_is_awaited(tmp_path):
    events = []

    class Process:
        def wait(self, timeout):
            events.append(('wait', timeout))

    def say(text):
        events.append(('say', text))
        return Process()

    feedback = Feedback({'saved': sound_file(tmp_path)}, {'saved': 'Saved'}, speech_enabled=True,
                        play_sound=lambda path: events.append(('sound', path)), say=say)

    feedback('saved')

    assert events == [('sound', sound_file(tmp_path)), ('say', 'Saved'), ('wait', 10)]


def test_speech_errors_do_not_break_feedback(tmp_path):
    def broken(text):
        raise OSError('espeak missing')

    Feedback({}, {'saved': 'Saved'}, speech_enabled=True, play_sound=None, say=broken)('saved')


def test_default_sounds_exist_for_every_event():
    for event in EVENTS:
        with wave.open(str(ROOT / 'resources' / 'audio' / 'recorder' / f'{event}.wav')) as wav:
            assert (wav.getnchannels(), wav.getsampwidth()) == (1, 2)
            assert wav.getnframes() > 0


def test_sound_generator_creates_every_event(tmp_path):
    spec = importlib.util.spec_from_file_location(
        'generate_recorder_sounds', ROOT / 'tools' / 'generate_recorder_sounds.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.main(['generate_recorder_sounds.py', str(tmp_path)]) == 0
    assert sorted(path.stem for path in tmp_path.glob('*.wav')) == sorted(EVENTS)


def test_say_returns_the_espeak_process(monkeypatch):
    monkeypatch.setattr(speaking_text, 'cfg', SimpleNamespace(setndefault=lambda *keys, value: value))
    monkeypatch.setattr(speaking_text.subprocess, 'Popen', lambda *args, **kwargs: sentinel.process)

    assert speaking_text.say('Saved') is sentinel.process
