# Kid Recordings: Design

Date: 2026-12-21
Status: Approved for planning
Base: `future3/develop` at `4733e24b`

## Summary

Kids can record their own audio onto blank RFID cards, play it back by
tapping the card, and erase it again, all without a display. One card holds
one recording. Parents manage all recordings from a new Recordings section
in the Web App and see recording cards on the existing Cards page.

## Goals

- Record, stop, pause/resume, play, and erase using cards only.
- Clear audio feedback for every step (sounds, optional speech).
- Never touch music cards or other registered cards by accident.
- Survive interruptions: other cards, buttons, Web App actions, timers,
  shutdown, and power loss.
- Parents can list, play, assign, unassign, delete, restore, and purge
  recordings in the Web App.

## Non-goals (v1)

- Hold-to-record on place-capable readers.
- Several takes per card or appending to an existing recording.
- Starting a recording from the Web App.
- Naming or renaming recordings.
- Selecting the capture device in `run_configure_audio.py`.
- Compressed formats (Opus/MP3).

## Kid-facing flows

Two command cards are set up by a parent (in `cards.yaml` or the Web App):

- **Record card** (alias `recorder_start`)
- **Eraser card** (alias `recorder_erase`)

Record: tap the Record card, tap a free card, speak, tap the same card again.
Pause/resume: tap the Record card while recording.
Play: tap the recording card.
Erase: tap the Eraser card, tap the recording card, tap it again to confirm.

## Card classification

For every tap, the recorder classifies the card from its database entry:

| Kind | Definition |
| --- | --- |
| `record` | Entry with alias `recorder_start` |
| `eraser` | Entry with alias `recorder_erase` |
| `recording` | Entry with alias `play_recording` whose folder exists in the library |
| `free` | No entry, or a `play_recording` entry whose folder no longer exists |
| `other` | Any other registered entry (music, volume, timers, ...) |

## States

`IDLE`, `ARMED`, `RECORDING`, `PAUSED`, `SAVING`, `ERASE_ARMED`,
`ERASE_CONFIRM`.

The recorder claims card taps in every state except `IDLE`. In `IDLE`, taps
follow the normal card database path, so the Record and Eraser cards reach
the recorder through their RPC aliases and recording cards play.

## Behaviour

"Sound X" means the feedback event X (see Feedback). The `other_cards` policy
is `block` (default) or `interrupt`.

### Arming

| State | Input | Result |
| --- | --- | --- |
| `IDLE` | Record card | Pre-checks (see Error handling). Pause the player if it is playing. Enter `ARMED`, sound `armed`, start arm timer (`arm_timeout_sec`). |
| `IDLE` | Eraser card | Enter `ERASE_ARMED`, sound `erase_armed`, start arm timer. |
| `ARMED` | Arm timer expires | `IDLE`, sound `cancelled`. |
| `ARMED` | Record card | `IDLE`, sound `cancelled`. |
| `ARMED` | Eraser card | Switch to `ERASE_ARMED`, sound `erase_armed`. |
| `ARMED` | `free` card | Sound `start` (blocking WAV), then start capture. Enter `RECORDING`. |
| `ARMED` | `recording` card | Sound `card_full`, stay `ARMED`. |
| `ARMED` | `other` card | `block`: sound `nope`, stay `ARMED`, card action does not run. `interrupt`: `IDLE`, card action runs. |

### Recording

| State | Input | Result |
| --- | --- | --- |
| `RECORDING` | Same card, less than `min_stop_after_sec` after start | Ignored (guards against double reads). |
| `RECORDING` / `PAUSED` | Same card | Stop capture, enter `SAVING`, finalize, sound `saved`, `IDLE`. |
| `RECORDING` | Record card | Stop capture, enter `PAUSED`, sound `paused`, start pause timer (`pause_timeout_sec`). |
| `PAUSED` | Record card | Sound `resumed`, resume capture, enter `RECORDING`. |
| `PAUSED` | Pause timer expires | Finalize as if the same card had been tapped. |
| `RECORDING` | Recorded length reaches `max_duration_sec` | Finalize as if the same card had been tapped. |
| `RECORDING` / `PAUSED` | Another `free` card or the Eraser card | Sound `nope`, no change. |
| `RECORDING` / `PAUSED` | `recording` or `other` card | `block`: sound `nope`, no change, card action does not run. `interrupt`: stop capture, finalize silently in the background, then the card action runs. |
| `SAVING` | Any card | Claimed and ignored, no sound. |

