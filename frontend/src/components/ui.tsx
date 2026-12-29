import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Droplet,
  Info,
  Loader2,
  X,
  XCircle,
} from 'lucide-react';
import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { useTranslation } from 'react-i18next';

export function Card({
  children,
  className = '',
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={`rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 sm:p-6 ${className}`}
    >
      {children}
    </div>
  );
}

export function PrimaryButton({
  className = '',
  loading = false,
  disabled,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { loading?: boolean }) {
  return (
    <button
      disabled={disabled || loading}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--color-crimson)] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[var(--color-crimson-hover)] disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
      {...props}
    >
      {loading ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" /> : null}
      {children}
    </button>
  );
}

export function SecondaryButton({
  className = '',
  disabled,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement>) {
  return (
    <button
      disabled={disabled}
      className={`inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-2 text-sm font-medium text-[var(--color-ink)] transition-colors hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function BloodGroupBadge({ group }: { group: string }) {
  const isUnknown = group === 'UNKNOWN';
  return (
    <span
      className={`tabular-nums inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold ${
        isUnknown
          ? 'bg-slate-100 text-[var(--color-ink-muted)]'
          : 'bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]'
      }`}
    >
      <Droplet className="h-3 w-3" aria-hidden="true" />
      <span>{group}</span>
    </span>
  );
}

export function UrgencyBadge({ urgency }: { urgency: string }) {
  const { t } = useTranslation();
  const normalized = urgency.toUpperCase();
  const style =
    normalized === 'CRITICAL'
      ? 'bg-[var(--color-crimson)] text-white'
      : normalized === 'URGENT'
        ? 'bg-[var(--color-caution-soft)] text-[var(--color-caution)] border border-[var(--color-caution)]/25'
        : 'bg-slate-100 text-[var(--color-ink-muted)]';
  const Icon = normalized === 'CRITICAL' ? AlertTriangle : Clock;

  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${style}`}
    >
      <Icon className="h-3 w-3" aria-hidden="true" />
      <span>{t(`urgency.${normalized}`, normalized)}</span>
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const { t } = useTranslation();
  const key = status.toUpperCase();

  let tone = 'bg-slate-100 text-[var(--color-ink-muted)]';
  let Icon = Info;

  if (
    key === 'VERIFIED' ||
    key === 'FULFILLED' ||
    key === 'DONATED' ||
    key === 'ACCEPTED' ||
    key === 'HOSPITAL_VERIFIED' ||
    key === 'ACTIVE'
  ) {
    tone = 'bg-[var(--color-verified-soft)] text-[var(--color-verified)]';
    Icon = CheckCircle2;
  } else if (
    key === 'PENDING' ||
    key === 'PENDING_HOSPITAL_APPROVAL' ||
    key === 'PAUSED_TARGET_MET' ||
    key === 'PLEDGED' ||
    key === 'CHECKED_IN'
  ) {
    tone = 'bg-[var(--color-caution-soft)] text-[var(--color-caution)]';
    Icon = Clock;
  } else if (
    key === 'SUSPENDED' ||
    key === 'REJECTED' ||
    key === 'CANCELLED' ||
    key === 'DECLINED' ||
    key === 'DEFERRED_AT_SITE' ||
    key === 'EXPIRED'
  ) {
    tone = 'bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]';
    Icon = XCircle;
  }

  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${tone}`}>
      <Icon className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>{t(`status.${key}`, key)}</span>
    </span>
  );
}

export function StatTile({
  label,
  value,
  tone = 'default',
}: {
  label: string;
  value: number | string;
  tone?: 'default' | 'crimson' | 'verified' | 'caution';
}) {
  const valueClass =
    tone === 'crimson'
      ? 'text-[var(--color-crimson)]'
      : tone === 'verified'
        ? 'text-[var(--color-verified)]'
        : tone === 'caution'
          ? 'text-[var(--color-caution)]'
          : 'text-[var(--color-ink)]';

  return (
    <div className="rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4">
      <div className="text-xs font-medium text-[var(--color-ink-muted)]">{label}</div>
      <div className={`tabular-nums mt-1 text-2xl font-semibold tracking-tight ${valueClass}`}>
        {value}
      </div>
    </div>
  );
}

export function AlertBanner({
  tone = 'error',
  message,
  onDismiss,
}: {
  tone?: 'error' | 'success' | 'info' | 'warning';
  message: string;
  onDismiss?: () => void;
}) {
  const styles =
    tone === 'success'
      ? 'border-[var(--color-verified)]/30 bg-[var(--color-verified-soft)] text-[var(--color-verified)]'
      : tone === 'warning'
        ? 'border-[var(--color-caution)]/30 bg-[var(--color-caution-soft)] text-[var(--color-caution)]'
        : tone === 'info'
          ? 'border-[var(--color-info)]/30 bg-[var(--color-info-soft)] text-[var(--color-info)]'
          : 'border-[var(--color-crimson)]/30 bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]';
  const Icon =
    tone === 'success'
      ? CheckCircle2
      : tone === 'warning'
        ? AlertTriangle
        : tone === 'info'
          ? Info
          : AlertCircle;

  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${styles}`}
    >
      <div className="flex items-start gap-2">
        <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
        <span>{message}</span>
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          className="rounded p-0.5 opacity-75 hover:opacity-100"
          aria-label="Close"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--color-border)] bg-[var(--color-surface)] px-6 py-10 text-center">
      <p className="text-sm font-semibold text-[var(--color-ink)]">{title}</p>
      {description ? (
        <p className="mt-1 max-w-md text-sm text-[var(--color-ink-muted)]">{description}</p>
      ) : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function LoadingBlock({ label }: { label?: string }) {
  const { t } = useTranslation();
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-[var(--color-ink-muted)]">
      <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
      <span>{label ?? t('common.loading')}</span>
    </div>
  );
}

export function ModalDialog({
  open,
  title,
  onClose,
  children,
}: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  if (!open) {
    return null;
  }
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/45 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 shadow-xl sm:p-6">
        <div className="mb-4 flex items-center justify-between gap-3">
          <h3 className="text-base font-semibold text-[var(--color-ink)]">{title}</h3>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg text-[var(--color-ink-muted)] hover:bg-slate-100"
            aria-label="Close"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export const fieldInputClass =
  'min-h-11 w-full rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-2 text-sm text-[var(--color-ink)] placeholder:text-slate-400 focus:border-[var(--color-crimson)]';
export const fieldLabelClass = 'block text-xs font-medium text-[var(--color-ink)] mb-1';
