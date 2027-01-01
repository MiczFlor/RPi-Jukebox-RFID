import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';

import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import CardsEdit from './edit';
import CardsList from './list';
import CardsRegister from './register';

vi.mock('../../utils/request', () => ({
  default: vi.fn(),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: key => key,
    i18n: { language: 'en-US' },
  }),
}));

const cardsList = {
  111: { from_alias: 'pause', nickname: 'Quiet', action: { args: [] } },
  222: { from_alias: 'shutdown', action: { args: [] } },
  333: { from_alias: 'play_folder', nickname: 'Songs', action: { args: ['Music'] } },
};

const Library = () => <div data-testid="search">{useLocation().search}</div>;

const page = (entry, state = {}) => (
  <PubSubContext.Provider value={{ state, setState: vi.fn() }}>
    <MemoryRouter initialEntries={[entry]}>
      <Routes>
        <Route path="/cards/:cardId/edit" element={<CardsEdit />} />
        <Route path="/cards/register" element={<CardsRegister />} />
        <Route path="/library" element={<Library />} />
        <Route path="*" element={null} />
      </Routes>
    </MemoryRouter>
  </PubSubContext.Provider>
);

const registerEntry = registerCard => ({ pathname: '/cards/register', state: { registerCard } });
const pauseAction = { action: 'audio', command: { name: 'pause', args: {} } };
const field = () => screen.findByLabelText('cards.form.nickname');
const save = user => user.click(screen.getByRole('button', { name: 'general.buttons.save' }));

beforeEach(() => {
  request.mockReset();
  request.mockImplementation(async command => (
    command === 'cardsList' ? { result: cardsList } : { result: null }
  ));
});

test('the list shows the nickname and keeps the card ID visible', () => {
  render(<MemoryRouter><CardsList cardsList={cardsList} /></MemoryRouter>);

  expect(screen.getByText('Quiet')).toBeInTheDocument();
  expect(screen.getByText(/^111 · pause/)).toBeInTheDocument();
  expect(screen.getByText('222')).toBeInTheDocument();
});

test('renaming a card changes only its nickname', async () => {
  const user = userEvent.setup();
  render(page('/cards/111/edit'));
  await waitFor(async () => expect(await field()).toHaveValue('Quiet'));

  await user.clear(await field());
  await user.type(await field(), 'Silence');
  await save(user);

  await waitFor(() => expect(request).toHaveBeenCalledWith('setCardNickname', {
    card_id: '111', nickname: 'Silence',
  }));
  expect(request.mock.calls.map(([command]) => command)).not.toContain('registerCard');
});

test('saving an unchanged card registers it with its nickname', async () => {
  const user = userEvent.setup();
  render(page('/cards/111/edit'));
  await waitFor(async () => expect(await field()).toHaveValue('Quiet'));

  await save(user);

  await waitFor(() => expect(request).toHaveBeenCalledWith('registerCard', {
    card_id: '111', cmd_alias: 'pause', overwrite: true, nickname: 'Quiet',
  }));
});

test('choosing music carries the edited nickname along', async () => {
  const user = userEvent.setup();
  render(page('/cards/333/edit'));
  await waitFor(async () => expect(await field()).toHaveValue('Songs'));

  await user.type(await field(), ' & more');
  await user.click(await screen.findByRole('button', {
    name: 'cards.controls.actions.play-music.button-label',
  }));

  const search = new URLSearchParams((await screen.findByTestId('search')).textContent);
  expect(search.get('nickname')).toBe('Songs & more');
  expect(search.get('cardId')).toBe('333');
});

test('registering keeps a carried nickname, even an emptied one', async () => {
  const user = userEvent.setup();
  render(page(registerEntry({ cardId: '111', nickname: '', actionData: pauseAction })));
  await waitFor(() => expect(request).toHaveBeenCalledWith('cardsList'));
  expect(await field()).toHaveValue('');

  await save(user);

  await waitFor(() => expect(request).toHaveBeenCalledWith('registerCard', {
    card_id: '111', cmd_alias: 'pause', overwrite: true, nickname: '',
  }));
});

test('swiping another card does not carry the nickname over', async () => {
  const user = userEvent.setup();
  const { rerender } = render(page('/cards/register', { 'rfid.card_id': '222' }));
  await user.type(await field(), 'Off');
  expect(await field()).toHaveValue('Off');

  rerender(page('/cards/register', { 'rfid.card_id': '111' }));

  await waitFor(async () => expect(await field()).toHaveValue('Quiet'));
});
