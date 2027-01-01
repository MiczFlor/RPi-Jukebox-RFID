import { useTranslation } from 'react-i18next';

import {
  Grid,
  Typography,
} from '@mui/material';

import SelectCommandAliases from './select-command-aliases';
import SelectPlayMusic from './actions/play-music';
import SelectTimers from './actions/timers';
import SelectAudio from './actions/audio';
import { buildActionData } from '../utils';
import SelectHost from './actions/host';
import SelectSynchronisation from './actions/synchronisation';
import SelectRecording from './actions/recordings';
import CommandSelector from './command-selector';

const ControlsSelector = ({
  actionData,
  setActionData,
  cardId,
  nickname,
}) => {
  const { t } = useTranslation();

  const handleActionChange = (event) => {
    setActionData(
      buildActionData(event.target.value)
    );
  };

  const handleActionDataChange = (action, command, args) => {
    setActionData(
      buildActionData(action, command, args)
    );
  }

  return (
    <Grid container sx={{ flexDirection: 'column' }}>
      <Grid container sx={{ alignItems: 'center' }}>
        <Grid size={5}>
          <Typography>
            {t('cards.controls.controls-selector.label')}
          </Typography>
        </Grid>
        <Grid size={7}>
          <SelectCommandAliases
            actionData={actionData}
            handleActionChange={handleActionChange}
          />
        </Grid>
      </Grid>
      <Grid
        container
        sx={{
          alignItems: 'center',
          marginTop: '20px',
        }}
      >
        {actionData.action === 'host' &&
          <SelectHost
          actionData={actionData}
          handleActionDataChange={handleActionDataChange}
          />
        }

        {actionData.action === 'play_music' &&
          <SelectPlayMusic
            actionData={actionData}
            cardId={cardId}
            nickname={nickname}
          />
        }

        {actionData.action === 'timers' &&
          <SelectTimers
            actionData={actionData}
            handleActionDataChange={handleActionDataChange}
          />
        }

        {actionData.action === 'audio' &&
          <SelectAudio
            actionData={actionData}
            handleActionDataChange={handleActionDataChange}
          />
        }

        {actionData.action === 'synchronisation' &&
          <SelectSynchronisation
            actionData={actionData}
            handleActionDataChange={handleActionDataChange}
          />
        }

        {actionData.action === 'recordings' &&
          <SelectRecording
            actionData={actionData}
            cardId={cardId}
            nickname={nickname}
          />
        }

        {actionData.action === 'recorder' &&
          <CommandSelector
            actionData={actionData}
            handleActionDataChange={handleActionDataChange}
          />
        }
      </Grid>
    </Grid>
  );
};

export default ControlsSelector;
