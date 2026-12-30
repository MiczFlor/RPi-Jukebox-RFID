import { render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';

import RecorderStatus from './status';

vi.mock('react-i18next', () => ({
  useTranslation: () => ({
    t: (key, options) => (options ? `${key} ${JSON.stringify(options)}` : key),
  }),
}));

test('nothing is shown while the recorder is idle or unknown', () => {
  const { container, rerender } = render(<RecorderStatus state={{ state: 'idle' }} />);
  expect(container).toBeEmptyDOMElement();

  rerender(<RecorderStatus state={undefined} />);
  expect(container).toBeEmptyDOMElement();
});

test('a recording shows its elapsed and maximum time', () => {
  render(<RecorderStatus state={{ state: 'recording', elapsed_sec: 65, max_duration_sec: 300 }} />);

  expect(screen.getByText('recordings.status-line.recording {"elapsed":"1:05","max":"5:00"}'))
    .toBeInTheDocument();
});

test('other active states are described', () => {
  render(<RecorderStatus state={{ state: 'erase_confirm', elapsed_sec: 0, max_duration_sec: 300 }} />);

  expect(screen.getByText(/^recordings\.status-line\.erase_confirm/)).toBeInTheDocument();
});
