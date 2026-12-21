import json
import shutil
import time
import wave
from datetime import datetime

import pytest

import components.recorder.storage as storage
from components.recorder.storage import RecordingStore

RATE = 100
NOW = 1_800_000_000.0
DAY = 24 * 3600


@pytest.fixture
def clock():
    return {'now': NOW}


def make_store(tmp_path, clock, **kwargs):
    settings = {'sample_rate': RATE, 'min_duration_sec': 1, 'retention_days': 30, **kwargs}
    store = RecordingStore(tmp_path / 'library', 'Recordings', tmp_path / 'work', tmp_path / 'trash',
                           now=lambda: clock['now'], **settings)
    store.ensure_dirs()
    return store


@pytest.fixture
def store(tmp_path, clock):
    return make_store(tmp_path, clock)


def record(store, card_id='C1', seconds=2.0):
    session = store.new_session(card_id)
    session.raw_path.write_bytes(b'\x01\x00' * int(RATE * seconds))
    return session


def local_iso(timestamp):
    return datetime.fromtimestamp(timestamp).isoformat(timespec='seconds')


def test_new_session_is_named_by_its_start_time(store):
    session = store.new_session('C1')

    assert session.id == time.strftime('%Y-%m-%d_%H%M%S', time.localtime(NOW))
    assert json.loads((session.path / 'session.json').read_text())['card_id'] == 'C1'
    assert session.raw_path.exists()


def test_ids_get_a_suffix_when_taken(store):
    first = store.new_session('C1')
    second = store.new_session('C2')

    assert second.id == f'{first.id}_2'


def test_finalize_writes_a_wav_into_the_library(store, tmp_path):
    session = record(store, seconds=2.5)

    folder = store.finalize(session)

    assert folder == f'Recordings/{session.id}'
    wav_path = tmp_path / 'library' / folder / 'recording.wav'
    with wave.open(str(wav_path)) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate(), wav.getnframes()) == (1, 2, RATE, 250)
    assert [path.name for path in wav_path.parent.iterdir()] == ['recording.wav']
    assert not session.path.exists()
    assert store.folder_exists(folder)


def test_finalize_drops_a_partial_sample(store, tmp_path):
    session = store.new_session('C1')
    session.raw_path.write_bytes(b'\x01\x00' * 150 + b'\x01')

    folder = store.finalize(session)

    with wave.open(str(tmp_path / 'library' / folder / 'recording.wav')) as wav:
        assert wav.getnframes() == 150


def test_too_short_recordings_are_discarded(store):
    session = record(store, seconds=0.5)

    assert store.finalize(session) is None
    assert not session.path.exists()


def test_recorded_seconds(store):
    assert store.recorded_seconds(record(store, seconds=1.5)) == 1.5


def test_pending_sessions_survive_a_restart(store, tmp_path, clock):
    session = record(store, card_id='C7')

    assert make_store(tmp_path, clock).pending_sessions() == [session]


def test_folder_exists_only_for_recording_folders(store):
    assert not store.folder_exists('Music/song')
    assert not store.folder_exists('Recordings/../settings')
    assert not store.folder_exists('Recordings/2026-12-21_153012')
    assert not store.folder_exists(None)


def test_list_recordings_reports_status_and_cards(store, clock):
    assigned = store.finalize(record(store))
    clock['now'] += 60
    unassigned = store.finalize(record(store, seconds=3))

    items = store.list_recordings({assigned: ['C2', 'C1']})

    assert items == [
        {'id': unassigned.split('/')[1], 'folder': unassigned, 'created': local_iso(NOW + 60),
         'duration_sec': 3.0, 'card_ids': [], 'status': 'unassigned', 'trashed_at': None, 'purge_at': None},
        {'id': assigned.split('/')[1], 'folder': assigned, 'created': local_iso(NOW),
         'duration_sec': 2.0, 'card_ids': ['C1', 'C2'], 'status': 'assigned', 'trashed_at': None,
         'purge_at': None},
    ]


