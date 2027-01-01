import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import {
  createSearchParams,
  useNavigate,
} from 'react-router-dom';

import {
  Button,
  Grid,
  Typography,
} from '@mui/material';

import KeyboardArrowRightIcon from '@mui/icons-material/KeyboardArrowRight';

import request from '../../../../../utils/request';
import { getArgsValues } from '../../../utils';
import {
  recordingLabel,
  recordingsByFolder,
} from '../../../../Recordings/utils';

const SelectRecording = ({
  actionData,
  cardId,
  nickname,
}) => {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const [folder] = getArgsValues(actionData);
  const [recordings, setRecordings] = useState(null);

  useEffect(() => {
    let isCurrent = true;
    const loadRecordings = async () => {
      const { result } = await request('listRecordings');
      if (isCurrent) setRecordings(result || []);
    };

    loadRecordings();
    return () => {
      isCurrent = false;
    };
  }, []);

  const selectRecording = () => {
    const searchParams = createSearchParams({
      isSelecting: true,
      cardId,
      ...(nickname !== undefined && { nickname }),
    });

    navigate({
      pathname: '/recordings',
      search: `?${searchParams}`,
    });
  };

  const description = () => {
    if (!folder) return t('cards.controls.actions.recordings.no-recording-selected');
    if (recordings === null) return folder;
    return recordingLabel(recordingsByFolder(recordings)[folder], t, i18n?.language);
  };

  return (
    <Grid container>
      <Grid size={12}>
        <Typography sx={{ margin: '10px' }}>
          {description()}
        </Typography>
      </Grid>
      <Grid size={12} sx={{ display: 'flex', justifyContent: 'center' }}>
        <Button
          variant="outlined"
          onClick={selectRecording}
          endIcon={<KeyboardArrowRightIcon />}
        >
          {t('cards.controls.actions.recordings.button-label')}
        </Button>
      </Grid>
    </Grid>
  );
};

export default SelectRecording;
