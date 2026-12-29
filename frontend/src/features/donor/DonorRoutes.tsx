import { HeartHandshake } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import { requestDonorOtp, verifyDonorOtp } from '../../api/endpoints';
import {
  AlertBanner,
  Card,
  LoadingBlock,
  PrimaryButton,
  SecondaryButton,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import { useAuth } from '../../context/AuthContext';
import { toLocale } from '../../utils/format';
import { DonorAlertsTab } from './DonorAlertsTab';
import { DonorHistoryPrivacyTab } from './DonorHistoryPrivacyTab';
import { DonorPledgesTab } from './DonorPledgesTab';
import { DonorProfileTab } from './DonorProfileTab';

type DonorTab = 'alerts' | 'pledges' | 'profile' | 'history';

function DonorOtpLogin() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);
  const { loginWithSession } = useAuth();

  const [phone, setPhone] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const handleRequest = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await requestDonorOtp({ phone: phone.trim(), locale });
      setChallengeId(res.challenge_id);
      setInfo(t('family.otpSent'));
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleVerify = async (event: FormEvent) => {
    event.preventDefault();
    if (!challengeId) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const session = await verifyDonorOtp({
        challenge_id: challengeId,
        phone: phone.trim(),
        code: otpCode.trim(),
        display_name: displayName.trim(),
        preferred_locale: locale,
      });
      loginWithSession(session);
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-md">
      <Card className="space-y-4">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]">
            <HeartHandshake className="h-5 w-5" aria-hidden="true" />
          </span>
          <div>
            <h1 className="text-xl font-semibold text-[var(--color-ink)]">
              {t('donor.loginTitle')}
            </h1>
            <p className="text-xs text-[var(--color-ink-muted)]">{t('donor.loginSubtitle')}</p>
          </div>
        </div>

        {error ? (
          <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
        ) : null}
        {info ? <AlertBanner tone="info" message={info} onDismiss={() => setInfo(null)} /> : null}

        <form onSubmit={(e) => void handleRequest(e)} className="space-y-4">
          <div>
            <label htmlFor="donor-phone" className={fieldLabelClass}>
              {t('common.phone')}
            </label>
            <input
              id="donor-phone"
              type="tel"
              required
              placeholder="+237 6XX XXX XXX"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              disabled={Boolean(challengeId)}
              className={fieldInputClass}
            />
          </div>
          {!challengeId ? (
            <PrimaryButton type="submit" loading={busy} className="w-full">
              {t('family.sendOtp')}
            </PrimaryButton>
          ) : null}
        </form>

        {challengeId ? (
          <form
            onSubmit={(e) => void handleVerify(e)}
            className="space-y-4 border-t border-[var(--color-border)] pt-4"
          >
            <div>
              <label htmlFor="donor-otp" className={fieldLabelClass}>
                {t('common.otpCode')}
              </label>
              <input
                id="donor-otp"
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={otpCode}
                onChange={(e) => setOtpCode(e.target.value)}
                className={`${fieldInputClass} tabular-nums font-mono tracking-widest`}
              />
            </div>
            <div>
              <label htmlFor="donor-login-name" className={fieldLabelClass}>
                {t('donor.displayName')} ({t('common.optional')})
              </label>
              <input
                id="donor-login-name"
                type="text"
                maxLength={120}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <div className="flex gap-2">
              <SecondaryButton
                type="button"
                onClick={() => {
                  setChallengeId(null);
                  setOtpCode('');
                }}
              >
                {t('common.cancel')}
              </SecondaryButton>
              <PrimaryButton type="submit" loading={busy} className="flex-1">
                {t('family.verifyOtp')}
              </PrimaryButton>
            </div>
          </form>
        ) : null}
      </Card>
    </div>
  );
}

export default function DonorRoutes() {
  const { t } = useTranslation();
  const { user, bootstrapping, bootstrapAttempted, bootstrapSession } = useAuth();
  const [activeTab, setActiveTab] = useState<DonorTab>('alerts');

  useEffect(() => {
    if (!user && !bootstrapAttempted) {
      void bootstrapSession();
    }
  }, [user, bootstrapAttempted, bootstrapSession]);

  if (bootstrapping && !user) {
    return <LoadingBlock />;
  }

  if (!user || user.role !== 'DONOR') {
    return <DonorOtpLogin />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-ink)]">
          {t('donor.title')}
        </h1>
        {user.display_name ? (
          <p className="mt-0.5 text-sm text-[var(--color-ink-muted)]">{user.display_name}</p>
        ) : null}
      </div>

      <div
        role="tablist"
        className="flex gap-1 overflow-x-auto border-b border-[var(--color-border)] pb-2"
      >
        {(['alerts', 'pledges', 'profile', 'history'] as const).map((tab) => (
          <button
            key={tab}
            role="tab"
            type="button"
            aria-selected={activeTab === tab}
            onClick={() => setActiveTab(tab)}
            className={`min-h-10 whitespace-nowrap rounded-lg px-3.5 text-sm font-medium transition-colors ${
              activeTab === tab
                ? 'bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]'
                : 'text-[var(--color-ink-muted)] hover:bg-slate-100 hover:text-[var(--color-ink)]'
            }`}
          >
            {t(`donor.tabs.${tab}`)}
          </button>
        ))}
      </div>

      {activeTab === 'alerts' ? <DonorAlertsTab /> : null}
      {activeTab === 'pledges' ? <DonorPledgesTab /> : null}
      {activeTab === 'profile' ? <DonorProfileTab /> : null}
      {activeTab === 'history' ? <DonorHistoryPrivacyTab /> : null}
    </div>
  );
}
