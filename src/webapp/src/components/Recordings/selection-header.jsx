import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router-dom';

import {
  Button,
  Grid,
  Typography,
} from '@mui/material';
import { useTheme } from '@mui/material/styles';

const SelectionHeader = ({ cardId, nickname }) => {
  const { t } = useTranslation();
  const theme = useTheme();
  const navigate = useNavigate();

  const cancel = () => {
    navigate('/cards/register', {
      state: { registerCard: { actionData: {}, cardId, nickname } },
    });
  };

  return (
    <Grid container size={12} sx={{
      backgroundColor: theme.palette.primary.main,
      padding: '10px',
      position: 'sticky',
      top: '0',
      zIndex: '1000',
    }}>
      <Grid
        size={12}
        sx={{
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
        }}
      >
        <Typography>
          {t('recordings.selection-header.title')}
        </Typography>
        <Button
          color="secondary"
          onClick={cancel}
          size="small"
          variant="contained"
        >
          {t('general.buttons.cancel')}
        </Button>
      </Grid>
    </Grid>
  );
};

export default SelectionHeader;
