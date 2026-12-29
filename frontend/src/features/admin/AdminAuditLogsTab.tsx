import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import { type AuditLog, cursorParam, listAdminAuditLogs } from '../../api/endpoints';
import {
  AlertBanner,
  EmptyState,
  LoadingBlock,
  SecondaryButton,
  fieldInputClass,
} from '../../components/ui';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { formatDateTime, toLocale } from '../../utils/format';

export function AdminAuditLogsTab() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [actionInput, setActionInput] = useState('');
  const [hospitalInput, setHospitalInput] = useState('');
  const debouncedAction = useDebouncedValue(actionInput.trim(), 250);
  const debouncedHospital = useDebouncedValue(hospitalInput.trim(), 250);

  const [logs, setLogs] = useState<AuditLog[]>([]);
  const [nextCursor, setNextCursor] = useState<string | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchLogs = useCallback(
    async (cursor?: string, append = false, signal?: AbortSignal) => {
      if (!append) {
        setLoading(true);
      }
      try {
        const res = await listAdminAuditLogs(
          {
            action: debouncedAction || undefined,
            hospital_id: debouncedHospital || undefined,
            cursor,
          },
          signal,
        );
        setLogs((prev) => (append ? [...prev, ...res.results] : res.results));
        setNextCursor(cursorParam(res.next));
        setError(null);
      } catch (err) {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
        }
      } finally {
        setLoading(false);
      }
    },
    [debouncedAction, debouncedHospital, t],
  );

  useEffect(() => {
    const controller = new AbortController();
    void fetchLogs(undefined, false, controller.signal);
    return () => controller.abort();
  }, [fetchLogs]);

  return (
    <div className="space-y-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <input
          type="text"
          value={actionInput}
          onChange={(e) => setActionInput(e.target.value)}
          placeholder={t('admin.audit.filterAction')}
          aria-label={t('admin.audit.filterAction')}
          className={fieldInputClass}
        />
        <input
          type="text"
          value={hospitalInput}
          onChange={(e) => setHospitalInput(e.target.value)}
          placeholder={t('admin.audit.filterHospital')}
          aria-label={t('admin.audit.filterHospital')}
          className={fieldInputClass}
        />
      </div>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {loading ? <LoadingBlock /> : null}
      {!loading && logs.length === 0 ? <EmptyState title={t('admin.audit.empty')} /> : null}

      {logs.length > 0 ? (
        <div className="overflow-x-auto rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)]">
          <table className="w-full min-w-[680px] text-left text-xs">
            <thead className="border-b border-[var(--color-border)] bg-slate-50 text-[var(--color-ink-muted)]">
              <tr>
                <th className="px-4 py-3 font-medium">{t('admin.audit.date')}</th>
                <th className="px-4 py-3 font-medium">{t('admin.audit.action')}</th>
                <th className="px-4 py-3 font-medium">{t('admin.audit.actor')}</th>
                <th className="px-4 py-3 font-medium">{t('admin.audit.target')}</th>
                <th className="px-4 py-3 font-medium">{t('admin.audit.metadata')}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--color-border)]">
              {logs.map((entry) => (
                <tr key={entry.id} className="hover:bg-slate-50/70">
                  <td className="tabular-nums whitespace-nowrap px-4 py-2.5 text-[var(--color-ink-muted)]">
                    {formatDateTime(entry.created_at, locale)}
                  </td>
                  <td className="px-4 py-2.5 font-mono font-medium text-[var(--color-ink)]">
                    {entry.action}
                  </td>
                  <td className="px-4 py-2.5 text-[var(--color-ink-muted)]">
                    {entry.actor_role || 'SYSTEM'}
                  </td>
                  <td className="px-4 py-2.5 text-[var(--color-ink-muted)]">
                    {entry.target_type}
                    {entry.target_id ? `:${entry.target_id.slice(0, 8)}` : ''}
                  </td>
                  <td className="max-w-xs truncate px-4 py-2.5 font-mono text-[11px] text-[var(--color-ink-muted)]">
                    {JSON.stringify(entry.metadata_json)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      {nextCursor ? (
        <div className="flex justify-center">
          <SecondaryButton type="button" onClick={() => void fetchLogs(nextCursor, true)}>
            {t('common.loadMore')}
          </SecondaryButton>
        </div>
      ) : null}
    </div>
  );
}