def test_trash_and_restore(store):
    folder = store.finalize(record(store))
    recording_id = folder.split('/')[1]

    store.trash(recording_id, ['C1'])

    assert not store.folder_exists(folder)
    [item] = store.list_recordings({})
    assert (item['status'], item['folder']) == ('trash', None)
    assert item['trashed_at'] == local_iso(NOW)
    assert item['purge_at'] == local_iso(NOW + 30 * DAY)
    assert store.restore(recording_id) == folder
    assert store.folder_exists(folder)
    assert store.list_recordings({})[0]['status'] == 'unassigned'


def test_restore_renames_on_a_name_clash(store, tmp_path):
    folder = store.finalize(record(store))
    recording_id = folder.split('/')[1]
    store.trash(recording_id, [])
    shutil.copytree(tmp_path / 'trash' / recording_id, tmp_path / 'library' / folder)

    assert store.restore(recording_id) == f'{folder}_2'


def test_purge_and_purge_expired(store, clock):
    first = store.finalize(record(store)).split('/')[1]
    store.trash(first, [])
    clock['now'] += 10
    second = store.finalize(record(store)).split('/')[1]
    store.trash(second, [])
    clock['now'] = NOW + 30 * DAY + 5

    assert store.purge_expired() == [first]

    store.purge(second)
    assert store.list_recordings({}) == []


def test_retention_zero_keeps_the_trash(tmp_path, clock):
    store = make_store(tmp_path, clock, retention_days=0)
    recording_id = store.finalize(record(store)).split('/')[1]
    store.trash(recording_id, [])
    clock['now'] += 365 * DAY

    assert store.purge_expired() == []
    assert store.list_recordings({})[0]['purge_at'] is None


@pytest.mark.parametrize('bad', ['../etc', '2026-12-21_153012/../../x', '', None, 'Recordings/2026-12-21_153012'])
def test_invalid_ids_are_rejected(store, bad):
    for action in (store.restore, store.purge, lambda recording_id: store.trash(recording_id, []),
                   store.folder_of):
        with pytest.raises(ValueError):
            action(bad)


def test_missing_recordings_are_reported(store):
    with pytest.raises(FileNotFoundError):
        store.trash('2026-12-21_153012', [])
    with pytest.raises(FileNotFoundError):
        store.restore('2026-12-21_153012')
    with pytest.raises(FileNotFoundError):
        store.purge('2026-12-21_153012')


def test_free_space(store):
    assert store.free_space_mb() > 0


def test_a_failed_move_keeps_the_recording_for_recovery(store, tmp_path, clock, monkeypatch):
    session = record(store, seconds=2)
    real_move = storage._move_file

    def broken(source, target):
        raise PermissionError('library is read-only')

    monkeypatch.setattr(storage, '_move_file', broken)
    with pytest.raises(PermissionError):
        store.finalize(session)
    monkeypatch.setattr(storage, '_move_file', real_move)

    [pending] = make_store(tmp_path, clock).pending_sessions()
    folder = store.finalize(pending)

    with wave.open(str(tmp_path / 'library' / folder / 'recording.wav')) as wav:
        assert wav.getnframes() == 200


def test_a_converted_session_without_raw_audio_is_kept(store):
    session = record(store, seconds=2)
    store._write_wav(session.raw_path, session.path / 'recording.wav')
    session.raw_path.unlink()

    folder = store.finalize(session)

    assert store.folder_exists(folder)


def test_free_space_considers_the_library(store, monkeypatch):
    usage = {'work': 500, 'library': 20}

    def disk_usage(path):
        name = 'library' if path.name == 'Recordings' else 'work'
        return shutil._ntuple_diskusage(0, 0, usage[name] * 1024 * 1024)

    monkeypatch.setattr(storage.shutil, 'disk_usage', disk_usage)

    assert store.free_space_mb() == 20
