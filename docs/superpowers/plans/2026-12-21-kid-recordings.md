# Kid Recordings Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let kids record audio onto blank RFID cards, play it back by tapping the card and erase it again, and let parents manage recordings in the Web App, as specified in `docs/superpowers/specs/2026-12-21-kid-recordings-design.md`.

**Architecture:** A new `recorder` plugin (`src/jukebox/components/recorder/`) combines a pure state machine (`state.py`) with an `arecord` capture wrapper, a file store, audible feedback and an orchestrating service. Two small, generic hooks connect it to the core: a card claim hook in the RFID reader and playback-command callbacks in the player coordinator. The Web App gets a Recordings section, live refresh on the Cards page, and card editor support for recording and recorder cards.

**Tech Stack:** Python 3.11 (pytest, flake8 with max-complexity 12), `arecord` (alsa-utils), MPD via the player coordinator, React with MUI, i18next and Vitest.

---

## Conventions for this plan

- Work in the worktree `../RPi-Jukebox-RFID-kid-recordings` on branch `feat/kid-recordings`. It has `.venv` and `src/webapp/node_modules` symlinked from the main checkout.
- Python tests: `.venv/bin/python -m pytest -c pytest.ini <paths> -q`.
- Python lint: `.venv/bin/flake8 --config .flake8 <paths>`.
- Web App tests: `cd src/webapp && npx vitest run <paths>`. Web App lint: `cd src/webapp && npx eslint <paths>`.
- Baseline before this plan: 276 Python tests pass. The three `test/installation/test_soloist.py::test_verified_archive_installs_atomically` cases fail on macOS only, because GNU `sha256sum` is missing. Treat those three as known.
- Code blocks whose info string contains `file=<path>` are the **complete content** of a new file. Other code blocks show the exact edit to make.
- **Threading rule for the recorder** (from the plugs module): all plugin calls share one global lock. The recorder must never call another plugin (`plugs.*`, the host object, the feedback object) while holding its own lock. It also must never wait for another thread inside a playback-command callback.

## File map

| File | Responsibility |
| --- | --- |
| `src/jukebox/components/player/__init__.py` | Add `playback_command_callbacks` |
| `src/jukebox/components/player/coordinator.py` | Notify callbacks before playback commands; `update`/`update_wait` take a folder |
| `src/jukebox/components/player/backends/mpd.py` | Folder-scoped `update`/`update_wait` |
| `src/jukebox/components/player/mpd_plugin.py` | Pass the callbacks to the coordinator |
| `src/jukebox/components/rfid/reader/__init__.py` | `set_card_claimant` hook |
| `src/jukebox/components/timers/idle_shutdown_timer.py` | Recorder activity detector |
| `src/jukebox/jukebox/speaking_text/__init__.py` | `say` returns the espeak process |
| `src/jukebox/components/rpc_command_alias.py` | `recorder_start`, `recorder_erase`, `play_recording`; drop v2 recording stubs |
| `src/jukebox/components/recorder/__init__.py` | Package docstring only (no plugin side effects) |
| `src/jukebox/components/recorder/state.py` | Pure state machine |
| `src/jukebox/components/recorder/cardkinds.py` | Classify card entries |
| `src/jukebox/components/recorder/capture.py` | `arecord` wrapper |
| `src/jukebox/components/recorder/storage.py` | Sessions, finalize, trash, listing |
| `src/jukebox/components/recorder/feedback.py` | Sounds and optional speech |
| `src/jukebox/components/recorder/service.py` | Orchestration and threading |
| `src/jukebox/components/recorder/plugin.py` | Plugin entry point (`recorder`), config, RPC functions |
| `resources/default-settings/jukebox.default.yaml` | Load the plugin; `recorder:` section |
| `tools/generate_recorder_sounds.py`, `resources/audio/recorder/*.wav` | Default feedback sounds |
| `src/webapp/src/commands/index.js`, `src/webapp/src/config.js` | Recorder commands, subscriptions, action groups |
| `src/webapp/src/components/Recordings/*` | New Recordings section |
| `src/webapp/src/components/Cards/*` | Live refresh, recording labels, editor groups |
| `src/webapp/src/components/Navigation/index.jsx`, `src/webapp/src/router.jsx` | Route and navigation item |
| `src/webapp/public/locales/{en,de}/translation.json` | Strings |
| `documentation/builders/recordings.md` and index | Builder documentation |

---

### Task 1: Player playback-command callbacks and folder-scoped rescans

**Files:**

- Modify: `src/jukebox/components/player/__init__.py`
- Modify: `src/jukebox/components/player/coordinator.py`
- Modify: `src/jukebox/components/player/backends/mpd.py:327-337`
- Modify: `src/jukebox/components/player/mpd_plugin.py:17`
- Test: `test/player/test_player_coordinator.py`, `test/player/test_mpd_backend_contract.py`

- [ ] **Step 1: Write the failing coordinator tests**

Append to `test/player/test_player_coordinator.py`:

```python
@pytest.mark.parametrize(
    ('method', 'args'),
    [
        ('play', ()),
        ('stop', ()),
        ('pause', ()),
        ('prev', ()),
        ('next', ()),
        ('seek', (5,)),
        ('rewind', ()),
        ('replay', ()),
        ('toggle', ()),
        ('replay_if_stopped', ()),
        ('resume', ()),
        ('play_single', ('album/song.mp3',)),
        ('play_folder', ('album',)),
        ('play_album', ('Artist', 'Album')),
        ('queue_load', ('album',)),
    ],
)
def test_playback_commands_notify_callbacks_before_the_backend(method, args):
    events = []
    backend = backend_with(**{method: Mock(side_effect=lambda *a: events.append('backend'))})
    callbacks = Mock()
    callbacks.run_callbacks.side_effect = lambda command: events.append(f'notify:{command}')
    coordinator = PlayerCoordinator(playback_command_callbacks=callbacks)
    coordinator.register_backend('mpd', backend)

    getattr(coordinator, method)(*args)

    assert events == [f'notify:{method}', 'backend']


def test_play_card_notifies_callbacks_once():
    callbacks = Mock()
    backend = backend_with(is_second_swipe=Mock(return_value=False), play_folder=Mock())
    coordinator = PlayerCoordinator(playback_command_callbacks=callbacks)
    coordinator.register_backend('mpd', backend)

    coordinator.play_card('Recordings/2026-12-21_153012')

    callbacks.run_callbacks.assert_called_once_with('play_card')


def test_switching_backends_notifies_but_reselecting_does_not():
    callbacks = Mock()
    coordinator = PlayerCoordinator(playback_command_callbacks=callbacks)
    coordinator.register_backend('mpd', backend_with())
    coordinator.register_backend('streaming', backend_with())

    coordinator.select_backend('mpd')
    callbacks.run_callbacks.assert_not_called()

    coordinator.select_backend('streaming')
    callbacks.run_callbacks.assert_called_once_with('select_backend')


@pytest.mark.parametrize(
    ('method', 'args'),
    [
        ('update', ()),
        ('update_wait', ()),
        ('shuffle', ()),
        ('repeat', ()),
        ('playerstatus', ()),
        ('get_volume', ()),
        ('set_volume', (3,)),
    ],
)
def test_other_commands_do_not_notify(method, args):
    callbacks = Mock()
    coordinator = PlayerCoordinator(playback_command_callbacks=callbacks)
    coordinator.register_backend('mpd', backend_with(**{method: Mock()}))

    getattr(coordinator, method)(*args)

    callbacks.run_callbacks.assert_not_called()


def test_update_forwards_an_optional_folder():
    update = Mock()
    update_wait = Mock()
    coordinator = PlayerCoordinator()
    coordinator.register_backend('mpd', backend_with(update=update, update_wait=update_wait))

    coordinator.update('Recordings')
    coordinator.update_wait(folder='Recordings')

    update.assert_called_once_with('Recordings')
    update_wait.assert_called_once_with('Recordings')
```

- [ ] **Step 2: Write the failing MPD backend tests**

Append to `test/player/test_mpd_backend_contract.py`:

```python
def test_update_rescans_everything_without_a_folder():
    backend = mpd_backend()
    backend.mpd_lock = nullcontext()
    update = Mock(return_value='7')
    backend.mpd_client = SimpleNamespace(update=update)

    assert backend.update() == '7'

    update.assert_called_once_with()


def test_update_scopes_the_rescan_to_a_folder():
    backend = mpd_backend()
    backend.mpd_lock = nullcontext()
    update = Mock(return_value='8')
    backend.mpd_client = SimpleNamespace(update=update)

    assert backend.update('Recordings') == '8'

    update.assert_called_once_with('Recordings')


def test_update_wait_waits_for_the_folder_rescan(monkeypatch):
    backend = mpd_backend()
    backend.mpd_lock = nullcontext()
    backend.mpd_client = SimpleNamespace(update=Mock(return_value='9'))
    waited = []
    monkeypatch.setattr(backend, '_db_wait_for_update', waited.append)

    assert backend.update_wait('Recordings') == '9'

    assert waited == ['9']
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -c pytest.ini test/player -q`
Expected: FAIL with `TypeError: PlayerCoordinator.__init__() got an unexpected keyword argument 'playback_command_callbacks'` and `TypeError: PlayerMPD.update() takes 1 positional argument but 2 were given`.

- [ ] **Step 4: Add the callback handler to the player package**

In `src/jukebox/components/player/__init__.py`, change the imports and add the handler after `play_card_callbacks`:

```python
import os
import re
import logging
import threading
import jukebox.cfghandler
from typing import Optional
from jukebox.callingback import CallbackHandler
from .playcontentcallback import PlayContentCallbacks, PlayCardState
```

```python
#: Callbacks run before every player command that starts or changes playback.
#: Signature: ``func(command: str)``. The recorder uses it to end a recording session
#: whenever something else wants to play. Re-entrant, so a callback may trigger player commands.
playback_command_callbacks = CallbackHandler(
    'playback_command_callbacks', logger, context=threading.RLock()
)
```

- [ ] **Step 5: Notify from the coordinator and scope rescans**

In `src/jukebox/components/player/coordinator.py`, add after `logger = logging.getLogger('jb.player')`:

```python
#: Commands that start or change playback. They run the playback-command callbacks first.
PLAYBACK_COMMANDS = frozenset({
    'play', 'stop', 'pause', 'prev', 'next', 'seek', 'rewind', 'replay', 'toggle',
    'replay_if_stopped', 'resume', 'play_single', 'play_card', 'play_folder', 'play_album',
    'queue_load', 'select_backend',
})
```

Replace the constructor and add the notifier:

```python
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
```

Replace `select_backend`, `update` and `update_wait`:

```python
    @plugs.tag
    def select_backend(self, name: str):
        """Stop the current backend and select another registered backend."""
        if name != self.get_active_backend():
            self._notify_playback_command('select_backend')
        with self._lock:
            self._select_backend(name)
            return name
```

```python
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
```

Make each playback command notify first. The full set of replacements:

```python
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
        self._notify_playback_command('pause')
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
```

```python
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
```

(keep the rest of `play_card` unchanged)

```python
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
```

- [ ] **Step 6: Scope the MPD rescan**

In `src/jukebox/components/player/backends/mpd.py`, replace `update` and `update_wait`:

```python
    @plugs.tag
    def update(self, folder=None):
        """Start a library rescan, limited to *folder* when given. Returns the MPD update job id"""
        with self.mpd_lock:
            state = self.mpd_client.update() if folder is None else self.mpd_client.update(folder)
        return state

    @plugs.tag
    def update_wait(self, folder=None):
        """Rescan like :meth:`update` and wait until MPD has finished"""
        state = self.update(folder)
        self._db_wait_for_update(state)
        return state
```

- [ ] **Step 7: Wire the callbacks in the MPD player factory**

In `src/jukebox/components/player/mpd_plugin.py`, replace the coordinator construction:

```python
    player_ctrl = PlayerCoordinator(
        components.player.play_card_callbacks,
        components.player.playback_command_callbacks,
    )
```

- [ ] **Step 8: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -c pytest.ini test/player -q`
Expected: PASS (all player tests).

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/player`
Expected: `0` (no findings).

- [ ] **Step 9: Commit**

```bash
git add src/jukebox/components/player test/player
git commit -m "feat(player): Notify playback commands and scope rescans

Add playback_command_callbacks, which the coordinator runs before every
command that starts or changes playback. The recorder uses them to end
a session when something else wants to play. update and update_wait
now accept a folder, so a single library folder can be rescanned."
```

---

### Task 2: RFID reader card claim hook

**Files:**

- Modify: `src/jukebox/components/rfid/reader/__init__.py`
- Test: `test/rfid/test_reader_claim.py`

- [ ] **Step 1: Write the failing test**

```python file=test/rfid/test_reader_claim.py
import importlib
import logging
import sys
import types
from types import SimpleNamespace

import pytest

import jukebox.cfghandler
import jukebox.plugs as plugs


class FakeReader:
    card_ids = []

    def __init__(self, reader_cfg_key):
        self._card_ids = list(type(self).card_ids)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def __iter__(self):
        return iter(self._card_ids)

    def stop(self):
        pass


@pytest.fixture
def reader(monkeypatch):
    monkeypatch.setattr(plugs, 'ALLOW_DIRECT_IMPORTS', True)
    module = sys.modules.get('components.rfid.reader') or importlib.import_module('components.rfid.reader')
    yield module
    module.set_card_claimant(None)


@pytest.fixture
def rig(reader, monkeypatch):
    hardware = types.ModuleType('components.rfid.hardware.fake_claim.fake_claim')
    hardware.ReaderClass = FakeReader
    monkeypatch.setitem(sys.modules, 'components.rfid.hardware.fake_claim.fake_claim', hardware)
    cfg_rfid = jukebox.cfghandler.ConfigHandler('test_rfid')
    cfg_rfid.config_dict({'rfid': {'readers': {'test': {
        'module': 'fake_claim', 'same_id_delay': 0,
        'place_not_swipe': {'enabled': False, 'card_removal_action': {'alias': 'pause'}}}}}})
    monkeypatch.setattr(reader, 'cfg_rfid', cfg_rfid)

    result = SimpleNamespace(actions=[], published=[], callbacks=[])
    monkeypatch.setattr(reader.plugs, 'loaded_as', lambda module_name: 'rfid')
    monkeypatch.setattr(reader.plugs, 'call_ignore_errors',
                        lambda *args, **kwargs: result.actions.append(args[:3]))
    monkeypatch.setattr(reader.publishing, 'get_publisher',
                        lambda: SimpleNamespace(send=lambda topic, value: result.published.append(value)))
    monkeypatch.setattr(reader.rfid_card_detect_callbacks, 'run_callbacks',
                        lambda card_id, state: result.callbacks.append((card_id, state.name)))

    def run(cards, card_ids):
        cfg_cards = jukebox.cfghandler.ConfigHandler('test_cards')
        cfg_cards.config_dict(cards)
        monkeypatch.setattr(reader, 'cfg_cards', cfg_cards)
        FakeReader.card_ids = card_ids
        runner = reader.ReaderRunner('test')
        runner._cancel.wait = lambda timeout=None: False
        runner.run()
        return result

    result.run = run
    return result


CARDS = {'music': {'alias': 'play_card', 'args': ['Music']}}


def test_without_claimant_cards_act_normally(rig):
    result = rig.run(CARDS, ['music', 'blank'])

    assert result.actions == [('player', 'ctrl', 'play_card')]
    assert result.callbacks == [
        ('music', 'received'), ('music', 'isRegistered'), ('blank', 'received'), ('blank', 'isUnkown')]
    assert result.published == ['music', 'blank']


def test_claimed_taps_skip_the_card_action(rig, reader):
    seen = []
    reader.set_card_claimant(lambda card_id, entry: seen.append((card_id, entry)) or True)

    result = rig.run(CARDS, ['music', 'blank'])

    assert seen == [('music', {'alias': 'play_card', 'args': ['Music']}), ('blank', None)]
    assert result.actions == []
    assert result.callbacks == [('music', 'received'), ('blank', 'received')]
    assert result.published == ['music', 'blank']


def test_declined_taps_act_normally(rig, reader):
    reader.set_card_claimant(lambda card_id, entry: False)

    result = rig.run(CARDS, ['music'])

    assert result.actions == [('player', 'ctrl', 'play_card')]


def test_failing_claimant_is_logged_and_ignored(rig, reader, caplog):
    def broken(card_id, entry):
        raise RuntimeError('boom')

    reader.set_card_claimant(broken)

    with caplog.at_level(logging.ERROR):
        result = rig.run(CARDS, ['music'])

    assert result.actions == [('player', 'ctrl', 'play_card')]
    assert 'Card claimant failed' in caplog.text
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/rfid/test_reader_claim.py -q`
Expected: the first test passes; the others FAIL with `AttributeError: module 'components.rfid.reader' has no attribute 'set_card_claimant'`.

- [ ] **Step 3: Implement the hook**

In `src/jukebox/components/rfid/reader/__init__.py`, change `from typing import Callable` to `from typing import Callable, Optional`. Add after the `rfid_card_detect_callbacks` definition:

```python
#: Optional single claimant that may consume card taps. See :func:`set_card_claimant`
_card_claimant: Optional[Callable[[str, Optional[dict]], bool]] = None
_card_claimant_lock = threading.Lock()


def set_card_claimant(func: Optional[Callable[[str, Optional[dict]], bool]]) -> None:
    """Install the card claimant, or remove it with None

    The claimant is called for every accepted card tap, after the *received* callbacks and the card
    database lookup and before the card action: ``func(card_id, card_entry) -> bool``. *card_entry*
    is None for unknown cards. Returning True consumes the tap: the card ID is still published, but
    no further callbacks and no card action run, and the tap does not arm the card removal action.
    Exceptions are logged and count as False.

    There is one claimant at a time. The recorder uses it while it waits for or records onto a card.
    """
    global _card_claimant
    with _card_claimant_lock:
        _card_claimant = func


def _claim_card(card_id: str, card_entry, logger: logging.Logger) -> bool:
    with _card_claimant_lock:
        claimant = _card_claimant
    if claimant is None:
        return False
    try:
        return bool(claimant(card_id, card_entry))
    except Exception:
        logger.exception(f"Card claimant failed for card '{card_id}'; handling the card normally")
        return False
```

In `ReaderRunner.run`, replace the line `if card_entry is not None:` (directly after `card_entry = cfg_cards.get(card_id, default=None)`) with:

```python
                        if _claim_card(card_id, card_entry, self._logger):
                            self._logger.info(f"Card '{card_id}' claimed by the card claimant")
                            self.publisher.send(self.topic, card_id)
                        elif card_entry is not None:
```

The existing `else:` branch for unknown cards stays as it is.

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/rfid -q`
Expected: PASS (4 tests).

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/rfid/reader test/rfid`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/rfid/reader/__init__.py test/rfid
git commit -m "feat(rfid): Add a card claim hook to the reader