Paused time does not count towards `max_duration_sec`. A recording shorter
than `min_duration_sec` is discarded with sound `cancelled`, and the card
stays free. If the box is recording while a `nope` sound plays, the sound
ends up in the recording. This is accepted.

### Erasing

| State | Input | Result |
| --- | --- | --- |
| `ERASE_ARMED` | Arm timer expires | `IDLE`, sound `cancelled`. |
| `ERASE_ARMED` | Eraser card | `IDLE`, sound `cancelled`. |
| `ERASE_ARMED` | Record card | Switch to `ARMED` (same as Record card in `IDLE`). |
| `ERASE_ARMED` | `recording` card | Enter `ERASE_CONFIRM`, sound `erase_confirm`, start confirm timer (`erase_confirm_timeout_sec`). |
| `ERASE_ARMED` | `free` card | Sound `nope`, stay `ERASE_ARMED`. |
| `ERASE_ARMED` | `other` card | `block`: sound `nope`, stay. `interrupt`: `IDLE`, card action runs. |
| `ERASE_CONFIRM` | Same card | Move the recording to trash, free every card that points to it, sound `erased`, `IDLE`. |
| `ERASE_CONFIRM` | Confirm timer expires | `IDLE`, sound `cancelled`. |
| `ERASE_CONFIRM` | Any other card | `IDLE`, sound `cancelled`. Consumed under `block`. Under `interrupt` an `other` card's action runs. |

### Playing

| State | Input | Result |
| --- | --- | --- |
| `IDLE` | `recording` card | `play_recording(folder)` calls `player.ctrl.play_card(folder)`. Resume and second-swipe work as for music. |
| `IDLE` | `play_recording` card with a missing folder | Sound `error`, logged. The entry is kept. |

### Non-card actions

Anything that starts or changes playback cancels the recorder session and
then runs as requested. This covers GPIO buttons, Bluetooth headset buttons,
the Web App, RPC clients, and timers such as stop-player.

| State | Result |
| --- | --- |
| `ARMED`, `ERASE_ARMED`, `ERASE_CONFIRM` | `IDLE`, no sound. |
| `RECORDING`, `PAUSED` | Stop capture synchronously, finalize silently in the background (discard if shorter than `min_duration_sec`). |
| `SAVING`, `IDLE` | No effect. |

Commands that count: `play`, `pause`, `toggle`, `stop`, `next`, `prev`,
`seek`, `rewind`, `replay`, `replay_if_stopped`, `resume`, `play_single`,
`play_card`, `play_folder`, `play_album`, `queue_load`, `select_backend`.

`pause` and `stop` count only while the player is playing, because they
change nothing otherwise. This keeps, for example, the card removal action
of a music card that was on the reader just before the Record card from
cancelling the recorder. `pause(0)` resumes playback and counts as `resume`.

Commands that do not count: status and read-only calls, `update`,
`update_wait`, `shuffle`, `repeat`, and all volume calls. Volume calls
are excluded because `jingle.play` changes the volume for feedback sounds.

The recorder pauses the player before it leaves `IDLE`, and card-triggered
recordings only play from `IDLE`, so its own player calls never cancel
itself. A Web App `play_recording` during a session follows the rule above
(save, then play). `play_recording` must not hold the recorder lock while it
calls the player, because the callback re-enters the recorder.

### Shutdown and power loss

- `atexit`: if `RECORDING` or `PAUSED`, stop capture and finalize without
  sound. Request a non-waiting MPD `update` for the folder. If a save is
  already running (the daemon stops the player before the plugins shut
  down, which starts a silent save), wait up to 10 s for it. The recorder is
  loaded after `player`, `cards`, and `rfid`, so its `atexit` runs first
  (`plugs.close_down` runs handlers in reverse load order). `arecord` runs
  in its own session, so signals to the jukebox do not end the capture.
- Startup: if the work directory holds an unfinished session, recover it
  (see Storage). It is assigned to its card if that card is still free,
  otherwise it becomes an unassigned recording.
- Idle shutdown counts the recorder as active in every state except `IDLE`.

## Architecture

### New plugin: `src/jukebox/components/recorder/`

Loaded as `recorder` in `modules.named`, after `player`, `cards`, `rfid`,
and `jingle`.

