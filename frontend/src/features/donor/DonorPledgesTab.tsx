import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type DonorPledge,
  cancelDonorPledge,
  cursorParam,
  listDonorPledges,
} from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  EmptyState,
  LoadingBlock,
  SecondaryButton,
  StatusBadge,
  UrgencyBadge,
} from '../../components/ui';
import { formatDateTime, toLocale } from '../../utils/format';

export function DonorPledgesTab() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [pledges, setPledges] = useState<DonorPledge[]>([]);
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; msg: string } | null>(null);

  const fetchPledges = useCallback(
    async (cursor?: string, append = false) => {
      if (!append) {
        setLoading(true);
      }
      try {
        const res = await listDonorPledges(cursor);
        setPledges((prev) => (append ? [...prev, ...res.results] : res.results));
        setNextCursor(cursorParam(res.next));
      } catch (err) {
        setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void fetchPledges();
  }, [fetchPledges]);

  const handleCancel = async (id: string) => {
    setBusyId(id);
    setFeedback(null);
    try {
      await cancelDonorPledge(id);
      setFeedback({ tone: 'success', msg: t('donor.pledges.cancelled') });
      await fetchPledges();
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="space-y-4">
      {feedback ? (
        <AlertBanner
          tone={feedback.tone}
          message={feedback.msg}
          onDismiss={() => setFeedback(null)}
        />
      ) : null}

      {loading ? <LoadingBlock /> : null}

      {!loading && pledges.length === 0 ? <EmptyState title={t('donor.pledges.empty')} /> : null}

      <div className="space-y-3">
        {pledges.map((pledge) => (
          <Card key={pledge.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <BloodGroupBadge group={pledge.blood_group_needed} />
                  <UrgencyBadge urgency={pledge.urgency} />
                  <StatusBadge status={pledge.status} />
                </div>
                <h3 className="text-base font-semibold text-[var(--color-ink)]">
                  {pledge.hospital_name}
                </h3>
                <p className="text-xs text-[var(--color-ink-muted)]">
                  {pledge.hospital_address}
                  {pledge.distance_band ? ` · ${pledge.distance_band}` : ''}
                </p>
              </div>
              <span className="tabular-nums text-xs text-[var(--color-ink-muted)]">
                {formatDateTime(pledge.created_at, locale)}
              </span>
            </div>

            {pledge.status === 'PLEDGED' || pledge.status === 'CHECKED_IN' ? (
              <div className="pt-1">
                <SecondaryButton
                  type="button"
                  disabled={busyId === pledge.id}
                  onClick={() => void handleCancel(pledge.id)}
                >
                  {t('donor.pledges.cancel')}
                </SecondaryButton>
              </div>
            ) : null}
          </Card>
        ))}
      </div>

      {nextCursor ? (
        <div className="flex justify-center">
          <SecondaryButton type="button" onClick={() => void fetchPledges(nextCursor, true)}>
            {t('common.loadMore')}
          </SecondaryButton>
        </div>
      ) : null}
    </div>
  );
}
