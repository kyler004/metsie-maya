import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type DonorAlert,
  type DonorPledgeCreated,
  acceptDonorAlert,
  cursorParam,
  declineDonorAlert,
  listDonorAlerts,
} from '../../api/endpoints';
import { QrCodeBox } from '../../components/QrCodeBox';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  EmptyState,
  LoadingBlock,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
  UrgencyBadge,
} from '../../components/ui';
import { formatDateTime, toLocale } from '../../utils/format';

export function DonorAlertsTab() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [statusFilter, setStatusFilter] = useState<string>('');
  const [alerts, setAlerts] = useState<DonorAlert[]>([]);
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [acceptTarget, setAcceptTarget] = useState<DonorAlert | null>(null);
  const [selfCheck, setSelfCheck] = useState(false);
  const [createdPledge, setCreatedPledge] = useState<DonorPledgeCreated | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const fetchAlerts = useCallback(
    async (cursor?: string, append = false) => {
      if (!append) {
        setLoading(true);
      }
      try {
        const res = await listDonorAlerts(statusFilter || undefined, cursor);
        setAlerts((prev) => (append ? [...prev, ...res.results] : res.results));
        setNextCursor(cursorParam(res.next));
        setError(null);
      } catch (err) {
        setError(extractErrorMessage(err, t('common.errorGeneric')));
      } finally {
        setLoading(false);
      }
    },
    [statusFilter, t],
  );

  useEffect(() => {
    void fetchAlerts();
  }, [fetchAlerts]);

  const handleAccept = async () => {
    if (!acceptTarget || !selfCheck) {
      return;
    }
    setBusyId(acceptTarget.id);
    setError(null);
    try {
      const pledge = await acceptDonorAlert(acceptTarget.id, true);
      setAcceptTarget(null);
      setSelfCheck(false);
      setCreatedPledge(pledge);
      await fetchAlerts();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusyId(null);
    }
  };

  const handleDecline = async (alertId: string) => {
    setBusyId(alertId);
    setError(null);
    try {
      await declineDonorAlert(alertId);
      await fetchAlerts();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(['', 'PENDING', 'ACCEPTED', 'DECLINED', 'CANCELLED'] as const).map((st) => (
            <button
              key={st || 'ALL'}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`min-h-9 rounded-full px-3 text-xs font-medium transition-colors ${
                statusFilter === st
                  ? 'bg-[var(--color-crimson)] text-white'
                  : 'border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-ink-muted)] hover:bg-slate-50'
              }`}
            >
              {st ? t(`status.${st}`) : t('common.all')}
            </button>
          ))}
        </div>
        <SecondaryButton type="button" onClick={() => void fetchAlerts()}>
          {t('common.refresh')}
        </SecondaryButton>
      </div>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {loading ? <LoadingBlock /> : null}

      {!loading && alerts.length === 0 ? (
        <EmptyState title={t('donor.alerts.empty')} description={t('donor.alerts.emptyDesc')} />
      ) : null}

      <div className="space-y-3">
        {alerts.map((alert) => (
          <Card key={alert.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <BloodGroupBadge group={alert.blood_group_needed} />
                  <UrgencyBadge urgency={alert.urgency} />
                  <StatusBadge status={alert.response_status} />
                </div>
                <h3 className="text-base font-semibold text-[var(--color-ink)]">
                  {alert.hospital_name}
                </h3>
                <p className="text-xs text-[var(--color-ink-muted)]">
                  {alert.hospital_address}
                  {alert.distance_band ? ` · ${alert.distance_band}` : ''}
                </p>
              </div>
              <span className="tabular-nums text-xs text-[var(--color-ink-muted)]">
                {formatDateTime(alert.sent_at, locale)}
              </span>
            </div>

            {alert.notes_public ? (
              <p className="text-sm text-[var(--color-ink-muted)]">{alert.notes_public}</p>
            ) : null}

            {alert.response_status === 'PENDING' && alert.request_status === 'ACTIVE' ? (
              <div className="flex flex-wrap gap-2 pt-1">
                <PrimaryButton
                  type="button"
                  onClick={() => {
                    setAcceptTarget(alert);
                    setSelfCheck(false);
                  }}
                >
                  {t('donor.alerts.accept')}
                </PrimaryButton>
                <SecondaryButton
                  type="button"
                  disabled={busyId === alert.id}
                  onClick={() => void handleDecline(alert.id)}
                >
                  {t('donor.alerts.decline')}
                </SecondaryButton>
              </div>
            ) : null}
          </Card>
        ))}
      </div>

      {nextCursor ? (
        <div className="flex justify-center">
          <SecondaryButton type="button" onClick={() => void fetchAlerts(nextCursor, true)}>
            {t('common.loadMore')}
          </SecondaryButton>
        </div>
      ) : null}

      <ModalDialog
        open={Boolean(acceptTarget)}
        title={t('donor.alerts.selfCheckTitle')}
        onClose={() => setAcceptTarget(null)}
      >
        <div className="space-y-4">
          {acceptTarget ? (
            <div className="text-sm text-[var(--color-ink-muted)]">
              <strong className="text-[var(--color-ink)]">{acceptTarget.hospital_name}</strong> ·{' '}
              {acceptTarget.blood_group_needed}
            </div>
          ) : null}
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-[var(--color-border)] bg-slate-50 p-3 text-sm text-[var(--color-ink)]">
            <input
              type="checkbox"
              checked={selfCheck}
              onChange={(e) => setSelfCheck(e.target.checked)}
              className="mt-0.5 h-5 w-5 accent-[var(--color-crimson)]"
            />
            <span>{t('donor.alerts.selfCheckConfirm')}</span>
          </label>
          <div className="flex justify-end gap-2">
            <SecondaryButton type="button" onClick={() => setAcceptTarget(null)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton
              type="button"
              disabled={!selfCheck}
              loading={busyId === acceptTarget?.id}
              onClick={() => void handleAccept()}
            >
              {t('common.confirm')}
            </PrimaryButton>
          </div>
        </div>
      </ModalDialog>

      <ModalDialog
        open={Boolean(createdPledge)}
        title={t('donor.alerts.pinReadyTitle')}
        onClose={() => setCreatedPledge(null)}
      >
        {createdPledge ? (
          <div className="space-y-4">
            <p className="text-sm text-[var(--color-ink-muted)]">
              {t('donor.alerts.pinReadyBody')}
            </p>
            <QrCodeBox
              value={createdPledge.qr_payload}
              displayCode={createdPledge.checkin_code}
              label={createdPledge.hospital_name}
            />
            <p className="text-center text-xs text-[var(--color-ink-muted)]">
              {createdPledge.hospital_address}
            </p>
            <div className="flex justify-end">
              <PrimaryButton type="button" onClick={() => setCreatedPledge(null)}>
                {t('common.close')}
              </PrimaryButton>
            </div>
          </div>
        ) : null}
      </ModalDialog>
    </div>
  );
}
