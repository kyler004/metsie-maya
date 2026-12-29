import { ShieldCheck } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../api/client';
import {
  enrollMfa,
  staffLogin,
  verifyMfaEnrollment,
  verifyMfaLogin,
} from '../api/endpoints';
import { useAuth } from '../context/AuthContext';
import { QrCodeBox } from './QrCodeBox';
import {
  AlertBanner,
  Card,
  PrimaryButton,
  SecondaryButton,
  fieldInputClass,
  fieldLabelClass,
} from './ui';

interface StaffLoginViewProps {
  expectedRole: 'HOSPITAL_STAFF' | 'PLATFORM_ADMIN';
  titleKey: string;
}

export function StaffLoginView({ expectedRole, titleKey }: StaffLoginViewProps) {
  const { t } = useTranslation();
  const { loginWithSession, logout } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [mfaChallengeToken, setMfaChallengeToken] = useState<string | null>(null);
  const [totpCode, setTotpCode] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleLogin = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await staffLogin({ email: email.trim(), password });
      if (res.mfa_required && res.mfa_challenge_token) {
        setMfaChallengeToken(res.mfa_challenge_token);
        return;
      }
      if (!res.access_token || !res.user) {
        setError(t('common.errorGeneric'));
        return;
      }
      if (res.user.role !== expectedRole) {
        setError(t('auth.wrongRoleError'));
        await logout();
        return;
      }
      loginWithSession({
        access_token: res.access_token,
        expires_in: res.expires_in ?? 900,
        user: res.user,
      });
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setSubmitting(false);
    }
  };

  const handleMfaSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!mfaChallengeToken) {
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const session = await verifyMfaLogin({
        mfa_challenge_token: mfaChallengeToken,
        code: totpCode.trim(),
      });
      if (session.user.role !== expectedRole) {
        setError(t('auth.wrongRoleError'));
        await logout();
        return;
      }
      loginWithSession(session);
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-md">
      <Card>
        <div className="mb-5 flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[var(--color-crimson-soft)] text-[var(--color-crimson)]">
            <ShieldCheck className="h-5 w-5" aria-hidden="true" />
          </span>
          <h1 className="text-xl font-semibold text-[var(--color-ink)]">
            {mfaChallengeToken ? t('auth.mfaTitle') : t(titleKey)}
          </h1>
        </div>

        {error ? (
          <div className="mb-4">
            <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
          </div>
        ) : null}

        {!mfaChallengeToken ? (
          <form onSubmit={(e) => void handleLogin(e)} className="space-y-4">
            <div>
              <label htmlFor="staff-email" className={fieldLabelClass}>
                {t('common.email')}
              </label>
              <input
                id="staff-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <div>
              <label htmlFor="staff-password" className={fieldLabelClass}>
                {t('common.password')}
              </label>
              <input
                id="staff-password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <PrimaryButton type="submit" loading={submitting} className="w-full">
              {t('auth.loginCta')}
            </PrimaryButton>
          </form>
        ) : (
          <form onSubmit={(e) => void handleMfaSubmit(e)} className="space-y-4">
            <p className="text-sm text-[var(--color-ink-muted)]">{t('auth.mfaSubtitle')}</p>
            <div>
              <label htmlFor="staff-totp" className={fieldLabelClass}>
                {t('common.totpCode')}
              </label>
              <input
                id="staff-totp"
                type="text"
                inputMode="numeric"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                value={totpCode}
                onChange={(e) => setTotpCode(e.target.value)}
                className={`${fieldInputClass} tabular-nums font-mono tracking-widest`}
              />
            </div>
            <div className="flex gap-2">
              <SecondaryButton
                type="button"
                onClick={() => {
                  setMfaChallengeToken(null);
                  setTotpCode('');
                }}
              >
                {t('common.cancel')}
              </SecondaryButton>
              <PrimaryButton type="submit" loading={submitting} className="flex-1">
                {t('auth.mfaVerifyCta')}
              </PrimaryButton>
            </div>
          </form>
        )}
      </Card>
    </div>
  );
}

export function MfaSetupPanel() {
  const { t } = useTranslation();
  const { user, refreshUser } = useAuth();
  const [enrollment, setEnrollment] = useState<{
    secret: string;
    provisioning_uri: string;
  } | null>(null);
  const [code, setCode] = useState('');
  const [loading, setLoading] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; msg: string } | null>(null);

  const handleStart = async () => {
    setLoading(true);
    setFeedback(null);
    try {
      const data = await enrollMfa();
      setEnrollment(data);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setLoading(false);
    }
  };

  const handleActivate = async (event: FormEvent) => {
    event.preventDefault();
    setLoading(true);
    setFeedback(null);
    try {
      await verifyMfaEnrollment(code.trim());
      setEnrollment(null);
      setCode('');
      await refreshUser();
      setFeedback({ tone: 'success', msg: t('auth.mfaActivatedSuccess') });
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setLoading(false);
    }
  };

  return (
    <Card className="max-w-lg space-y-4">
      <div>
        <h2 className="text-base font-semibold text-[var(--color-ink)]">
          {t('auth.mfaSetupTitle')}
        </h2>
        <p className="mt-1 text-sm text-[var(--color-ink-muted)]">{t('auth.mfaSetupDesc')}</p>
      </div>

      {feedback ? (
        <AlertBanner
          tone={feedback.tone}
          message={feedback.msg}
          onDismiss={() => setFeedback(null)}
        />
      ) : null}

      {user?.mfa_enabled ? (
        <AlertBanner tone="success" message={t('auth.mfaEnabled')} />
      ) : null}

      {!enrollment ? (
        <SecondaryButton type="button" onClick={() => void handleStart()} disabled={loading}>
          {t('auth.mfaStart')}
        </SecondaryButton>
      ) : (
        <form onSubmit={(e) => void handleActivate(e)} className="space-y-4">
          <QrCodeBox
            value={enrollment.provisioning_uri}
            displayCode={enrollment.secret}
            label={t('auth.mfaSecretLabel')}
          />
          <div>
            <label htmlFor="mfa-activate-code" className={fieldLabelClass}>
              {t('common.totpCode')}
            </label>
            <input
              id="mfa-activate-code"
              type="text"
              inputMode="numeric"
              pattern="[0-9]{6}"
              maxLength={6}
              required
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className={`${fieldInputClass} tabular-nums font-mono tracking-widest`}
            />
          </div>
          <PrimaryButton type="submit" loading={loading}>
            {t('auth.mfaActivate')}
          </PrimaryButton>
        </form>
      )}
    </Card>
  );
}
