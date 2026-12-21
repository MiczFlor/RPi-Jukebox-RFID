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
