import { useTranslation } from 'react-i18next';

import {
  Avatar,
  Box,
  IconButton,
  List,
  ListItem,
  ListItemAvatar,
  ListItemText,
  Typography,
} from '@mui/material';

import AddCardIcon from '@mui/icons-material/AddCard';
import DeleteForeverIcon from '@mui/icons-material/DeleteForever';
import DeleteIcon from '@mui/icons-material/Delete';
import MicIcon from '@mui/icons-material/Mic';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import RestoreFromTrashIcon from '@mui/icons-material/RestoreFromTrash';

import {
  formatCreated,
  formatDuration,
  recordingStatus,
} from './utils';

const Action = ({ label, icon: Icon, onClick }) => (
  <IconButton aria-label={label} title={label} onClick={onClick}>
    <Icon />
  </IconButton>
);

const RecordingsList = ({
  recordings,
  isSelecting = false,
  onAssign,
  onDelete,
  onPlay,
  onPurge,
  onRestore,
}) => {
  const { t, i18n } = useTranslation();

  if (!recordings.length) {
    return <Typography>{t('recordings.list.empty')}</Typography>;
  }

  return (
    <List sx={{ width: '100%' }}>
      {recordings.map(recording => (
        <ListItem disablePadding key={recording.id} sx={{ flexWrap: 'wrap' }}>
          <ListItemAvatar>
            <Avatar>
              <MicIcon />
            </Avatar>
          </ListItemAvatar>
          <ListItemText
            primary={`${formatCreated(recording.created, i18n?.language)} · ${formatDuration(recording.duration_sec)}`}
            secondary={recordingStatus(recording, t)}
          />
          <Box sx={{ display: 'flex' }}>
            {recording.status === 'trash'
              ? <>
                  <Action
                    label={t('recordings.list.restore')}
                    icon={RestoreFromTrashIcon}
                    onClick={() => onRestore(recording)}
                  />
                  <Action
                    label={t('recordings.list.purge')}
                    icon={DeleteForeverIcon}
                    onClick={() => onPurge(recording)}
                  />
                </>
              : <>
                  <Action
                    label={t('recordings.list.play')}
                    icon={PlayArrowIcon}
                    onClick={() => onPlay(recording)}
                  />
                  <Action
                    label={t('recordings.list.assign')}
                    icon={AddCardIcon}
                    onClick={() => onAssign(recording)}
                  />
                  {!isSelecting &&
                    <Action
                      label={t('recordings.list.delete')}
                      icon={DeleteIcon}
                      onClick={() => onDelete(recording)}
                    />
                  }
                </>
            }
          </Box>
        </ListItem>
      ))}
    </List>
  );
};

export default RecordingsList;
