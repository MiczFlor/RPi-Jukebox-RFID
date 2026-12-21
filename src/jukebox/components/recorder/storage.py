"""Recording files: work sessions, library folders and the trash

Layout (see the spec, Storage):

* ``<work_dir>/<id>/audio.raw`` and ``session.json`` while recording
* ``<library>/<library_folder>/<id>/recording.wav`` once saved
* ``<trash_dir>/<id>/recording.wav`` and ``trash.json`` once erased

``<id>`` is the start time ``YYYY-MM-DD_HHMMSS`` with an optional ``_N`` suffix. Every id coming from
outside (RPC) is validated against that pattern, so no path outside these folders can be reached.
"""

import errno
import json
import logging
import os
import re
import shutil
import time
import wave
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional

logger = logging.getLogger('jb.recorder.storage')

ID_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}_\d{6}(_\d+)?$')
WAV_NAME = 'recording.wav'
RAW_NAME = 'audio.raw'
SESSION_NAME = 'session.json'
TRASH_META = 'trash.json'
#: Signed 16 bit mono
BYTES_PER_FRAME = 2
_ID_TIME_FORMAT = '%Y-%m-%d_%H%M%S'
_ID_TIME_LENGTH = 17
_CHUNK = 64 * 1024
_DAY = 24 * 3600


@dataclass(frozen=True)
class Session:
    id: str
    card_id: Optional[str]
    path: Path

    @property
    def raw_path(self) -> Path:
        return self.path / RAW_NAME


def _move_file(source: Path, target: Path) -> None:
    """Move a file so that *target* never holds a partial file, also across filesystems"""
    try:
        os.replace(source, target)
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        partial = target.with_name(target.name + '.part')
        shutil.copyfile(source, partial)
        os.replace(partial, target)
        source.unlink()


def _iso(timestamp: float) -> str:
    return datetime.fromtimestamp(timestamp).isoformat(timespec='seconds')


def _created_iso(recording_id: str) -> str:
    return datetime.strptime(recording_id[:_ID_TIME_LENGTH], _ID_TIME_FORMAT).isoformat()