| File | Responsibility |
| --- | --- |
| `state.py` | Pure state machine. Inputs: classified card taps, timer expiry, capture exit, playback-command notifications. Outputs: a list of effects (start/stop capture, play sound, finalize, trash, run card action or not). No I/O, fully unit-testable. |
| `capture.py` | `Capture` class wrapping `arecord`. Start, stop (SIGINT and wait), and process-exit detection. |
| `storage.py` | Work directory, finalize (raw to WAV), recovery, move into the library, trash, restore, purge, listing with metadata. |
| `feedback.py` | Maps feedback events to `jingle.play` and, when enabled, `speaking_text.say`. |
| `__init__.py` | Plugin wiring: config, claimant and callback registration, timers, worker thread for finalize, RPC methods, publishing. |

The state machine runs under one lock. Effects that block (capture stop,
finalize, MPD rescan) run outside the lock or on a worker thread, so the
reader thread is never blocked for long.

### Reader change: card claim hook

`src/jukebox/components/rfid/reader/__init__.py` gets a module-level
`set_card_claimant(func | None)`. It is not exposed over RPC.

- Signature: `func(card_id: str, card_entry: Optional[dict]) -> bool`.
- One claimant at a time. Registration is thread-safe.
- Called for every tap that passes `same_id_delay`, after the `received`
  callbacks and the database lookup, and before the card action.
- If it returns `True`, the tap is consumed. `rfid.card_id` is still
  published, but neither the `isRegistered` nor the `isUnkown` callbacks run,
  the card action does not run, and the tap is not valid for the card removal
  action.
- If it returns `False` or raises, the reader continues unchanged. An
  exception is logged.

In `IDLE` the recorder returns `False` for every card.

### Player change: playback-command callbacks

- `src/jukebox/components/player/__init__.py` adds
  `playback_command_callbacks`, a `CallbackHandler` with signature
  `func(command: str)`, next to `play_card_callbacks`.
- `PlayerCoordinator` runs these callbacks at the start of each counting
  command, before it acquires its lock.
- `update_wait` (coordinator and MPD backend) gets an optional `folder`
  argument that is passed to MPD's `update <path>`. `update` gets the same.

### Idle shutdown change

`IdleShutdownTimer` gets a `recorder_detector` constructor argument, following
the existing `playback_detector`/`ssh_detector` pattern. The default calls
`recorder.get_state` and reports activity when the state is not `IDLE`. If
the recorder plugin is not loaded, it reports no activity.

### Aliases

Added to `src/jukebox/components/rpc_command_alias.py`:

| Alias | Target | Notes |
| --- | --- | --- |
| `recorder_start` | `recorder.arm_record` | `ignore_card_removal_action: True` |
| `recorder_erase` | `recorder.arm_erase` | `ignore_card_removal_action: True` |
| `play_recording` | `recorder.play_recording` | One arg: library folder |

The commented-out v2 recording stubs in that file are removed.

## Capture

- Tool: `arecord -t raw -f S16_LE -c 1 -r <sample_rate> -D <device> -d <remaining_seconds>`
  writing to stdout. The recorder appends stdout to `audio.raw` in the
  session directory.
- Raw PCM is chosen because it stays valid after power loss. A WAV header
  is only written on finalize.
- Pause stops `arecord`. Resume starts a new `arecord` that appends to the
  same file.
- `-d` is the remaining allowance (`max_duration_sec` minus recorded
  seconds, at least 1). When `arecord` exits on its own after `-d`, the
  recorder finalizes. Any other unexpected exit counts as a capture failure.
- Recorded length is `size(audio.raw) / (sample_rate * 2)`.

## Storage

Paths are relative to `src/jukebox`, following the existing config rule.

| What | Location |
| --- | --- |
| Recordings (in the MPD library) | `<music_library>/<library_folder>/<id>/recording.wav`. Default `library_folder` is `Recordings`. |
| Work directory | `../../shared/recordings/work/<id>/` with `audio.raw` and `session.json` (`card_id`, `started_at`) |
| Trash | `../../shared/recordings/trash/<id>/recording.wav` plus `trash.json` (`trashed_at`, `card_ids`) |

- `<id>` is the start time `YYYY-MM-DD_HHMMSS`. If it already exists, a
  suffix `_2`, `_3`, ... is added.
