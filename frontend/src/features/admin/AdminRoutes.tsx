import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type AdminCity,
  type AdminHospital,
  type AdminSummary,
  getAdminSummary,
  listAdminCities,
  listAdminHospitals,
} from '../../api/endpoints';
import { MfaSetupPanel, StaffLoginView } from '../../components/StaffLoginView';
import { AlertBanner, LoadingBlock, StatTile } from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { useVisibilityPolling } from '../../hooks/useVisibilityPolling';
import { AdminAuditLogsTab } from './AdminAuditLogsTab';
import { AdminCitiesTab } from './AdminCitiesTab';
import { AdminHospitalsTab } from './AdminHospitalsTab';

type AdminTab = 'hospitals' | 'audit' | 'cities' | 'security';

export default function AdminRoutes() {
  const { t } = useTranslation();
  const { user, bootstrapping, bootstrapAttempted, bootstrapSession } = useAuth();

  const [tab, setTab] = useState<AdminTab>('hospitals');
  const [summary, setSummary] = useState<AdminSummary | null>(null);
  const [hospitals, setHospitals] = useState<AdminHospital[]>([]);
  const [cities, setCities] = useState<AdminCity[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user && !bootstrapAttempted) {
      void bootstrapSession();
    }
  }, [user, bootstrapAttempted, bootstrapSession]);

  const isAdmin = Boolean(user && user.role === 'PLATFORM_ADMIN');

  const refreshAll = useCallback(
    async (signal?: AbortSignal) => {
      if (!isAdmin) {
        return;
      }
      try {
        const [sum, hosps, cts] = await Promise.all([
          getAdminSummary(signal),
          listAdminHospitals(undefined, undefined, signal),
          listAdminCities(undefined, signal),
        ]);
        setSummary(sum);
        setHospitals(hosps.results);
        setCities(cts.results);
        setError(null);
      } catch (err) {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
          throw err;
        }
      }
    },
    [isAdmin, t],
  );

  useVisibilityPolling(refreshAll, { intervalMs: 10_000, enabled: isAdmin });

  if (bootstrapping && !user) {
    return <LoadingBlock />;
  }

  if (!isAdmin) {
    return <StaffLoginView expectedRole="PLATFORM_ADMIN" titleKey="auth.adminTitle" />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-ink)]">
          {t('admin.title')}
        </h1>
        <p className="text-xs text-[var(--color-ink-muted)]">{t('common.pollingHint')}</p>
      </div>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {summary ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <StatTile label={t('admin.summary.citiesActive')} value={summary.cities_active} />
          <StatTile
            label={t('admin.summary.hospitalsVerified')}
            value={summary.hospitals_verified}
            tone="verified"
          />
          <StatTile
            label={t('admin.summary.hospitalsPending')}
            value={summary.hospitals_pending}
            tone="caution"
          />
          <StatTile
            label={t('admin.summary.hospitalsSuspended')}
            value={summary.hospitals_suspended}
            tone="crimson"
          />
          <StatTile
            label={t('admin.summary.donorsAvailable')}
            value={summary.donors_available}
            tone="verified"
          />
          <StatTile label={t('admin.summary.staffUsers')} value={summary.users_hospital_staff} />
        </div>
      ) : null}

      <div
        role="tablist"
        className="flex gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-2"
      >
        {(['hospitals', 'audit', 'cities', 'security'] as const).map((key) => (
          <button
            key={key}
            role="tab"
            type="button"
            aria-selected={tab === key}
            onClick={() => setTab(key)}
            className={`min-h-10 whitespace-nowrap rounded-lg px-3.5 text-sm font-medium transition-colors ${
              tab === key
                ? 'bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]'
                : 'text-[var(--color-ink-muted)] hover:bg-slate-100 hover:text-[var(--color-ink)]'
            }`}
          >
            {t(`admin.tabs.${key}`)}
          </button>
        ))}
      </div>

      {tab === 'hospitals' ? (
        <AdminHospitalsTab hospitals={hospitals} cities={cities} onChanged={() => refreshAll()} />
      ) : null}
      {tab === 'audit' ? <AdminAuditLogsTab /> : null}
      {tab === 'cities' ? <AdminCitiesTab cities={cities} onChanged={() => refreshAll()} /> : null}
      {tab === 'security' ? <MfaSetupPanel /> : null}
    </div>
  );
}
