import { useCallback, useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

import {
  Alert,
  Button,
  Card,
  CardActions,
  CardContent,
  CardHeader,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Divider,
  IconButton,
  List,
  ListItem,
  ListItemText,
  TextField,
  Tooltip,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';

import LinkIcon from '@mui/icons-material/Link';
import LinkOffIcon from '@mui/icons-material/LinkOff';
import RefreshIcon from '@mui/icons-material/Refresh';

import {
  completeSpotifyAuthorization,
  disconnectSpotify,
  getSpotifyLibrary,
  getSpotifyStatus,
  setSpotifyLibraryMode,
  startSpotifyAuthorization,
} from '../../utils/spotify-api';

const LOOPBACK_HOSTS = new Set(['127.0.0.1', '[::1]', 'localhost']);

// Spotify only allows plain HTTP redirects to loopback addresses. When the
// redirect points at a loopback address this browser does not serve the Web App
// from, Spotify's redirect cannot reach the Phoniebox, so the user pastes the
// address of the page it lands on instead.
const needsPastedRedirect = (redirectUri, origin = window.location.origin) => {
  try {
    const url = new URL(redirectUri);
    return LOOPBACK_HOSTS.has(url.hostname) && url.origin !== origin;
  }
  catch {
    return false;
  }
};

const SettingsSpotify = () => {
  const { t } = useTranslation();
  const [status, setStatus] = useState(null);
  const [library, setLibrary] = useState(null);
  const [error, setError] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isUpdatingLibrary, setIsUpdatingLibrary] = useState(false);
  const [isPasting, setIsPasting] = useState(false);
  const [pastedUrl, setPastedUrl] = useState('');
  const [pasteError, setPasteError] = useState(null);
  const [isCompleting, setIsCompleting] = useState(false);
  // Soloist only appears as a Spotify Connect device once someone selected it
  // in a Spotify app, so a new connection ends with that reminder.
  const [isPairing, setIsPairing] = useState(false);
  const pollTimer = useRef(null);
  const popupRef = useRef(null);

  const loadStatus = useCallback(async () => {
    try {
      const [nextStatus, nextLibrary] = await Promise.all([
        getSpotifyStatus(),
        getSpotifyLibrary(),
      ]);
      setStatus(nextStatus);
      setLibrary(nextLibrary);
      setError(null);
      return nextStatus;
    }
    catch (requestError) {
      setError(requestError.message);
      return null;
    }
    finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    loadStatus();
    return () => window.clearInterval(pollTimer.current);
  }, [loadStatus]);

  const closePopup = () => {
    const popup = popupRef.current;
    popupRef.current = null;
    if (popup && !popup.closed) popup.close();
  };

  const stopPasting = () => {
    setIsPasting(false);
    setPastedUrl('');
    setPasteError(null);
  };

  const connect = async () => {
    const popup = window.open(
      '',
      'spotify-authorization',
      'popup,width=640,height=760',
    );
    if (!popup) {
      setError(t('settings.spotify.popup-blocked'));
      return;
    }
    popupRef.current = popup;

    // The user may close the Spotify window after copying its address, so a
    // closed window only ends the wait when nothing needs to be pasted.
    const pasteMode = needsPastedRedirect(status?.redirect_uri);

    setIsLoading(true);
    try {
      const { authorization_url } = await startSpotifyAuthorization();
      popup.location.href = authorization_url;
      if (pasteMode) setIsPasting(true);

      window.clearInterval(pollTimer.current);
      pollTimer.current = window.setInterval(async () => {
        const nextStatus = await loadStatus();
        if (nextStatus?.connected || (!pasteMode && popup.closed)) {
          window.clearInterval(pollTimer.current);
          closePopup();
          if (nextStatus?.connected) {
            stopPasting();
            setIsPairing(true);
          }
        }
      }, 1500);
    }
    catch (requestError) {
      closePopup();
      setError(requestError.message);
      setIsLoading(false);
    }
  };

  const cancelPasting = () => {
    window.clearInterval(pollTimer.current);
    closePopup();
    stopPasting();
    setIsLoading(false);
  };

  const completePasting = async (event) => {
    event.preventDefault();
    setIsCompleting(true);
    try {
      await completeSpotifyAuthorization(pastedUrl.trim());
      window.clearInterval(pollTimer.current);
      closePopup();
      stopPasting();
      await loadStatus();
      setIsPairing(true);
    }
    catch (requestError) {
      setPasteError(t(`settings.spotify.paste.errors.${requestError.code}`, {
        defaultValue: requestError.message,
      }));
    }
    finally {
      setIsCompleting(false);
    }
  };

  const disconnect = async () => {
    setIsLoading(true);
    try {
      await disconnectSpotify();
      await loadStatus();
    }
    catch (requestError) {
      setError(requestError.message);
      setIsLoading(false);
    }
  };

  const updateLibraryMode = async (_event, mode) => {
    if (!mode) return;
    setIsUpdatingLibrary(true);
    try {
      setLibrary(await setSpotifyLibraryMode(mode));
      setError(null);
    }
    catch (requestError) {
      setError(requestError.message);
    }
    finally {
      setIsUpdatingLibrary(false);
    }
  };

  const stateLabel = !status?.enabled
    ? 'disabled'
    : (!status?.configured
      ? 'not-configured'
      : (status?.connected ? 'connected' : 'not-connected'));

  return (
    <Card>
      <CardHeader
        title={t('settings.spotify.title')}
        action={
          <Tooltip title={t('settings.spotify.refresh')}>
            <span>
              <IconButton
                aria-label={t('settings.spotify.refresh')}
                disabled={isLoading}
                onClick={() => {
                  setIsLoading(true);
                  loadStatus();
                }}
              >
                <RefreshIcon />
              </IconButton>
            </span>
          </Tooltip>
        }
      />
      <Divider />
      <CardContent>
        {isLoading && !status
          ? <CircularProgress size={24} />
          : (
            <List disablePadding>
              <ListItem disableGutters>
                <ListItemText
                  primary={t('settings.spotify.status')}
                  secondary={t(`settings.spotify.states.${stateLabel}`)}
                />
              </ListItem>
              {status?.device_name &&
                <ListItem disableGutters>
                  <ListItemText
                    primary={t('settings.spotify.device')}
                    secondary={status.device_name}
                  />
                </ListItem>
              }
              {status?.redirect_uri &&
                <ListItem disableGutters>
                  <ListItemText
                    primary={t('settings.spotify.redirect-uri')}
                    secondary={status.redirect_uri}
                    slotProps={{
                      secondary: { sx: { overflowWrap: 'anywhere' } },
                    }}
                  />
                </ListItem>
              }
            </List>
          )
        }
        {library &&
          <>
            <Divider sx={{ marginY: 2 }} />
            <Typography component="h3" variant="subtitle1" sx={{ marginBottom: 1 }}>
              {t('settings.spotify.library.title')}
            </Typography>
            <ToggleButtonGroup
              aria-label={t('settings.spotify.library.mode')}
              color="primary"
              disabled={isUpdatingLibrary}
              exclusive
              fullWidth
              onChange={updateLibraryMode}
              size="small"
              value={library.mode}
            >
              <ToggleButton value="account">
                {t('settings.spotify.library.account')}
              </ToggleButton>
              <ToggleButton value="curated">
                {t('settings.spotify.library.curated')}
              </ToggleButton>
            </ToggleButtonGroup>
          </>
        }
        {error && <Alert severity="error">{error}</Alert>}
      </CardContent>
      <CardActions sx={{ justifyContent: 'flex-end' }}>
        {status?.connected
          ? (
            <Button
              disabled={isLoading}
              onClick={disconnect}
              startIcon={<LinkOffIcon />}
            >
              {t('settings.spotify.disconnect')}
            </Button>
          )
          : (
            <Button
              disabled={isLoading || !status?.enabled || !status?.configured}
              onClick={connect}
              startIcon={<LinkIcon />}
              variant="contained"
            >
              {t('settings.spotify.connect')}
            </Button>
          )
        }
      </CardActions>
      <Dialog
        aria-labelledby="spotify-paste-title"
        fullWidth
        maxWidth="sm"
        onClose={isCompleting ? undefined : cancelPasting}
        open={isPasting}
      >
        <form noValidate onSubmit={completePasting}>
          <DialogTitle id="spotify-paste-title">
            {t('settings.spotify.paste.title')}
          </DialogTitle>
          <DialogContent>
            <DialogContentText component="div">
              {t('settings.spotify.paste.intro')}
              <ol>
                <li>{t('settings.spotify.paste.step-sign-in')}</li>
                <li>{t('settings.spotify.paste.step-unreachable')}</li>
                <li>{t('settings.spotify.paste.step-copy')}</li>
              </ol>
            </DialogContentText>
            <TextField
              autoComplete="off"
              autoFocus
              error={Boolean(pasteError)}
              fullWidth
              helperText={pasteError}
              label={t('settings.spotify.paste.field')}
              onChange={(event) => {
                setPastedUrl(event.target.value);
                setPasteError(null);
              }}
              placeholder={status?.redirect_uri ? `${status.redirect_uri}?code=…` : undefined}
              slotProps={{ htmlInput: { spellCheck: false } }}
              value={pastedUrl}
            />
          </DialogContent>
          <DialogActions>
            <Button disabled={isCompleting} onClick={cancelPasting}>
              {t('general.buttons.cancel')}
            </Button>
            <Button
              disabled={isCompleting || !pastedUrl.trim()}
              type="submit"
              variant="contained"
            >
              {t('settings.spotify.paste.submit')}
            </Button>
          </DialogActions>
        </form>
      </Dialog>
      <Dialog
        aria-labelledby="spotify-pair-title"
        fullWidth
        maxWidth="sm"
        onClose={() => setIsPairing(false)}
        open={isPairing}
      >
        <DialogTitle id="spotify-pair-title">
          {t('settings.spotify.pair.title')}
        </DialogTitle>
        <DialogContent>
          <DialogContentText component="div">
            {t('settings.spotify.pair.intro')}
            <ol>
              <li>{t('settings.spotify.pair.step-app')}</li>
              <li>
                {t('settings.spotify.pair.step-device', {
                  device: status?.device_name || 'Phoniebox',
                })}
              </li>
              <li>{t('settings.spotify.pair.step-done')}</li>
            </ol>
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setIsPairing(false)} variant="contained">
            {t('settings.spotify.pair.done')}
          </Button>
        </DialogActions>
      </Dialog>
    </Card>
  );
};

export { needsPastedRedirect };
export default SettingsSpotify;
