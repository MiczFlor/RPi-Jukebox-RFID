import logging
import threading
from typing import Any, Dict, Optional

import jukebox.plugs as plugs

from .playcontentcallback import PlayCardState, PlayContentCallbacks


logger = logging.getLogger('jb.player')


class PlayerCoordinator:
    """Provider-neutral facade for playback and content backends."""

    def __init__(self, play_card_callbacks: Optional[PlayContentCallbacks] = None,
                 playback_command_callbacks=None):
        self._backends: Dict[str, Any] = {}
        self._default_backend_name: Optional[str] = None
        self._active_backend_name: Optional[str] = None
        self._lock = threading.RLock()
        self._play_card_callbacks = play_card_callbacks
        self._playback_command_callbacks = playback_command_callbacks

    def _notify_playback_command(self, command: str) -> None:
        """Run the playback-command callbacks. Called before acquiring the coordinator lock"""
        if self._playback_command_callbacks is not None:
            self._playback_command_callbacks.run_callbacks(command)

    def register_backend(self, name: str, backend: Any, make_active: bool = False) -> None:
        """Register a backend, selecting the first registered backend by default."""
        if not name:
            raise ValueError("Player backend name must not be empty")
        with self._lock:
            if name in self._backends:
                raise ValueError(f"Player backend '{name}' is already registered")
            self._backends[name] = backend
            if self._default_backend_name is None:
                self._default_backend_name = name
            if self._active_backend_name is None or make_active:
                self._select_backend(name)

    @staticmethod
    def _set_backend_active(backend: Any, active: bool) -> None:
        set_active = getattr(backend, 'set_active', None)
        if callable(set_active):
            set_active(active)

    def _get_backend(self, name: str) -> Any:
        try:
            return self._backends[name]
        except KeyError:
            available = ', '.join(self._backends) or 'none'
            raise KeyError(
                f"Unknown player backend '{name}'. Available backends: {available}"
            ) from None

    def _get_active_backend(self) -> Any:
        if self._active_backend_name is None:
            raise RuntimeError("No player backend is registered")
        return self._get_backend(self._active_backend_name)

    def _get_default_backend_name(self) -> str:
        if self._default_backend_name is None:
            raise RuntimeError("No player backend is registered")
        return self._default_backend_name

    def _select_backend(self, name: str) -> Any:
        backend = self._get_backend(name)
        if self._active_backend_name == name:
            return backend
        if self._active_backend_name is not None:
            active_backend = self._get_active_backend()
            self._call_backend(active_backend, 'stop')
            self._set_backend_active(active_backend, False)
        self._active_backend_name = name
        self._set_backend_active(backend, True)
        logger.info(f"Selected player backend '{name}'")
        return backend

    def _content_backend_name(self, provider=None, content_uri=None) -> str:
        if isinstance(content_uri, str) and content_uri.startswith('spotify:'):
            return provider or 'spotify'
        return provider or self._get_default_backend_name()

    def _content_backend(self, provider=None, content_uri=None) -> Any:
        return self._select_backend(
            self._content_backend_name(provider, content_uri)
        )

    def _call_backend(self, backend: Any, method: str, *args, **kwargs):
        func = getattr(backend, method, None)
        if not callable(func):
            backend_name = backend.__class__.__name__
            raise NotImplementedError(
                f"Player backend '{backend_name}' does not support '{method}'"
            )
        return func(*args, **kwargs)

    def _call_named(self, backend_name: str, method: str, *args, **kwargs):
        with self._lock:
            return self._call_backend(
                self._get_backend(backend_name),
                method,
                *args,
                **kwargs,
            )

    def _call_default(self, method: str, *args, **kwargs):
        return self._call_named(
            self._get_default_backend_name(),
            method,
            *args,
            **kwargs,
        )

    def _call_active(self, method: str, *args, **kwargs):
        with self._lock:
            return self._call_backend(self._get_active_backend(), method, *args, **kwargs)

    @plugs.tag
    def list_backends(self):
        with self._lock:
            return list(self._backends)

    @plugs.tag
    def get_active_backend(self):
        with self._lock:
            return self._active_backend_name

    @plugs.tag
    def get_default_backend(self):
        with self._lock:
            return self._default_backend_name

    @plugs.tag
    def select_backend(self, name: str):
        """Stop the current backend and select another registered backend."""
        if name != self.get_active_backend():
            self._notify_playback_command('select_backend')
        with self._lock:
            self._select_backend(name)
            return name

    @plugs.tag
    def get_player_type_and_version(self):
        return self._call_active('get_player_type_and_version')

    @plugs.tag
    def update(self, folder=None):
        """Rescan the library, or only *folder* (relative to the library root)"""
        if folder is None:
            return self._call_default('update')
        return self._call_default('update', folder)

    @plugs.tag
    def update_wait(self, folder=None):
        """Rescan like :meth:`update` and wait until the rescan has finished"""
        if folder is None:
            return self._call_default('update_wait')
        return self._call_default('update_wait', folder)

    @plugs.tag
    def play(self, pos=None):
        """
        Start playback on the active backend

        :param pos: Optional position in the backend's current playlist, counting from 0.
                    Omit to start at the current position
        """
        self._notify_playback_command('play')
        # Forward only when given, so backends with an argument-less play() keep working
        if pos is None:
            return self._call_active('play')
        return self._call_active('play', pos)

    @plugs.tag
    def stop(self):
        self._notify_playback_command('stop')
        return self._call_active('stop')

    @plugs.tag
    def pause(self, state: int = 1):
        # pause(0) resumes playback
        self._notify_playback_command('resume' if str(state) == '0' else 'pause')
        return self._call_active('pause', state)

    @plugs.tag
    def prev(self):
        self._notify_playback_command('prev')
        return self._call_active('prev')

    @plugs.tag
    def next(self):
        self._notify_playback_command('next')
        return self._call_active('next')

    @plugs.tag
    def seek(self, new_time):
        self._notify_playback_command('seek')
        return self._call_active('seek', new_time)

    @plugs.tag
    def rewind(self):
        self._notify_playback_command('rewind')
        return self._call_active('rewind')

    @plugs.tag
    def replay(self):
        self._notify_playback_command('replay')
        return self._call_active('replay')

    @plugs.tag
    def toggle(self):
        self._notify_playback_command('toggle')
        return self._call_active('toggle')

    @plugs.tag
    def replay_if_stopped(self):
        self._notify_playback_command('replay_if_stopped')
        return self._call_active('replay_if_stopped')

    @plugs.tag
    def shuffle(self, option='toggle'):
        return self._call_active('shuffle', option)

    @plugs.tag
    def repeat(self, option='toggle'):
        return self._call_active('repeat', option)

    @plugs.tag
    def get_current_song(self, param):
        return self._call_active('get_current_song', param)

    @plugs.tag
    def map_filename_to_playlist_pos(self, filename):
        return self._call_active('map_filename_to_playlist_pos', filename)

    @plugs.tag
    def remove(self):
        return self._call_active('remove')

    @plugs.tag
    def move(self):
        return self._call_active('move')

    @plugs.tag
    def play_single(self, song_url, provider=None):
        self._notify_playback_command('play_single')
        with self._lock:
            backend = self._content_backend(provider, song_url)
            return self._call_backend(backend, 'play_single', song_url)

    @plugs.tag
    def resume(self):
        self._notify_playback_command('resume')
        return self._call_active('resume')

    @plugs.tag
    def play_card(self, folder: str, recursive: bool = False):
        self._notify_playback_command('play_card')
        with self._lock:
            backend = self._content_backend()
            is_second_swipe = self._call_backend(backend, 'is_second_swipe', folder)
            if is_second_swipe:
                if self._play_card_callbacks is not None:
                    self._play_card_callbacks.run_callbacks(folder, PlayCardState.secondSwipe)
                return self._call_backend(backend, 'play_second_swipe')

            if self._play_card_callbacks is not None:
                self._play_card_callbacks.run_callbacks(folder, PlayCardState.firstSwipe)
            return self._call_backend(backend, 'play_folder', folder, recursive)

    @plugs.tag
    def get_single_coverart(self, song_url, provider=None):
        return self._call_named(
            self._content_backend_name(provider, song_url),
            'get_single_coverart',
            song_url,
        )

    @plugs.tag
    def get_album_coverart(
            self,
            albumartist: str,
            album: str,
            content_uri=None,
            provider=None):
        backend_name = self._content_backend_name(provider, content_uri)
        args = (albumartist, album, content_uri) if content_uri else (albumartist, album)
        return self._call_named(backend_name, 'get_album_coverart', *args)

    @plugs.tag
    def flush_coverart_cache(self):
        return self._call_default('flush_coverart_cache')

    @plugs.tag
    def get_folder_content(self, folder: str):
        return self._call_default('get_folder_content', folder)

    @plugs.tag
    def play_folder(self, folder: str, recursive: bool = False) -> None:
        self._notify_playback_command('play_folder')
        with self._lock:
            backend = self._content_backend()
            return self._call_backend(backend, 'play_folder', folder, recursive)

    @plugs.tag
    def play_album(
            self,
            albumartist: str,
            album: str,
            content_uri=None,
            provider=None):
        self._notify_playback_command('play_album')
        with self._lock:
            backend = self._content_backend(provider, content_uri)
            args = (albumartist, album, content_uri) if content_uri else (albumartist, album)
            return self._call_backend(backend, 'play_album', *args)

    @plugs.tag
    def queue_load(self, folder):
        self._notify_playback_command('queue_load')
        return self._call_default('queue_load', folder)

    @plugs.tag
    def playerstatus(self):
        return self._call_active('playerstatus')

    @plugs.tag
    def playlistinfo(self):
        return self._call_active('playlistinfo')

    @plugs.tag
    def list_all_dirs(self):
        return self._call_default('list_all_dirs')

    @plugs.tag
    def list_albums(self, provider=None):
        with self._lock:
            if provider:
                return self._call_backend(
                    self._get_backend(provider),
                    'list_albums',
                )
            if len(self._backends) == 1:
                return self._call_backend(
                    next(iter(self._backends.values())),
                    'list_albums',
                )

            result = []
            for name, backend in self._backends.items():
                try:
                    result.extend(self._call_backend(backend, 'list_albums') or [])
                except Exception as error:
                    logger.warning("Could not read '%s' player catalog: %s", name, error)
            return result

    @plugs.tag
    def list_library_sources(self):
        with self._lock:
            result = []
            for backend in self._backends.values():
                source = getattr(backend, 'library_source', None)
                if callable(source):
                    source_metadata = source()
                    if source_metadata:
                        result.append(source_metadata)
            return result

    @plugs.tag
    def list_library_items(self, provider=None, content_types=None):
        with self._lock:
            backend_names = [provider] if provider else list(self._backends)
            result = []
            for name in backend_names:
                backend = self._get_backend(name)
                try:
                    result.extend(
                        self._call_backend(
                            backend,
                            'list_library_items',
                            content_types,
                        ) or []
                    )
                except Exception as error:
                    if provider:
                        raise
                    logger.warning("Could not read '%s' player catalog: %s", name, error)
            return result

    @plugs.tag
    def list_songs_by_artist_and_album(
            self,
            albumartist,
            album,
            content_uri=None,
            provider=None):
        backend_name = self._content_backend_name(provider, content_uri)
        args = (albumartist, album, content_uri) if content_uri else (albumartist, album)
        return self._call_named(
            backend_name,
            'list_songs_by_artist_and_album',
            *args,
        )

    @plugs.tag
    def get_song_by_url(self, song_url, provider=None):
        return self._call_named(
            self._content_backend_name(provider, song_url),
            'get_song_by_url',
            song_url,
        )

    def get_volume(self):
        return self._call_active('get_volume')

    def set_volume(self, volume):
        return self._call_active('set_volume', volume)

    def exit(self):
        with self._lock:
            return [
                self._call_backend(backend, 'exit')
                for backend in reversed(list(self._backends.values()))
            ]
