import { Download, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type DonorDonation,
  cursorParam,
  eraseDonorAccount,
  exportDonorData,
  listDonorDonations,
} from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  EmptyState,
  LoadingBlock,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  fieldInputClass,
} from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { formatDate, toLocale } from '../../utils/format';

export function DonorHistoryPrivacyTab() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);
  const { clearLocalSession } = useAuth();

  const [donations, setDonations] = useState<DonorDonation[]>([]);
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [eraseOpen, setEraseOpen] = useState(false);
  const [eraseConfirm, setEraseConfirm] = useState('');

  const keyword = t('donor.history.eraseKeyword');

  const fetchDonations = useCallback(
    async (cursor?: string, append = false) => {
      if (!append) {
        setLoading(true);
      }
      try {
        const res = await listDonorDonations(cursor);
        setDonations((prev) => (append ? [...prev, ...res.results] : res.results));
        setNextCursor(cursorParam(res.next));
      } catch (err) {
        setError(extractErrorMessage(err, t('common.errorGeneric')));
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void fetchDonations();
  }, [fetchDonations]);

  const handleExport = async () => {
    setBusy(true);
    setError(null);
    try {
      const payload = await exportDonorData();
      const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'metsie-maya-donor-export.json';
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleErase = async () => {
    if (eraseConfirm.trim().toUpperCase() !== keyword) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await eraseDonorAccount();
      setEraseOpen(false);
      clearLocalSession();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      <Card className="space-y-4">
        <h2 className="text-base font-semibold text-[var(--color-ink)]">
          {t('donor.history.donationsTitle')}
        </h2>
        {loading ? <LoadingBlock /> : null}
        {!loading && donations.length === 0 ? (
          <EmptyState title={t('donor.history.emptyDonations')} />
        ) : null}

        {donations.length > 0 ? (
          <ul className="divide-y divide-[var(--color-border)] rounded-xl border border-[var(--color-border)]">
            {donations.map((don) => (
              <li
                key={don.id}
                className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm"
              >
                <div className="flex items-center gap-2.5">
                  <BloodGroupBadge group={don.blood_group_at_donation} />
                  <span className="font-medium text-[var(--color-ink)]">{don.hospital_name}</span>
                </div>
                <span className="tabular-nums text-xs text-[var(--color-ink-muted)]">
                  {formatDate(don.donated_at, locale)}
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {nextCursor ? (
          <SecondaryButton type="button" onClick={() => void fetchDonations(nextCursor, true)}>
            {t('common.loadMore')}
          </SecondaryButton>
        ) : null}
      </Card>

      <Card className="space-y-4">
        <h2 className="text-base font-semibold text-[var(--color-ink)]">
          {t('donor.history.privacyTitle')}
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-3 rounded-xl border border-[var(--color-border)] p-4">
            <p className="text-sm text-[var(--color-ink-muted)]">
              {t('donor.history.exportDesc')}
            </p>
            <SecondaryButton type="button" disabled={busy} onClick={() => void handleExport()}>
              <Download className="h-4 w-4" aria-hidden="true" />
              <span>{t('donor.history.exportBtn')}</span>
            </SecondaryButton>
          </div>
          <div className="space-y-3 rounded-xl border border-[var(--color-crimson)]/25 bg-[var(--color-crimson-soft)]/50 p-4">
            <p className="text-sm text-[var(--color-ink-muted)]">
              {t('donor.history.eraseDesc')}
            </p>
            <PrimaryButton type="button" onClick={() => setEraseOpen(true)}>
              <Trash2 className="h-4 w-4" aria-hidden="true" />
              <span>{t('donor.history.eraseBtn')}</span>
            </PrimaryButton>
          </div>
        </div>
      </Card>

      <ModalDialog
        open={eraseOpen}
        title={t('donor.history.eraseConfirmTitle')}
        onClose={() => setEraseOpen(false)}
      >
        <div className="space-y-4">
          <p className="text-sm text-[var(--color-ink-muted)]">
            {t('donor.history.eraseConfirmPrompt')}
          </p>
          <input
            type="text"
            value={eraseConfirm}
            onChange={(e) => setEraseConfirm(e.target.value)}
            placeholder={keyword}
            className={fieldInputClass}
          />
          <div className="flex justify-end gap-2">
            <SecondaryButton type="button" onClick={() => setEraseOpen(false)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton
              type="button"
              disabled={eraseConfirm.trim().toUpperCase() !== keyword}
              loading={busy}
              onClick={() => void handleErase()}
            >
              {t('donor.history.eraseBtn')}
            </PrimaryButton>
          </div>
        </div>
      </ModalDialog>
    </div>
  );
}
