import {
  render,
  screen,
  waitFor,
} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {
  afterEach,
  beforeEach,
  expect,
  test,
  vi,
} from 'vitest';

import {
  completeSpotifyAuthorization,
  getSpotifyLibrary,
  getSpotifyStatus,
  startSpotifyAuthorization,
} from '../../utils/spotify-api';
import SettingsSpotify, { needsPastedRedirect } from './spotify';

vi.mock('../../utils/spotify-api', () => ({
  completeSpotifyAuthorization: vi.fn(),
  disconnectSpotify: vi.fn(),
  getSpotifyLibrary: vi.fn(),
  getSpotifyStatus: vi.fn(),
  setSpotifyLibraryMode: vi.fn(),
  startSpotifyAuthorization: vi.fn(),
}));
vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options?.device ? `${key}:${options.device}` : key),
  }),
}));

const LOOPBACK_REDIRECT = 'http://127.0.0.1:3000/api/v1/spotify/oauth/callback';
const PASTED = `${LOOPBACK_REDIRECT}?code=abc&state=xyz`;

const spotifyStatus = (overrides = {}) => ({
  enabled: true,
  configured: true,
  connected: false,
  redirect_uri: LOOPBACK_REDIRECT,
  device_name: 'Living Room',
  ...overrides,
});

let popup;

beforeEach(() => {
  popup = { closed: false, close: vi.fn(), location: {} };
  vi.spyOn(window, 'open').mockReturnValue(popup);
  getSpotifyLibrary.mockResolvedValue(null);
  startSpotifyAuthorization.mockResolvedValue({
    authorization_url: 'https://accounts.spotify.com/authorize?state=xyz',
  });
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

test.each([
  [LOOPBACK_REDIRECT, 'http://phoniebox.local', true],
  ['http://[::1]:3000/api/v1/spotify/oauth/callback', 'http://phoniebox.local', true],
  [LOOPBACK_REDIRECT, 'http://127.0.0.1:3000', false],
  ['https://phoniebox.example/api/v1/spotify/oauth/callback', 'http://phoniebox.local', false],
  ['not a url', 'http://phoniebox.local', false],
  [undefined, 'http://phoniebox.local', false],
])('needsPastedRedirect(%s) from %s is %s', (redirectUri, origin, expected) => {
  expect(needsPastedRedirect(redirectUri, origin)).toBe(expected);
});

test('completes a loopback authorization with the pasted address', async () => {
  const user = userEvent.setup();
  // Spotify only reports a connection once the pasted address completed the
  // authorization; polling before that must keep the dialog open.
  getSpotifyStatus.mockResolvedValue(spotifyStatus());
  completeSpotifyAuthorization.mockImplementation(async () => {
    getSpotifyStatus.mockResolvedValue(spotifyStatus({ connected: true }));
    return spotifyStatus({ connected: true });
  });

  render(<SettingsSpotify />);
  await user.click(await screen.findByRole('button', { name: 'settings.spotify.connect' }));

  expect(popup.location.href).toBe('https://accounts.spotify.com/authorize?state=xyz');
  expect(await screen.findByRole('dialog')).toHaveTextContent('settings.spotify.paste.title');
  const submit = screen.getByRole('button', { name: 'settings.spotify.paste.submit' });
  expect(submit).toBeDisabled();

  await user.click(screen.getByLabelText('settings.spotify.paste.field'));
  await user.paste(`  ${PASTED}  `);
  await user.click(submit);

  expect(completeSpotifyAuthorization).toHaveBeenCalledWith(PASTED);
  expect(popup.close).toHaveBeenCalled();
  expect(await screen.findByText('settings.spotify.states.connected')).toBeInTheDocument();

  // The receiver only plays after it was selected once in a Spotify app.
  const pairing = await screen.findByRole('dialog', { name: 'settings.spotify.pair.title' });
  expect(pairing).toHaveTextContent('settings.spotify.pair.step-device:Living Room');
  await waitFor(() => expect(
    screen.queryByRole('dialog', { name: 'settings.spotify.paste.title' }),
  ).not.toBeInTheDocument());

  await user.click(screen.getByRole('button', { name: 'settings.spotify.pair.done' }));
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
});

test('keeps the dialog open and explains a rejected address', async () => {
  const user = userEvent.setup();
  getSpotifyStatus.mockResolvedValue(spotifyStatus());
  completeSpotifyAuthorization.mockRejectedValue(Object.assign(
    new Error('Paste the address of the page Spotify redirected to.'),
    { code: 'redirect_url_mismatch' },
  ));

  render(<SettingsSpotify />);
  await user.click(await screen.findByRole('button', { name: 'settings.spotify.connect' }));
  await user.click(await screen.findByLabelText('settings.spotify.paste.field'));
  await user.paste('https://accounts.spotify.com/authorize');
  await user.click(screen.getByRole('button', { name: 'settings.spotify.paste.submit' }));

  expect(await screen.findByText('settings.spotify.paste.errors.redirect_url_mismatch'))
    .toBeInTheDocument();
  expect(screen.getByRole('dialog')).toBeInTheDocument();
  expect(popup.close).not.toHaveBeenCalled();
});

test('cancelling closes the Spotify window', async () => {
  const user = userEvent.setup();
  getSpotifyStatus.mockResolvedValue(spotifyStatus());

  render(<SettingsSpotify />);
  await user.click(await screen.findByRole('button', { name: 'settings.spotify.connect' }));
  await user.click(await screen.findByRole('button', { name: 'general.buttons.cancel' }));

  expect(popup.close).toHaveBeenCalled();
  await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
  expect(completeSpotifyAuthorization).not.toHaveBeenCalled();
});

test('does not ask for an address when the redirect reaches the Phoniebox', async () => {
  const user = userEvent.setup();
  getSpotifyStatus.mockResolvedValue(spotifyStatus({
    redirect_uri: 'https://phoniebox.example/api/v1/spotify/oauth/callback',
  }));

  render(<SettingsSpotify />);
  await user.click(await screen.findByRole('button', { name: 'settings.spotify.connect' }));

  expect(startSpotifyAuthorization).toHaveBeenCalled();
  expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
});

test('reminds to pair the receiver when the redirect reached the Phoniebox', async () => {
  const user = userEvent.setup();
  const direct = { redirect_uri: 'https://phoniebox.example/api/v1/spotify/oauth/callback' };
  getSpotifyStatus.mockResolvedValue(spotifyStatus(direct));
  startSpotifyAuthorization.mockImplementation(async () => {
    getSpotifyStatus.mockResolvedValue(spotifyStatus({ ...direct, connected: true }));
    return { authorization_url: 'https://accounts.spotify.com/authorize?state=xyz' };
  });

  render(<SettingsSpotify />);
  await user.click(await screen.findByRole('button', { name: 'settings.spotify.connect' }));

  const pairing = await screen.findByRole(
    'dialog', { name: 'settings.spotify.pair.title' }, { timeout: 4000 },
  );
  expect(pairing).toHaveTextContent('settings.spotify.pair.step-device:Living Room');
  expect(popup.close).toHaveBeenCalled();
});
