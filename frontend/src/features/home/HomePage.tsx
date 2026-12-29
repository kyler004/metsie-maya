import {
  ArrowRight,
  Building2,
  HeartHandshake,
  Lock,
  Radar,
  Search,
  ShieldCheck,
  Users,
} from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router-dom';

import { SecondaryButton, fieldInputClass } from '../../components/ui';

const SURFACES = [
  { key: 'donor', to: '/donor', icon: HeartHandshake, primary: true },
  { key: 'family', to: '/request', icon: Users, primary: false },
  { key: 'hospital', to: '/hospital', icon: Building2, primary: false },
  { key: 'admin', to: '/admin', icon: ShieldCheck, primary: false },
] as const;

const PILLARS = [
  { key: 'privacy', icon: Lock },
  { key: 'verified', icon: ShieldCheck },
  { key: 'waves', icon: Radar },
] as const;

export default function HomePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [tokenInput, setTokenInput] = useState('');

  const handleTrackSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = tokenInput.trim();
    if (!cleaned) {
      return;
    }
    const parts = cleaned.split('/track/');
    const token = parts.length > 1 ? parts[parts.length - 1].replace(/\/$/, '') : cleaned;
    if (token) {
      navigate(`/track/${encodeURIComponent(token)}`);
    }
  };

  return (
    <div className="space-y-10 sm:space-y-14">
      <section className="max-w-3xl space-y-5">
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="inline-flex items-center rounded-full bg-[var(--color-verified-soft)] px-3 py-1 text-xs font-medium text-[var(--color-verified)]">
            {t('home.eyebrow')}
          </span>
          <span className="inline-flex items-center rounded-full border border-[var(--color-border)] bg-[var(--color-surface)] px-3 py-1 text-xs font-medium text-[var(--color-ink-muted)]">
            {t('brand.pilotBadge')}
          </span>
        </div>

        <h1 className="text-3xl font-semibold tracking-tight text-[var(--color-ink)] sm:text-5xl">
          {t('home.title')}
        </h1>
        <p className="text-base leading-relaxed text-[var(--color-ink-muted)] sm:text-lg">
          {t('home.subtitle')}
        </p>
      </section>

      <section className="grid gap-4 sm:grid-cols-2">
        {SURFACES.map(({ key, to, icon: Icon, primary }) => (
          <Link
            key={key}
            to={to}
            className={`group flex flex-col justify-between rounded-2xl border p-6 transition-colors ${
              primary
                ? 'border-[var(--color-crimson)]/25 bg-[var(--color-surface)] hover:border-[var(--color-crimson)]/50'
                : 'border-[var(--color-border)] bg-[var(--color-surface)] hover:border-slate-300'
            }`}
          >
            <div>
              <span
                className={`inline-flex h-11 w-11 items-center justify-center rounded-xl ${
                  primary
                    ? 'bg-[var(--color-crimson)] text-white'
                    : 'bg-slate-100 text-[var(--color-ink)]'
                }`}
              >
                <Icon className="h-5 w-5" aria-hidden="true" />
              </span>
              <h2 className="mt-4 text-lg font-semibold text-[var(--color-ink)]">
                {t(`home.cards.${key}.title`)}
              </h2>
              <p className="mt-1.5 text-sm leading-relaxed text-[var(--color-ink-muted)]">
                {t(`home.cards.${key}.description`)}
              </p>
            </div>

            <span
              className={`mt-5 inline-flex min-h-10 items-center gap-1.5 text-sm font-medium ${
                primary ? 'text-[var(--color-crimson)]' : 'text-[var(--color-ink)]'
              }`}
            >
              <span>{t(`home.cards.${key}.cta`)}</span>
              <ArrowRight
                className="h-4 w-4 transition-transform group-hover:translate-x-0.5"
                aria-hidden="true"
              />
            </span>
          </Link>
        ))}
      </section>

      <section className="rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-5 sm:p-6">
        <form
          onSubmit={handleTrackSubmit}
          className="flex flex-col gap-3 sm:flex-row sm:items-end"
        >
          <div className="flex-1">
            <label
              htmlFor="home-track-token"
              className="mb-1.5 block text-sm font-medium text-[var(--color-ink)]"
            >
              {t('home.trackForm.title')}
            </label>
            <input
              id="home-track-token"
              type="text"
              value={tokenInput}
              onChange={(e) => setTokenInput(e.target.value)}
              placeholder={t('home.trackForm.placeholder')}
              className={fieldInputClass}
            />
          </div>
          <SecondaryButton type="submit" disabled={!tokenInput.trim()}>
            <Search className="h-4 w-4" aria-hidden="true" />
            <span>{t('home.trackForm.submit')}</span>
          </SecondaryButton>
        </form>
      </section>

      <section className="grid gap-4 border-t border-[var(--color-border)] pt-8 md:grid-cols-3">
        {PILLARS.map(({ key, icon: Icon }) => (
          <div key={key} className="flex items-start gap-3">
            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[var(--color-verified-soft)] text-[var(--color-verified)]">
              <Icon className="h-4 w-4" aria-hidden="true" />
            </span>
            <div>
              <h3 className="text-sm font-semibold text-[var(--color-ink)]">
                {t(`home.pillars.${key}.title`)}
              </h3>
              <p className="mt-1 text-sm leading-relaxed text-[var(--color-ink-muted)]">
                {t(`home.pillars.${key}.body`)}
              </p>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}