A single claimant can consume card taps before the card action runs.
The card ID is still published, but no further callbacks or actions
run for claimed taps. The recorder will use this to capture blank
cards and to block other cards while it is active."
```

---

### Task 3: Idle shutdown counts recorder activity

**Files:**

- Modify: `src/jukebox/components/timers/idle_shutdown_timer.py`
- Test: `test/timers/test_idle_shutdown_timer.py`

- [ ] **Step 1: Write the failing tests**

In `test/timers/test_idle_shutdown_timer.py`, extend the `create` function of the `controller_factory` fixture. Add the parameter `recorder_detector=lambda: False,` after `ssh_detector=lambda: False,` and pass `recorder_detector=recorder_detector,` after `ssh_detector=ssh_detector,` in the `IdleShutdownTimer(...)` call. Then append:

```python
def test_recorder_activity_counts_as_playback(controller_factory):
    create, _, _ = controller_factory
    timer = create(recorder_detector=lambda: True)

    assert timer._detect_activity() == (True, False, [])


def test_recorder_detector_errors_postpone_shutdown(controller_factory):
    create, _, _ = controller_factory
    error = RuntimeError('recorder unavailable')

    def broken():
        raise error

    timer = create(recorder_detector=broken)

    assert timer._detect_activity() == (False, False, [error])


def test_recorder_active_without_recorder_plugin(monkeypatch):
    monkeypatch.setattr(idle_shutdown.plugin, 'exists', lambda *args: False)

    assert idle_shutdown.recorder_active() is False


@pytest.mark.parametrize(('state', 'active'), [('idle', False), ('armed', True), ('recording', True)])
def test_recorder_active_reads_the_recorder_state(monkeypatch, state, active):
    monkeypatch.setattr(idle_shutdown.plugin, 'exists', lambda *args: True)
    monkeypatch.setattr(idle_shutdown.plugin, 'call', lambda *args: {'state': state})

    assert idle_shutdown.recorder_active() is active
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `.venv/bin/python -m pytest -c pytest.ini test/timers/test_idle_shutdown_timer.py -q`
Expected: FAIL with `TypeError: IdleShutdownTimer.__init__() got an unexpected keyword argument 'recorder_detector'`.

- [ ] **Step 3: Implement the detector**

In `src/jukebox/components/timers/idle_shutdown_timer.py`, add after `playback_active`:

```python
def recorder_active():
    """Return whether the recorder is armed, recording, paused or saving."""
    if not plugin.exists('recorder', 'get_state'):
        return False
    return plugin.call('recorder', 'get_state').get('state', 'idle') != 'idle'
```

In `IdleShutdownTimer.__init__`, add the parameter `recorder_detector=recorder_active,` after `ssh_detector=ssh_activity,` and store it after `self._ssh_detector = ssh_detector`:

```python
        self._recorder_detector = recorder_detector
```

Replace `_detect_activity`:

```python
    def _detect_activity(self):
        detector_errors = []
        playback = False
        ssh = False
        try:
            playback = bool(self._playback_detector())
        except Exception as error:
            detector_errors.append(error)
        try:
            # An active recorder session keeps the box awake like playback does
            playback = bool(self._recorder_detector()) or playback
        except Exception as error:
            detector_errors.append(error)
        try:
            ssh = bool(self._ssh_detector())
        except Exception as error:
            detector_errors.append(error)
        return playback, ssh, detector_errors
```

In `resources/default-settings/jukebox.default.yaml`, change the idle shutdown comment line to:

```yaml
    # Inactivity is defined as: no music playing, no recorder session, no active SSH sessions, no changes in configs or audio content.
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -c pytest.ini test/timers -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/timers test/timers`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/timers/idle_shutdown_timer.py test/timers resources/default-settings/jukebox.default.yaml
git commit -m "feat(timers): Keep the box awake during recorder sessions

Idle shutdown asks the recorder plugin for its state and treats any
session (armed, recording, paused, saving) like playback. A missing
recorder plugin counts as inactive."
```

---

### Task 4: Recorder state machine

**Files:**

- Create: `src/jukebox/components/recorder/__init__.py`
- Create: `src/jukebox/components/recorder/state.py`
- Test: `test/recorder/test_state.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_state.py
import pytest

from components.recorder.state import (CancelTimer, CardKind, Decision, Erase, Finalize, PauseCapture, Policy,
                                       RecorderMachine, ResumeCapture, Sound, StartCapture, StartTimer, State,
                                       Timeouts)

TIMEOUTS = Timeouts(arm=15, pause=120, confirm=10, min_stop_after=2)


def machine(policy=Policy.BLOCK):
    return RecorderMachine(policy, TIMEOUTS)


def armed(policy=Policy.BLOCK):
    m = machine(policy)
    m.press_record()
    return m


def recording(policy=Policy.BLOCK):
    m = armed(policy)
    m.tap('C1', CardKind.FREE, None, now=10)
    return m


def erase_armed(policy=Policy.BLOCK):
    m = machine(policy)
    m.press_eraser()
    return m


def erase_confirm(policy=Policy.BLOCK):
    m = erase_armed(policy)
    m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=1)
    return m


def test_idle_does_not_claim_cards():
    m = machine()
    for kind in CardKind:
        assert m.tap('C1', kind, None, now=0) == Decision(False)
    assert m.state is State.IDLE


def test_record_card_arms_with_a_timeout():
    m = machine()
    assert m.press_record() == (Sound('armed'), StartTimer('arm', 15))
    assert m.state is State.ARMED


def test_arm_timeout_cancels():
    m = armed()
    assert m.timer_expired('arm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


def test_record_card_again_cancels_arming():
    m = armed()
    assert m.tap('R', CardKind.RECORD, None, now=1) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_eraser_card_switches_from_armed_to_erase_armed():
    m = armed()
    assert m.tap('E', CardKind.ERASER, None, now=1) == Decision(True, (Sound('erase_armed'), StartTimer('arm', 15)))
    assert m.state is State.ERASE_ARMED


def test_free_card_starts_recording_after_the_start_sound():
    m = armed()
    assert m.tap('C1', CardKind.FREE, None, now=1) == Decision(
        True, (CancelTimer(), Sound('start'), StartCapture('C1')))
    assert (m.state, m.card_id) == (State.RECORDING, 'C1')


def test_card_with_a_recording_is_full():
    m = armed()
    assert m.tap('C2', CardKind.RECORDING, 'Recordings/a', now=1) == Decision(True, (Sound('card_full'),))
    assert m.state is State.ARMED


@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.ARMED),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(),)), State.IDLE),
])
def test_other_card_while_armed(policy, expected, state):
    m = armed(policy)
    assert m.tap('M', CardKind.OTHER, None, now=1) == expected
    assert m.state is state


def test_same_card_right_after_start_is_ignored():
    m = recording()
    assert m.tap('C1', CardKind.FREE, None, now=11) == Decision(True)
    assert m.state is State.RECORDING


def test_same_card_stops_and_saves():
    m = recording()
    assert m.tap('C1', CardKind.FREE, None, now=13) == Decision(True, (CancelTimer(), Finalize(silent=False)))
    assert (m.state, m.card_id) == (State.SAVING, 'C1')


def test_record_card_pauses_and_resumes():
    m = recording()
    assert m.tap('R', CardKind.RECORD, None, now=13) == Decision(
        True, (PauseCapture(), Sound('paused'), StartTimer('pause', 120)))
    assert m.state is State.PAUSED
    assert m.press_record() == (CancelTimer(), Sound('resumed'), ResumeCapture())
    assert (m.state, m.card_id) == (State.RECORDING, 'C1')


def test_same_card_while_paused_saves_without_the_double_read_guard():
    m = recording()
    m.press_record()
    assert m.tap('C1', CardKind.FREE, None, now=11) == Decision(True, (CancelTimer(), Finalize(silent=False)))


def test_pause_timeout_saves():
    m = recording()
    m.press_record()
    assert m.timer_expired('pause') == (Finalize(silent=False),)
    assert m.state is State.SAVING


def test_reaching_the_maximum_length_saves():
    m = recording()
    assert m.capture_ended(reached_limit=True) == (CancelTimer(), Finalize(silent=False))
    assert m.state is State.SAVING


def test_capture_failure_saves_and_reports():
    m = recording()
    assert m.capture_ended(reached_limit=False) == (CancelTimer(), Finalize(silent=False, failed=True))


def test_capture_end_outside_recording_is_ignored():
    m = recording()
    m.press_record()
    assert m.capture_ended(reached_limit=False) == ()
    assert m.state is State.PAUSED


@pytest.mark.parametrize('kind', [CardKind.FREE, CardKind.ERASER])
def test_free_card_or_eraser_while_recording_is_refused(kind):
    m = recording()
    assert m.tap('X', kind, None, now=13) == Decision(True, (Sound('nope'),))
    assert m.state is State.RECORDING


@pytest.mark.parametrize('kind', [CardKind.OTHER, CardKind.RECORDING])
@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.RECORDING),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(), Finalize(silent=True))), State.SAVING),
])
def test_registered_card_while_recording(kind, policy, expected, state):
    m = recording(policy)
    assert m.tap('M', kind, 'Recordings/a', now=13) == expected
    assert m.state is state


def test_saving_swallows_everything():
    m = recording()
    m.tap('C1', CardKind.FREE, None, now=13)
    for kind in CardKind:
        assert m.tap('X', kind, None, now=14) == Decision(True)
    assert m.press_record() == ()
    assert m.press_eraser() == ()
    assert m.abort() == ()
    assert m.saved() == ()
    assert (m.state, m.card_id) == (State.IDLE, None)


def test_eraser_arms_erasing_with_a_timeout():
    m = machine()
    assert m.press_eraser() == (Sound('erase_armed'), StartTimer('arm', 15))
    assert m.state is State.ERASE_ARMED


def test_erase_arm_timeout_cancels():
    m = erase_armed()
    assert m.timer_expired('arm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


def test_eraser_again_cancels_erasing():
    m = erase_armed()
    assert m.tap('E', CardKind.ERASER, None, now=1) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_record_card_switches_from_erasing_to_armed():
    m = erase_armed()
    assert m.tap('R', CardKind.RECORD, None, now=1) == Decision(True, (Sound('armed'), StartTimer('arm', 15)))
    assert m.state is State.ARMED


def test_recording_card_asks_for_erase_confirmation():
    m = erase_armed()
    assert m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=1) == Decision(
        True, (Sound('erase_confirm'), StartTimer('confirm', 10)))
    assert (m.state, m.card_id, m.folder) == (State.ERASE_CONFIRM, 'C1', 'Recordings/a')


def test_free_card_while_erase_armed_is_refused():
    m = erase_armed()
    assert m.tap('X', CardKind.FREE, None, now=1) == Decision(True, (Sound('nope'),))
    assert m.state is State.ERASE_ARMED


@pytest.mark.parametrize(('policy', 'expected', 'state'), [
    (Policy.BLOCK, Decision(True, (Sound('nope'),)), State.ERASE_ARMED),
    (Policy.INTERRUPT, Decision(False, (CancelTimer(),)), State.IDLE),
])
def test_other_card_while_erase_armed(policy, expected, state):
    m = erase_armed(policy)
    assert m.tap('M', CardKind.OTHER, None, now=1) == expected
    assert m.state is state


def test_same_card_confirms_the_erase():
    m = erase_confirm()
    assert m.tap('C1', CardKind.RECORDING, 'Recordings/a', now=2) == Decision(
        True, (CancelTimer(), Erase('Recordings/a')))
    assert (m.state, m.card_id, m.folder) == (State.IDLE, None, None)


def test_erase_confirm_timeout_cancels():
    m = erase_confirm()
    assert m.timer_expired('confirm') == (Sound('cancelled'),)
    assert m.state is State.IDLE


