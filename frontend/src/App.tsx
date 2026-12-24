import { Suspense, lazy } from 'react';
import { Route, Routes } from 'react-router-dom';

import { Layout } from './components/Layout';
import HomePage from './features/home/HomePage';

const DonorRoutes = lazy(() => import('./features/donor/DonorRoutes'));
const FamilyRoutes = lazy(() => import('./features/family/FamilyRoutes'));
const HospitalRoutes = lazy(() => import('./features/hospital/HospitalRoutes'));
const AdminRoutes = lazy(() => import('./features/admin/AdminRoutes'));

export function App() {
  return (
    <Suspense
      fallback={
        <div className="flex min-h-screen items-center justify-center bg-[var(--color-canvas)] text-sm text-[var(--color-ink-muted)]">
          Loading…
        </div>
      }
    >
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="donor/*" element={<DonorRoutes />} />
          <Route path="request/*" element={<FamilyRoutes />} />
          <Route path="track/*" element={<FamilyRoutes />} />
          <Route path="hospital/*" element={<HospitalRoutes />} />
          <Route path="admin/*" element={<AdminRoutes />} />
          <Route path="*" element={<HomePage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}

export default App;