class RecordingStore:
    def __init__(self, library_root, library_folder: str = 'Recordings',
                 work_dir='../../shared/recordings/work', trash_dir='../../shared/recordings/trash', *,
                 sample_rate: int = 22050, min_duration_sec: float = 1.0, retention_days: int = 30,
                 now: Callable[[], float] = time.time):
        self._library_root = Path(library_root)
        self._library_folder = str(library_folder).strip('/')
        self._work_dir = Path(work_dir)
        self._trash_dir = Path(trash_dir)
        self._sample_rate = int(sample_rate)
        self._min_duration = float(min_duration_sec)
        self._retention_days = int(retention_days)
        self._now = now

    @property
    def library_folder(self) -> str:
        """Library folder holding all recordings, relative to the music library"""
        return self._library_folder

    @property
    def _recordings_dir(self) -> Path:
        return self._library_root / self._library_folder

    def ensure_dirs(self) -> None:
        for directory in (self._recordings_dir, self._work_dir, self._trash_dir):
            directory.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Ids and folders

    @staticmethod
    def validate_id(recording_id) -> str:
        if not isinstance(recording_id, str) or not ID_PATTERN.fullmatch(recording_id):
            raise ValueError(f"Invalid recording id: {recording_id!r}")
        return recording_id

    def folder_of(self, recording_id) -> str:
        """Library folder of a recording, e.g. ``Recordings/2026-12-21_153012``"""
        return f'{self._library_folder}/{self.validate_id(recording_id)}'

    def id_of(self, folder) -> Optional[str]:
        """Recording id of a library folder, or None if it is not a recording folder"""
        prefix = f'{self._library_folder}/'
        if not isinstance(folder, str) or not folder.startswith(prefix):
            return None
        candidate = folder[len(prefix):]
        return candidate if ID_PATTERN.fullmatch(candidate) else None

    def folder_exists(self, folder) -> bool:
        recording_id = self.id_of(folder)
        return recording_id is not None and (self._recordings_dir / recording_id / WAV_NAME).is_file()

    def _new_id(self) -> str:
        base = time.strftime(_ID_TIME_FORMAT, time.localtime(self._now()))
        return self._unique(base, (self._recordings_dir, self._work_dir, self._trash_dir))

    @staticmethod
    def _unique(recording_id: str, directories) -> str:
        base = recording_id[:_ID_TIME_LENGTH]
        candidate = recording_id
        number = 1
        while any((directory / candidate).exists() for directory in directories):
            number += 1
            candidate = f'{base}_{number}'
        return candidate

    # ------------------------------------------------------------------
    # Sessions

    def new_session(self, card_id: Optional[str]) -> Session:
        recording_id = self._new_id()
        path = self._work_dir / recording_id
        path.mkdir(parents=True)
        (path / SESSION_NAME).write_text(json.dumps({'card_id': card_id, 'started_at': self._now()}))
        (path / RAW_NAME).touch()
        return Session(recording_id, card_id, path)

    def recorded_seconds(self, session: Session) -> float:
        try:
            size = session.raw_path.stat().st_size
        except FileNotFoundError:
            return 0.0
        return size / (self._sample_rate * BYTES_PER_FRAME)

    def pending_sessions(self) -> List[Session]:
        """Sessions left in the work directory, e.g. after a power loss"""
        if not self._work_dir.is_dir():
            return []
        sessions = []
        for path in sorted(self._work_dir.iterdir()):
            if not path.is_dir() or not ID_PATTERN.fullmatch(path.name):
                continue
            card_id = None
            try:
                card_id = json.loads((path / SESSION_NAME).read_text()).get('card_id')
            except (OSError, ValueError) as error:
                logger.warning(f"Unreadable session data in '{path}': {error}")
            sessions.append(Session(path.name, card_id, path))
        return sessions

    def finalize(self, session: Session) -> Optional[str]:
        """Turn a session into a library recording

        Returns the library folder, or None if the recording was too short and has been discarded.

        Safe to repeat after a crash: the session is removed only once its WAV file is in the library, and
        a session that already holds its WAV file is never discarded."""
        wav_path = session.path / WAV_NAME
        if not wav_path.is_file():
            if self.recorded_seconds(session) < self._min_duration:
                self.discard(session)
                return None
            partial = session.path / (WAV_NAME + '.part')
            self._write_wav(session.raw_path, partial)
            os.replace(partial, wav_path)
        self._recordings_dir.mkdir(parents=True, exist_ok=True)
        target_id = self._unique(session.id, (self._recordings_dir,))
        target = self._recordings_dir / target_id
        target.mkdir()
        try:
            _move_file(wav_path, target / WAV_NAME)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        self.discard(session)
        return f'{self._library_folder}/{target_id}'

    def discard(self, session: Session) -> None:
        shutil.rmtree(session.path, ignore_errors=True)

    def _write_wav(self, raw_path: Path, wav_path: Path) -> None:
        remaining = (raw_path.stat().st_size // BYTES_PER_FRAME) * BYTES_PER_FRAME
        with open(raw_path, 'rb') as raw, wave.open(str(wav_path), 'wb') as wav:
            wav.setnchannels(1)
            wav.setsampwidth(BYTES_PER_FRAME)
            wav.setframerate(self._sample_rate)
            while remaining > 0:
                chunk = raw.read(min(_CHUNK, remaining))
                if not chunk:
                    break
                wav.writeframes(chunk)
                remaining -= len(chunk)

    # ------------------------------------------------------------------
    # Listing

    def list_recordings(self, card_ids_by_folder: Mapping[str, List[str]]) -> List[Dict]:
        """All recordings, library and trash, newest first"""
        items = []
        for path in self._recording_dirs(self._recordings_dir):
            folder = f'{self._library_folder}/{path.name}'
            card_ids = sorted(card_ids_by_folder.get(folder, []))
            items.append(self._entry(path, folder, card_ids, 'assigned' if card_ids else 'unassigned', None))
        for path in self._recording_dirs(self._trash_dir):
            items.append(self._entry(path, None, [], 'trash', self._trash_meta(path).get('trashed_at')))
        items.sort(key=lambda item: item['id'], reverse=True)
        return items

    def _entry(self, path: Path, folder, card_ids, status, trashed_at) -> Dict:
        purge_at = None
        if trashed_at is not None and self._retention_days > 0:
            purge_at = _iso(trashed_at + self._retention_days * _DAY)
        return {
            'id': path.name,
            'folder': folder,
            'created': _created_iso(path.name),
            'duration_sec': self._duration(path / WAV_NAME),
            'card_ids': card_ids,
            'status': status,
            'trashed_at': _iso(trashed_at) if trashed_at is not None else None,
            'purge_at': purge_at,
        }

    @staticmethod
    def _recording_dirs(directory: Path) -> List[Path]:
        if not directory.is_dir():
            return []
        return sorted(path for path in directory.iterdir()
                      if path.is_dir() and ID_PATTERN.fullmatch(path.name) and (path / WAV_NAME).is_file())

    @staticmethod
    def _duration(wav_path: Path) -> float:
        try:
            with wave.open(str(wav_path), 'rb') as wav:
                return round(wav.getnframes() / wav.getframerate(), 1)
        except (OSError, EOFError, wave.Error, ZeroDivisionError):
            return 0.0

    @staticmethod
    def _trash_meta(path: Path) -> Dict:
        try:
            return json.loads((path / TRASH_META).read_text())
        except (OSError, ValueError):
            return {}

    # ------------------------------------------------------------------
    # Trash

    def trash(self, recording_id: str, card_ids) -> str:
        """Move a library recording to the trash. Returns its id in the trash"""
        source = self._recordings_dir / self.validate_id(recording_id)
        if not (source / WAV_NAME).is_file():
            raise FileNotFoundError(f"No recording '{recording_id}'")
        self._trash_dir.mkdir(parents=True, exist_ok=True)
        target_id = self._unique(recording_id, (self._trash_dir,))
        shutil.move(str(source), str(self._trash_dir / target_id))
        meta = {'trashed_at': self._now(), 'card_ids': list(card_ids)}
        (self._trash_dir / target_id / TRASH_META).write_text(json.dumps(meta))
        return target_id

    def restore(self, recording_id: str) -> str:
        """Move a recording from the trash back into the library. Returns its library folder"""
        source = self._trash_dir / self.validate_id(recording_id)
        if not (source / WAV_NAME).is_file():
            raise FileNotFoundError(f"No recording '{recording_id}' in the trash")
        (source / TRASH_META).unlink(missing_ok=True)
        self._recordings_dir.mkdir(parents=True, exist_ok=True)
        target_id = self._unique(recording_id, (self._recordings_dir,))
        shutil.move(str(source), str(self._recordings_dir / target_id))
        return f'{self._library_folder}/{target_id}'

    def purge(self, recording_id: str) -> None:
        """Delete a recording from the trash permanently"""
        path = self._trash_dir / self.validate_id(recording_id)
        if not path.is_dir():
            raise FileNotFoundError(f"No recording '{recording_id}' in the trash")
        shutil.rmtree(path)

    def purge_expired(self) -> List[str]:
        """Delete trash entries older than the retention period. Returns the purged ids"""
        if self._retention_days <= 0:
            return []
        cutoff = self._now() - self._retention_days * _DAY
        purged = []
        for path in self._recording_dirs(self._trash_dir):
            trashed_at = self._trash_meta(path).get('trashed_at', path.stat().st_mtime)
            if trashed_at <= cutoff:
                shutil.rmtree(path, ignore_errors=True)
                purged.append(path.name)
        if purged:
            logger.info(f"Purged recordings from the trash: {purged}")
        return purged

    def free_space_mb(self) -> float:
        """Free space in MB on the fuller of the work and the library filesystem"""
        return min(self._free_mb(self._work_dir), self._free_mb(self._recordings_dir))

    @staticmethod
    def _free_mb(path: Path) -> float:
        while not path.exists() and path != path.parent:
            path = path.parent
        return shutil.disk_usage(path).free / (1024 * 1024)
