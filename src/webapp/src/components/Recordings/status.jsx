import { useTranslation } from 'react-i18next';

import Alert from '@mui/material/Alert';
import MicIcon from '@mui/icons-material/Mic';

import { formatDuration } from './utils';

const RecorderStatus = ({ state }) => {
  const { t } = useTranslation();

  if (!state?.state || state.state === 'idle') return null;

  return (
    <Alert
      icon={<MicIcon />}
      severity={state.state === 'recording' ? 'warning' : 'info'}
      sx={{ width: '100%', marginBottom: '10px' }}
    >
      {t(`recordings.status-line.${state.state}`, {
        elapsed: formatDuration(state.elapsed_sec),
        max: formatDuration(state.max_duration_sec),
      })}
    </Alert>
  );
};

export default RecorderStatus;