@pytest.mark.parametrize(('policy', 'kind', 'claimed'), [
    (Policy.BLOCK, CardKind.OTHER, True),
    (Policy.BLOCK, CardKind.FREE, True),
    (Policy.INTERRUPT, CardKind.OTHER, False),
    (Policy.INTERRUPT, CardKind.RECORDING, True),
])
def test_any_other_card_cancels_the_erase_confirmation(policy, kind, claimed):
    m = erase_confirm(policy)
    assert m.tap('X', kind, 'Recordings/b', now=2) == Decision(claimed, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


def test_eraser_card_cancels_the_erase_confirmation():
    m = erase_confirm()
    assert m.tap('E', CardKind.ERASER, None, now=2) == Decision(True, (CancelTimer(), Sound('cancelled')))
    assert m.state is State.IDLE


@pytest.mark.parametrize('start', [armed, erase_armed, erase_confirm])
def test_abort_cancels_arming_silently(start):
    m = start()
    assert m.abort() == (CancelTimer(),)
    assert m.state is State.IDLE


@pytest.mark.parametrize('paused', [False, True])
def test_abort_saves_an_active_recording_silently(paused):
    m = recording()
    if paused:
        m.press_record()
    assert m.abort() == (CancelTimer(), Finalize(silent=True))
    assert m.state is State.SAVING


def test_cancel_gives_feedback():
    m = armed()
    assert m.cancel() == (CancelTimer(), Sound('cancelled'))
    m = recording()
    assert m.cancel() == (CancelTimer(), Finalize(silent=False))


def test_stale_timers_are_ignored():
    m = recording()
    assert m.timer_expired('arm') == ()
    assert m.timer_expired('confirm') == ()
    assert m.timer_expired('pause') == ()
    assert m.state is State.RECORDING


def test_policy_accepts_strings():
    assert RecorderMachine('interrupt', TIMEOUTS).policy is Policy.INTERRUPT
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_state.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder'`.

- [ ] **Step 3: Create the package and the state machine**

```python file=src/jukebox/components/recorder/__init__.py
"""Kid recordings: record onto blank RFID cards, play them back and erase them again

The plugin entry point is :mod:`components.recorder.plugin` (loaded as ``recorder``).
The other modules have no plugin side effects, so they can be imported and tested on their own.
"""
```

```python file=src/jukebox/components/recorder/state.py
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_state.py -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder test/recorder`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/recorder test/recorder
git commit -m "feat(recorder): Add the recorder state machine

A pure state machine for arming, recording, pausing, saving and
erasing. Every input returns the effects to carry out, so the
behaviour tables of the spec are tested without hardware or threads."
```

---

### Task 5: Recorder aliases and card classification

**Files:**

- Modify: `src/jukebox/components/rpc_command_alias.py`
- Create: `src/jukebox/components/recorder/cardkinds.py`
- Test: `test/recorder/test_cardkinds.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_cardkinds.py
from components.recorder.cardkinds import card_ids_by_folder, classify, recording_folder
from components.recorder.state import CardKind
from components.rpc_command_alias import cmd_alias_definitions


def exists(*folders):
    return lambda folder: folder in folders


def test_recorder_aliases_point_to_the_plugin():
    assert {alias: (cmd_alias_definitions[alias]['package'], cmd_alias_definitions[alias]['plugin'])
            for alias in ('recorder_start', 'recorder_erase', 'play_recording')} == {
        'recorder_start': ('recorder', 'arm_record'),
        'recorder_erase': ('recorder', 'arm_erase'),
        'play_recording': ('recorder', 'play_recording'),
    }


def test_unknown_card_is_free():
    assert classify(None, exists()) == (CardKind.FREE, None)


def test_recorder_command_cards():
    assert classify({'alias': 'recorder_start'}, exists()) == (CardKind.RECORD, None)
    assert classify({'alias': 'recorder_erase'}, exists()) == (CardKind.ERASER, None)


def test_recording_card_with_an_existing_folder():
    entry = {'alias': 'play_recording', 'args': ['Recordings/2026-12-21_153012']}
    assert classify(entry, exists('Recordings/2026-12-21_153012')) == (
        CardKind.RECORDING, 'Recordings/2026-12-21_153012')


def test_recording_card_with_a_missing_folder_is_free():
    entry = {'alias': 'play_recording', 'args': ['Recordings/gone']}
    assert classify(entry, exists()) == (CardKind.FREE, None)


def test_full_rpc_specifications_are_recognised():
    entry = {'package': 'recorder', 'plugin': 'play_recording', 'kwargs': {'folder': 'Recordings/a'}}
    assert recording_folder(entry) == 'Recordings/a'
    assert classify({'package': 'recorder', 'plugin': 'arm_record'}, exists()) == (CardKind.RECORD, None)


def test_scalar_args_are_accepted():
    assert recording_folder({'alias': 'play_recording', 'args': 'Recordings/a'}) == 'Recordings/a'


def test_music_and_other_cards():
    assert classify({'alias': 'play_card', 'args': ['Music']}, exists('Music')) == (CardKind.OTHER, None)
    assert classify({'package': 'recorder', 'plugin': 'get_state'}, exists()) == (CardKind.OTHER, None)
    assert recording_folder({'alias': 'play_card', 'args': ['Music']}) is None


def test_card_ids_by_folder():
    entries = {
        '1': {'alias': 'play_recording', 'args': ['Recordings/a']},
        '2': {'alias': 'play_card', 'args': ['Music']},
        3: {'alias': 'play_recording', 'args': ['Recordings/a']},
    }
    assert card_ids_by_folder(entries) == {'Recordings/a': ['1', '3']}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_cardkinds.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.cardkinds'`.

- [ ] **Step 3: Add the aliases**

In `src/jukebox/components/rpc_command_alias.py`, add at the end of `cmd_alias_definitions`, after the `sync_rfidcards_change_on_rfid_scan` entry:

```python
    # RECORDER
    'recorder_start': {
        'package': 'recorder',
        'plugin': 'arm_record',
        'title': 'Record card: arm the recorder, then tap a free card to record onto it',
        'note': 'Tap again to cancel. While recording, tap to pause or resume',
        'ignore_card_removal_action': True},
    'recorder_erase': {
        'package': 'recorder',
        'plugin': 'arm_erase',
        'title': 'Eraser card: tap a recording card, then tap it again to erase it',
        'ignore_card_removal_action': True},
    'play_recording': {
        'package': 'recorder',
        'plugin': 'play_recording',
        'title': 'Play a recording made on the Phoniebox',
        'note': 'Written by the recorder. The argument is the recording folder in the music library'},
```

Delete these commented v2 lines from the same file:

```python
# ## Recording audio commands
# ### Start recording for 10 sec. duration
# RECORDSTART10="%RECORDSTART10%"
# ### Start recording for 60 sec. duration
# RECORDSTART60="%RECORDSTART60%"
# ### Start recording for 600 sec. duration
# RECORDSTART600="%RECORDSTART600%"
# ### Stop recording
# RECORDSTOP="%RECORDSTOP%"
# ### Replay latest recording
# RECORDPLAYBACKLATEST="%RECORDPLAYBACKLATEST%"
#
```

- [ ] **Step 4: Create the classifier**

```python file=src/jukebox/components/recorder/cardkinds.py
"""Classify card database entries for the recorder"""

import logging
from typing import Callable, Dict, List, Mapping, Optional, Tuple

import jukebox.utils as utils

from .state import CardKind

logger = logging.getLogger('jb.recorder.cards')

ALIAS_RECORD = 'recorder_start'
ALIAS_ERASER = 'recorder_erase'
ALIAS_PLAY = 'play_recording'

_PACKAGE = 'recorder'
_PLAY_PLUGIN = 'play_recording'
_KIND_BY_PLUGIN = {
    'arm_record': CardKind.RECORD,
    'arm_erase': CardKind.ERASER,
}


def _decode(entry: Optional[Mapping]) -> Optional[dict]:
    if not entry:
        return None
    return utils.decode_rpc_command(entry, logger)


def _folder_of(action: dict) -> Optional[str]:
    kwargs = action.get('kwargs') or {}
    if 'folder' in kwargs:
        return kwargs['folder']
    args = action.get('args')
    if isinstance(args, (list, tuple)):
        return args[0] if args else None
    return args


def recording_folder(entry: Optional[Mapping]) -> Optional[str]:
    """Return the library folder of a ``play_recording`` card entry, else None"""
    action = _decode(entry)
    if action is None or action['package'] != _PACKAGE or action['plugin'] != _PLAY_PLUGIN:
        return None
    return _folder_of(action)


def classify(entry: Optional[Mapping], folder_exists: Callable[[str], bool]) -> Tuple[CardKind, Optional[str]]:
    """Return the card kind and, for recording cards, the recording folder

    A ``play_recording`` card whose folder no longer exists counts as free, so it can be recorded onto again."""
    action = _decode(entry)
    if action is None:
        return CardKind.FREE, None
    if action['package'] != _PACKAGE:
        return CardKind.OTHER, None
    if action['plugin'] in _KIND_BY_PLUGIN:
        return _KIND_BY_PLUGIN[action['plugin']], None
    if action['plugin'] == _PLAY_PLUGIN:
        folder = _folder_of(action)
        if folder and folder_exists(folder):
            return CardKind.RECORDING, folder
        return CardKind.FREE, None
    return CardKind.OTHER, None


def card_ids_by_folder(entries: Mapping) -> Dict[str, List[str]]:
    """Map every recording folder to the IDs of the cards that play it"""
    result: Dict[str, List[str]] = {}
    for card_id, entry in entries.items():
        folder = recording_folder(entry)
        if folder:
            result.setdefault(folder, []).append(str(card_id))
    return result
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder test/player -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder src/jukebox/components/rpc_command_alias.py test/recorder`
Expected: `0`.

- [ ] **Step 6: Commit**

```bash
git add src/jukebox/components/rpc_command_alias.py src/jukebox/components/recorder/cardkinds.py test/recorder/test_cardkinds.py
git commit -m "feat(recorder): Add recorder aliases and card classification

recorder_start, recorder_erase and play_recording point to the new
recorder plugin. The classifier tells the recorder whether a tapped
card is a Record or Eraser card, a recording, free, or anything else."
```

---

### Task 6: Capture with arecord

**Files:**

- Create: `src/jukebox/components/recorder/capture.py`
- Create: `test/recorder/fake_arecord.py`
- Test: `test/recorder/test_capture.py`

- [ ] **Step 1: Write the fake arecord and the failing test**

```python file=test/recorder/fake_arecord.py
"""Stand-in for arecord in tests: writes silence to stdout until SIGINT or the -d limit

Set FAKE_ARECORD_EXIT to exit immediately with that exit code instead.
"""
import os
import signal
import sys
import time

if 'FAKE_ARECORD_EXIT' in os.environ:
    sys.exit(int(os.environ['FAKE_ARECORD_EXIT']))

args = sys.argv[1:]
limit = float(args[args.index('-d') + 1])
rate = int(args[args.index('-r') + 1])
stopped = False


def stop(signum, frame):
    global stopped
    stopped = True


signal.signal(signal.SIGINT, stop)
chunk = b'\0\0' * (rate // 20)
started = time.monotonic()
while not stopped and time.monotonic() - started < limit:
    sys.stdout.buffer.write(chunk)
    sys.stdout.buffer.flush()
    time.sleep(0.05)
```

```python file=test/recorder/test_capture.py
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
    time.sleep(0.5)
    capture.stop()

    assert not capture.running
    time.sleep(0.2)
    assert exits == []
    assert raw.stat().st_size > 0


def test_resume_appends_to_the_same_file(tmp_path):
    capture = Capture('default', RATE, command=FAKE)
    raw = tmp_path / 'audio.raw'

    capture.start(raw, 10)
    time.sleep(0.4)
    capture.stop()
    first = raw.stat().st_size
    capture.start(raw, 10)
    time.sleep(0.4)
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_capture.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.capture'`.

- [ ] **Step 3: Implement the capture wrapper**

```python file=src/jukebox/components/recorder/capture.py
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
                process = self._popen(self.argv(max_seconds), stdout=output, stderr=subprocess.DEVNULL)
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
            process.wait()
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_capture.py -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder test/recorder`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/recorder/capture.py test/recorder/fake_arecord.py test/recorder/test_capture.py
git commit -m "feat(recorder): Capture audio with arecord as raw PCM

Raw PCM survives a power loss, and pausing simply starts a new
arecord process that appends to the same file. Exits at the length
limit and failures are reported; explicit stops are not."
```

---

### Task 7: Recording storage

**Files:**

- Create: `src/jukebox/components/recorder/storage.py`
- Test: `test/recorder/test_storage.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_storage.py
import json
import shutil
import time
import wave
from datetime import datetime

import pytest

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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_storage.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.storage'`.

- [ ] **Step 3: Implement the store**

```python file=src/jukebox/components/recorder/storage.py
"""Recording files: work sessions, library folders and the trash

Layout (see the spec, Storage):

* ``<work_dir>/<id>/audio.raw`` and ``session.json`` while recording
* ``<library>/<library_folder>/<id>/recording.wav`` once saved
* ``<trash_dir>/<id>/recording.wav`` and ``trash.json`` once erased

``<id>`` is the start time ``YYYY-MM-DD_HHMMSS`` with an optional ``_N`` suffix. Every id coming from
outside (RPC) is validated against that pattern, so no path outside these folders can be reached.
"""

import json
import logging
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
        if not isinstance(recording_id, str) or not ID_PATTERN.match(recording_id):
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
        return candidate if ID_PATTERN.match(candidate) else None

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
            if not path.is_dir() or not ID_PATTERN.match(path.name):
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

        Returns the library folder, or None if the recording was too short and has been discarded."""
        if self.recorded_seconds(session) < self._min_duration:
            self.discard(session)
            return None
        self._write_wav(session.raw_path, session.path / WAV_NAME)
        session.raw_path.unlink()
        (session.path / SESSION_NAME).unlink(missing_ok=True)
        self._recordings_dir.mkdir(parents=True, exist_ok=True)
        target_id = self._unique(session.id, (self._recordings_dir,))
        shutil.move(str(session.path), str(self._recordings_dir / target_id))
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
                      if path.is_dir() and ID_PATTERN.match(path.name) and (path / WAV_NAME).is_file())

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
        path = self._work_dir
        while not path.exists() and path != path.parent:
            path = path.parent
        return shutil.disk_usage(path).free / (1024 * 1024)
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_storage.py -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder test/recorder`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/recorder/storage.py test/recorder/test_storage.py
git commit -m "feat(recorder): Store recordings, trash and sessions

Sessions are written to a work directory as raw PCM, turned into WAV
files in the music library when saved, and moved to a trash outside
the library when erased. Ids are validated so RPC callers cannot reach
other paths."
```

---

### Task 8: Feedback, default sounds and speech

**Files:**

- Create: `src/jukebox/components/recorder/feedback.py`
- Create: `tools/generate_recorder_sounds.py`
- Create: `resources/audio/recorder/*.wav` (generated)
- Modify: `src/jukebox/jukebox/speaking_text/__init__.py:52-60`
- Test: `test/recorder/test_feedback.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_feedback.py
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_feedback.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.feedback'`.

- [ ] **Step 3: Implement feedback, the generator and the speech return value**

```python file=src/jukebox/components/recorder/feedback.py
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
```

```python file=tools/generate_recorder_sounds.py
#!/usr/bin/env python3
"""Generate the default recorder feedback sounds (short sine tones) as WAV files

Usage: python tools/generate_recorder_sounds.py [output_dir]

Default output directory: resources/audio/recorder
"""

import math
import struct
import sys
import wave
from pathlib import Path

RATE = 22050
AMPLITUDE = 0.45
FADE_SEC = 0.006

#: Each sound is a sequence of (frequency in Hz, duration in seconds). Frequency 0 is silence
SOUNDS = {
    'armed': [(660, 0.12), (880, 0.16)],
    'start': [(880, 0.08), (0, 0.06), (880, 0.08), (0, 0.06), (1320, 0.22)],
    'paused': [(880, 0.12), (660, 0.18)],
    'resumed': [(660, 0.12), (990, 0.18)],
    'saved': [(523, 0.1), (659, 0.1), (784, 0.22)],
    'cancelled': [(784, 0.12), (523, 0.22)],
    'nope': [(220, 0.12), (0, 0.05), (220, 0.12)],
    'card_full': [(440, 0.1), (0, 0.06), (440, 0.1), (0, 0.06), (440, 0.1)],
    'erase_armed': [(880, 0.12), (440, 0.25)],
    'erase_confirm': [(440, 0.2), (0, 0.08), (440, 0.2)],
    'erased': [(784, 0.08), (659, 0.08), (523, 0.08), (392, 0.2)],
    'error': [(196, 0.45)],
}


def tone(frequency, seconds):
    count = int(RATE * seconds)
    fade = max(1, int(RATE * FADE_SEC))
    for index in range(count):
        if frequency == 0:
            yield 0
            continue
        envelope = min(1.0, index / fade, (count - index) / fade)
        yield int(32767 * AMPLITUDE * envelope * math.sin(2 * math.pi * frequency * index / RATE))


def write(path, parts):
    samples = [sample for frequency, seconds in parts for sample in tone(frequency, seconds)]
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(struct.pack(f'<{len(samples)}h', *samples))


def main(argv):
    default = Path(__file__).resolve().parents[1] / 'resources' / 'audio' / 'recorder'
    output = Path(argv[1]) if len(argv) > 1 else default
    output.mkdir(parents=True, exist_ok=True)
    for name, parts in SOUNDS.items():
        write(output / f'{name}.wav', parts)
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
```

In `src/jukebox/jukebox/speaking_text/__init__.py`, make the espeak process available to the caller. Replace the last two lines of `with_espeak` and the `say` function:

```python
    command = 'espeak -v%s+%s -s%s %s "%s" 2>>/dev/null' % (lang, voice, speed, speak_punct, text)
    logger.info(f"Command: '{command}'")
    return run_unix_command(command)


def say(text, lang=None, speed=None, speak_punct=None, voice=None):
    """Speak *text*. Returns the espeak process, so callers can wait for it to finish"""
    return with_espeak(text, lang, speed, speak_punct, voice)
```

- [ ] **Step 4: Generate the default sounds**

Run: `.venv/bin/python tools/generate_recorder_sounds.py && ls resources/audio/recorder`
Expected: `armed.wav cancelled.wav card_full.wav erase_armed.wav erase_confirm.wav erased.wav error.wav nope.wav paused.wav resumed.wav saved.wav start.wav`

- [ ] **Step 5: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_feedback.py -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder src/jukebox/jukebox/speaking_text tools/generate_recorder_sounds.py test/recorder`
Expected: `0`.

- [ ] **Step 6: Commit**

```bash
git add src/jukebox/components/recorder/feedback.py tools/generate_recorder_sounds.py resources/audio/recorder src/jukebox/jukebox/speaking_text/__init__.py test/recorder/test_feedback.py
git commit -m "feat(recorder): Add feedback sounds and optional speech

Twelve short generated tones give feedback without a display. Speech
uses espeak and is awaited, so it never ends up in a recording; say()
now returns the espeak process for that."
```

---

### Task 9: Recorder service

**Files:**

- Create: `src/jukebox/components/recorder/service.py`
- Test: `test/recorder/test_service.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_service.py
import pytest

from components.recorder.service import TOPIC_RECORDINGS, TOPIC_STATE, RecorderConfig, RecorderService
from components.recorder.state import Policy, State, Timeouts
from components.recorder.storage import RecordingStore

RATE = 100
NOW = 1_800_000_000.0


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


class FakeCapture:
    def __init__(self, on_exit):
        self.on_exit = on_exit
        self.running = False
        self.starts = []
        self.seconds_per_start = 2.0
        self.fail_start = False

    def start(self, raw_path, max_seconds):
        if self.fail_start:
            raise OSError('device busy')
        self.running = True
        self.starts.append(max_seconds)
        with open(raw_path, 'ab') as raw:
            raw.write(b'\x01\x00' * int(RATE * self.seconds_per_start))

    def stop(self, timeout=2.0):
        self.running = False

    def exit_by_itself(self, reached_limit):
        self.running = False
        self.on_exit(reached_limit)


class FakeTimer:
    def __init__(self, registry, seconds, function, args=()):
        self.seconds = seconds
        self.function = function
        self.args = args
        self.cancelled = False
        self.daemon = False
        registry.append(self)

    def start(self):
        pass

    def cancel(self):
        self.cancelled = True

    def fire(self):
        self.function(*self.args)


class FakeHost:
    def __init__(self):
        self.cards = {
            'R': {'alias': 'recorder_start'},
            'E': {'alias': 'recorder_erase'},
            'M': {'alias': 'play_card', 'args': ['Music']},
        }
        self.calls = []
        self.published = []
        self.fail_register = False

    def card_entries(self):
        return dict(self.cards)

    def register_recording(self, card_id, folder):
        if self.fail_register:
            raise KeyError('card database is read-only')
        self.cards[card_id] = {'alias': 'play_recording', 'args': [folder]}
        self.calls.append(('register', card_id, folder))

    def delete_card(self, card_id):
        del self.cards[card_id]
        self.calls.append(('delete', card_id))

    def rescan(self, folder, wait=True):
        self.calls.append(('rescan', folder, wait))

    def play_folder(self, folder):
        self.calls.append(('play', folder))

    def pause_player_if_playing(self):
        self.calls.append(('pause_player',))

    def publish(self, topic, payload):
        self.published.append((topic, payload))


class Rig:
    """A recorder service with fakes for capture, timers, threads and the jukebox"""

    def __init__(self, tmp_path, **config):
        self.clock = Clock()
        self.sounds = []
        self.host = FakeHost()
        self.timers = []
        self.spawned = []
        self.device_available = True
        self.store = RecordingStore(tmp_path / 'library', 'Recordings', tmp_path / 'work', tmp_path / 'trash',
                                    sample_rate=RATE, min_duration_sec=1, retention_days=30,
                                    now=lambda: NOW + self.clock.now)
        settings = {'max_duration_sec': 300, 'min_free_space_mb': 0, 'policy': Policy.BLOCK,
                    'timeouts': Timeouts(arm=15, pause=120, confirm=10, min_stop_after=2),
                    'check_capture_device': False, **config}
        self.service = RecorderService(
            RecorderConfig(**settings), self.store, self.sounds.append, self.host,
            capture_factory=self._capture, clock=self.clock,
            timer_factory=lambda *args, **kwargs: FakeTimer(self.timers, *args, **kwargs),
            spawn=self._spawn, capture_device_available=lambda: self.device_available, tick_seconds=None)

    def _capture(self, on_exit):
        self.capture = FakeCapture(on_exit)
        return self.capture

    def _spawn(self, job, name):
        self.spawned.append(name)
        job()

    def swipe(self, card_id):
        """Simulate the RFID reader: the claimant first, then the card action"""
        entry = self.host.cards.get(card_id)
        if self.service.claim(card_id, entry):
            return 'claimed'
        alias = (entry or {}).get('alias')
        if alias == 'recorder_start':
            self.service.arm_record()
        elif alias == 'recorder_erase':
            self.service.arm_erase()
        elif alias == 'play_recording':
            self.service.play_recording(entry['args'][0])
        elif entry is not None:
            self.host.calls.append(('action', card_id))
        return 'action'

    def start_recording(self, card_id='C1'):
        self.swipe('R')
        self.swipe(card_id)
        self.clock.now += 3

    def record(self, card_id='C1'):
        self.start_recording(card_id)
        self.swipe(card_id)
        return self.host.cards[card_id]['args'][0]

    def fire_timer(self):
        [timer for timer in self.timers if not timer.cancelled][-1].fire()


def started(tmp_path, **config):
    rig = Rig(tmp_path, **config)
    rig.service.start()
    return rig


@pytest.fixture
def rig(tmp_path):
    return started(tmp_path)


def test_records_onto_a_free_card(rig, tmp_path):
    assert rig.swipe('R') == 'action'
    assert rig.service.state is State.ARMED
    assert rig.host.calls == [('pause_player',)]

    assert rig.swipe('C1') == 'claimed'
    assert rig.capture.running
    assert rig.capture.starts == [300]

    rig.clock.now += 3
    assert rig.swipe('C1') == 'claimed'

    folder = rig.host.cards['C1']['args'][0]
    assert rig.sounds == ['armed', 'start', 'saved']
    assert rig.service.state is State.IDLE
    assert (tmp_path / 'library' / folder / 'recording.wav').is_file()
    assert ('rescan', 'Recordings', True) in rig.host.calls
    assert any(topic == TOPIC_RECORDINGS for topic, _ in rig.host.published)
    assert rig.spawned == ['RecorderFinalize']


def test_state_changes_are_published(rig):
    rig.swipe('R')
    rig.swipe('C1')

    states = [payload['state'] for topic, payload in rig.host.published if topic == TOPIC_STATE]
    assert states == ['idle', 'armed', 'recording']


def test_recording_card_plays_when_idle(rig):
    folder = rig.record()

    rig.swipe('C1')

    assert rig.host.calls[-1] == ('play', folder)


def test_double_read_right_after_start_is_ignored(rig):
    rig.swipe('R')
    rig.swipe('C1')
    rig.clock.now += 1

    assert rig.swipe('C1') == 'claimed'
    assert rig.service.state is State.RECORDING


def test_record_card_pauses_and_resumes(rig):
    rig.start_recording()

    rig.swipe('R')
    assert rig.service.state is State.PAUSED
    assert not rig.capture.running

    rig.swipe('R')
    assert rig.capture.running
    assert rig.capture.starts == [300, 298]

    rig.swipe('C1')
    [item] = rig.service.list_recordings()
    assert item['duration_sec'] == 4.0
    assert rig.sounds == ['armed', 'start', 'paused', 'resumed', 'saved']


def test_pause_timeout_saves(rig):
    rig.start_recording()
    rig.swipe('R')

    rig.fire_timer()

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'saved'


def test_arm_timeout_cancels(rig):
    rig.swipe('R')

    rig.fire_timer()

    assert rig.service.state is State.IDLE
    assert rig.sounds == ['armed', 'cancelled']


def test_card_with_a_recording_is_full(rig):
    rig.record()
    rig.swipe('R')

    assert rig.swipe('C1') == 'claimed'
    assert rig.sounds[-1] == 'card_full'
    assert rig.service.state is State.ARMED


def test_music_card_is_blocked_while_armed(rig):
    rig.swipe('R')

    assert rig.swipe('M') == 'claimed'
    assert ('action', 'M') not in rig.host.calls
    assert rig.sounds[-1] == 'nope'


def test_music_card_interrupts_and_saves_silently(tmp_path):
    rig = started(tmp_path, policy=Policy.INTERRUPT)
    rig.start_recording()

    assert rig.swipe('M') == 'action'

    assert rig.host.calls[-1] == ('action', 'M')
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds == ['armed', 'start']


def test_player_command_ends_the_session_silently(rig):
    rig.start_recording()

    rig.service.on_playback_command('next')

    assert rig.service.state is State.IDLE
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds == ['armed', 'start']


def test_player_command_cancels_arming(rig):
    rig.swipe('R')

    rig.service.on_playback_command('play')

    assert rig.service.state is State.IDLE
    assert rig.sounds == ['armed']


def test_too_short_recording_is_discarded(rig):
    rig.capture.seconds_per_start = 0.5
    rig.start_recording()

    rig.swipe('C1')

    assert 'C1' not in rig.host.cards
    assert rig.sounds[-1] == 'cancelled'
    assert rig.service.list_recordings() == []


def test_capture_start_failure_reports_an_error(rig, tmp_path):
    rig.capture.fail_start = True

    rig.swipe('R')
    rig.swipe('C1')

    assert rig.sounds == ['armed', 'start', 'error']
    assert rig.service.state is State.IDLE
    assert list((tmp_path / 'work').iterdir()) == []


def test_reaching_the_limit_saves(rig):
    rig.swipe('R')
    rig.swipe('C1')

    rig.capture.exit_by_itself(reached_limit=True)

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'saved'


def test_capture_crash_keeps_the_audio_and_reports(rig):
    rig.swipe('R')
    rig.swipe('C1')

    rig.capture.exit_by_itself(reached_limit=False)

    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert rig.sounds[-1] == 'error'


def test_resuming_at_the_limit_saves(tmp_path):
    rig = started(tmp_path, max_duration_sec=2)
    rig.start_recording()
    rig.swipe('R')

    rig.swipe('R')

    assert rig.capture.starts == [2]
    assert rig.sounds[-1] == 'saved'


def test_erase_with_confirmation(rig):
    rig.record()

    rig.swipe('E')
    assert rig.swipe('C1') == 'claimed'
    assert rig.sounds[-1] == 'erase_confirm'
    rig.swipe('C1')

    assert rig.sounds[-1] == 'erased'
    assert 'C1' not in rig.host.cards
    [item] = rig.service.list_recordings()
    assert item['status'] == 'trash'


def test_other_card_cancels_the_erase_confirmation(rig):
    rig.record()
    rig.swipe('E')
    rig.swipe('C1')

    rig.swipe('M')

    assert rig.sounds[-1] == 'cancelled'
    assert rig.host.cards['C1']['alias'] == 'play_recording'


def test_arming_needs_a_capture_device(tmp_path):
    rig = started(tmp_path, check_capture_device=True)
    rig.device_available = False

    rig.swipe('R')

    assert rig.sounds == ['error']
    assert rig.service.state is State.IDLE
    assert rig.host.calls == []


def test_arming_needs_free_space(tmp_path):
    rig = started(tmp_path, min_free_space_mb=10 ** 12)

    rig.swipe('R')

    assert rig.sounds == ['error']
    assert rig.service.state is State.IDLE


def test_stale_recording_card_is_recorded_onto(rig):
    rig.host.cards['C1'] = {'alias': 'play_recording', 'args': ['Recordings/gone']}
    rig.swipe('R')

    assert rig.swipe('C1') == 'claimed'
    assert rig.service.state is State.RECORDING
    rig.clock.now += 3
    rig.swipe('C1')

    assert rig.host.cards['C1']['args'][0] != 'Recordings/gone'


def test_card_taken_meanwhile_keeps_the_recording_unassigned(rig):
    rig.start_recording()
    rig.host.cards['C1'] = {'alias': 'play_card', 'args': ['Music']}

    rig.service.cancel()

    assert rig.host.cards['C1']['alias'] == 'play_card'
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'
    assert rig.sounds[-1] == 'saved'


def test_register_failure_keeps_the_recording_and_reports(rig):
    rig.host.fail_register = True
    rig.start_recording()

    rig.swipe('C1')

    assert rig.sounds[-1] == 'error'
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'


def test_playing_a_missing_recording_reports_an_error(rig):
    with pytest.raises(FileNotFoundError):
        rig.service.play_recording('Recordings/gone')

    assert rig.sounds == ['error']


def test_web_app_delete_restore_and_purge(rig):
    folder = rig.record()
    rig.host.cards['C2'] = {'alias': 'play_recording', 'args': [folder]}
    recording_id = folder.split('/')[1]

    rig.service.delete_recording(recording_id)
    assert 'C1' not in rig.host.cards
    assert 'C2' not in rig.host.cards

    assert rig.service.restore_recording(recording_id) == folder
    assert rig.service.list_recordings()[0]['status'] == 'unassigned'

    rig.service.delete_recording(recording_id)
    rig.service.purge_recording(recording_id)
    assert rig.service.list_recordings() == []


def test_web_app_rejects_invalid_ids(rig):
    with pytest.raises(ValueError):
        rig.service.delete_recording('../../settings')


def test_interrupted_session_is_recovered_on_start(tmp_path):
    rig = Rig(tmp_path)
    session = rig.store.new_session('C9')
    session.raw_path.write_bytes(b'\x01\x00' * RATE * 3)

    rig.service.start()

    assert rig.host.cards['C9']['alias'] == 'play_recording'
    assert rig.sounds == []


def test_shutdown_saves_synchronously_without_waiting_for_mpd(rig):
    rig.start_recording()

    rig.service.shutdown()

    assert rig.spawned == []
    assert rig.host.cards['C1']['alias'] == 'play_recording'
    assert ('rescan', 'Recordings', False) in rig.host.calls
    assert rig.sounds == ['armed', 'start']


def test_get_state_reports_the_elapsed_time(rig):
    rig.swipe('R')
    rig.swipe('C1')

    assert rig.service.get_state() == {
        'enabled': True, 'state': 'recording', 'card_id': 'C1', 'elapsed_sec': 2.0, 'max_duration_sec': 300}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_service.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.service'`.

- [ ] **Step 3: Implement the service**

```python file=src/jukebox/components/recorder/service.py
"""Recorder orchestration: ties the state machine to capture, storage, feedback and the jukebox

Threading rules. The plugs module serializes all plugin calls with one global lock, and card
actions, RPC calls and the playback-command callbacks run while a thread holds it.

* ``self._lock`` guards the state machine, the capture process and the current session.
* Never call into the jukebox (host or feedback) while holding ``self._lock``. Capture start and
  stop and file operations are fine under the lock.
* Never wait for another thread from :meth:`on_playback_command`: the finalize worker needs the
  plugs lock to register the card.
"""

import logging
import math
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

from .capture import has_capture_device
from .cardkinds import card_ids_by_folder, classify
from .state import (CancelTimer, CardKind, Decision, Erase, Finalize, PauseCapture, Policy, RecorderMachine,
                    ResumeCapture, Sound, StartCapture, StartTimer, State, Timeouts)
from .storage import RecordingStore, Session

logger = logging.getLogger('jb.recorder')

TOPIC_STATE = 'recorder.state'
TOPIC_RECORDINGS = 'recorder.recordings.has_changed'


@dataclass(frozen=True)
class RecorderConfig:
    max_duration_sec: int = 300
    min_free_space_mb: float = 50
    policy: Policy = Policy.BLOCK
    timeouts: Timeouts = field(default_factory=Timeouts)
    #: Check ``arecord -l`` before arming. Only meaningful for the 'default' capture device
    check_capture_device: bool = True


def _spawn_thread(job: Callable[[], None], name: str) -> None:
    threading.Thread(target=job, name=name, daemon=True).start()


class RecorderService:
    """Runs the recorder. See the module docstring for the threading rules

    *host* connects to the rest of the jukebox: ``card_entries()``, ``register_recording(card_id, folder)``,
    ``delete_card(card_id)``, ``rescan(folder, wait)``, ``play_folder(folder)``,
    ``pause_player_if_playing()`` and ``publish(topic, payload)``.
    *feedback* is called with an event name from :data:`feedback.EVENTS`.
    *capture_factory* is called with the capture exit callback and returns a :class:`capture.Capture`.
    """

    def __init__(self, config: RecorderConfig, store: RecordingStore, feedback: Callable[[str], None], host,
                 *, capture_factory, clock: Callable[[], float] = time.monotonic,
                 timer_factory=threading.Timer, spawn=_spawn_thread,
                 capture_device_available: Callable[[], bool] = has_capture_device,
                 tick_seconds: Optional[float] = 1.0):
        self.config = config
        self._store = store
        self._feedback = feedback
        self._host = host
        self._clock = clock
        self._timer_factory = timer_factory
        self._spawn = spawn
        self._capture_device_available = capture_device_available
        self._tick_seconds = tick_seconds
        self._lock = threading.RLock()
        self._machine = RecorderMachine(config.policy, config.timeouts)
        self._capture = capture_factory(self._on_capture_exit)
        self._session: Optional[Session] = None
        self._timer = None
        self._timer_token = 0
        self._synchronous_finalize = False
        self._stop_ticker = threading.Event()
        self._handlers = {
            Sound: self._do_sound,
            StartTimer: self._do_start_timer,
            CancelTimer: self._do_cancel_timer,
            StartCapture: self._do_start_capture,
            PauseCapture: self._do_pause_capture,
            ResumeCapture: self._do_resume_capture,
            Finalize: self._do_finalize,
            Erase: self._do_erase,
        }

    # ------------------------------------------------------------------
    # Lifecycle

    def start(self) -> None:
        """Create the folders, recover sessions interrupted by a power loss and purge old trash"""
        self._store.ensure_dirs()
        for session in self._store.pending_sessions():
            logger.info(f"Recovering the unfinished recording '{session.id}'")
            try:
                self._save_session(session, wait=True)
            except Exception:
                logger.exception(f"Recovering the recording '{session.id}' failed")
        self._store.purge_expired()
        if self._tick_seconds:
            _spawn_thread(self._tick, 'RecorderTicker')
        self._publish_state()

    def shutdown(self) -> None:
        """Save an active recording synchronously and stop the workers"""
        self._stop_ticker.set()
        with self._lock:
            self._synchronous_finalize = True
            effects = self._machine.abort()
        self._execute(effects)
        self._do_cancel_timer()

    # ------------------------------------------------------------------
    # Cards, buttons and the player

    @property
    def state(self) -> State:
        with self._lock:
            return self._machine.state

    def arm_record(self) -> None:
        """Record card or button: arm, cancel, pause or resume, depending on the state"""
        if self.state is State.IDLE:
            problem = self._arm_problem()
            if problem is not None:
                logger.error(f"Cannot start the recorder: {problem}")
                self._feedback('error')
                return
            # Pause while still IDLE, so this player command does not end our own session
            self._host.pause_player_if_playing()
        self._transition(self._machine.press_record)

    def arm_erase(self) -> None:
        """Eraser card or button"""
        self._transition(self._machine.press_eraser)

    def cancel(self) -> None:
        """Cancel the session. An active recording is saved"""
        self._transition(self._machine.cancel)

    def claim(self, card_id, card_entry) -> bool:
        """Card claimant for the RFID reader. Returns True if the tap is consumed"""
        if self.state is State.IDLE:
            return False
        kind, folder = classify(card_entry, self._store.folder_exists)
        decision = self._transition(lambda: self._machine.tap(str(card_id), kind, folder, self._clock()))
        return decision.claimed

    def on_playback_command(self, command: str) -> None:
        """Playback-command callback of the player: anything that plays ends the session"""
        if self.state in (State.IDLE, State.SAVING):
            return
        logger.info(f"Player command '{command}' ends the recorder session")
        self._transition(self._machine.abort)

    def play_recording(self, folder: str) -> None:
        if not self._store.folder_exists(folder):
            logger.error(f"Recording not found: '{folder}'")
            self._feedback('error')
            raise FileNotFoundError(f"Recording not found: '{folder}'")
        self._host.play_folder(folder)

    def get_state(self) -> Dict[str, Any]:
        with self._lock:
            state = self._machine.state
            card_id = self._machine.card_id
            session = self._session
        elapsed = self._store.recorded_seconds(session) if session is not None else 0.0
        return {'enabled': True, 'state': state.value, 'card_id': card_id, 'elapsed_sec': round(elapsed, 1),
                'max_duration_sec': self.config.max_duration_sec}

    # ------------------------------------------------------------------
    # Recordings management (Web App)

    def list_recordings(self):
        self._store.purge_expired()
        return self._store.list_recordings(card_ids_by_folder(self._host.card_entries()))

    def delete_recording(self, recording_id: str) -> None:
        self._trash(self._store.folder_of(recording_id))

    def restore_recording(self, recording_id: str) -> str:
        folder = self._store.restore(recording_id)
        self._host.rescan(self._store.library_folder, wait=True)
        self._recordings_changed()
        return folder

    def purge_recording(self, recording_id: str) -> None:
        self._store.purge(recording_id)
        self._recordings_changed()

    # ------------------------------------------------------------------
    # Transitions and effects

    def _arm_problem(self) -> Optional[str]:
        if self.config.check_capture_device and not self._capture_device_available():
            return 'no capture device found'
        free_mb = self._store.free_space_mb()
        if free_mb < self.config.min_free_space_mb:
            return f'only {free_mb:.0f} MB of free space left'
        return None

    def _transition(self, step):
        with self._lock:
            before = self._machine.state
            result = step()
            after = self._machine.state
        effects = result.effects if isinstance(result, Decision) else (result or ())
        self._execute(effects)
        if effects or after is not before:
            self._publish_state()
        return result

    def _execute(self, effects) -> None:
        for effect in effects:
            self._handlers[type(effect)](effect)

    def _publish_state(self) -> None:
        self._host.publish(TOPIC_STATE, self.get_state())

    def _recordings_changed(self) -> None:
        self._host.publish(TOPIC_RECORDINGS, time.time())

    def _tick(self) -> None:
        while not self._stop_ticker.wait(self._tick_seconds):
            if self.state is State.RECORDING:
                self._publish_state()

    def _do_sound(self, effect: Sound) -> None:
        self._feedback(effect.event)

    def _do_start_timer(self, effect: StartTimer) -> None:
        with self._lock:
            self._cancel_timer_locked()
            timer = self._timer_factory(effect.seconds, self._on_timer, args=(effect.name, self._timer_token))
            timer.daemon = True
            self._timer = timer
        timer.start()

    def _do_cancel_timer(self, effect: Optional[CancelTimer] = None) -> None:
        with self._lock:
            self._cancel_timer_locked()

    def _cancel_timer_locked(self) -> None:
        self._timer_token += 1
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self, name: str, token: int) -> None:
        with self._lock:
            if token != self._timer_token:
                return
            self._timer = None
        self._transition(lambda: self._machine.timer_expired(name))

    def _do_start_capture(self, effect: StartCapture) -> None:
        with self._lock:
            if (self._machine.state is not State.RECORDING or self._machine.card_id != effect.card_id
                    or self._session is not None):
                return
            effects = self._start_capture_locked(lambda: self._store.new_session(effect.card_id))
        self._run_follow_up(effects)

    def _do_resume_capture(self, effect: ResumeCapture) -> None:
        with self._lock:
            session = self._session
            if self._machine.state is not State.RECORDING or session is None or self._capture.running:
                return
            effects = self._start_capture_locked(lambda: session)
        self._run_follow_up(effects)

    def _start_capture_locked(self, get_session):
        """Start capturing. Returns follow-up effects when the capture cannot run"""
        try:
            session = get_session()
            self._session = session
            remaining = self.config.max_duration_sec - self._store.recorded_seconds(session)
            if remaining < 1:
                return self._machine.capture_ended(reached_limit=True)
            self._capture.start(session.raw_path, math.ceil(remaining))
            return ()
        except Exception as error:
            logger.error(f"Cannot record: {error.__class__.__name__}: {error}")
            return self._machine.capture_ended(reached_limit=False)

    def _run_follow_up(self, effects) -> None:
        if effects:
            self._execute(effects)
            self._publish_state()

    def _do_pause_capture(self, effect: PauseCapture) -> None:
        with self._lock:
            self._capture.stop()

    def _on_capture_exit(self, reached_limit: bool) -> None:
        if not reached_limit:
            logger.error('The recording stopped unexpectedly')
        self._transition(lambda: self._machine.capture_ended(reached_limit))

    def _do_finalize(self, effect: Finalize) -> None:
        with self._lock:
            self._capture.stop()
            session, self._session = self._session, None
            synchronous = self._synchronous_finalize

        def job():
            outcome = 'error'
            try:
                outcome = 'cancelled' if session is None else self._save_session(session, wait=not synchronous)
            except Exception:
                logger.exception('Saving the recording failed')
            if not effect.silent:
                self._feedback('error' if effect.failed else outcome)
            self._transition(self._machine.saved)

        if synchronous:
            job()
        else:
            self._spawn(job, 'RecorderFinalize')

    def _save_session(self, session: Session, *, wait: bool) -> str:
        """Finalize *session* into the library and assign it to its card. Returns the feedback event"""
        folder = self._store.finalize(session)
        if folder is None:
            logger.info(f"Recording '{session.id}' was too short and has been discarded")
            return 'cancelled'
        outcome = 'saved' if session.card_id is None else self._assign(session.card_id, folder)
        self._host.rescan(self._store.library_folder, wait=wait)
        self._recordings_changed()
        logger.info(f"Saved the recording '{folder}'")
        return outcome

    def _assign(self, card_id: str, folder: str) -> str:
        kind, _ = classify(self._host.card_entries().get(card_id), self._store.folder_exists)
        if kind is not CardKind.FREE:
            logger.warning(f"Card '{card_id}' is in use; keeping '{folder}' unassigned")
            return 'saved'
        try:
            self._host.register_recording(card_id, folder)
        except Exception as error:
            logger.error(f"Could not assign '{folder}' to card '{card_id}': {error}")
            return 'error'
        return 'saved'

    def _do_erase(self, effect: Erase) -> None:
        try:
            self._trash(effect.folder)
        except Exception as error:
            logger.error(f"Erasing '{effect.folder}' failed: {error}")
            self._feedback('error')
            return
        self._feedback('erased')

    def _trash(self, folder: str) -> None:
        recording_id = self._store.id_of(folder)
        if recording_id is None:
            raise ValueError(f"Not a recording folder: '{folder}'")
        card_ids = card_ids_by_folder(self._host.card_entries()).get(folder, [])
        self._store.trash(recording_id, card_ids)
        for card_id in card_ids:
            try:
                self._host.delete_card(card_id)
            except Exception as error:
                logger.error(f"Could not free card '{card_id}': {error}")
        self._store.purge_expired()
        self._host.rescan(self._store.library_folder, wait=True)
        self._recordings_changed()
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder -q`
Expected: PASS.

Run: `.venv/bin/flake8 --config .flake8 src/jukebox/components/recorder test/recorder`
Expected: `0`.

- [ ] **Step 5: Commit**

```bash
git add src/jukebox/components/recorder/service.py test/recorder/test_service.py
git commit -m "feat(recorder): Orchestrate recording sessions

The service runs the state machine effects: feedback, timers,
capture, saving, assigning and erasing. It never calls other plugins
while holding its own lock, so it cannot deadlock with the global
plugin lock. Sessions survive power loss and are saved on shutdown."
```

---

### Task 10: Plugin entry point and default configuration

**Files:**

- Create: `src/jukebox/components/recorder/plugin.py`
- Modify: `resources/default-settings/jukebox.default.yaml`
- Test: `test/recorder/test_plugin.py`

- [ ] **Step 1: Write the failing test**

```python file=test/recorder/test_plugin.py
import importlib
import sys
from pathlib import Path

import pytest
from ruamel.yaml import YAML

import jukebox.cfghandler
import jukebox.plugs as plugs
from components.recorder.feedback import EVENTS
from components.recorder.state import Policy

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope='module')
def plugin_module():
    previous = plugs.ALLOW_DIRECT_IMPORTS
    plugs.ALLOW_DIRECT_IMPORTS = True
    try:
        return sys.modules.get('components.recorder.plugin') or importlib.import_module(
            'components.recorder.plugin')
    finally:
        plugs.ALLOW_DIRECT_IMPORTS = previous


@pytest.fixture
def configure(plugin_module, monkeypatch, tmp_path):
    def apply(**settings):
        handler = jukebox.cfghandler.ConfigHandler('recorder_test')
        handler.config_dict({'recorder': {'work_dir': str(tmp_path / 'work'),
                                          'trash_dir': str(tmp_path / 'trash'), **settings}})
        monkeypatch.setattr(plugin_module, 'cfg', handler)
        monkeypatch.setattr(plugin_module.components.player, 'get_music_library_path',
                            lambda: str(tmp_path / 'library'))
        return handler

    return apply


def test_build_service_reads_the_configuration(plugin_module, configure):
    handler = configure(other_cards='interrupt', max_duration_sec=60, device='hw:1,0', arm_timeout_sec=20)

    service = plugin_module._build_service()

    assert service.config.policy is Policy.INTERRUPT
    assert service.config.max_duration_sec == 60
    assert service.config.timeouts.arm == 20
    assert service.config.check_capture_device is False
    assert handler.getn('recorder', 'sounds', 'start') == '../../resources/audio/recorder/start.wav'
    assert handler.getn('recorder', 'speech_texts', 'saved') == 'Saved'


def test_an_invalid_policy_falls_back_to_block(plugin_module, configure):
    configure(other_cards='sometimes')

    assert plugin_module._build_service().config.policy is Policy.BLOCK


def test_a_disabled_recorder_reports_idle_and_refuses_commands(plugin_module, monkeypatch):
    monkeypatch.setattr(plugin_module, 'service', None)

    assert plugin_module.get_state() == {
        'enabled': False, 'state': 'idle', 'card_id': None, 'elapsed_sec': 0, 'max_duration_sec': 0}
    with pytest.raises(RuntimeError, match='disabled'):
        plugin_module.arm_record()


def test_default_configuration_loads_the_plugin_and_every_sound():
    config = YAML(typ='safe').load(ROOT / 'resources' / 'default-settings' / 'jukebox.default.yaml')

    assert config['modules']['named']['recorder'] == 'recorder.plugin'
    recorder = config['recorder']
    assert set(recorder['sounds']) == set(EVENTS)
    assert set(recorder['speech_texts']) == set(EVENTS)
    for path in recorder['sounds'].values():
        assert (ROOT / 'src' / 'jukebox' / path).resolve().is_file()


def test_default_speech_texts_match_the_default_configuration(plugin_module):
    config = YAML(typ='safe').load(ROOT / 'resources' / 'default-settings' / 'jukebox.default.yaml')

    assert config['recorder']['speech_texts'] == plugin_module.DEFAULT_SPEECH_TEXTS
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `.venv/bin/python -m pytest -c pytest.ini test/recorder/test_plugin.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'components.recorder.plugin'`.

- [ ] **Step 3: Implement the plugin**

```python file=src/jukebox/components/recorder/plugin.py
"""Plugin entry point of the kid recorder (loaded as ``recorder``)

Kids record onto blank RFID cards, play recordings by tapping the card and erase them with an
Eraser card. Parents manage recordings in the Web App. See documentation/builders/recordings.md.
"""

import logging
import sys
from typing import Optional

import components.player
import jukebox.cfghandler
import jukebox.plugs as plugs
import jukebox.publishing as publishing
import jukebox.speaking_text

from .capture import Capture
from .cardkinds import ALIAS_PLAY
from .feedback import EVENTS, Feedback
from .service import RecorderConfig, RecorderService
from .state import Policy, Timeouts
from .storage import RecordingStore

logger = logging.getLogger('jb.recorder')
cfg = jukebox.cfghandler.get_handler('jukebox')
cfg_cards = jukebox.cfghandler.get_handler('cards')

READER_MODULE = 'components.rfid.reader'
SOUND_DIR = '../../resources/audio/recorder'
DEFAULT_SPEECH_TEXTS = {
    'armed': 'Tap a free card to record',
    'start': 'Recording',
    'paused': 'Paused',
    'resumed': 'Recording',
    'saved': 'Saved',
    'cancelled': 'Cancelled',
    'nope': 'Not now',
    'card_full': 'This card already has a recording',
    'erase_armed': 'Tap the card to erase',
    'erase_confirm': 'Tap again to erase',
    'erased': 'Erased',
    'error': 'Something went wrong',
}

service: Optional[RecorderService] = None


class JukeboxHost:
    """Connects the recorder service to the other plugins"""

    @staticmethod
    def card_entries():
        with cfg_cards:
            return {str(card_id): entry for card_id, entry in cfg_cards.items()}

    @staticmethod
    def register_recording(card_id, folder):
        plugs.call('cards', 'register_card', args=[card_id, ALIAS_PLAY],
                   kwargs={'args': [folder], 'overwrite': True})

    @staticmethod
    def delete_card(card_id):
        plugs.call('cards', 'delete_card', args=[card_id])

    @staticmethod
    def rescan(folder, wait=True):
        plugs.call_ignore_errors('player', 'ctrl', 'update_wait' if wait else 'update', kwargs={'folder': folder})

    @staticmethod
    def play_folder(folder):
        plugs.call('player', 'ctrl', 'play_card', args=[folder])

    @staticmethod
    def pause_player_if_playing():
        status = plugs.call_ignore_errors('player', 'ctrl', 'playerstatus') or {}
        if status.get('state') == 'play':
            plugs.call_ignore_errors('player', 'ctrl', 'pause')

    @staticmethod
    def publish(topic, payload):
        publishing.get_publisher().send(topic, payload)


def _setting(*keys, default):
    return cfg.setndefault('recorder', *keys, value=default)


def _policy() -> Policy:
    value = _setting('other_cards', default=Policy.BLOCK.value)
    try:
        return Policy(value)
    except ValueError:
        logger.warning(f"Invalid recorder.other_cards '{value}'; using 'block'")
        return Policy.BLOCK


def _play_sound(path):
    plugs.call_ignore_errors('jingle', 'play', args=[path])


def _build_service() -> RecorderService:
    library_root = components.player.get_music_library_path()
    if library_root is None:
        raise RuntimeError('Cannot determine the music library path, which the recorder needs')
    device = _setting('device', default='default')
    sample_rate = int(_setting('sample_rate', default=22050))
    store = RecordingStore(
        library_root,
        _setting('library_folder', default='Recordings'),
        _setting('work_dir', default='../../shared/recordings/work'),
        _setting('trash_dir', default='../../shared/recordings/trash'),
        sample_rate=sample_rate,
        min_duration_sec=float(_setting('min_duration_sec', default=1)),
        retention_days=int(_setting('trash_retention_days', default=30)))
    feedback = Feedback(
        {event: _setting('sounds', event, default=f'{SOUND_DIR}/{event}.wav') for event in EVENTS},
        {event: _setting('speech_texts', event, default=DEFAULT_SPEECH_TEXTS[event]) for event in EVENTS},
        speech_enabled=bool(_setting('speech', default=False)),
        play_sound=_play_sound,
        say=jukebox.speaking_text.say)
    timeouts = Timeouts(
        arm=float(_setting('arm_timeout_sec', default=15)),
        pause=float(_setting('pause_timeout_sec', default=120)),
        confirm=float(_setting('erase_confirm_timeout_sec', default=10)),
        min_stop_after=float(_setting('min_stop_after_sec', default=2)))
    config = RecorderConfig(
        max_duration_sec=int(_setting('max_duration_sec', default=300)),
        min_free_space_mb=float(_setting('min_free_space_mb', default=50)),
        policy=_policy(),
        timeouts=timeouts,
        check_capture_device=(device == 'default'))
    return RecorderService(config, store, feedback, JukeboxHost(),
                           capture_factory=lambda on_exit: Capture(device, sample_rate, on_exit=on_exit))


def _reader():
    return sys.modules.get(READER_MODULE)


def _service() -> RecorderService:
    if service is None:
        raise RuntimeError('The recorder is disabled (recorder.enable: false) or failed to start')
    return service


@plugs.initialize
def initialize():
    global service
    if not _setting('enable', default=True):
        logger.info('The recorder is disabled (recorder.enable: false)')
        return
    service = _build_service()
    components.player.playback_command_callbacks.register(service.on_playback_command)


@plugs.finalize
def finalize():
    if service is None:
        return
    reader = _reader()
    if reader is None:
        logger.warning('The RFID reader is not loaded, so recorder cards cannot be used')
    else:
        reader.set_card_claimant(service.claim)
    service.start()


@plugs.atexit
def atexit(**ignored_kwargs):
    if service is None:
        return
    reader = _reader()
    if reader is not None:
        reader.set_card_claimant(None)
    service.shutdown()


@plugs.register
def arm_record():
    """Record card: arm the recorder, then tap a free card to record onto it

    While armed, tap again to cancel. While recording, tap to pause or resume."""
    _service().arm_record()


@plugs.register
def arm_erase():
    """Eraser card: tap a recording card next, then tap it again to erase the recording"""
    _service().arm_erase()


@plugs.register
def cancel():
    """Cancel the recorder session. An active recording is saved"""
    _service().cancel()


@plugs.register
def play_recording(folder: str):
    """Play a recording

    :param folder: Recording folder relative to the music library, e.g. Recordings/2026-12-21_153012"""
    _service().play_recording(folder)


@plugs.register
def get_state():
    """Get the recorder state: enabled, state, card_id, elapsed_sec, max_duration_sec"""
    if service is None:
        return {'enabled': False, 'state': 'idle', 'card_id': None, 'elapsed_sec': 0, 'max_duration_sec': 0}
    return service.get_state()


@plugs.register
def list_recordings():
    """List all recordings, including the trash, newest first"""
    return _service().list_recordings()


@plugs.register
def delete_recording(recording_id: str):
    """Move a recording to the trash and free all cards that play it"""
    _service().delete_recording(recording_id)


@plugs.register
def restore_recording(recording_id: str):
    """Restore a recording from the trash as unassigned recording. Returns its folder"""
    return _service().restore_recording(recording_id)


@plugs.register
def purge_recording(recording_id: str):
    """Delete a recording from the trash permanently"""
    _service().purge_recording(recording_id)
```

- [ ] **Step 4: Add the default configuration**

In `resources/default-settings/jukebox.default.yaml`, add to `modules.named` after `sync_rfidcards: synchronisation.rfidcards`:

```yaml
    recorder: recorder.plugin
```

Append at the end of the file:

```yaml
recorder:
  # Kids record onto blank cards. See documentation/builders/recordings.md
  enable: true
  # ALSA capture device for arecord. 'default' routes through PipeWire; e.g. plughw:1,0 selects a USB microphone directly
  device: default
  sample_rate: 22050
  # Recordings are stored in this folder of the music library
  library_folder: Recordings
  work_dir: ../../shared/recordings/work
  trash_dir: ../../shared/recordings/trash
  # Days until erased recordings are removed from the trash (0 keeps them forever)
  trash_retention_days: 30
  max_duration_sec: 300
  # Shorter recordings are discarded
  min_duration_sec: 1
  # Tapping the recording card again within this time after the start is ignored
  min_stop_after_sec: 2
  arm_timeout_sec: 15
  pause_timeout_sec: 120
  erase_confirm_timeout_sec: 10
  min_free_space_mb: 50
  # Other registered cards while the recorder is active: block | interrupt
  # interrupt saves an active recording and then runs the card
  other_cards: block
  # Speak the feedback (espeak, see speaking_text) after each sound
  speech: false
  sounds:
    armed: ../../resources/audio/recorder/armed.wav
    start: ../../resources/audio/recorder/start.wav
    paused: ../../resources/audio/recorder/paused.wav
    resumed: ../../resources/audio/recorder/resumed.wav
    saved: ../../resources/audio/recorder/saved.wav
    cancelled: ../../resources/audio/recorder/cancelled.wav
    nope: ../../resources/audio/recorder/nope.wav
    card_full: ../../resources/audio/recorder/card_full.wav
    erase_armed: ../../resources/audio/recorder/erase_armed.wav
    erase_confirm: ../../resources/audio/recorder/erase_confirm.wav
    erased: ../../resources/audio/recorder/erased.wav
    error: ../../resources/audio/recorder/error.wav
  speech_texts:
    armed: Tap a free card to record
    start: Recording
    paused: Paused
    resumed: Recording
    saved: Saved
    cancelled: Cancelled
    nope: Not now
    card_full: This card already has a recording
    erase_armed: Tap the card to erase
    erase_confirm: Tap again to erase
    erased: Erased
    error: Something went wrong
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `.venv/bin/python -m pytest -c pytest.ini test -q --maxfail=1000`
Expected: everything passes except the three known `test_soloist` cases.

Run: `.venv/bin/flake8 --config .flake8`
Expected: `0`.

- [ ] **Step 6: Commit**

```bash
git add src/jukebox/components/recorder/plugin.py resources/default-settings/jukebox.default.yaml test/recorder/test_plugin.py
git commit -m "feat(recorder): Load the recorder plugin by default

The plugin builds the service from the recorder configuration,
installs the card claimant and the playback-command callback, and
exposes the RPC functions for cards, buttons and the Web App."
```

---

### Task 11: Web App commands, subscriptions and recording helpers

**Files:**

- Modify: `src/webapp/src/commands/index.js`
- Modify: `src/webapp/src/config.js`
- Create: `src/webapp/src/components/Recordings/utils.js`
- Test: `src/webapp/src/components/Recordings/utils.test.js`

- [ ] **Step 1: Write the failing test**

```js file=src/webapp/src/components/Recordings/utils.test.js
import { describe, expect, test } from 'vitest';

import commands from '../../commands';
import { JUKEBOX_ACTIONS_MAP, SUBSCRIPTIONS } from '../../config';
import {
  daysUntil,
  formatCreated,
  formatDuration,
  recordingFolderOfCard,
  recordingLabel,
  recordingsByFolder,
  recordingStatus,
} from './utils';

const t = (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key);

describe('commands and configuration', () => {
  test('recorder commands target the recorder plugin', () => {
    expect(commands.play_recording).toEqual({
      _package: 'recorder', plugin: 'play_recording', argKeys: ['folder'],
    });
    expect(commands.recorder_start.plugin).toBe('arm_record');
    expect(commands.recorder_erase.plugin).toBe('arm_erase');
    expect(commands.recorderState.plugin).toBe('get_state');
    expect(commands.listRecordings.plugin).toBe('list_recordings');
    expect(commands.deleteRecording.plugin).toBe('delete_recording');
    expect(commands.restoreRecording.plugin).toBe('restore_recording');
    expect(commands.purgeRecording.plugin).toBe('purge_recording');
  });

  test('cards can play recordings and act as recorder cards', () => {
    expect(Object.keys(JUKEBOX_ACTIONS_MAP.recordings.commands)).toEqual(['play_recording']);
    expect(Object.keys(JUKEBOX_ACTIONS_MAP.recorder.commands)).toEqual(['recorder_start', 'recorder_erase']);
  });

  test('the Web App listens to card and recorder changes', () => {
    expect(SUBSCRIPTIONS).toEqual(expect.arrayContaining([
      'cards.database.has_changed',
      'recorder.recordings.has_changed',
      'recorder.state',
    ]));
  });
});

test('formatDuration shows minutes and seconds', () => {
  expect(formatDuration(0)).toBe('0:00');
  expect(formatDuration(65.4)).toBe('1:05');
  expect(formatDuration(600)).toBe('10:00');
  expect(formatDuration(undefined)).toBe('0:00');
});

test('formatCreated formats local timestamps and keeps unknown values', () => {
  expect(formatCreated('2026-12-21T15:30:12', 'en-US')).toContain('2026');
  expect(formatCreated('not a date', 'en-US')).toBe('not a date');
  expect(formatCreated(undefined, 'en-US')).toBe('');
});

test('daysUntil rounds up and never goes below zero', () => {
  const now = new Date('2026-12-21T12:00:00').getTime();
  expect(daysUntil('2026-12-31T12:00:00', now)).toBe(10);
  expect(daysUntil('2026-12-21T13:00:00', now)).toBe(1);
  expect(daysUntil('2026-12-20T12:00:00', now)).toBe(0);
  expect(daysUntil(null, now)).toBeNull();
});

test('recordingFolderOfCard reads play_recording cards only', () => {
  expect(recordingFolderOfCard({
    from_alias: 'play_recording', action: { args: ['Recordings/a'] },
  })).toBe('Recordings/a');
  expect(recordingFolderOfCard({
    from_alias: 'play_recording', action: { kwargs: { folder: 'Recordings/b' } },
  })).toBe('Recordings/b');
  expect(recordingFolderOfCard({ from_alias: 'play_folder', action: { args: ['Music'] } })).toBeUndefined();
  expect(recordingFolderOfCard({ func: 'volume.ctrl.set_volume(12)' })).toBeUndefined();
});

test('recordingsByFolder skips recordings in the trash', () => {
  const library = { id: 'a', folder: 'Recordings/a' };
  expect(recordingsByFolder([library, { id: 't', folder: null }])).toEqual({ 'Recordings/a': library });
  expect(recordingsByFolder(null)).toEqual({});
});

test('recordingLabel describes the recording or reports it missing', () => {
  const recording = { created: '2026-12-21T15:30:12', duration_sec: 65 };
  expect(recordingLabel(recording, t, 'en-US')).toBe(
    `cards.list.recording ${JSON.stringify({
      created: formatCreated(recording.created, 'en-US'),
      duration: '1:05',
    })}`,
  );
  expect(recordingLabel(undefined, t, 'en-US')).toBe('cards.list.recording-missing');
});

test('recordingStatus covers every status', () => {
  expect(recordingStatus({ status: 'assigned', card_ids: ['1', '2'] }, t))
    .toBe('recordings.status.assigned {"cards":"1, 2"}');
  expect(recordingStatus({ status: 'unassigned', card_ids: [] }, t)).toBe('recordings.status.unassigned');
  expect(recordingStatus({ status: 'trash', purge_at: null }, t)).toBe('recordings.status.trash-kept');
  const inFiveDays = new Date(Date.now() + 5 * 24 * 3600 * 1000 - 1000).toISOString();
  expect(recordingStatus({ status: 'trash', purge_at: inFiveDays }, t)).toBe('recordings.status.trash {"count":5}');
});
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd src/webapp && npx vitest run src/components/Recordings/utils.test.js`
Expected: FAIL, `Failed to resolve import "./utils"`.

- [ ] **Step 3: Add the commands**

In `src/webapp/src/commands/index.js`, add before the closing `};` of `commands`, after the `sync_rfidcards_change_on_rfid_scan` entry:

```js
  // Recorder
  play_recording: {
    _package: 'recorder',
    plugin: 'play_recording',
    argKeys: ['folder'],
  },
  recorder_start: {
    _package: 'recorder',
    plugin: 'arm_record',
  },
  recorder_erase: {
    _package: 'recorder',
    plugin: 'arm_erase',
  },
  recorderState: {
    _package: 'recorder',
    plugin: 'get_state',
  },
  listRecordings: {
    _package: 'recorder',
    plugin: 'list_recordings',
  },
  deleteRecording: {
    _package: 'recorder',
    plugin: 'delete_recording',
  },
  restoreRecording: {
    _package: 'recorder',
    plugin: 'restore_recording',
  },
  purgeRecording: {
    _package: 'recorder',
    plugin: 'purge_recording',
  },
```

- [ ] **Step 4: Add the subscriptions and card actions**

In `src/webapp/src/config.js`, replace `SUBSCRIPTIONS` with:

```js
const SUBSCRIPTIONS = [
  'batt_status',
  'cards.database.has_changed',
  'core.plugins.loaded',
  'core.version',
  'core.started_at',
  'host.timer.cputemp',
  'host.temperature.cpu',
  'playerstatus',
  'recorder.recordings.has_changed',
  'recorder.state',
  'rfid.card_id',
  'timers.timer_fade_volume',
  'timers.timer_idle_shutdown',
  'timers.timer_shutdown',
  'timers.timer_stop_player',
  'volume.level',
];
```

In `JUKEBOX_ACTIONS_MAP`, add after the `play_music` group:

```js
  // Recordings
  recordings: {
    commands: {
      play_recording: {},
    }
  },
```

and after the `synchronisation` group:

```js
  // Recorder
  recorder: {
    commands: {
      recorder_start: {},
      recorder_erase: {},
    }
  },
```

- [ ] **Step 5: Add the helpers**

```js file=src/webapp/src/components/Recordings/utils.js
const DAY_MS = 24 * 60 * 60 * 1000;

const pad = value => String(value).padStart(2, '0');

const formatDuration = (seconds = 0) => {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(total / 60)}:${pad(total % 60)}`;
};

// `created` is a local ISO timestamp without a timezone, e.g. 2026-12-21T15:30:12
const formatCreated = (created, locale) => {
  const date = new Date(created);
  if (!created || Number.isNaN(date.getTime())) return created || '';
  return date.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' });
};

const daysUntil = (isoDate, now = Date.now()) => {
  const time = isoDate ? new Date(isoDate).getTime() : NaN;
  if (Number.isNaN(time)) return null;
  return Math.max(0, Math.ceil((time - now) / DAY_MS));
};

const recordingsByFolder = recordings => Object.fromEntries(
  (recordings || [])
    .filter(({ folder }) => folder)
    .map(recording => [recording.folder, recording])
);

// Library folder of a card that plays a recording, otherwise undefined
const recordingFolderOfCard = (card = {}) => {
  if (card.from_alias !== 'play_recording') return undefined;
  const { args, kwargs } = card.action || {};
  if (kwargs?.folder) return kwargs.folder;
  return Array.isArray(args) ? args[0] : args;
};

const recordingLabel = (recording, t, locale) => (
  recording
    ? t('cards.list.recording', {
        created: formatCreated(recording.created, locale),
        duration: formatDuration(recording.duration_sec),
      })
    : t('cards.list.recording-missing')
);

const recordingStatus = (recording, t) => {
  if (recording.status === 'trash') {
    const days = daysUntil(recording.purge_at);
    return days === null
      ? t('recordings.status.trash-kept')
      : t('recordings.status.trash', { count: days });
  }
  if (recording.status === 'assigned') {
    return t('recordings.status.assigned', { cards: recording.card_ids.join(', ') });
  }
  return t('recordings.status.unassigned');
};

export {
  daysUntil,
  formatCreated,
  formatDuration,
  recordingFolderOfCard,
  recordingLabel,
  recordingsByFolder,
  recordingStatus,
};
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd src/webapp && npx vitest run && npx eslint .`
Expected: all tests PASS, no lint errors.

- [ ] **Step 7: Commit**

```bash
git add src/webapp/src/commands/index.js src/webapp/src/config.js src/webapp/src/components/Recordings
git commit -m "feat(webapp): Add recorder commands and helpers

The Web App can call the recorder plugin, listens to recorder and card
database changes, and offers recording and recorder card actions."
```

---

### Task 12: Recording cards on the Cards page

**Files:**

- Modify: `src/webapp/src/components/Cards/overview.jsx`
- Modify: `src/webapp/src/components/Cards/list.jsx`
- Modify: `src/webapp/src/components/Cards/controls/controls-selector.jsx`
- Create: `src/webapp/src/components/Cards/controls/actions/recordings/index.jsx`
- Modify: `src/webapp/src/components/Cards/utils.test.js`
- Modify: `src/webapp/src/components/Cards/controls/actions-controls.test.jsx`
- Test: `src/webapp/src/components/Cards/list.test.jsx`
- Test: `src/webapp/src/components/Cards/overview.test.jsx`

- [ ] **Step 1: Write the failing tests**

```jsx file=src/webapp/src/components/Cards/list.test.jsx
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';

import CardsList from './list';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
    i18n: { language: 'en-US' },
  }),
}));

const cardsList = {
  111: { from_alias: 'play_recording', action: { args: ['Recordings/2026-12-21_153012'] } },
  222: { from_alias: 'play_recording', action: { args: ['Recordings/gone'] } },
  333: { from_alias: 'play_folder', action: { args: ['Music'] } },
};
const recordings = [{
  id: '2026-12-21_153012',
  folder: 'Recordings/2026-12-21_153012',
  created: '2026-12-21T15:30:12',
  duration_sec: 65,
  card_ids: ['111'],
  status: 'assigned',
}];

test('recording cards show a microphone and describe the recording', () => {
  render(
    <MemoryRouter>
      <CardsList cardsList={cardsList} recordings={recordings} />
    </MemoryRouter>,
  );

  expect(screen.getAllByTestId('MicIcon')).toHaveLength(2);
  expect(screen.getAllByTestId('BookmarkIcon')).toHaveLength(1);
  expect(screen.getByText(/^cards\.list\.recording .*"duration":"1:05"/)).toBeInTheDocument();
  expect(screen.getByText('cards.list.recording-missing')).toBeInTheDocument();
  expect(screen.getByText('play_folder, Music')).toBeInTheDocument();
});
```

```jsx file=src/webapp/src/components/Cards/overview.test.jsx
import { render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';

import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import CardsOverview from './overview';

vi.mock('../../utils/request', () => ({
  default: vi.fn(),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
    i18n: { language: 'en-US' },
  }),
}));

const RESPONSES = {
  cardsList: {
    result: { 111: { from_alias: 'play_recording', action: { args: ['Recordings/a'] } } },
  },
  listRecordings: {
    result: [{
      id: 'a', folder: 'Recordings/a', created: '2026-12-21T15:30:12', duration_sec: 5,
      card_ids: ['111'], status: 'assigned',
    }],
  },
};

const overview = state => (
  <PubSubContext.Provider value={{ state, setState: vi.fn() }}>
    <MemoryRouter>
      <CardsOverview />
    </MemoryRouter>
  </PubSubContext.Provider>
);

const calls = command => request.mock.calls.filter(([name]) => name === command);

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async command => RESPONSES[command]);
});

test('recording cards are joined with their recordings', async () => {
  render(overview({}));

  expect(await screen.findByText(/^cards\.list\.recording .*"duration":"0:05"/)).toBeInTheDocument();
});

test('the list reloads when the card database changes', async () => {
  const { rerender } = render(overview({ 'cards.database.has_changed': 'Mon Dec 21 15:30:12 2026' }));
  await screen.findByText('111');

  rerender(overview({ 'cards.database.has_changed': 'Mon Dec 21 15:31:00 2026' }));

  await waitFor(() => expect(calls('cardsList')).toHaveLength(2));
});

test('the list reloads when the recordings change', async () => {
  const { rerender } = render(overview({}));
  await screen.findByText('111');

  rerender(overview({ 'recorder.recordings.has_changed': 1800000000 }));

  await waitFor(() => expect(calls('listRecordings')).toHaveLength(2));
});

test('cards are listed when the recorder is unavailable', async () => {
  request.mockImplementation(async command => (
    command === 'listRecordings' ? { error: new Error('disabled') } : RESPONSES[command]
  ));

  render(overview({}));

  expect(await screen.findByText('cards.list.recording-missing')).toBeInTheDocument();
});
```

Append to `src/webapp/src/components/Cards/utils.test.js`:

```js
test('recording cards round-trip their folder', () => {
  expect(findActionByCommand('play_recording')).toBe('recordings');
  expect(findActionByCommand('recorder_start')).toBe('recorder');
  expect(findActionByCommand('recorder_erase')).toBe('recorder');

  const fromCard = buildActionData('recordings', 'play_recording', ['Recordings/2026-12-21_153012']);
  expect(fromCard.command).toEqual({
    name: 'play_recording',
    args: { folder: 'Recordings/2026-12-21_153012' },
  });
  expect(getArgsValues(fromCard)).toEqual(['Recordings/2026-12-21_153012']);

  const fromRecordings = buildActionData('recordings', 'play_recording', { folder: 'Recordings/a' });
  expect(getArgsValues(fromRecordings)).toEqual(['Recordings/a']);

  expect(getArgsValues(buildActionData('recorder', 'recorder_start', undefined))).toEqual([]);
});
```

and change its import to:

```js
import {
  buildActionData,
  findActionByCommand,
  getArgsValues,
} from './utils';
```

Append to `src/webapp/src/components/Cards/controls/actions-controls.test.jsx`:

```jsx
test('saving a recording card submits its folder', async () => {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={['/cards/register']}>
      <Routes>
        <Route
          path="/cards/register"
          element={
            <ActionsControls
              actionData={{
                action: 'recordings',
                command: {
                  name: 'play_recording',
                  args: { folder: 'Recordings/2026-12-21_153012' },
                },
              }}
              cardId="123"
            />
          }
        />
        <Route path="/cards" element={<div>Cards</div>} />
      </Routes>
    </MemoryRouter>,
  );

  await user.click(screen.getByRole('button', { name: 'Save' }));

  await waitFor(() => {
    expect(request).toHaveBeenCalledWith('registerCard', {
      card_id: '123',
      cmd_alias: 'play_recording',
      overwrite: true,
      args: ['Recordings/2026-12-21_153012'],
    });
  });
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd src/webapp && npx vitest run src/components/Cards`
Expected: FAIL. `list.test.jsx` finds no `MicIcon`, `overview.test.jsx` never requests `listRecordings`. The utils and actions-controls tests already pass, because Task 11 added the configuration.

- [ ] **Step 3: Reload the overview and join recordings**

```jsx file=src/webapp/src/components/Cards/overview.jsx
import { useContext, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import AddIcon from '@mui/icons-material/Add';
import CardsList from './list';
import CircularProgress from '@mui/material/CircularProgress';
import Fab from '@mui/material/Fab';
import Grid from '@mui/material/Grid';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';

import Header from '../Header';
import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';

const CardsOverview = () => {
  const navigate = useNavigate();
  const theme = useTheme();
  const { t } = useTranslation();
  const { state: pubsub = {} } = useContext(PubSubContext);
  const cardsChanged = pubsub['cards.database.has_changed'];
  const recordingsChanged = pubsub['recorder.recordings.has_changed'];

  const [data, setData] = useState({});
  const [recordings, setRecordings] = useState([]);
  const [error, setError] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const openRegisterCard = () => {
    navigate('register');
  };

  useEffect(() => {
    let isCurrent = true;

    const loadCardList = async () => {
      const [cards, recordingList] = await Promise.all([
        request('cardsList'),
        request('listRecordings'),
      ]);
      if (!isCurrent) return;

      setIsLoading(false);
      if (cards.result) {
        setData(cards.result);
        setError(null);
      }
      if (cards.error) setError(cards.error);
      setRecordings(recordingList.result || []);
    };

    loadCardList();
    return () => {
      isCurrent = false;
    };
  }, [cardsChanged, recordingsChanged]);

  return (
    <Grid container id="cards" size={12}>
      <Header title={t('cards.overview.cards')} />
      <Grid
        container
        size={12}
        spacing={1}
        sx={{
          display: 'flex',
          justifyContent: 'center',
        }}
      >
        {isLoading
          ? <CircularProgress />
          : <CardsList cardsList={data} recordings={recordings} />
        }
        {error &&
          <Typography>{t('cards.overview.loading-error')}</Typography>
        }
      </Grid>
      <Fab
        aria-label={t('cards.overview.register-card')}
        color="primary"
        onClick={openRegisterCard}
        sx={{
          position: 'fixed',
          bottom: '76px',
          right: theme.spacing(2),
        }}
      >
        <AddIcon />
      </Fab>
    </Grid>
  );
};

export default CardsOverview;
```

- [ ] **Step 4: Show recording cards in the list**

```jsx file=src/webapp/src/components/Cards/list.jsx
import { forwardRef, memo } from 'react';
import { Link } from 'react-router-dom';
import { isNil, reject } from 'ramda';
import { useTranslation } from 'react-i18next';

import {
  Avatar,
  List,
  ListItem,
  ListItemAvatar,
  ListItemButton,
  ListItemText,
  Typography
} from '@mui/material';

import BookmarkIcon from '@mui/icons-material/Bookmark';
import MicIcon from '@mui/icons-material/Mic';

import {
  recordingFolderOfCard,
  recordingLabel,
  recordingsByFolder,
} from '../Recordings/utils';

const CardsList = ({ cardsList, recordings = [] }) => {
  const { t, i18n } = useTranslation();
  const byFolder = recordingsByFolder(recordings);

  const describe = (card) => {
    const folder = recordingFolderOfCard(card);
    if (folder !== undefined) {
      return recordingLabel(byFolder[folder], t, i18n?.language);
    }

    return card.from_alias
      ? reject(
          isNil,
          [card.from_alias, card.action.args]
        ).join(', ')
      : card.func;
  };

  const ListItemLink = (cardId) => {
    const card = cardsList[cardId];
    const EditCardLink = forwardRef((props, ref) => {
      return (
        <Link
          ref={ref}
          state={{ id: cardId, ...card }}
          to={`/cards/${cardId}/edit`}
          {...props}
        />
      );
    });
    EditCardLink.displayName = 'EditCardLink';

    const isRecording = recordingFolderOfCard(card) !== undefined;

    return (
      <ListItem disablePadding key={cardId}>
        <ListItemButton component={EditCardLink} nativeButton={false}>
          <ListItemAvatar>
            <Avatar>
              {isRecording ? <MicIcon /> : <BookmarkIcon />}
            </Avatar>
          </ListItemAvatar>
          <ListItemText
            primary={cardId}
            secondary={describe(card)}
          />
        </ListItemButton>
      </ListItem>
    );
  }

  return (
    cardsList && Object.keys(cardsList).length > 0
      ? <List sx={{ width: '100%' }}>
          {Object.keys(cardsList).map(ListItemLink)}
        </List>
      : <Typography>{t('cards.list.no-cards-registered')}</Typography>
  );
}

export default memo(CardsList);
```

- [ ] **Step 5: Add the recording and recorder card editors**

```jsx file=src/webapp/src/components/Cards/controls/actions/recordings/index.jsx
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  createSearchParams,
  useNavigate,
} from 'react-router-dom';

import {
  Button,
  Grid,
  Typography,
} from '@mui/material';

import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight';

import request from '../../../../../utils/request';
import { getArgsValues } from '../../../utils';
import {
  recordingLabel,
  recordingsByFolder,
} from '../../../../Recordings/utils';

const SelectRecording = ({
  actionData,
  cardId,
}) => {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [folder] = getArgsValues(actionData);
  const [recordings, setRecordings] = useState(null);

  useEffect(() => {
    let isCurrent = true;
    const loadRecordings = async () => {
      const { result } = await request('listRecordings');
      if (isCurrent) setRecordings(result || []);
    };

    loadRecordings();
    return () => {
      isCurrent = false;
    };
  }, []);

  const selectRecording = () => {
    const searchParams = createSearchParams({
      isSelecting: true,
      cardId,
    });

    navigate({
      pathname: '/recordings',
      search: `?${searchParams}`,
    });
  };

  const description = () => {
    if (!folder) return t('cards.controls.actions.recordings.no-recording-selected');
    if (recordings === null) return folder;
    return recordingLabel(recordingsByFolder(recordings)[folder], t, i18n?.language);
  };

  return (
    <Grid container>
      <Grid size={12}>
        <Typography sx={{ margin: '10px' }}>
          {description()}
        </Typography>
      </Grid>
      <Grid size={12} sx={{ display: 'flex', justifyContent: 'center' }}>
        <Button
          variant="outlined"
          onClick={selectRecording}
          endIcon={<KeyboardArrowRightIcon />}
        >
          {t('cards.controls.actions.recordings.button-label')}
        </Button>
      </Grid>
    </Grid>
  );
};

export default SelectRecording;
```

In `src/webapp/src/components/Cards/controls/controls-selector.jsx`, add the imports after `import SelectSynchronisation from './actions/synchronisation';`:

```jsx
import SelectRecording from './actions/recordings';
import CommandSelector from './command-selector';
```

and add after the `synchronisation` block, before the closing `</Grid>`:

```jsx
        {actionData.action === 'recordings' &&
          <SelectRecording
            actionData={actionData}
            cardId={cardId}
          />
        }

        {actionData.action === 'recorder' &&
          <CommandSelector
            actionData={actionData}
            handleActionDataChange={handleActionDataChange}
          />
        }
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd src/webapp && npx vitest run && npx eslint .`
Expected: all tests PASS, no lint errors.

- [ ] **Step 7: Commit**

```bash
git add src/webapp/src/components/Cards
git commit -m "feat(webapp): Show recording cards on the Cards page

Recording cards get a microphone icon and show the date and length of
their recording, or that it is missing. The list refreshes when cards
or recordings change. Parents can create recording, Record and Eraser
cards in the card editor."
```

---

### Task 13: Recordings section

**Files:**

- Create: `src/webapp/src/components/Recordings/index.jsx`
- Create: `src/webapp/src/components/Recordings/overview.jsx`
- Create: `src/webapp/src/components/Recordings/list.jsx`
- Create: `src/webapp/src/components/Recordings/status.jsx`
- Create: `src/webapp/src/components/Recordings/selection-header.jsx`
- Create: `src/webapp/src/components/Recordings/dialogs/confirm.jsx`
- Modify: `src/webapp/src/router.jsx`
- Modify: `src/webapp/src/components/Navigation/index.jsx`
- Test: `src/webapp/src/components/Recordings/list.test.jsx`
- Test: `src/webapp/src/components/Recordings/status.test.jsx`
- Test: `src/webapp/src/components/Recordings/overview.test.jsx`

- [ ] **Step 1: Write the failing tests**

```jsx file=src/webapp/src/components/Recordings/list.test.jsx
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';

import RecordingsList from './list';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
    i18n: { language: 'en-US' },
  }),
}));

const DAY_MS = 24 * 3600 * 1000;
const RECORDINGS = [
  {
    id: 'b', folder: 'Recordings/b', created: '2026-12-21T16:00:00', duration_sec: 12,
    card_ids: ['111', '222'], status: 'assigned', trashed_at: null, purge_at: null,
  },
  {
    id: 'a', folder: 'Recordings/a', created: '2026-12-21T15:00:00', duration_sec: 3,
    card_ids: [], status: 'unassigned', trashed_at: null, purge_at: null,
  },
  {
    id: 't', folder: null, created: '2026-12-20T10:00:00', duration_sec: 7, card_ids: [], status: 'trash',
    trashed_at: '2026-12-20T11:00:00', purge_at: new Date(Date.now() + 5 * DAY_MS - 1000).toISOString(),
  },
];

const handlers = {
  onAssign: vi.fn(),
  onDelete: vi.fn(),
  onPlay: vi.fn(),
  onPurge: vi.fn(),
  onRestore: vi.fn(),
};

beforeEach(() => {
  Object.values(handlers).forEach(handler => handler.mockReset());
});

test('every recording shows its length and status', () => {
  render(<RecordingsList recordings={RECORDINGS} {...handlers} />);

  expect(screen.getByText('recordings.status.assigned {"cards":"111, 222"}')).toBeInTheDocument();
  expect(screen.getByText('recordings.status.unassigned')).toBeInTheDocument();
  expect(screen.getByText('recordings.status.trash {"count":5}')).toBeInTheDocument();
  expect(screen.getByText(/· 0:12$/)).toBeInTheDocument();
});

test('row actions report their recording', async () => {
  const user = userEvent.setup();
  render(<RecordingsList recordings={RECORDINGS} {...handlers} />);
  const [assigned, , trashed] = screen.getAllByRole('listitem');

  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.play' }));
  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.assign' }));
  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.delete' }));
  await user.click(within(trashed).getByRole('button', { name: 'recordings.list.restore' }));
  await user.click(within(trashed).getByRole('button', { name: 'recordings.list.purge' }));

  expect(handlers.onPlay).toHaveBeenCalledWith(RECORDINGS[0]);
  expect(handlers.onAssign).toHaveBeenCalledWith(RECORDINGS[0]);
  expect(handlers.onDelete).toHaveBeenCalledWith(RECORDINGS[0]);
  expect(handlers.onRestore).toHaveBeenCalledWith(RECORDINGS[2]);
  expect(handlers.onPurge).toHaveBeenCalledWith(RECORDINGS[2]);
  expect(within(trashed).queryByRole('button', { name: 'recordings.list.play' })).toBeNull();
});

test('selection mode offers no delete', () => {
  render(<RecordingsList recordings={RECORDINGS.slice(0, 1)} isSelecting {...handlers} />);

  expect(screen.getByRole('button', { name: 'recordings.list.assign' })).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'recordings.list.delete' })).toBeNull();
});

test('an empty list explains how to record', () => {
  render(<RecordingsList recordings={[]} {...handlers} />);

  expect(screen.getByText('recordings.list.empty')).toBeInTheDocument();
});
```

```jsx file=src/webapp/src/components/Recordings/status.test.jsx
import { render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';

import RecorderStatus from './status';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
  }),
}));

test('nothing is shown while the recorder is idle or unknown', () => {
  const { container, rerender } = render(<RecorderStatus state={{ state: 'idle' }} />);
  expect(container).toBeEmptyDOMElement();

  rerender(<RecorderStatus state={undefined} />);
  expect(container).toBeEmptyDOMElement();
});

test('a recording shows its elapsed and maximum time', () => {
  render(<RecorderStatus state={{ state: 'recording', elapsed_sec: 65, max_duration_sec: 300 }} />);

  expect(screen.getByText('recordings.status-line.recording {"elapsed":"1:05","max":"5:00"}'))
    .toBeInTheDocument();
});

test('other active states are described', () => {
  render(<RecorderStatus state={{ state: 'erase_confirm', elapsed_sec: 0, max_duration_sec: 300 }} />);

  expect(screen.getByText(/^recordings\.status-line\.erase_confirm/)).toBeInTheDocument();
});
```

```jsx file=src/webapp/src/components/Recordings/overview.test.jsx
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  MemoryRouter,
  Route,
  Routes,
  useLocation,
} from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';

import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import RecordingsOverview from './overview';

vi.mock('../../utils/request', () => ({
  default: vi.fn(),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
    i18n: { language: 'en-US' },
  }),
}));

const RECORDINGS = [
  {
    id: 'b', folder: 'Recordings/b', created: '2026-12-21T16:00:00', duration_sec: 12,
    card_ids: ['111'], status: 'assigned', trashed_at: null, purge_at: null,
  },
  {
    id: 't', folder: null, created: '2026-12-20T10:00:00', duration_sec: 7, card_ids: [], status: 'trash',
    trashed_at: '2026-12-20T11:00:00', purge_at: null,
  },
];

const RegisterProbe = () => {
  const { state } = useLocation();
  return <pre data-testid="register-state">{JSON.stringify(state)}</pre>;
};

const page = (url, state = {}) => (
  <PubSubContext.Provider value={{ state, setState: vi.fn() }}>
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/recordings" element={<RecordingsOverview />} />
        <Route path="/cards/register" element={<RegisterProbe />} />
      </Routes>
    </MemoryRouter>
  </PubSubContext.Provider>
);

const calls = command => request.mock.calls.filter(([name]) => name === command);

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async command => (
    command === 'listRecordings' ? { result: RECORDINGS } : { result: null }
  ));
});

test('deleting asks for confirmation and names the freed cards', async () => {
  const user = userEvent.setup();
  render(page('/recordings'));
  const [assigned] = await screen.findAllByRole('listitem');

  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.delete' }));
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByText('recordings.dialogs.delete.description-cards {"cards":"111"}'))
    .toBeInTheDocument();
  await user.click(within(dialog).getByRole('button', { name: 'general.buttons.delete' }));

  await waitFor(() => expect(request).toHaveBeenCalledWith('deleteRecording', { recording_id: 'b' }));
  await waitFor(() => expect(calls('listRecordings')).toHaveLength(2));
});

test('trash rows restore and purge', async () => {
  const user = userEvent.setup();
  render(page('/recordings'));
  const [, trashed] = await screen.findAllByRole('listitem');

  await user.click(within(trashed).getByRole('button', { name: 'recordings.list.restore' }));
  await waitFor(() => expect(request).toHaveBeenCalledWith('restoreRecording', { recording_id: 't' }));

  await user.click(within(trashed).getByRole('button', { name: 'recordings.list.purge' }));
  const dialog = await screen.findByRole('dialog');
  expect(within(dialog).getByText('recordings.dialogs.purge.description')).toBeInTheDocument();
  await user.click(within(dialog).getByRole('button', { name: 'general.buttons.delete' }));
  await waitFor(() => expect(request).toHaveBeenCalledWith('purgeRecording', { recording_id: 't' }));
});

test('play sends the recording folder', async () => {
  const user = userEvent.setup();
  render(page('/recordings'));
  const [assigned] = await screen.findAllByRole('listitem');

  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.play' }));

  expect(request).toHaveBeenCalledWith('play_recording', { folder: 'Recordings/b' });
});

test('assigning opens the card registration with the recording', async () => {
  const user = userEvent.setup();
  render(page('/recordings'));
  const [assigned] = await screen.findAllByRole('listitem');

  await user.click(within(assigned).getByRole('button', { name: 'recordings.list.assign' }));

  expect(JSON.parse(screen.getByTestId('register-state').textContent)).toEqual({
    registerCard: {
      actionData: {
        action: 'recordings',
        command: { name: 'play_recording', args: { folder: 'Recordings/b' } },
      },
    },
  });
});

test('selection mode lists active recordings and keeps the card', async () => {
  const user = userEvent.setup();
  render(page('/recordings?isSelecting=true&cardId=123'));

  expect(await screen.findByText('recordings.selection-header.title')).toBeInTheDocument();
  const rows = await screen.findAllByRole('listitem');
  expect(rows).toHaveLength(1);

  await user.click(within(rows[0]).getByRole('button', { name: 'recordings.list.assign' }));

  expect(JSON.parse(screen.getByTestId('register-state').textContent).registerCard.cardId).toBe('123');
});

test('the list reloads when the recordings change', async () => {
  const { rerender } = render(page('/recordings'));
  await screen.findAllByRole('listitem');

  rerender(page('/recordings', { 'recorder.recordings.has_changed': 1800000000 }));

  await waitFor(() => expect(calls('listRecordings')).toHaveLength(2));
});

test('the recorder state is shown', async () => {
  render(page('/recordings', { 'recorder.state': { state: 'armed', elapsed_sec: 0, max_duration_sec: 300 } }));

  expect(await screen.findByText(/^recordings\.status-line\.armed/)).toBeInTheDocument();
});
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `cd src/webapp && npx vitest run src/components/Recordings`
Expected: FAIL, `Failed to resolve import "./list"` (and `./status`, `./overview`).

- [ ] **Step 3: Implement the components**

```jsx file=src/webapp/src/components/Recordings/status.jsx
import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import MicIcon from '@mui/icons-material/Mic';

import { formatDuration } from './utils';

const RecorderStatus = ({ state }) => {
  const { t } = useTranslation();

  if (!state?.state || state.state === 'idle') return null;

  return (
    <Alert
      icon={<MicIcon />}
      severity={state.state === 'recording' ? 'warning' : 'info'}
      sx={{ width: '100%', marginBottom: '10px' }}
    >
      {t(`recordings.status-line.${state.state}`, {
        elapsed: formatDuration(state.elapsed_sec),
        max: formatDuration(state.max_duration_sec),
      })}
    </Alert>
  );
};

export default RecorderStatus;
```

```jsx file=src/webapp/src/components/Recordings/list.jsx
import { useTranslation } from 'react-i18next';

import {
  Avatar,
  Box,
  IconButton,
  List,
  ListItem,
  ListItemAvatar,
  ListItemText,
  Typography,
} from '@mui/material';

import AddCardIcon from '@mui/icons-material/AddCard';
import DeleteForeverIcon from '@mui/icons-material/DeleteForever';
import DeleteIcon from '@mui/icons-material/Delete';
import MicIcon from '@mui/icons-material/Mic';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RestoreFromTrashIcon from '@mui/icons-material/RestoreFromTrash';

import {
  formatCreated,
  formatDuration,
  recordingStatus,
} from './utils';

const Action = ({ label, icon: Icon, onClick }) => (
  <IconButton aria-label={label} title={label} onClick={onClick}>
    <Icon />
  </IconButton>
);

const RecordingsList = ({
  recordings,
  isSelecting = false,
  onAssign,
  onDelete,
  onPlay,
  onPurge,
  onRestore,
}) => {
  const { t, i18n } = useTranslation();

  if (!recordings.length) {
    return <Typography>{t('recordings.list.empty')}</Typography>;
  }

  return (
    <List sx={{ width: '100%' }}>
      {recordings.map(recording => (
        <ListItem disablePadding key={recording.id} sx={{ flexWrap: 'wrap' }}>
          <ListItemAvatar>
            <Avatar>
              <MicIcon />
            </Avatar>
          </ListItemAvatar>
          <ListItemText
            primary={`${formatCreated(recording.created, i18n?.language)} · ${formatDuration(recording.duration_sec)}`}
            secondary={recordingStatus(recording, t)}
          />
          <Box sx={{ display: 'flex' }}>
            {recording.status === 'trash'
              ? <>
                  <Action
                    label={t('recordings.list.restore')}
                    icon={RestoreFromTrashIcon}
                    onClick={() => onRestore(recording)}
                  />
                  <Action
                    label={t('recordings.list.purge')}
                    icon={DeleteForeverIcon}
                    onClick={() => onPurge(recording)}
                  />
                </>
              : <>
                  <Action
                    label={t('recordings.list.play')}
                    icon={PlayArrowIcon}
                    onClick={() => onPlay(recording)}
                  />
                  <Action
                    label={t('recordings.list.assign')}
                    icon={AddCardIcon}
                    onClick={() => onAssign(recording)}
                  />
                  {!isSelecting &&
                    <Action
                      label={t('recordings.list.delete')}
                      icon={DeleteIcon}
                      onClick={() => onDelete(recording)}
                    />
                  }
                </>
            }
          </Box>
        </ListItem>
      ))}
    </List>
  );
};

export default RecordingsList;
```

```jsx file=src/webapp/src/components/Recordings/dialogs/confirm.jsx
import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogContentText from '@mui/material/DialogContentText';
import DialogTitle from '@mui/material/DialogTitle';

// pending: { kind: 'delete' | 'purge', recording } or null
const RecordingConfirmDialog = ({ pending, onClose, onConfirm }) => {
  const { t } = useTranslation();
  const kind = pending?.kind;
  const cardIds = pending?.recording?.card_ids || [];

  const description = () => {
    if (!kind) return '';
    if (kind === 'delete' && cardIds.length > 0) {
      return t('recordings.dialogs.delete.description-cards', { cards: cardIds.join(', ') });
    }
    return t(`recordings.dialogs.${kind}.description`);
  };

  return (
    <Dialog
      open={Boolean(pending)}
      onClose={onClose}
      aria-labelledby="recording-dialog-title"
      aria-describedby="recording-dialog-description"
    >
      <DialogTitle id="recording-dialog-title">
        {kind && t(`recordings.dialogs.${kind}.title`)}
      </DialogTitle>
      <DialogContent>
        <DialogContentText id="recording-dialog-description">
          {description()}
        </DialogContentText>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} color="primary" autoFocus>
          {t('general.buttons.cancel')}
        </Button>
        <Button onClick={onConfirm} color="secondary">
          {t('general.buttons.delete')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default RecordingConfirmDialog;
```

```jsx file=src/webapp/src/components/Recordings/selection-header.jsx
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';

import {
  Button,
  Grid,
  Typography,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';

const SelectionHeader = ({ cardId }) => {
  const { t } = useTranslation();
  const theme = useTheme();
  const navigate = useNavigate();

  const cancel = () => {
    navigate('/cards/register', {
      state: { registerCard: { actionData: {}, cardId } },
    });
  };

  return (
    <Grid container size={12} sx={{
      backgroundColor: theme.palette.primary.main,
      padding: '10px',
      position: 'sticky',
      top: '0',
      zIndex: '1000',
    }}>
      <Grid
        size={12}
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Typography>
          {t('recordings.selection-header.title')}
        </Typography>
        <Button
          color="secondary"
          onClick={cancel}
          size="small"
          variant="contained"
        >
          {t('general.buttons.cancel')}
        </Button>
      </Grid>
    </Grid>
  );
};

export default SelectionHeader;
```

```jsx file=src/webapp/src/components/Recordings/overview.jsx
import { useContext, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import CircularProgress from '@mui/material/CircularProgress';
import Grid from '@mui/material/Grid';
import Typography from '@mui/material/Typography';

import Header from '../Header';
import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import { buildActionData } from '../Cards/utils';
import RecordingConfirmDialog from './dialogs/confirm';
import RecordingsList from './list';
import RecorderStatus from './status';
import SelectionHeader from './selection-header';

const CONFIRMED_COMMANDS = {
  delete: 'deleteRecording',
  purge: 'purgeRecording',
};

const RecordingsOverview = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const isSelecting = searchParams.get('isSelecting') === 'true';
  const cardId = searchParams.get('cardId') || undefined;
  const { state: pubsub = {} } = useContext(PubSubContext);
  const recordingsChanged = pubsub['recorder.recordings.has_changed'];

  const [recordings, setRecordings] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadingError, setLoadingError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [pending, setPending] = useState(null);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    const loadRecordings = async () => {
      const { result, error } = await request('listRecordings');
      if (!isCurrent) return;

      setIsLoading(false);
      if (result) {
        setRecordings(result);
        setLoadingError(null);
      }
      if (error) setLoadingError(error);
    };

    loadRecordings();
    return () => {
      isCurrent = false;
    };
  }, [recordingsChanged, reloads]);

  const run = async (command, kwargs, { reload = true } = {}) => {
    const { error } = await request(command, kwargs);
    setActionError(error || null);
    if (reload) setReloads(count => count + 1);
  };

  const assign = (recording) => {
    const actionData = buildActionData('recordings', 'play_recording', { folder: recording.folder });
    navigate('/cards/register', { state: { registerCard: { actionData, cardId } } });
  };

  const confirm = async () => {
    const { kind, recording } = pending;
    setPending(null);
    await run(CONFIRMED_COMMANDS[kind], { recording_id: recording.id });
  };

  const visible = isSelecting
    ? recordings.filter(({ status }) => status !== 'trash')
    : recordings;

  return (
    <>
      {isSelecting && <SelectionHeader cardId={cardId} />}
      <Grid container id="recordings" size={12} sx={{ padding: '10px' }}>
        <Header title={t('recordings.overview.title')} />
        <RecorderStatus state={pubsub['recorder.state']} />
        <Grid
          container
          size={12}
          sx={{
            display: 'flex',
            justifyContent: 'center',
          }}
        >
          {isLoading
            ? <CircularProgress />
            : <RecordingsList
                recordings={visible}
                isSelecting={isSelecting}
                onAssign={assign}
                onDelete={recording => setPending({ kind: 'delete', recording })}
                onPlay={recording => run('play_recording', { folder: recording.folder }, { reload: false })}
                onPurge={recording => setPending({ kind: 'purge', recording })}
                onRestore={recording => run('restoreRecording', { recording_id: recording.id })}
              />
          }
          {loadingError &&
            <Typography>{t('recordings.overview.loading-error')}</Typography>
          }
          {actionError &&
            <Typography>{t('recordings.overview.action-error')}</Typography>
          }
        </Grid>
      </Grid>
      <RecordingConfirmDialog
        pending={pending}
        onClose={() => setPending(null)}
        onConfirm={confirm}
      />
    </>
  );
};

export default RecordingsOverview;
```

```jsx file=src/webapp/src/components/Recordings/index.jsx
import {
  Route,
  Routes,
} from 'react-router-dom';

import RecordingsOverview from './overview';

const Recordings = () => (
  <Routes>
    <Route
      index
      element={<RecordingsOverview />}
    />
  </Routes>
);

export default Recordings;
```

- [ ] **Step 4: Add the route and the navigation item**

In `src/webapp/src/router.jsx`, add after `const Player = lazy(...)`:

```jsx
const Recordings = lazy(() => import('./components/Recordings'));
```

and add after the `cards/*` route:

```jsx
          <Route
            path="recordings/*"
            element={<Recordings/>}
          />
```

In `src/webapp/src/components/Navigation/index.jsx`, add the import after `import MusicNoteIcon ...`:

```jsx
import MicIcon from '@mui/icons-material/Mic';
```

and add to `navigationItems` after the cards item:

```jsx
  {
    icon: MicIcon,
    labelKey: 'navigation.recordings',
    matchPattern: { path: '/recordings/*' },
    to: '/recordings',
  },
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `cd src/webapp && npx vitest run && npx eslint .`
Expected: all tests PASS, no lint errors.

- [ ] **Step 6: Commit**

```bash
git add src/webapp/src/components/Recordings src/webapp/src/router.jsx src/webapp/src/components/Navigation/index.jsx
git commit -m "feat(webapp): Add the Recordings section

Parents see every recording with its length and card, play it, assign
it to a card, move it to the trash, restore it or delete it for good.
A status line follows the recorder, and the card editor can pick a
recording from here."
```

---

### Task 14: Translations

**Files:**

- Modify: `src/webapp/public/locales/en/translation.json`
- Modify: `src/webapp/public/locales/de/translation.json`

- [ ] **Step 1: Add the strings**

Run this script from the repository root:

```python file=/tmp/kid-recordings-translations.py
"""Add the recorder strings to the Web App translations"""
import json
from pathlib import Path

LOCALES = Path('src/webapp/public/locales')

STRINGS = {
    'en': {
        'navigation': {'recordings': 'Recordings'},
        'cards': {
            'list': {
                'recording': 'Recording · {{created}} · {{duration}}',
                'recording-missing': 'Recording missing',
            },
            'controls': {
                'select-command-aliases': {'actions': {'recordings': 'Play recording', 'recorder': 'Recorder'}},
                'command-selector': {'commands': {'recorder_start': 'Record card', 'recorder_erase': 'Eraser card'}},
                'actions': {'recordings': {
                    'button-label': 'Choose recording',
                    'no-recording-selected': 'No recording selected',
                }},
            },
        },
        'recordings': {
            'overview': {
                'title': 'Recordings',
                'loading-error': 'An error occurred while loading recordings.',
                'action-error': 'The action failed.',
            },
            'list': {
                'empty': 'No recordings yet. Tap the Record card and then a free card to start recording.',
                'play': 'Play',
                'assign': 'Assign to card',
                'delete': 'Delete',
                'restore': 'Restore',
                'purge': 'Delete permanently',
            },
            'status': {
                'assigned': 'On card {{cards}}',
                'unassigned': 'Unassigned',
                'trash_one': 'In trash, deleted in {{count}} day',
                'trash_other': 'In trash, deleted in {{count}} days',
                'trash-kept': 'In trash',
            },
            'status-line': {
                'armed': 'Tap a free card to start recording',
                'recording': 'Recording {{elapsed}} / {{max}}',
                'paused': 'Recording paused at {{elapsed}}',
                'saving': 'Saving the recording …',
                'erase_armed': 'Tap a recording card to erase it',
                'erase_confirm': 'Tap the card again to erase it',
            },
            'selection-header': {'title': 'Choose a recording'},
            'dialogs': {
                'delete': {
                    'title': 'Delete recording?',
                    'description': 'The recording moves to the trash.',
                    'description-cards': 'The recording moves to the trash and these cards become free: {{cards}}',
                },
                'purge': {
                    'title': 'Delete permanently?',
                    'description': 'The recording is deleted and cannot be restored.',
                },
            },
        },
    },
    'de': {
        'navigation': {'recordings': 'Aufnahmen'},
        'cards': {
            'list': {
                'recording': 'Aufnahme · {{created}} · {{duration}}',
                'recording-missing': 'Aufnahme fehlt',
            },
            'controls': {
                'select-command-aliases': {'actions': {'recordings': 'Aufnahme abspielen', 'recorder': 'Rekorder'}},
                'command-selector': {'commands': {'recorder_start': 'Aufnahmekarte', 'recorder_erase': 'Löschkarte'}},
                'actions': {'recordings': {
                    'button-label': 'Aufnahme auswählen',
                    'no-recording-selected': 'Keine Aufnahme ausgewählt',
                }},
            },
        },
        'recordings': {
            'overview': {
                'title': 'Aufnahmen',
                'loading-error': 'Beim Laden der Aufnahmen ist ein Fehler aufgetreten.',
                'action-error': 'Die Aktion ist fehlgeschlagen.',
            },
            'list': {
                'empty': 'Noch keine Aufnahmen. Halte die Aufnahmekarte und dann eine freie Karte an die Box.',
                'play': 'Abspielen',
                'assign': 'Karte zuweisen',
                'delete': 'Löschen',
                'restore': 'Wiederherstellen',
                'purge': 'Endgültig löschen',
            },
            'status': {
                'assigned': 'Auf Karte {{cards}}',
                'unassigned': 'Keiner Karte zugewiesen',
                'trash_one': 'Im Papierkorb, wird in {{count}} Tag gelöscht',
                'trash_other': 'Im Papierkorb, wird in {{count}} Tagen gelöscht',
                'trash-kept': 'Im Papierkorb',
            },
            'status-line': {
                'armed': 'Halte eine freie Karte an die Box, um die Aufnahme zu starten',
                'recording': 'Aufnahme läuft {{elapsed}} / {{max}}',
                'paused': 'Aufnahme pausiert bei {{elapsed}}',
                'saving': 'Aufnahme wird gespeichert …',
                'erase_armed': 'Halte eine Aufnahmekarte an die Box, um sie zu löschen',
                'erase_confirm': 'Halte die Karte noch einmal an die Box, um sie zu löschen',
            },
            'selection-header': {'title': 'Wähle eine Aufnahme'},
            'dialogs': {
                'delete': {
                    'title': 'Aufnahme löschen?',
                    'description': 'Die Aufnahme wird in den Papierkorb verschoben.',
                    'description-cards': 'Die Aufnahme wird in den Papierkorb verschoben und diese Karten werden frei: {{cards}}',
                },
                'purge': {
                    'title': 'Endgültig löschen?',
                    'description': 'Die Aufnahme wird gelöscht und kann nicht wiederhergestellt werden.',
                },
            },
        },
    },
}


def merge(target, source, path=''):
    for key, value in source.items():
        if isinstance(value, dict):
            merge(target.setdefault(key, {}), value, f'{path}{key}.')
        elif key in target and target[key] != value:
            raise SystemExit(f'Refusing to overwrite {path}{key}')
        else:
            target[key] = value


for language, strings in STRINGS.items():
    path = LOCALES / language / 'translation.json'
    data = json.loads(path.read_text(encoding='utf-8'))
    merge(data, strings)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
```

Run: `python3 /tmp/kid-recordings-translations.py && git diff --stat src/webapp/public/locales`
Expected: both files change, with only additions (`git diff` shows no removed lines apart from re-flowed closing braces).

- [ ] **Step 2: Check that every key used by the new code exists in both languages**

Run:

```bash
python3 - <<'EOF'
import json
for lang in ('en', 'de'):
    data = json.load(open(f'src/webapp/public/locales/{lang}/translation.json'))
    def get(path):
        node = data
        for part in path.split('.'):
            node = node[part]
        return node
    for key in ['navigation.recordings', 'cards.list.recording', 'cards.list.recording-missing',
                'cards.controls.select-command-aliases.actions.recordings',
                'cards.controls.select-command-aliases.actions.recorder',
                'cards.controls.command-selector.commands.recorder_start',
                'cards.controls.command-selector.commands.recorder_erase',
                'cards.controls.actions.recordings.button-label',
                'cards.controls.actions.recordings.no-recording-selected',
                'recordings.overview.title', 'recordings.overview.loading-error', 'recordings.overview.action-error',
                'recordings.list.empty', 'recordings.list.play', 'recordings.list.assign', 'recordings.list.delete',
                'recordings.list.restore', 'recordings.list.purge', 'recordings.status.assigned',
                'recordings.status.unassigned', 'recordings.status.trash_one', 'recordings.status.trash_other',
                'recordings.status.trash-kept', 'recordings.selection-header.title',
                'recordings.dialogs.delete.title', 'recordings.dialogs.delete.description',
                'recordings.dialogs.delete.description-cards', 'recordings.dialogs.purge.title',
                'recordings.dialogs.purge.description'] + [
                f'recordings.status-line.{state}' for state in
                ('armed', 'recording', 'paused', 'saving', 'erase_armed', 'erase_confirm')]:
        get(key)
print('ok')
EOF
```

Expected: `ok`.

- [ ] **Step 3: Run the Web App checks**

Run: `cd src/webapp && npx vitest run && npx eslint .`
Expected: all tests PASS, no lint errors.

- [ ] **Step 4: Commit**

```bash
git add src/webapp/public/locales
git commit -m "feat(webapp): Translate the recorder strings

English and German texts for the Recordings section, recording cards
and the recorder card actions."
```

---

### Task 15: Documentation

**Files:**

- Create: `documentation/builders/recordings.md`
- Modify: `documentation/builders/README.md`
- Modify: `documentation/builders/card-database.md`
- Modify: `docs/superpowers/specs/2026-12-21-kid-recordings-design.md`

- [ ] **Step 1: Write the builder guide**

````markdown file=documentation/builders/recordings.md
# Kid Recordings

Kids record their own stories, songs and messages on the Phoniebox and play them back with a card. No display is needed: everything happens with RFID cards, and the box answers with short sounds.

* One card holds one recording. Any card that is not registered yet can take a recording.
* A **Record card** starts, pauses and resumes recordings.
* An **Eraser card** deletes a recording. Deleted recordings go to a trash first, so a parent can restore them.
* Parents manage all recordings in the Web App under **Recordings**.

## Hardware

You need a microphone. The simplest option is a USB microphone or a USB sound card with a microphone input.

Check that the microphone is found:

```bash
arecord -l
```

The list must show at least one card. By default the recorder uses the ALSA device `default`, which routes through PipeWire. If recordings stay silent, select the microphone directly, e.g. `plughw:1,0` for card 1, device 0 (see [Configuration](#configuration)).

## Setting up the cards

Create a Record card and an Eraser card once. In the Web App:

1. Open **Cards** and register a new card.
2. Choose the action **Recorder** and the command **Record card**. Save.
3. Register another card with the action **Recorder** and the command **Eraser card**. Save.

You can also add them to the card database directly:

```yaml
'1001':
    alias: recorder_start
'1002':
    alias: recorder_erase
```

Mark the two cards so the kids can tell them apart, e.g. with a red dot for recording and an eraser sticker.

## How kids use it

### Record

1. Tap the **Record card**. The box beeps and waits for a card.
2. Tap a **free card**. After the start sound, the box records.
3. Tap the **same card** again to stop. The box plays the "saved" sound.

From now on, tapping that card plays the recording.

While recording, tap the **Record card** to pause, and tap it again to resume. A paused recording is saved automatically after two minutes.

If the box plays the "full" sound, the card already holds a recording. Use another card or erase the recording first.

To cancel before recording starts, tap the Record card again or simply wait 15 seconds.

### Erase

1. Tap the **Eraser card**.
2. Tap the **recording card**. The box asks for confirmation with a sound.
3. Tap the **same card** again. The recording moves to the trash and the card is free again.

### Other cards and buttons

While the recorder waits for a card or records, other registered cards (music, volume, ...) are refused with a short "nope" sound. With `other_cards: interrupt`, they work instead: an active recording is saved first.

Buttons, the Web App and timers always work. Any playback command (play, pause, next, ...) cancels a waiting recorder and saves an active recording.

## Managing recordings in the Web App

**Recordings** in the bottom navigation lists all recordings with date, length and status:

* **On card ...**: the cards that play the recording
* **Unassigned**: no card plays it
* **In trash**: deleted, and removed for good after the retention period

For each recording you can:

* **Play** it on the box
* **Assign to card**: opens the card registration. Swipe the card and save.
* **Delete**: moves it to the trash and frees its cards
* **Restore** it from the trash (unassigned)
* **Delete permanently** from the trash

On the **Cards** page, recording cards have a microphone icon and show the date and length of their recording. To use a recording card for something else, edit the card and choose another action, or delete the card: the recording stays and is listed as unassigned.

## Files and the trash

* Recordings are WAV files in the music library: `<music library>/Recordings/<date_time>/recording.wav`. They also show up in the Library.
* The trash is `shared/recordings/trash`. It is not part of the music library. You can reach it over the [network share](./samba.md).
* A recording in progress is written to `shared/recordings/work`. After a power loss, it is saved on the next start.

If you delete a recording folder through the Library, its cards become free again.

## Configuration

The recorder is configured in the `recorder` section of `shared/settings/jukebox.yaml`. See [Configuring Phoniebox](./configuration.md).

| Setting | Default | Meaning |
| --- | --- | --- |
| `enable` | `true` | Load the recorder |
| `device` | `default` | ALSA capture device for `arecord` |
| `sample_rate` | `22050` | Sample rate in Hz (mono, 16 bit) |
| `library_folder` | `Recordings` | Folder in the music library for recordings |
| `work_dir` | `../../shared/recordings/work` | Recordings in progress |
| `trash_dir` | `../../shared/recordings/trash` | Deleted recordings |
| `trash_retention_days` | `30` | Days until the trash is emptied. `0` keeps deleted recordings forever |
| `max_duration_sec` | `300` | Maximum length of a recording; paused time does not count |
| `min_duration_sec` | `1` | Shorter recordings are discarded |
| `min_stop_after_sec` | `2` | Tapping the recording card again within this time after the start is ignored |
| `arm_timeout_sec` | `15` | Time to tap a card after the Record or Eraser card |
| `pause_timeout_sec` | `120` | A paused recording is saved after this time |
| `erase_confirm_timeout_sec` | `10` | Time to confirm an erase |
| `min_free_space_mb` | `50` | Recording does not start with less free space |
| `other_cards` | `block` | `block` or `interrupt`, see [Other cards and buttons](#other-cards-and-buttons) |
| `speech` | `false` | Speak the `speech_texts` after each sound (uses espeak) |
| `sounds` | | WAV file per event |
| `speech_texts` | | Text per event |

The feedback events are: `armed`, `start`, `paused`, `resumed`, `saved`, `cancelled`, `nope`, `card_full`, `erase_armed`, `erase_confirm`, `erased` and `error`. You can replace any sound with your own WAV file. The default sounds are generated by `tools/generate_recorder_sounds.py`.

The box plays the `error` sound when no microphone is found, the disk is almost full, or recording fails. Details are in the log.

## RPC commands

The `recorder` plugin provides `arm_record`, `arm_erase`, `cancel`, `play_recording(folder)`, `get_state`, `list_recordings`, `delete_recording(recording_id)`, `restore_recording(recording_id)` and `purge_recording(recording_id)`. It publishes `recorder.state` and `recorder.recordings.has_changed`. See [RPC Commands](./rpc-commands.md).
````

- [ ] **Step 2: Link the guide and document the card aliases**

In `documentation/builders/README.md`, add under `## Features`, after the Card Database entries:

```markdown
* [Kid Recordings](./recordings.md)
```

Append to `documentation/builders/card-database.md`, before `## Full RPC action specification`:

````markdown
## Recorder cards

The [kid recorder](./recordings.md) uses three aliases:

``` yaml
'1001':
    # Record card: arm the recorder, then tap a free card to record onto it
    alias: recorder_start
'1002':
    # Eraser card: tap a recording card, then tap it again to erase the recording
    alias: recorder_erase
'1003':
    # Written by the recorder when a recording is saved onto card '1003'
    alias: play_recording
    args: [Recordings/2026-12-21_153012]
```

A `play_recording` card whose recording folder no longer exists counts as free, so a new recording can be made onto it.

````

- [ ] **Step 3: Align the spec with the implementation**

In `docs/superpowers/specs/2026-12-21-kid-recordings-design.md`:

- Replace `` - `documentation/builders/card-database.md` and `rpc-commands.md`: new
  aliases. `` with `` - `documentation/builders/card-database.md`: new aliases. ``
  (`rpc-commands.md` has no alias list).
- In the RPC table, replace `` `{state, card_id, elapsed_sec, max_duration_sec}` `` with
  `` `{enabled, state, card_id, elapsed_sec, max_duration_sec}` ``.

- [ ] **Step 4: Lint the documentation**

Run: `./run_markdownlint.sh documentation/builders/recordings.md documentation/builders/card-database.md documentation/builders/README.md`
Expected: no errors. If `markdownlint-cli2` is not installed, run `npx --yes markdownlint-cli2 documentation/builders/recordings.md documentation/builders/card-database.md documentation/builders/README.md`.

- [ ] **Step 5: Commit**

```bash
git add documentation/builders docs/superpowers/specs/2026-12-21-kid-recordings-design.md
git commit -m "docs: Document kid recordings

A builder guide covers the microphone, Record and Eraser cards, the
kid flows, the Web App, the trash and the configuration. The card
database guide lists the recorder aliases."
```

---

### Task 16: Final verification

- [ ] **Step 1: Python tests and lint**

Run: `.venv/bin/python -m pytest -c pytest.ini -q --maxfail=1000`
Expected: everything passes except the three known `test/installation/test_soloist.py::test_verified_archive_installs_atomically` cases (macOS `sha256sum`).

Run: `.venv/bin/flake8 --config .flake8`
Expected: no output.

- [ ] **Step 2: Web App tests, lint and build**

Run: `cd src/webapp && npx vitest run && npx eslint . && npx vite build --outDir /tmp/kid-recordings-webapp-build`
Expected: all tests PASS, no lint errors, the build succeeds.

- [ ] **Step 3: Markdown**

Run: `./run_markdownlint.sh`
Expected: no errors in files touched by this branch.

- [ ] **Step 4: Review the branch**

Run: `git -P log --oneline upstream/future3/develop..HEAD && git -P diff --stat upstream/future3/develop..HEAD`
Expected: one commit per task, no unrelated files.
