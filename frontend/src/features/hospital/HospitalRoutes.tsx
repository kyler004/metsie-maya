import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type HospitalRequest,
  type HospitalSummary,
  getHospitalSummary,
  listHospitalQueue,
  listHospitalRequests,
} from '../../api/endpoints';
import { MfaSetupPanel, StaffLoginView } from '../../components/StaffLoginView';
import { AlertBanner, LoadingBlock, StatTile } from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { useVisibilityPolling } from '../../hooks/useVisibilityPolling';
import { HospitalQueueTab } from './HospitalQueueTab';
import { HospitalNewRequestTab, HospitalRequestsTab } from './HospitalRequestsTab';

type HospitalTab = 'queue' | 'requests' | 'new' | 'security';

export default function HospitalRoutes() {
  const { t } = useTranslation();
  const { user, bootstrapping, bootstrapAttempted, bootstrapSession } = useAuth();

  const [tab, setTab] = useState<HospitalTab>('queue');
  const [selectedRequestId, setSelectedRequestId] = useState<string | null>(null);
  const [summary, setSummary] = useState<HospitalSummary | null>(null);
  const [queue, setQueue] = useState<HospitalRequest[]>([]);
  const [requests, setRequests] = useState<HospitalRequest[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!user && !bootstrapAttempted) {
      void bootstrapSession();
    }
  }, [user, bootstrapAttempted, bootstrapSession]);

  const isHospitalStaff = Boolean(user && user.role === 'HOSPITAL_STAFF');

  const refreshAll = useCallback(
    async (signal?: AbortSignal) => {
      if (!isHospitalStaff) {
        return;
      }
      try {
        const [sum, q, reqs] = await Promise.all([
          getHospitalSummary(signal),
          listHospitalQueue(undefined, signal),
          listHospitalRequests(undefined, undefined, signal),
        ]);
        setSummary(sum);
        setQueue(q.results);
        setRequests(reqs.results);
        setError(null);
      } catch (err) {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
          throw err;
        }
      }
    },
    [isHospitalStaff, t],
  );

  useVisibilityPolling(refreshAll, { intervalMs: 10_000, enabled: isHospitalStaff });

  if (bootstrapping && !user) {
    return <LoadingBlock />;
  }

  if (!isHospitalStaff) {
    return <StaffLoginView expectedRole="HOSPITAL_STAFF" titleKey="auth.staffTitle" />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-ink)]">
            {t('hospital.title')}
          </h1>
          <p className="text-xs text-[var(--color-ink-muted)]">{t('common.pollingHint')}</p>
        </div>
      </div>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {summary ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <StatTile
            label={t('hospital.summary.pending')}
            value={summary.pending_approval_count}
            tone="caution"
          />
          <StatTile
            label={t('hospital.summary.active')}
            value={summary.active_requests_count}
            tone="crimson"
          />
          <StatTile label={t('hospital.summary.paused')} value={summary.paused_requests_count} />
          <StatTile
            label={t('hospital.summary.fulfilled')}
            value={summary.fulfilled_requests_count}
            tone="verified"
          />
          <StatTile label={t('hospital.summary.pledges')} value={summary.total_active_pledges} />
          <StatTile
            label={t('hospital.summary.donations')}
            value={summary.total_completed_donations}
            tone="verified"
          />
        </div>
      ) : null}

      <div
        role="tablist"
        className="flex gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-2"
      >
        {(['queue', 'requests', 'new', 'security'] as const).map((key) => (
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
            {t(`hospital.tabs.${key}`)}
          </button>
        ))}
      </div>

      {tab === 'queue' ? (
        <HospitalQueueTab queue={queue} onChanged={() => refreshAll()} />
      ) : null}
      {tab === 'requests' ? (
        <HospitalRequestsTab
          requests={requests}
          onChanged={() => refreshAll()}
          initialSelectedId={selectedRequestId}
          onClearSelected={() => setSelectedRequestId(null)}
        />
      ) : null}
      {tab === 'new' ? (
        <HospitalNewRequestTab
          onCreated={(created) => {
            setSelectedRequestId(created.id);
            setTab('requests');
            void refreshAll();
          }}
        />
      ) : null}
      {tab === 'security' ? <MfaSetupPanel /> : null}
    </div>
  );
}
