import { RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Workbox } from 'workbox-window';

/** Prompts users to reload when a new production PWA service worker is waiting. */
export function PwaUpdatePrompt() {
  const { t } = useTranslation();
  const [waitingWorker, setWaitingWorker] = useState<Workbox | null>(null);

  useEffect(() => {
    if (!import.meta.env.PROD || typeof window === 'undefined' || !('serviceWorker' in navigator)) {
      return;
    }

    const wb = new Workbox('/sw.js');
    wb.addEventListener('waiting', () => {
      setWaitingWorker(wb);
    });
    wb.addEventListener('controlling', () => {
      window.location.reload();
    });
    void wb.register().catch(() => {
      // Registration failures should not disrupt the app shell.
    });
  }, []);

  if (!waitingWorker) {
    return null;
  }

  return (
    <div
      role="status"
      className="fixed right-4 bottom-4 z-40 flex items-center gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] px-4 py-3 text-sm text-[var(--color-ink)] shadow-lg"
    >
      <span>{t('pwa.updateReady')}</span>
      <button
        type="button"
        onClick={() => waitingWorker.messageSkipWaiting()}
        className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-[var(--color-crimson)] px-3 text-xs font-medium text-white hover:bg-[var(--color-crimson-hover)]"
      >
        <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
        <span>{t('pwa.reload')}</span>
      </button>
    </div>
  );
}
