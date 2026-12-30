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
