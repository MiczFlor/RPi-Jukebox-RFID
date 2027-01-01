import { forwardRef, memo } from 'react';
import { Link } from 'react-router-dom';
import { isNil, reject } from 'ramda';
import { useTranslation } from 'react-i18next';

import {
  Avatar,
  List,
  ListItem,
  ListItemAvatar,
  ListItemButton,
  ListItemText,
  Typography
} from '@mui/material';

import BookmarkIcon from '@mui/icons-material/Bookmark';
import MicIcon from '@mui/icons-material/Mic';

import {
  recordingFolderOfCard,
  recordingLabel,
  recordingsByFolder,
} from '../Recordings/utils';

const CardsList = ({ cardsList, recordings = [] }) => {
  const { t, i18n } = useTranslation();
  const byFolder = recordingsByFolder(recordings);

  const describe = (card) => {
    const folder = recordingFolderOfCard(card);
    if (folder !== undefined) {
      return recordingLabel(byFolder[folder], t, i18n?.language);
    }

    return card.from_alias
      ? reject(
          isNil,
          [card.from_alias, card.action.args]
        ).join(', ')
      : card.func;
  };

  const ListItemLink = (cardId) => {
    const card = cardsList[cardId];
    const EditCardLink = forwardRef((props, ref) => {
      return (
        <Link
          ref={ref}
          state={{ id: cardId, ...card }}
          to={`/cards/${cardId}/edit`}
          {...props}
        />
      );
    });
    EditCardLink.displayName = 'EditCardLink';

    const isRecording = recordingFolderOfCard(card) !== undefined;

    return (
      <ListItem disablePadding key={cardId}>
        <ListItemButton component={EditCardLink} nativeButton={false}>
          <ListItemAvatar>
            <Avatar>
              {isRecording ? <MicIcon /> : <BookmarkIcon />}
            </Avatar>
          </ListItemAvatar>
          <ListItemText
            primary={card.nickname || cardId}
            secondary={card.nickname ? `${cardId} · ${describe(card)}` : describe(card)}
          />
        </ListItemButton>
      </ListItem>
    );
  }

  return (
    cardsList && Object.keys(cardsList).length > 0
      ? <List sx={{ width: '100%' }}>
          {Object.keys(cardsList).map(ListItemLink)}
        </List>
      : <Typography>{t('cards.list.no-cards-registered')}</Typography>
  );
}

export default memo(CardsList);
