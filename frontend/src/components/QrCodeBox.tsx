import { Check, Copy } from 'lucide-react';
import QRCode from 'qrcode';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface QrCodeBoxProps {
  /** QR payload string (e.g. `MM1:<req_id>:<PIN>` or `otpauth://...`). */
  value: string;
  /** Optional short human-readable PIN code displayed alongside the QR. */
  displayCode?: string;
  /** Optional caption above the code. */
  label?: string;
}

export function QrCodeBox({ value, displayCode, label }: QrCodeBoxProps) {
  const { t } = useTranslation();
  const [dataUrl, setDataUrl] = useState<string>('');
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    QRCode.toDataURL(value, {
      width: 220,
      margin: 1,
      color: { dark: '#0F172A', light: '#FFFFFF' },
    })
      .then((url) => {
        if (active) {
          setDataUrl(url);
        }
      })
      .catch(() => {
        if (active) {
          setDataUrl('');
        }
      });
    return () => {
      active = false;
    };
  }, [value]);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(displayCode ?? value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="flex flex-col items-center gap-3 rounded-xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-center">
      {label ? (
        <span className="text-xs font-medium uppercase tracking-wide text-[var(--color-ink-muted)]">
          {label}
        </span>
      ) : null}
      {dataUrl ? (
        <img
          src={dataUrl}
          alt={label ?? 'QR code'}
          className="h-44 w-44 rounded-lg border border-[var(--color-border)] bg-white p-1"
        />
      ) : (
        <div className="flex h-44 w-44 items-center justify-center rounded-lg border border-dashed border-[var(--color-border)] text-xs text-[var(--color-ink-muted)]">
          {t('common.loading')}
        </div>
      )}
      {displayCode ? (
        <div className="flex flex-col items-center gap-2">
          <code className="tabular-nums rounded-lg bg-slate-100 px-3 py-1.5 font-mono text-lg font-semibold tracking-wider text-[var(--color-ink)]">
            {displayCode}
          </code>
          <button
            type="button"
            onClick={() => void handleCopy()}
            className="inline-flex min-h-10 items-center gap-1.5 rounded-lg border border-[var(--color-border)] bg-[var(--color-surface)] px-3 text-xs font-medium text-[var(--color-ink)] hover:bg-slate-50"
          >
            {copied ? (
              <>
                <Check className="h-3.5 w-3.5 text-[var(--color-verified)]" aria-hidden="true" />
                <span>{t('common.copied')}</span>
              </>
            ) : (
              <>
                <Copy className="h-3.5 w-3.5 text-[var(--color-ink-muted)]" aria-hidden="true" />
                <span>{t('common.copy')}</span>
              </>
            )}
          </button>
        </div>
      ) : null}
    </div>
  );
}
