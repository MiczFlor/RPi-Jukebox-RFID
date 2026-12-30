import { expect, test } from 'vitest';

import commands from '../../commands';
import {
  buildActionData,
  findActionByCommand,
  getArgsValues,
} from './utils';


test('timer commands map and default the restart argument', () => {
  for (const command of [
    'timer_fade_volume',
    'timer_idle_shutdown',
    'timer_shutdown',
    'timer_stop_player',
  ]) {
    expect(commands[command].argKeys).toEqual(['wait_seconds', 'restart']);
  }

  const legacy = buildActionData(
    'timers',
    'timer_shutdown',
    [300],
  );
  expect(getArgsValues(legacy)).toEqual([300, true]);

  const explicit = buildActionData(
    'timers',
    'timer_shutdown',
    [300, false],
  );
  expect(getArgsValues(explicit)).toEqual([300, false]);
});

test('player card contracts preserve provider-qualified content', () => {
  expect(commands.play_single.argKeys).toEqual(['song_url', 'provider']);
  expect(commands.play_album.argKeys).toEqual([
    'albumartist',
    'album',
    'content_uri',
    'provider',
  ]);

  const providerAlbum = buildActionData('play_music', 'play_album', {
    albumartist: 'Artist',
    album: 'Album',
    content_uri: 'service:album:123',
    provider: 'streaming',
  });
  expect(getArgsValues(providerAlbum)).toEqual([
    'Artist',
    'Album',
    'service:album:123',
    'streaming',
  ]);

  const legacyAlbum = buildActionData(
    'play_music',
    'play_album',
    ['Artist', 'Album'],
  );
  expect(getArgsValues(legacyAlbum)).toEqual([
    'Artist',
    'Album',
    undefined,
    undefined,
  ]);
});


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
