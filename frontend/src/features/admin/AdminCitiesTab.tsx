import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import { type AdminCity, updateAdminCity } from '../../api/endpoints';
import {
  AlertBanner,
  Card,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import { toLocale } from '../../utils/format';

export function AdminCitiesTab({
  cities,
  onChanged,
}: {
  cities: AdminCity[];
  onChanged: () => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [editing, setEditing] = useState<AdminCity | null>(null);
  const [radii, setRadii] = useState('');
  const [intervalMin, setIntervalMin] = useState(12);
  const [multiplier, setMultiplier] = useState(2);
  const [cooldownMale, setCooldownMale] = useState(90);
  const [cooldownFemale, setCooldownFemale] = useState(120);
  const [cooldownUnspec, setCooldownUnspec] = useState(120);
  const [dailyCap, setDailyCap] = useState(2);
  const [isActive, setIsActive] = useState(true);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const openEdit = (city: AdminCity) => {
    setEditing(city);
    setRadii((city.wave_radii_km ?? [5, 15, 30]).join(', '));
    setIntervalMin(city.wave_interval_minutes ?? 12);
    setMultiplier(city.default_pledge_multiplier ?? 2);
    setCooldownMale(city.cooldown_male_days ?? 90);
    setCooldownFemale(city.cooldown_female_days ?? 120);
    setCooldownUnspec(city.cooldown_unspecified_days ?? 120);
    setDailyCap(city.daily_alert_cap ?? 2);
    setIsActive(Boolean(city.is_active));
    setError(null);
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    if (!editing) {
      return;
    }
    const parsedRadii = radii
      .split(',')
      .map((s) => Number(s.trim()))
      .filter((n) => Number.isFinite(n) && n >= 1);
    setBusy(true);
    setError(null);
    try {
      await updateAdminCity(editing.id, {
        wave_radii_km: parsedRadii.length > 0 ? parsedRadii : [5, 15, 30],
        wave_interval_minutes: Number(intervalMin),
        default_pledge_multiplier: Number(multiplier),
        cooldown_male_days: Number(cooldownMale),
        cooldown_female_days: Number(cooldownFemale),
        cooldown_unspecified_days: Number(cooldownUnspec),
        daily_alert_cap: Number(dailyCap),
        is_active: isActive,
      });
      setEditing(null);
      await onChanged();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2">
        {cities.map((city) => (
          <Card key={city.id} className="space-y-3">
            <div className="flex items-start justify-between gap-2">
              <div>
                <h3 className="text-base font-semibold text-[var(--color-ink)]">
                  {locale === 'en' ? city.name_en : city.name_fr}
                </h3>
                <p className="text-xs text-[var(--color-ink-muted)]">
                  {city.slug} · {city.timezone}
                </p>
              </div>
              <SecondaryButton type="button" onClick={() => openEdit(city)}>
                {t('admin.cities.edit')}
              </SecondaryButton>
            </div>
            <dl className="grid grid-cols-2 gap-2 text-xs text-[var(--color-ink-muted)] tabular-nums">
              <div>
                <dt>Waves</dt>
                <dd className="font-medium text-[var(--color-ink)]">
                  {(city.wave_radii_km ?? []).join(' → ')} km ({city.wave_interval_minutes} min)
                </dd>
              </div>
              <div>
                <dt>{t('admin.cities.dailyCap')}</dt>
                <dd className="font-medium text-[var(--color-ink)]">{city.daily_alert_cap}</dd>
              </div>
              <div>
                <dt>{t('admin.cities.multiplier')}</dt>
                <dd className="font-medium text-[var(--color-ink)]">
                  {city.default_pledge_multiplier}×
                </dd>
              </div>
              <div>
                <dt>Cooldown</dt>
                <dd className="font-medium text-[var(--color-ink)]">
                  {city.cooldown_male_days} / {city.cooldown_female_days} d
                </dd>
              </div>
            </dl>
          </Card>
        ))}
      </div>

      <ModalDialog
        open={Boolean(editing)}
        title={editing ? `${editing.name_fr} / ${editing.name_en}` : ''}
        onClose={() => setEditing(null)}
      >
        <form onSubmit={(e) => void handleSave(e)} className="space-y-3">
          <div>
            <label htmlFor="city-radii" className={fieldLabelClass}>
              {t('admin.cities.radii')}
            </label>
            <input
              id="city-radii"
              required
              value={radii}
              onChange={(e) => setRadii(e.target.value)}
              className={fieldInputClass}
            />
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label htmlFor="city-interval" className={fieldLabelClass}>
                {t('admin.cities.interval')}
              </label>
              <input
                id="city-interval"
                type="number"
                min={1}
                value={intervalMin}
                onChange={(e) => setIntervalMin(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="city-mult" className={fieldLabelClass}>
                {t('admin.cities.multiplier')}
              </label>
              <input
                id="city-mult"
                type="number"
                min={1}
                value={multiplier}
                onChange={(e) => setMultiplier(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="city-cap" className={fieldLabelClass}>
                {t('admin.cities.dailyCap')}
              </label>
              <input
                id="city-cap"
                type="number"
                min={1}
                value={dailyCap}
                onChange={(e) => setDailyCap(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label htmlFor="city-cd-m" className={fieldLabelClass}>
                {t('admin.cities.cooldownMale')}
              </label>
              <input
                id="city-cd-m"
                type="number"
                min={30}
                value={cooldownMale}
                onChange={(e) => setCooldownMale(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="city-cd-f" className={fieldLabelClass}>
                {t('admin.cities.cooldownFemale')}
              </label>
              <input
                id="city-cd-f"
                type="number"
                min={30}
                value={cooldownFemale}
                onChange={(e) => setCooldownFemale(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="city-cd-u" className={fieldLabelClass}>
                {t('admin.cities.cooldownUnspec')}
              </label>
              <input
                id="city-cd-u"
                type="number"
                min={30}
                value={cooldownUnspec}
                onChange={(e) => setCooldownUnspec(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={isActive}
              onChange={(e) => setIsActive(e.target.checked)}
              className="h-5 w-5 accent-[var(--color-crimson)]"
            />
            <span>{t('admin.cities.active')}</span>
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <SecondaryButton type="button" onClick={() => setEditing(null)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton type="submit" loading={busy}>
              {t('common.save')}
            </PrimaryButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