- Trash lives outside the library, so MPD never indexes it. Parents can
  reach it over Samba (which shares `shared/`).
- The plugin creates missing directories at startup.

Finalize steps:

1. Discard the session if shorter than `min_duration_sec`.
2. Write `recording.wav` in the session folder from `audio.raw` (streamed,
   never loaded whole, through a temporary file).
3. Move `recording.wav` into a new library folder, then remove the session
   folder. Each step is safe to repeat: recovery skips step 1 and 2 for a
   session that already holds its `recording.wav`.
4. Register the card with `cards.register_card(card_id, 'play_recording', args=[folder], overwrite=True)`.
   `overwrite` is needed for `free` cards whose old `play_recording` entry
   points to a missing folder.
5. `player.ctrl.update_wait(folder=<library_folder>)`. Rescanning the
   whole `library_folder` also covers removals.
6. Publish `recorder.recordings.has_changed`.

Trash steps: move the folder to trash with `trash.json`, delete every card
entry whose `play_recording` arg is the folder, rescan `library_folder`
without waiting, publish. Restore moves it back into the library as
unassigned (with a new suffix on a name clash), rescans `library_folder`,
and publishes.

Purge: trash entries older than `trash_retention_days` are deleted at
startup and after every trash operation. `0` keeps them forever.

If a parent deletes a recording folder through Library file management, its
cards become `free` (see Card classification). No cleanup job runs.

## Configuration

New `recorder:` section in `resources/default-settings/jukebox.default.yaml`:

