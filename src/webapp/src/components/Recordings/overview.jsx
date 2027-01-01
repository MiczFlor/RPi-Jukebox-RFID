import { useContext, useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import CircularProgress from '@mui/material/CircularProgress';
import Grid from '@mui/material/Grid';
import Typography from '@mui/material/Typography';

import Header from '../Header';
import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';
import { buildActionData } from '../Cards/utils';
import RecordingConfirmDialog from './dialogs/confirm';
import RecordingsList from './list';
import RecorderStatus from './status';
import SelectionHeader from './selection-header';

const CONFIRMED_COMMANDS = {
  delete: 'deleteRecording',
  purge: 'purgeRecording',
};

const RecordingsOverview = () => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const isSelecting = searchParams.get('isSelecting') === 'true';
  const cardId = searchParams.get('cardId') || undefined;
  const nickname = searchParams.get('nickname') ?? undefined;
  const { state: pubsub = {} } = useContext(PubSubContext);
  const recordingsChanged = pubsub['recorder.recordings.has_changed'];

  const [recordings, setRecordings] = useState([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadingError, setLoadingError] = useState(null);
  const [actionError, setActionError] = useState(null);
  const [pending, setPending] = useState(null);
  const [reloads, setReloads] = useState(0);

  useEffect(() => {
    let isCurrent = true;

    const loadRecordings = async () => {
      const { result, error } = await request('listRecordings');
      if (!isCurrent) return;

      setIsLoading(false);
      if (result) {
        setRecordings(result);
        setLoadingError(null);
      }
      if (error) setLoadingError(error);
    };

    loadRecordings();
    return () => {
      isCurrent = false;
    };
  }, [recordingsChanged, reloads]);

  const run = async (command, kwargs, { reload = true } = {}) => {
    const { error } = await request(command, kwargs);
    setActionError(error || null);
    if (reload) setReloads(count => count + 1);
  };

  const assign = (recording) => {
    const actionData = buildActionData('recordings', 'play_recording', { folder: recording.folder });
    navigate('/cards/register', { state: { registerCard: { actionData, cardId, nickname } } });
  };

  const confirm = async () => {
    const { kind, recording } = pending;
    setPending(null);
    await run(CONFIRMED_COMMANDS[kind], { recording_id: recording.id });
  };

  const visible = isSelecting
    ? recordings.filter(({ status }) => status !== 'trash')
    : recordings;

  return (
    <>
      {isSelecting && <SelectionHeader cardId={cardId} nickname={nickname} />}
      <Grid container id="recordings" size={12} sx={{ padding: '10px' }}>
        <Header title={t('recordings.overview.title')} />
        <RecorderStatus state={pubsub['recorder.state']} />
        <Grid
          container
          size={12}
          sx={{
            display: 'flex',
            justifyContent: 'center',
          }}
        >
          {isLoading
            ? <CircularProgress />
            : <RecordingsList
                recordings={visible}
                isSelecting={isSelecting}
                onAssign={assign}
                onDelete={recording => setPending({ kind: 'delete', recording })}
                onPlay={recording => run('play_recording', { folder: recording.folder }, { reload: false })}
                onPurge={recording => setPending({ kind: 'purge', recording })}
                onRestore={recording => run('restoreRecording', { recording_id: recording.id })}
              />
          }
          {loadingError &&
            <Typography>{t('recordings.overview.loading-error')}</Typography>
          }
          {actionError &&
            <Typography>{t('recordings.overview.action-error')}</Typography>
          }
        </Grid>
      </Grid>
      <RecordingConfirmDialog
        pending={pending}
        onClose={() => setPending(null)}
        onConfirm={confirm}
      />
    </>
  );
};

export default RecordingsOverview;
