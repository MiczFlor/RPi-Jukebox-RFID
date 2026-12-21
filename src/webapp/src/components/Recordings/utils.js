const DAY_MS = 24 * 60 * 60 * 1000;

const pad = value => String(value).padStart(2, '0');

const formatDuration = (seconds = 0) => {
  const total = Math.max(0, Math.round(Number(seconds) || 0));
  return `${Math.floor(total / 60)}:${pad(total % 60)}`;
};

// `created` is a local ISO timestamp without a timezone, e.g. 2026-12-21T15:30:12
const formatCreated = (created, locale) => {
  const date = new Date(created);
  if (!created || Number.isNaN(date.getTime())) return created || '';
  return date.toLocaleString(locale, { dateStyle: 'medium', timeStyle: 'short' });
};

const daysUntil = (isoDate, now = Date.now()) => {
  const time = isoDate ? new Date(isoDate).getTime() : NaN;
  if (Number.isNaN(time)) return null;
  return Math.max(0, Math.ceil((time - now) / DAY_MS));
};

const recordingsByFolder = recordings => Object.fromEntries(
  (recordings || [])
    .filter(({ folder }) => folder)
    .map(recording => [recording.folder, recording])
);

// Library folder of a card that plays a recording, otherwise undefined
const recordingFolderOfCard = (card = {}) => {
  if (card.from_alias !== 'play_recording') return undefined;
  const { args, kwargs } = card.action || {};
  if (kwargs?.folder) return kwargs.folder;
  return Array.isArray(args) ? args[0] : args;
};

const recordingLabel = (recording, t, locale) => (
  recording
    ? t('cards.list.recording', {
        created: formatCreated(recording.created, locale),
        duration: formatDuration(recording.duration_sec),
      })
    : t('cards.list.recording-missing')
);

const recordingStatus = (recording, t) => {
  if (recording.status === 'trash') {
    const days = daysUntil(recording.purge_at);
    return days === null
      ? t('recordings.status.trash-kept')
      : t('recordings.status.trash', { count: days });
  }
  if (recording.status === 'assigned') {
    return t('recordings.status.assigned', { cards: recording.card_ids.join(', ') });
  }
  return t('recordings.status.unassigned');
};

export {
  daysUntil,
  formatCreated,
  formatDuration,
  recordingFolderOfCard,
  recordingLabel,
  recordingsByFolder,
  recordingStatus,
};
