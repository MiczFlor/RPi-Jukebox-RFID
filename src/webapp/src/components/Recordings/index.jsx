import {
  Route,
  Routes,
} from 'react-router-dom';

import RecordingsOverview from './overview';

const Recordings = () => (
  <Routes>
    <Route
      index
      element={<RecordingsOverview />}
    />
  </Routes>
);

export default Recordings;
