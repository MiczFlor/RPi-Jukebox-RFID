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
