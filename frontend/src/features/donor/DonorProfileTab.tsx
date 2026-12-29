import { Bell, MapPin, Trash2 } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type DonorProfile,
  type PublicCity,
  type PushSubscriptionSummary,
  deletePushSubscription,
  getDonorProfile,
  listCities,
  listPushSubscriptions,
  registerPushSubscription,
  setDonorAvailability,
  updateDonorLocation,
  updateDonorProfile,
} from '../../api/endpoints';
import {
  AlertBanner,
  Card,
  LoadingBlock,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import {
  DONOR_BLOOD_GROUPS,
  type DonorBloodGroupValue,
  YAOUNDE_NEIGHBORHOODS,
  formatDate,
  formatDateTime,
  toLocale,
} from '../../utils/format';
import { isWebPushSupported, subscribeBrowserPush } from '../../utils/push';

export function DonorProfileTab() {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [profile, setProfile] = useState<DonorProfile | null>(null);
  const [cities, setCities] = useState<PublicCity[]>([]);
  const [pushSubs, setPushSubs] = useState<PushSubscriptionSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error' | 'info'; msg: string } | null>(
    null,
  );

  // Editable profile fields
  const [displayName, setDisplayName] = useState('');
  const [cityId, setCityId] = useState('');
  const [bloodGroup, setBloodGroup] = useState<DonorBloodGroupValue>('UNKNOWN');
  const [sexForCooldown, setSexForCooldown] = useState<'MALE' | 'FEMALE' | 'UNSPECIFIED'>(
    'UNSPECIFIED',
  );
  const [customCooldown, setCustomCooldown] = useState('');
  const [lastDonationAt, setLastDonationAt] = useState('');
  const [smsOptIn, setSmsOptIn] = useState(true);
  const [consentChecked, setConsentChecked] = useState(false);

  const [homePreset, setHomePreset] = useState('');
  const [workPreset, setWorkPreset] = useState('');

  const hydrate = useCallback((p: DonorProfile) => {
    setProfile(p);
    setDisplayName(p.display_name ?? '');
    setCityId(p.city_id ?? '');
    setBloodGroup(p.blood_group as DonorBloodGroupValue);
    setSexForCooldown(p.sex_for_cooldown as 'MALE' | 'FEMALE' | 'UNSPECIFIED');
    setCustomCooldown(p.custom_cooldown_days ? String(p.custom_cooldown_days) : '');
    setLastDonationAt(p.last_donation_at ?? '');
    setSmsOptIn(p.sms_opt_in);
    setConsentChecked(Boolean(p.consented_at));
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([
      getDonorProfile(controller.signal),
      listCities(undefined, controller.signal),
      listPushSubscriptions(controller.signal),
    ])
      .then(([p, c, subs]) => {
        hydrate(p);
        setCities(c.results);
        setPushSubs(subs.results);
      })
      .catch((err) => {
        if ((err as { name?: string })?.name !== 'AbortError') {
          setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
        }
      })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [hydrate, t]);

  const handleToggleAvailability = async () => {
    if (!profile) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await setDonorAvailability(!profile.is_available);
      hydrate(updated);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const handleSaveProfile = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await updateDonorProfile({
        display_name: displayName.trim(),
        city_id: cityId || undefined,
        blood_group: bloodGroup,
        sex_for_cooldown: sexForCooldown,
        custom_cooldown_days: customCooldown.trim() ? Number(customCooldown) : null,
        last_donation_at: lastDonationAt || null,
        sms_opt_in: smsOptIn,
        ...(consentChecked ? { consent_version: 'v1' } : {}),
      });
      hydrate(updated);
      setFeedback({ tone: 'success', msg: t('donor.profile.saved') });
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const applyLocation = async (payload: {
    home_lat?: number;
    home_lng?: number;
    work_lat?: number;
    work_lng?: number;
    clear_work?: boolean;
  }) => {
    setBusy(true);
    setFeedback(null);
    try {
      const updated = await updateDonorLocation({
        ...payload,
        clear_work: Boolean(payload.clear_work),
      });
      hydrate(updated);
      setFeedback({ tone: 'success', msg: t('donor.profile.locationSaved') });
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const handleGpsHome = () => {
    if (typeof navigator === 'undefined' || !navigator.geolocation) {
      setFeedback({ tone: 'info', msg: t('donor.profile.gpsUnavailable') });
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        void applyLocation({
          home_lat: pos.coords.latitude,
          home_lng: pos.coords.longitude,
        });
      },
      () => setFeedback({ tone: 'info', msg: t('donor.profile.gpsUnavailable') }),
      { timeout: 8000 },
    );
  };

  const handleEnablePush = async () => {
    if (!isWebPushSupported()) {
      setFeedback({ tone: 'info', msg: t('donor.profile.pushUnsupported') });
      return;
    }
    const vapidKey = import.meta.env.VITE_VAPID_PUBLIC_KEY ?? '';
    if (!vapidKey) {
      setFeedback({ tone: 'info', msg: t('donor.profile.pushMissingKey') });
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const subPayload = await subscribeBrowserPush(vapidKey);
      await registerPushSubscription(subPayload);
      const [p, subs] = await Promise.all([getDonorProfile(), listPushSubscriptions()]);
      hydrate(p);
      setPushSubs(subs.results);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteSub = async (id: string) => {
    setBusy(true);
    try {
      await deletePushSubscription(id);
      const [p, subs] = await Promise.all([getDonorProfile(), listPushSubscriptions()]);
      hydrate(p);
      setPushSubs(subs.results);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  if (loading || !profile) {
    return <LoadingBlock />;
  }

  return (
    <div className="space-y-5">
      {feedback ? (
        <AlertBanner
          tone={feedback.tone}
          message={feedback.msg}
          onDismiss={() => setFeedback(null)}
        />
      ) : null}

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[var(--color-ink)]">
              {t('donor.profile.availabilityTitle')}
            </h2>
            <p className="mt-0.5 text-sm text-[var(--color-ink-muted)]">
              {profile.eligible_for_urgent_alerts
                ? t('donor.profile.eligible')
                : t('donor.profile.notEligible')}
              {profile.next_eligible_at
                ? ` · ${t('donor.profile.nextEligible')}: ${formatDate(profile.next_eligible_at, locale)}`
                : ''}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status={profile.blood_group_status} />
            <PrimaryButton
              type="button"
              loading={busy}
              onClick={() => void handleToggleAvailability()}
            >
              {profile.is_available
                ? t('donor.profile.available')
                : t('donor.profile.unavailable')}
            </PrimaryButton>
          </div>
        </div>

        {profile.ineligibility_reasons.length > 0 ? (
          <div className="flex flex-wrap gap-1.5 border-t border-[var(--color-border)] pt-3">
            {profile.ineligibility_reasons.map((reason) => (
              <span
                key={reason}
                className="rounded-full bg-[var(--color-caution-soft)] px-2.5 py-0.5 text-xs font-medium text-[var(--color-caution)]"
              >
                {t(`donor.profile.reasonLabels.${reason}`, reason)}
              </span>
            ))}
          </div>
        ) : null}
      </Card>

      <Card>
        <h2 className="mb-4 text-base font-semibold text-[var(--color-ink)]">
          {t('donor.profile.formTitle')}
        </h2>
        <form onSubmit={(e) => void handleSaveProfile(e)} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="donor-display-name" className={fieldLabelClass}>
                {t('donor.displayName')}
              </label>
              <input
                id="donor-display-name"
                type="text"
                maxLength={120}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                className={fieldInputClass}
              />
            </div>

            <div>
              <label htmlFor="donor-city" className={fieldLabelClass}>
                {t('common.city')}
              </label>
              <select
                id="donor-city"
                value={cityId}
                onChange={(e) => setCityId(e.target.value)}
                className={fieldInputClass}
              >
                {cities.map((c) => (
                  <option key={c.id} value={c.id}>
                    {locale === 'en' ? c.name_en : c.name_fr}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="donor-blood-group" className={fieldLabelClass}>
                {t('common.bloodGroup')}
              </label>
              <select
                id="donor-blood-group"
                value={bloodGroup}
                onChange={(e) => setBloodGroup(e.target.value as DonorBloodGroupValue)}
                className={fieldInputClass}
              >
                {DONOR_BLOOD_GROUPS.map((bg) => (
                  <option key={bg} value={bg}>
                    {bg}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="donor-sex" className={fieldLabelClass}>
                {t('donor.profile.sexCooldown')}
              </label>
              <select
                id="donor-sex"
                value={sexForCooldown}
                onChange={(e) =>
                  setSexForCooldown(e.target.value as 'MALE' | 'FEMALE' | 'UNSPECIFIED')
                }
                className={fieldInputClass}
              >
                <option value="MALE">{t('donor.profile.sexOptions.MALE')}</option>
                <option value="FEMALE">{t('donor.profile.sexOptions.FEMALE')}</option>
                <option value="UNSPECIFIED">{t('donor.profile.sexOptions.UNSPECIFIED')}</option>
              </select>
            </div>

            <div>
              <label htmlFor="donor-last-donation" className={fieldLabelClass}>
                {t('donor.profile.lastDonation')} ({t('common.optional')})
              </label>
              <input
                id="donor-last-donation"
                type="date"
                value={lastDonationAt}
                onChange={(e) => setLastDonationAt(e.target.value)}
                className={fieldInputClass}
              />
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="donor-custom-cooldown" className={fieldLabelClass}>
                {t('donor.profile.customCooldown')} ({t('common.optional')})
              </label>
              <input
                id="donor-custom-cooldown"
                type="number"
                min={1}
                max={365}
                value={customCooldown}
                onChange={(e) => setCustomCooldown(e.target.value)}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>

            <div className="flex items-end">
              <label className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-[var(--color-ink)]">
                <input
                  type="checkbox"
                  checked={smsOptIn}
                  onChange={(e) => setSmsOptIn(e.target.checked)}
                  className="h-5 w-5 accent-[var(--color-crimson)]"
                />
                <span>{t('donor.profile.smsOptIn')}</span>
              </label>
            </div>
          </div>

          <label className="flex cursor-pointer items-start gap-2.5 rounded-xl border border-[var(--color-border)] bg-slate-50 p-3 text-sm text-[var(--color-ink)]">
            <input
              type="checkbox"
              checked={consentChecked}
              onChange={(e) => setConsentChecked(e.target.checked)}
              className="mt-0.5 h-5 w-5 accent-[var(--color-crimson)]"
            />
            <span>{t('donor.profile.consentLabel')}</span>
          </label>

          <PrimaryButton type="submit" loading={busy}>
            {t('common.save')}
          </PrimaryButton>
        </form>
      </Card>

      <Card className="space-y-4">
        <div>
          <h2 className="text-base font-semibold text-[var(--color-ink)]">
            {t('donor.profile.locationTitle')}
          </h2>
          <p className="mt-1 text-sm text-[var(--color-ink-muted)]">
            {t('donor.profile.locationNote')}
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2 rounded-xl border border-[var(--color-border)] p-4">
            <div className="text-xs font-semibold text-[var(--color-ink)]">
              {t('donor.profile.homePin')}
            </div>
            <div className="tabular-nums text-xs text-[var(--color-ink-muted)]">
              {profile.home_lat != null && profile.home_lng != null
                ? `${profile.home_lat.toFixed(3)}, ${profile.home_lng.toFixed(3)} (±${profile.grid_resolution_m} m)`
                : '—'}
            </div>
            <select
              value={homePreset}
              onChange={(e) => {
                setHomePreset(e.target.value);
                const match = YAOUNDE_NEIGHBORHOODS.find((n) => n.id === e.target.value);
                if (match) {
                  void applyLocation({ home_lat: match.lat, home_lng: match.lng });
                }
              }}
              className={fieldInputClass}
            >
              <option value="">{t('donor.profile.presetPlaceholder')}</option>
              {YAOUNDE_NEIGHBORHOODS.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
            <SecondaryButton type="button" onClick={handleGpsHome} disabled={busy}>
              <MapPin className="h-4 w-4" aria-hidden="true" />
              <span>{t('donor.profile.useGps')}</span>
            </SecondaryButton>
          </div>

          <div className="space-y-2 rounded-xl border border-[var(--color-border)] p-4">
            <div className="text-xs font-semibold text-[var(--color-ink)]">
              {t('donor.profile.workPin')}
            </div>
            <div className="tabular-nums text-xs text-[var(--color-ink-muted)]">
              {profile.work_lat != null && profile.work_lng != null
                ? `${profile.work_lat.toFixed(3)}, ${profile.work_lng.toFixed(3)} (±${profile.grid_resolution_m} m)`
                : '—'}
            </div>
            <select
              value={workPreset}
              onChange={(e) => {
                setWorkPreset(e.target.value);
                const match = YAOUNDE_NEIGHBORHOODS.find((n) => n.id === e.target.value);
                if (match) {
                  void applyLocation({ work_lat: match.lat, work_lng: match.lng });
                }
              }}
              className={fieldInputClass}
            >
              <option value="">{t('donor.profile.presetPlaceholder')}</option>
              {YAOUNDE_NEIGHBORHOODS.map((n) => (
                <option key={n.id} value={n.id}>
                  {n.label}
                </option>
              ))}
            </select>
            {profile.work_lat != null ? (
              <SecondaryButton
                type="button"
                disabled={busy}
                onClick={() => void applyLocation({ clear_work: true })}
              >
                {t('donor.profile.clearWork')}
              </SecondaryButton>
            ) : null}
          </div>
        </div>
      </Card>

      <Card className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-semibold text-[var(--color-ink)]">
            {t('donor.profile.pushTitle')}
          </h2>
          <SecondaryButton type="button" disabled={busy} onClick={() => void handleEnablePush()}>
            <Bell className="h-4 w-4" aria-hidden="true" />
            <span>{t('donor.profile.pushEnable')}</span>
          </SecondaryButton>
        </div>

        {pushSubs.length === 0 ? (
          <p className="text-sm text-[var(--color-ink-muted)]">{t('donor.profile.pushEmpty')}</p>
        ) : (
          <ul className="divide-y divide-[var(--color-border)] rounded-xl border border-[var(--color-border)]">
            {pushSubs.map((sub) => (
              <li key={sub.id} className="flex items-center justify-between gap-3 px-4 py-3 text-sm">
                <div>
                  <div className="font-medium text-[var(--color-ink)]">
                    {sub.user_agent_short || 'Browser device'}
                  </div>
                  <div className="text-xs text-[var(--color-ink-muted)]">
                    {formatDateTime(sub.created_at, locale)}
                  </div>
                </div>
                <SecondaryButton
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDeleteSub(sub.id)}
                >
                  <Trash2 className="h-4 w-4 text-[var(--color-crimson)]" aria-hidden="true" />
                  <span>{t('donor.profile.pushRemove')}</span>
                </SecondaryButton>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
