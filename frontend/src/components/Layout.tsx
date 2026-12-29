import { Droplet, Globe, LogOut } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, Outlet } from 'react-router-dom';

import { useAuth } from '../context/AuthContext';
import { setLocale } from '../i18n';
import { PwaUpdatePrompt } from './PwaUpdatePrompt';

export function Layout() {
  const { t, i18n } = useTranslation();
  const { user, logout } = useAuth();
  const currentLocale: 'fr' | 'en' = i18n.language.startsWith('en') ? 'en' : 'fr';
  const nextLocale: 'fr' | 'en' = currentLocale === 'fr' ? 'en' : 'fr';

  const navLinkClass = ({ isActive }: { isActive: boolean }) =>
    `inline-flex min-h-10 items-center rounded-lg px-3 text-sm font-medium transition-colors whitespace-nowrap ${
      isActive
        ? 'bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]'
        : 'text-[var(--color-ink-muted)] hover:bg-slate-100 hover:text-[var(--color-ink)]'
    }`;

  return (
    <div className="flex min-h-screen flex-col bg-[var(--color-canvas)] text-[var(--color-ink)]">
      <header className="sticky top-0 z-20 border-b border-[var(--color-border)] bg-[var(--color-surface)]/95 backdrop-blur">
        <div className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--color-crimson)] text-white">
              <Droplet className="h-5 w-5" aria-hidden="true" />
            </span>
            <span className="flex flex-col leading-tight">
              <span className="text-base font-semibold tracking-tight">{t('brand.name')}</span>
              <span className="hidden text-xs text-[var(--color-ink-muted)] sm:inline">
                {t('brand.tagline')}
              </span>
            </span>
          </Link>

          <nav className="hidden items-center gap-1 md:flex" aria-label="Main">
            <NavLink to="/donor" className={navLinkClass}>
              {t('nav.donor')}
            </NavLink>
            <NavLink to="/request" className={navLinkClass}>
              {t('nav.family')}
            </NavLink>
            <NavLink to="/hospital" className={navLinkClass}>
              {t('nav.hospital')}
            </NavLink>
            <NavLink to="/admin" className={navLinkClass}>
              {t('nav.admin')}
            </NavLink>
          </nav>

          <div className="flex items-center gap-2">
            {user ? (
              <button
                type="button"
                onClick={() => void logout()}
                className="inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-sm font-medium text-[var(--color-ink-muted)] transition-colors hover:bg-slate-50 hover:text-[var(--color-ink)]"
              >
                <LogOut className="h-4 w-4" aria-hidden="true" />
                <span className="hidden sm:inline">{t('nav.logout')}</span>
              </button>
            ) : null}

            <button
              type="button"
              onClick={() => setLocale(nextLocale)}
              aria-label={t('nav.switchLanguage')}
              className="inline-flex min-h-11 items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-sm font-medium text-[var(--color-ink)] transition-colors hover:bg-slate-50"
            >
              <Globe className="h-4 w-4 text-[var(--color-ink-muted)]" aria-hidden="true" />
              <span className="uppercase">{nextLocale}</span>
            </button>
          </div>
        </div>

        <nav
          className="flex items-center gap-1 overflow-x-auto border-t border-[var(--color-border)] px-3 py-1.5 md:hidden"
          aria-label="Mobile"
        >
          <NavLink to="/donor" className={navLinkClass}>
            {t('nav.donor')}
          </NavLink>
          <NavLink to="/request" className={navLinkClass}>
            {t('nav.family')}
          </NavLink>
          <NavLink to="/hospital" className={navLinkClass}>
            {t('nav.hospital')}
          </NavLink>
          <NavLink to="/admin" className={navLinkClass}>
            {t('nav.admin')}
          </NavLink>
        </nav>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 sm:px-6 sm:py-10">
        <Outlet />
      </main>

      <footer className="border-t border-[var(--color-border)] bg-[var(--color-surface)]">
        <div className="mx-auto flex w-full max-w-6xl flex-col items-start justify-between gap-2 px-4 py-5 text-xs text-[var(--color-ink-muted)] sm:flex-row sm:items-center sm:px-6">
          <span>{t('footer.note')}</span>
          <span>{t('footer.bilingual')}</span>
        </div>
      </footer>

      <PwaUpdatePrompt />
    </div>
  );
}
