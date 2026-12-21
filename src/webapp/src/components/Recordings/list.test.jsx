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
