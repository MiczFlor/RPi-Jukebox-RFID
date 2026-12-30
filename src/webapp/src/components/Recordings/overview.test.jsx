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
