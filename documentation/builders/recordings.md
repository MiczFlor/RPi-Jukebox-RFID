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

A [status light](./status-light.md) can show the recorder state as well: red flashing while the box waits for a card, red while it records, and green when the recording is saved.

### Erase

1. Tap the **Eraser card**.
2. Tap the **recording card**. The box asks for confirmation with a sound.
3. Tap the **same card** again. The recording moves to the trash and the card is free again.

### Other cards and buttons

While the recorder waits for a card or records, other registered cards (music, volume, ...) are refused with a short "nope" sound. With `other_cards: interrupt`, they work instead: an active recording is saved first.

Buttons, the Web App and timers always work. Any playback command (play, next, ...) cancels a waiting recorder and saves an active recording. Pause and stop do so only while something is playing.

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
