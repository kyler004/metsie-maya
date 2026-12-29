import { RefreshCw, Search } from 'lucide-react';
import { type FormEvent, useCallback, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router-dom';

import { ApiError, extractErrorMessage } from '../../api/client';
import { type FamilyTicketTrack, trackFamilyTicket } from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  LoadingBlock,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
  UrgencyBadge,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import { useVisibilityPolling } from '../../hooks/useVisibilityPolling';
import { formatDateTime, toLocale } from '../../utils/format';

export function FamilyTrackPage() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);
  const { token } = useParams<{ token: string }>();
  const navigate = useNavigate();

  const [lookupInput, setLookupInput] = useState(token ?? '');
  const [ticket, setTicket] = useState<FamilyTicketTrack | null>(null);
  const [loading, setLoading] = useState(Boolean(token));
  const [error, setError] = useState<string | null>(null);

  const loadTicket = useCallback(
    async (signal: AbortSignal) => {
      if (!token) {
        return;
      }
      try {
        const data = await trackFamilyTicket(token, signal);
        setTicket(data);
        setError(null);
      } catch (err) {
        if ((err as { name?: string })?.name === 'AbortError') {
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          setTicket(null);
          setError(t('family.notFound'));
        } else {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
        }
        throw err;
      } finally {
        setLoading(false);
      }
    },
    [token, t],
  );

  useVisibilityPolling(loadTicket, { intervalMs: 10_000, enabled: Boolean(token) });

  const handleLookup = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = lookupInput.trim();
    if (!cleaned) {
      return;
    }
    const parts = cleaned.split('/track/');
    const parsed = parts.length > 1 ? parts[parts.length - 1].replace(/\/$/, '') : cleaned;
    navigate(`/track/${encodeURIComponent(parsed)}`);
  };

  const progressPct =
    ticket && ticket.target_pledge_count > 0
      ? Math.min(100, Math.round((ticket.active_pledge_count / ticket.target_pledge_count) * 100))
      : 0;

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-ink)]">
            {t('family.trackTitle')}
          </h1>
          {token ? (
            <p className="mt-0.5 text-xs text-[var(--color-ink-muted)]">{t('common.pollingHint')}</p>
          ) : null}
        </div>
        <Link
          to="/request"
          className="inline-flex min-h-10 items-center rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-sm font-medium text-[var(--color-ink)] hover:bg-slate-50"
        >
          {t('family.newTicket')}
        </Link>
      </div>

      {!token ? (
        <Card>
          <form onSubmit={handleLookup} className="space-y-4">
            <div>
              <label htmlFor="track-token-input" className={fieldLabelClass}>
                {t('family.trackLookupLabel')}
              </label>
              <input
                id="track-token-input"
                type="text"
                required
                value={lookupInput}
                onChange={(e) => setLookupInput(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <PrimaryButton type="submit">
              <Search className="h-4 w-4" aria-hidden="true" />
              <span>{t('family.trackLookupCta')}</span>
            </PrimaryButton>
          </form>
        </Card>
      ) : null}

      {loading ? <LoadingBlock /> : null}
      {error ? <AlertBanner tone="error" message={error} /> : null}

      {ticket ? (
        <Card className="space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge status={ticket.status} />
                <BloodGroupBadge group={ticket.blood_group_needed} />
                <UrgencyBadge urgency={ticket.urgency} />
              </div>
              <h2 className="text-lg font-semibold text-[var(--color-ink)]">
                {ticket.hospital_name}
              </h2>
            </div>
            <SecondaryButton
              type="button"
              onClick={() => void loadTicket(new AbortController().signal).catch(() => undefined)}
            >
              <RefreshCw className="h-4 w-4" aria-hidden="true" />
              <span>{t('common.refresh')}</span>
            </SecondaryButton>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between text-xs font-medium text-[var(--color-ink-muted)]">
              <span>{t('family.pledgeProgress')}</span>
              <span className="tabular-nums text-[var(--color-ink)]">
                {ticket.active_pledge_count} / {ticket.target_pledge_count}
              </span>
            </div>
            <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full rounded-full bg-[var(--color-crimson)] transition-all"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          <dl className="grid gap-3 border-t border-[var(--color-border)] pt-4 text-sm sm:grid-cols-2">
            <div>
              <dt className="text-xs text-[var(--color-ink-muted)]">{t('common.units')}</dt>
              <dd className="tabular-nums font-medium">{ticket.units_needed}</dd>
            </div>
            <div>
              <dt className="text-xs text-[var(--color-ink-muted)]">
                {t('family.donationsCompleted')}
              </dt>
              <dd className="tabular-nums font-medium">{ticket.completed_donation_count}</dd>
            </div>
            <div>
              <dt className="text-xs text-[var(--color-ink-muted)]">{t('family.waveInfo')}</dt>
              <dd className="tabular-nums font-medium">
                {ticket.current_wave_number > 0
                  ? `#${ticket.current_wave_number} (${ticket.current_radius_km} km)`
                  : '—'}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-[var(--color-ink-muted)]">{t('common.expiresAt')}</dt>
              <dd className="tabular-nums font-medium">{formatDateTime(ticket.expires_at, locale)}</dd>
            </div>
          </dl>

          {ticket.rejection_reason ? (
            <AlertBanner
              tone="warning"
              message={`${t('family.rejectionReason')}: ${ticket.rejection_reason}`}
            />
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
