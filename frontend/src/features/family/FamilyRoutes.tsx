import { Route, Routes } from 'react-router-dom';

import { FamilyTicketFormPage } from './FamilyTicketFormPage';
import { FamilyTrackPage } from './FamilyTrackPage';

export default function FamilyRoutes({ mode = 'request' }: { mode?: 'request' | 'track' }) {
  if (mode === 'track') {
    return (
      <Routes>
        <Route path=":token" element={<FamilyTrackPage />} />
        <Route path="*" element={<FamilyTrackPage />} />
      </Routes>
    );
  }
  return (
    <Routes>
      <Route index element={<FamilyTicketFormPage />} />
      <Route path="*" element={<FamilyTicketFormPage />} />
    </Routes>
  );
}