```yaml
recorder:
  enable: true
  # ALSA capture device for arecord. 'default' routes through PipeWire.
  device: default
  sample_rate: 22050
  library_folder: Recordings
  work_dir: ../../shared/recordings/work
  trash_dir: ../../shared/recordings/trash
  trash_retention_days: 30
  max_duration_sec: 300
  min_duration_sec: 1
  min_stop_after_sec: 2
  arm_timeout_sec: 15
  pause_timeout_sec: 120
  erase_confirm_timeout_sec: 10
  min_free_space_mb: 50
  # What happens to other registered cards while the recorder is active: block | interrupt
  other_cards: block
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

`enable: false` registers no claimant or callbacks, and the aliases raise a
clear error.

## Feedback

- Default sounds are short generated tones, committed as WAV files to
  `resources/audio/recorder/`, together with the script that generates them
  (`tools/generate_recorder_sounds.py`). No third-party audio, no licensing
  question.
- Sounds must be WAV. The `alsawave` jingle service plays them
  synchronously, which the `start` sound relies on so that it is not
  recorded.
- With `speech: true`, the matching `speech_texts` entry is spoken through
  `speaking_text.say` after the sound.
- Feedback is skipped for silent finalizes (non-card actions, `interrupt`
  mode, shutdown), because the requested action provides the feedback.

## RPC API (`recorder` plugin)

| Method | Purpose |
| --- | --- |
| `arm_record()` | Record card action. |
| `arm_erase()` | Eraser card action. |
| `cancel()` | Cancel any session. An active recording is saved by the normal rules. |
| `play_recording(folder)` | Play a recording through `player.ctrl.play_card`. Used by cards and the Web App. |
| `get_state()` | `{enabled, state, card_id, elapsed_sec, max_duration_sec}` |
| `list_recordings()` | List of `{id, folder, created, duration_sec, card_ids, status, trashed_at, purge_at}`. `status` is `assigned`, `unassigned`, or `trash`. `folder` is `null` for trash. Newest first. |
| `delete_recording(id)` | Move to trash, free all its cards. |
| `restore_recording(id)` | Restore from trash as unassigned. |
| `purge_recording(id)` | Delete a trash entry permanently. |

Published topics:

- `recorder.state`, on every state change and once per second while
  `RECORDING`.
- `recorder.recordings.has_changed`, after finalize, trash, restore, purge,
  and assignment changes that the recorder makes.

Assigning a recording to a card uses the existing
`cards.register_card(card_id, 'play_recording', args=[folder])`. Unassigning
uses the existing `cards.delete_card`, which leaves the recording in place.
The same recording may be on several cards.

## Web App

### Recordings section (new)

- Route `/recordings/*` in `router.jsx`. Bottom navigation item with a
  microphone icon in `components/Navigation/index.jsx`.
- Component folder `components/Recordings/`.
- Status line from `recorder.state`: armed, recording (elapsed time),
  paused, saving. Hidden when idle.
- List from `recorder.list_recordings`, refreshed on
  `recorder.recordings.has_changed`. Each row shows the date, length, and
  status: "On card 1234", "Unassigned", or "In trash, deleted in N days".
- Row actions:
  - Active recordings: Play, Assign to card, Delete (confirmation dialog;
    names the cards that will be freed).
  - Trash: Restore, Delete permanently (confirmation dialog).
- Assign to card navigates to `/cards/register` with
  `state.registerCard = { actionData, cardId }`, built with the existing
  `buildActionData('recordings', 'play_recording', { folder })`. This is the
  same pattern as `registerMusicToCard` in the Library.
- Selection mode `/recordings?isSelecting=true&cardId=...`, used from the
  card editor. Picking a recording registers it to that card.

### Cards page changes

- Live refresh: add `cards.database.has_changed`, `recorder.state`, and
  `recorder.recordings.has_changed` to `SUBSCRIPTIONS` in `config.js`. The
  Cards overview reloads `cardsList` when `cards.database.has_changed`
  changes.
- Recording cards: microphone icon and the label
  "Recording · <date, time> · <m:ss>". The overview also requests
  `recorder.list_recordings` and joins by folder. If the recording is
  missing, the label shows "Recording missing".
- `JUKEBOX_ACTIONS_MAP` gets two groups:
  - `recordings` with command `play_recording` (`argKeys: ['folder']`). Its
    sub-UI offers "Choose recording", which opens the selection mode.
  - `recorder` with commands `recorder_start` and `recorder_erase` (no
    args), so parents can create Record and Eraser cards from the Web App.
- `commands/index.js` gets entries for `play_recording`, `recorder_start`,
  `recorder_erase`, `listRecordings`, `deleteRecording`, `restoreRecording`,
  `purgeRecording`, and `recorderState`.
- Unassign is the existing Delete action on the card editor. It frees the
  card and the recording stays as Unassigned.

### i18n

New strings in `public/locales/en/translation.json` and
`public/locales/de/translation.json`.

## Error handling

| Situation | Behaviour |
| --- | --- |
| No capture device (`arecord -l` lists none and `device` is `default`) | Sound `error` on Record card, stay `IDLE`, logged. |
| Free space below `min_free_space_mb` | Sound `error` on Record card, stay `IDLE`, logged. |
| `arecord` fails to start | Sound `error`, `IDLE`. |
| `arecord` exits unexpectedly during capture | Finalize what was captured (silently if shorter than `min_duration_sec`), then sound `error`. |
| `register_card` fails during finalize | Keep the recording as unassigned, sound `error`, logged. |
| MPD rescan fails | Logged. The recording is listed; playback works after the next rescan. |
| Claimant raises in the reader | Logged, tap handled normally. |
| Missing sound file | Logged once per file, feedback skipped, flow continues. |
| `recorder.enable: false` | No hooks. Aliases raise a clear error. |

## Testing

Python (pytest, existing `test/` layout):

- `state.py`: one test per row of the Behaviour tables, for both
  `other_cards` policies.
- Reader claim hook: claimed taps skip callbacks and the action; `False`
  and exceptions fall through; removal action is not armed for claimed taps.
- Coordinator: counting commands fire `playback_command_callbacks` before
  the backend call; non-counting commands do not.
- Capture: fake `arecord` script; append across pause/resume; `-d`
  allowance; unexpected exit.
- Storage: raw-to-WAV finalize, minimum length discard, recovery after a
  simulated power loss, trash, restore with name clash, purge by age,
  stale `play_recording` classified as `free`.
- Idle shutdown: recorder activity postpones shutdown; missing plugin does
  not.

Web App (Vitest and Testing Library):

- Recordings list rendering for all statuses, row actions call the right
  commands, live refresh on `recorder.recordings.has_changed`.
- Cards list label and icon for recording cards, including the missing
  case.
- Cards overview reloads on `cards.database.has_changed`.
- Card editor round-trips a `play_recording` card without losing its
  folder.

## Documentation

- `documentation/builders/recordings.md`: hardware (USB microphone),
  setting up Record and Eraser cards, kid flows, configuration, trash and
  Samba access.
- `documentation/builders/card-database.md`: new aliases.
