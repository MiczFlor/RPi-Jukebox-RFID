import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useTranslation } from 'react-i18next';

import {
  Button,
  CardActions,
} from '@mui/material';

import CardsDeleteDialog from '../dialogs/delete';
import request from '../../../utils/request';
import {
  getActionAndCommand,
  getArgsValues
} from '../utils';

const ActionsControls = ({
  actionData,
  cardId,
  nickname,
  isNicknameOnlyChange = false,
}) => {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { '*': path } = useParams();
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);

  const saveNickname = () => request('setCardNickname', {
    card_id: cardId.toString(),
    nickname,
  });

  const registerCard = () => {
    const args = getArgsValues(actionData);
    const { command: cmd_alias } = getActionAndCommand(actionData);

    const kwargs = {
      card_id: cardId.toString(),
      cmd_alias,
      overwrite: true,
      ...(args.length && { args }),
      ...(nickname !== undefined && { nickname }),
    };

    return request('registerCard', kwargs);
  };

  const handleSave = async () => {
    // Registering rewrites the whole entry, which would drop options only set in the card database
    const { error } = await (isNicknameOnlyChange ? saveNickname() : registerCard());

    if (error) {
      return console.error(error);
    }

    navigate('../');
  };

  const handleDeleteCard = async () => {
    const { error } = await request('deleteCard', { card_id: cardId });

    // TODO: Better Error handling in frontend
    if (error) {
      return console.error(error);
    }

    navigate('/cards');
  };

  return (
    <>
      <CardActions
        sx={{
          marginTop: '40px',
          justifyContent: path === 'register' ? 'flex-end' : 'space-between'
        }}
      >
        {path !== 'register' &&
          <Button
            color="secondary"
            size="small"
            onClick={() => setDeleteDialogOpen(true)}
          >
            {t('general.buttons.delete')}
          </Button>
        }
        <Button
          color="primary"
          onClick={handleSave}
          size="small"
        >
          {t('general.buttons.save')}
        </Button>
      </CardActions>
      <CardsDeleteDialog
        open={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        doDelete={handleDeleteCard}
        cardId={nickname ? `${nickname} (${cardId})` : cardId}
      />
    </>
  );
};

export default ActionsControls;
