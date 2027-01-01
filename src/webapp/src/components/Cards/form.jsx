import { useTranslation } from 'react-i18next';

import {
  Avatar,
  Card,
  CardContent,
  CardHeader,
  Grid,
  TextField,
  Typography
} from '@mui/material';
import BookmarkIcon from '@mui/icons-material/Bookmark';

import Header from '../Header';
import ActionsControls from './controls/actions-controls';
import ControlsSelector from './controls/controls-selector';

const InfoNoCardSwiped = () => {
  const { t } = useTranslation();

  return (
    <Typography>
      {`⚠️ ${t('cards.form.no-card-swiped')}`}
    </Typography>
  );
};

const CardsForm = ({
  title,
  cardId,
  actionData,
  setActionData,
  nickname,
  setNickname,
  isNicknameOnlyChange = false,
}) => {
  const { t } = useTranslation();

  return (
    <>
      <Header title={title} backLink="/cards" />
      <Grid container size={12}>
        <Grid size={12}>
          <Card elevation={0}>
            <CardHeader
              avatar={
                <Avatar aria-label={t('cards.form.no-card-swiped')}>
                  <BookmarkIcon />
                </Avatar>
              }
              title={
                cardId
                  ? cardId
                  : t('cards.form.no-card-id')
              }
            />
            <CardContent>
              {cardId &&
                <>
                  <TextField
                    fullWidth
                    helperText={t('cards.form.nickname-help')}
                    label={t('cards.form.nickname')}
                    onChange={(event) => setNickname(event.target.value)}
                    slotProps={{ htmlInput: { maxLength: 60 } }}
                    sx={{ marginBottom: '20px' }}
                    value={nickname ?? ''}
                  />
                  <Grid container sx={{ alignItems: 'center' }}>
                    <ControlsSelector
                      actionData={actionData}
                      setActionData={setActionData}
                      cardId={cardId}
                      nickname={nickname}
                    />
                  </Grid>
                  <ActionsControls
                    actionData={actionData}
                    cardId={cardId}
                    nickname={nickname}
                    isNicknameOnlyChange={isNicknameOnlyChange}
                  />
                </>
              }
              {!cardId && <InfoNoCardSwiped />}
            </CardContent>
          </Card>
        </Grid>
      </Grid>
    </>
  );
};



export default CardsForm;
