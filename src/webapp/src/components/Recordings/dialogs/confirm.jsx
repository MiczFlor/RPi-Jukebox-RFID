import { useTranslation } from 'react-i18next';

import Button from '@mui/material/Button';
import Dialog from '@mui/material/Dialog';
import DialogActions from '@mui/material/DialogActions';
import DialogContent from '@mui/material/DialogContent';
import DialogContentText from '@mui/material/DialogContentText';
import DialogTitle from '@mui/material/DialogTitle';

// pending: { kind: 'delete' | 'purge', recording } or null
const RecordingConfirmDialog = ({ pending, onClose, onConfirm }) => {
  const { t } = useTranslation();
  const kind = pending?.kind;
  const cardIds = pending?.recording?.card_ids || [];

  const description = () => {
    if (!kind) return '';
    if (kind === 'delete' && cardIds.length > 0) {
      return t('recordings.dialogs.delete.description-cards', { cards: cardIds.join(', ') });
    }
    return t(`recordings.dialogs.${kind}.description`);
  };

  return (
    <Dialog
      open={Boolean(pending)}
      onClose={onClose}
      aria-labelledby="recording-dialog-title"
      aria-describedby="recording-dialog-description"
    >
      <DialogTitle id="recording-dialog-title">
        {kind && t(`recordings.dialogs.${kind}.title`)}
      </DialogTitle>
      <DialogContent>
        <DialogContentText id="recording-dialog-description">
          {description()}
        </DialogContentText>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} color="primary" autoFocus>
          {t('general.buttons.cancel')}
        </Button>
        <Button onClick={onConfirm} color="secondary">
          {t('general.buttons.delete')}
        </Button>
      </DialogActions>
    </Dialog>
  );
};

export default RecordingConfirmDialog;
