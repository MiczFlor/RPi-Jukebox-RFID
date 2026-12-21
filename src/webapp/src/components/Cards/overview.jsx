import { useContext, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import AddIcon from '@mui/icons-material/Add';
import CardsList from './list';
import CircularProgress from '@mui/material/CircularProgress';
import Fab from '@mui/material/Fab';
import Grid from '@mui/material/Grid';
import Typography from '@mui/material/Typography';
import { useTheme } from '@mui/material/styles';

import Header from '../Header';
import PubSubContext from '../../context/pubsub/context';
import request from '../../utils/request';

const CardsOverview = () => {
  const navigate = useNavigate();
  const theme = useTheme();
  const { t } = useTranslation();
  const { state: pubsub = {} } = useContext(PubSubContext);
  const cardsChanged = pubsub['cards.database.has_changed'];
  const recordingsChanged = pubsub['recorder.recordings.has_changed'];

  const [data, setData] = useState({});
  const [recordings, setRecordings] = useState([]);
  const [error, setError] = useState(null);
  const [isLoading, setIsLoading] = useState(true);

  const openRegisterCard = () => {
    navigate('register');
  };

  useEffect(() => {
    let isCurrent = true;

    const loadCardList = async () => {
      const [cards, recordingList] = await Promise.all([
        request('cardsList'),
        request('listRecordings'),
      ]);
      if (!isCurrent) return;

      setIsLoading(false);
      if (cards.result) {
        setData(cards.result);
        setError(null);
      }
      if (cards.error) setError(cards.error);
      setRecordings(recordingList.result || []);
    };

    loadCardList();
    return () => {
      isCurrent = false;
    };
  }, [cardsChanged, recordingsChanged]);

  return (
    <Grid container id="cards" size={12}>
      <Header title={t('cards.overview.cards')} />
      <Grid
        container
        size={12}
        spacing={1}
        sx={{
          display: 'flex',
          justifyContent: 'center',
        }}
      >
        {isLoading
          ? <CircularProgress />
          : <CardsList cardsList={data} recordings={recordings} />
        }
        {error &&
          <Typography>{t('cards.overview.loading-error')}</Typography>
        }
      </Grid>
      <Fab
        aria-label={t('cards.overview.register-card')}
        color="primary"
        onClick={openRegisterCard}
        sx={{
          position: 'fixed',
          bottom: '76px',
          right: theme.spacing(2),
        }}
      >
        <AddIcon />
      </Fab>
    </Grid>
  );
};

export default CardsOverview;
