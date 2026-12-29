import { Check, Copy, ExternalLink } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router-dom';

import { createIdempotencyKey, extractErrorMessage } from '../../api/client';
import {
  type FamilyTicketSubmitted,
  type PublicCity,
  type PublicHospital,
  listCities,
  listCityHospitals,
  requestFamilyOtp,
  submitFamilyTicket,
  verifyFamilyOtp,
} from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import {
  BLOOD_GROUPS,
  type RequiredBloodGroupValue,
  URGENCY_LEVELS,
  type UrgencyValue,
  toLocale,
} from '../../utils/format';

export function FamilyTicketFormPage() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [step, setStep] = useState<'otp' | 'details' | 'done'>('otp');
  const [phone, setPhone] = useState('');
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [otpCode, setOtpCode] = useState('');
  const [submitToken, setSubmitToken] = useState<string | null>(null);

  const [cities, setCities] = useState<PublicCity[]>([]);
  const [citySlug, setCitySlug] = useState('');
  const [hospitals, setHospitals] = useState<PublicHospital[]>([]);
  const [hospitalId, setHospitalId] = useState('');
  const [bloodGroup, setBloodGroup] = useState<RequiredBloodGroupValue>('O+');
  const [unitsNeeded, setUnitsNeeded] = useState(1);
  const [urgency, setUrgency] = useState<UrgencyValue>('URGENT');
  const [wardRef, setWardRef] = useState('');
  const [notesPublic, setNotesPublic] = useState('');
  const [idempotencyKey, setIdempotencyKey] = useState(() => createIdempotencyKey());

  const [submitted, setSubmitted] = useState<FamilyTicketSubmitted | null>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  useEffect(() => {
    if (step !== 'details') {
      return;
    }
    const controller = new AbortController();
    void listCities(undefined, controller.signal)
      .then((res) => {
        setCities(res.results);
        if (res.results.length > 0) {
          setCitySlug((prev) => prev || res.results[0].slug);
        }
      })
      .catch((err) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
        }
      });
    return () => controller.abort();
  }, [step, t]);

  useEffect(() => {
    if (!citySlug) {
      setHospitals([]);
      setHospitalId('');
      return;
    }
    const controller = new AbortController();
    void listCityHospitals(citySlug, undefined, controller.signal)
      .then((res) => {
        setHospitals(res.results);
        setHospitalId((prev) =>
          res.results.some((h) => h.id === prev) ? prev : (res.results[0]?.id ?? ''),
        );
      })
      .catch((err) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setError(extractErrorMessage(err, t('common.errorGeneric')));
        }
      });
    return () => controller.abort();
  }, [citySlug, t]);

  const handleRequestOtp = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await requestFamilyOtp({ phone: phone.trim(), locale });
      setChallengeId(res.challenge_id);
      setInfo(t('family.otpSent'));
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleVerifyOtp = async (event: FormEvent) => {
    event.preventDefault();
    if (!challengeId) {
      return;
    }
    setError(null);
    setInfo(null);
    setBusy(true);
    try {
      const res = await verifyFamilyOtp({
        challenge_id: challengeId,
        phone: phone.trim(),
        code: otpCode.trim(),
      });
      setSubmitToken(res.family_submit_token);
      setIdempotencyKey(createIdempotencyKey());
      setStep('details');
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleSubmitTicket = async (event: FormEvent) => {
    event.preventDefault();
    if (!submitToken || !hospitalId) {
      return;
    }
    setError(null);
    setBusy(true);
    try {
      const res = await submitFamilyTicket(
        {
          family_submit_token: submitToken,
          phone: phone.trim(),
          hospital_id: hospitalId,
          blood_group_needed: bloodGroup,
          units_needed: Number(unitsNeeded),
          urgency,
          ward_bed_ref: wardRef.trim(),
          notes_public: notesPublic.trim(),
        },
        idempotencyKey,
      );
      setSubmitted(res);
      setStep('done');
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const trackingUrl =
    submitted && typeof window !== 'undefined'
      ? `${window.location.origin}${submitted.tracking_path}`
      : (submitted?.tracking_path ?? '');

  const handleCopy = async () => {
    if (!trackingUrl) {
      return;
    }
    try {
      await navigator.clipboard.writeText(trackingUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const resetForm = () => {
    setStep('otp');
    setChallengeId(null);
    setOtpCode('');
    setSubmitToken(null);
    setSubmitted(null);
    setWardRef('');
    setNotesPublic('');
    setError(null);
    setInfo(null);
  };

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div className="space-y-2">
        <h1 className="text-2xl font-semibold tracking-tight text-[var(--color-ink)] sm:text-3xl">
          {t('family.title')}
        </h1>
        <p className="text-sm leading-relaxed text-[var(--color-ink-muted)]">
          {t('family.subtitle')}
        </p>
      </div>

      <ol className="flex flex-wrap gap-2 text-xs font-medium">
        {(
          [
            ['otp', t('family.stepOtp')],
            ['details', t('family.stepDetails')],
            ['done', t('family.stepDone')],
          ] as const
        ).map(([id, label]) => (
          <li
            key={id}
            className={`rounded-full px-3 py-1 ${
              step === id
                ? 'bg-[var(--color-crimson)] text-white'
                : 'bg-slate-100 text-[var(--color-ink-muted)]'
            }`}
          >
            {label}
          </li>
        ))}
      </ol>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}
      {info ? <AlertBanner tone="info" message={info} onDismiss={() => setInfo(null)} /> : null}

      {step === 'otp' ? (
        <Card className="space-y-5">
          <form onSubmit={(e) => void handleRequestOtp(e)} className="space-y-4">
            <div>
              <label htmlFor="family-phone" className={fieldLabelClass}>
                {t('common.phone')}
              </label>
              <input
                id="family-phone"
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
              <PrimaryButton type="submit" loading={busy} className="w-full sm:w-auto">
                {t('family.sendOtp')}
              </PrimaryButton>
            ) : null}
          </form>

          {challengeId ? (
            <form
              onSubmit={(e) => void handleVerifyOtp(e)}
              className="space-y-4 border-t border-[var(--color-border)] pt-4"
            >
              <div>
                <label htmlFor="family-otp-code" className={fieldLabelClass}>
                  {t('common.otpCode')}
                </label>
                <input
                  id="family-otp-code"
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
              <div className="flex flex-wrap gap-2">
                <SecondaryButton
                  type="button"
                  onClick={() => {
                    setChallengeId(null);
                    setOtpCode('');
                    setInfo(null);
                  }}
                >
                  {t('common.cancel')}
                </SecondaryButton>
                <PrimaryButton type="submit" loading={busy}>
                  {t('family.verifyOtp')}
                </PrimaryButton>
              </div>
            </form>
          ) : null}
        </Card>
      ) : null}

      {step === 'details' ? (
        <Card>
          <form onSubmit={(e) => void handleSubmitTicket(e)} className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="family-city" className={fieldLabelClass}>
                  {t('family.selectCity')}
                </label>
                <select
                  id="family-city"
                  required
                  value={citySlug}
                  onChange={(e) => setCitySlug(e.target.value)}
                  className={fieldInputClass}
                >
                  {cities.map((c) => (
                    <option key={c.id} value={c.slug}>
                      {locale === 'en' ? c.name_en : c.name_fr}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="family-hospital" className={fieldLabelClass}>
                  {t('family.selectHospital')}
                </label>
                <select
                  id="family-hospital"
                  required
                  value={hospitalId}
                  onChange={(e) => setHospitalId(e.target.value)}
                  className={fieldInputClass}
                >
                  {hospitals.length === 0 ? (
                    <option value="">{t('family.noHospitals')}</option>
                  ) : null}
                  {hospitals.map((h) => (
                    <option key={h.id} value={h.id}>
                      {h.name}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <label htmlFor="family-blood-group" className={fieldLabelClass}>
                  {t('common.bloodGroup')}
                </label>
                <select
                  id="family-blood-group"
                  value={bloodGroup}
                  onChange={(e) => setBloodGroup(e.target.value as RequiredBloodGroupValue)}
                  className={fieldInputClass}
                >
                  {BLOOD_GROUPS.map((bg) => (
                    <option key={bg} value={bg}>
                      {bg}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label htmlFor="family-units" className={fieldLabelClass}>
                  {t('common.units')}
                </label>
                <input
                  id="family-units"
                  type="number"
                  min={1}
                  max={20}
                  required
                  value={unitsNeeded}
                  onChange={(e) => setUnitsNeeded(Number(e.target.value))}
                  className={`${fieldInputClass} tabular-nums`}
                />
              </div>

              <div>
                <label htmlFor="family-urgency" className={fieldLabelClass}>
                  {t('common.urgency')}
                </label>
                <select
                  id="family-urgency"
                  value={urgency}
                  onChange={(e) => setUrgency(e.target.value as UrgencyValue)}
                  className={fieldInputClass}
                >
                  {URGENCY_LEVELS.map((u) => (
                    <option key={u} value={u}>
                      {t(`urgency.${u}`)}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            <div>
              <label htmlFor="family-ward" className={fieldLabelClass}>
                {t('common.wardRef')} ({t('common.optional')})
              </label>
              <input
                id="family-ward"
                type="text"
                maxLength={64}
                value={wardRef}
                onChange={(e) => setWardRef(e.target.value)}
                className={fieldInputClass}
              />
            </div>

            <div>
              <label htmlFor="family-notes" className={fieldLabelClass}>
                {t('common.notesPublic')} ({t('common.optional')})
              </label>
              <textarea
                id="family-notes"
                rows={3}
                maxLength={280}
                value={notesPublic}
                onChange={(e) => setNotesPublic(e.target.value)}
                className={fieldInputClass}
              />
            </div>

            <PrimaryButton
              type="submit"
              loading={busy}
              disabled={!hospitalId}
              className="w-full sm:w-auto"
            >
              {t('family.submitTicket')}
            </PrimaryButton>
          </form>
        </Card>
      ) : null}

      {step === 'done' && submitted ? (
        <Card className="space-y-5">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge status={submitted.status} />
              <BloodGroupBadge group={submitted.blood_group_needed} />
            </div>
            <h2 className="pt-2 text-lg font-semibold text-[var(--color-ink)]">
              {t('family.ticketCreatedTitle')}
            </h2>
            <p className="text-sm text-[var(--color-ink-muted)]">
              {t('family.ticketCreatedBody')}
            </p>
          </div>

          <div className="rounded-xl border border-[var(--color-border)] bg-slate-50 p-4">
            <div className="mb-1.5 text-xs font-medium text-[var(--color-ink-muted)]">
              {t('family.trackingUrlLabel')}
            </div>
            <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
              <code className="flex-1 break-all rounded-lg border border-[var(--color-border)] bg-white px-3 py-2 font-mono text-xs text-[var(--color-ink)]">
                {trackingUrl}
              </code>
              <SecondaryButton type="button" onClick={() => void handleCopy()}>
                {copied ? (
                  <>
                    <Check className="h-4 w-4 text-[var(--color-verified)]" aria-hidden="true" />
                    <span>{t('common.copied')}</span>
                  </>
                ) : (
                  <>
                    <Copy className="h-4 w-4" aria-hidden="true" />
                    <span>{t('common.copy')}</span>
                  </>
                )}
              </SecondaryButton>
            </div>
          </div>

          <div className="flex flex-wrap gap-3">
            <Link
              to={submitted.tracking_path}
              className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-[var(--color-crimson)] px-4 text-sm font-medium text-white hover:bg-[var(--color-crimson-hover)]"
            >
              <ExternalLink className="h-4 w-4" aria-hidden="true" />
              <span>{t('family.openTracker')}</span>
            </Link>
            <SecondaryButton type="button" onClick={resetForm}>
              {t('family.newTicket')}
            </SecondaryButton>
          </div>
        </Card>
      ) : null}
    </div>
  );
}
