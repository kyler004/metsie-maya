import { ArrowLeft, GitBranch } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

interface PlaceholderRouteProps {
  sectionKey: 'donor' | 'family' | 'hospital' | 'admin';
  branch: string;
}

export function PlaceholderRoute({ sectionKey, branch }: PlaceholderRouteProps) {
  const { t } = useTranslation();

  return (
    <section className="mx-auto max-w-2xl rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-6 shadow-xs sm:p-8">
      <div className="inline-flex items-center gap-1.5 rounded-full bg-[var(--color-caution-soft)] px-3 py-1 text-xs font-medium text-[var(--color-caution)]">
        <GitBranch className="h-3.5 w-3.5" aria-hidden="true" />
        <span>
          {t('placeholder.branchLabel')}: <code>{branch}</code>
        </span>
      </div>

      <h1 className="mt-4 text-2xl font-semibold tracking-tight text-[var(--color-ink)]">
        {t(`placeholder.${sectionKey}.title`)}
      </h1>
      <p className="mt-2 text-sm leading-relaxed text-[var(--color-ink-muted)]">
        {t(`placeholder.${sectionKey}.description`)}
      </p>

      <Link
        to="/"
        className="mt-6 inline-flex min-h-11 items-center gap-2 rounded-lg border border-[var(--color-border)] px-4 text-sm font-medium text-[var(--color-ink)] transition-colors hover:bg-slate-50"
      >
        <ArrowLeft className="h-4 w-4" aria-hidden="true" />
        <span>{t('placeholder.backHome')}</span>
      </Link>
    </section>
  );
}
