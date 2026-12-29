import { Plus } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type AdminCity,
  type AdminHospital,
  createAdminHospital,
  suspendAdminHospital,
  verifyAdminHospital,
} from '../../api/endpoints';
import {
  AlertBanner,
  Card,
  EmptyState,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import { toLocale } from '../../utils/format';

export function AdminHospitalsTab({
  hospitals,
  cities,
  onChanged,
}: {
  hospitals: AdminHospital[];
  cities: AdminCity[];
  onChanged: () => Promise<void>;
}) {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [statusFilter, setStatusFilter] = useState('');
  const [addOpen, setAddOpen] = useState(false);
  const [suspendTarget, setSuspendTarget] = useState<AdminHospital | null>(null);
  const [suspendReason, setSuspendReason] = useState('');

  const [cityId, setCityId] = useState(cities[0]?.id ?? '');
  const [name, setName] = useState('');
  const [facilityType, setFacilityType] = useState<'HOSPITAL' | 'BLOOD_BANK' | 'CLINIC'>('HOSPITAL');
  const [address, setAddress] = useState('');
  const [publicPhone, setPublicPhone] = useState('');
  const [licenseRef, setLicenseRef] = useState('');
  const [lat, setLat] = useState('3.8689');
  const [lng, setLng] = useState('11.5117');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const filtered = statusFilter
    ? hospitals.filter((h) => h.status === statusFilter)
    : hospitals;

  const handleVerify = async (id: string) => {
    setBusy(true);
    setError(null);
    try {
      await verifyAdminHospital(id);
      await onChanged();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleSuspend = async (event: FormEvent) => {
    event.preventDefault();
    if (!suspendTarget) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await suspendAdminHospital(suspendTarget.id, suspendReason.trim());
      setSuspendTarget(null);
      setSuspendReason('');
      await onChanged();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleCreate = async (event: FormEvent) => {
    event.preventDefault();
    const resolvedCity = cityId || cities[0]?.id;
    if (!resolvedCity) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createAdminHospital({
        city_id: resolvedCity,
        name: name.trim(),
        facility_type: facilityType,
        address_text: address.trim(),
        public_phone: publicPhone.trim(),
        license_reference: licenseRef.trim(),
        lat: Number(lat),
        lng: Number(lng),
      });
      setAddOpen(false);
      setName('');
      setAddress('');
      setPublicPhone('');
      setLicenseRef('');
      await onChanged();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(['', 'PENDING', 'VERIFIED', 'SUSPENDED'] as const).map((st) => (
            <button
              key={st || 'ALL'}
              type="button"
              onClick={() => setStatusFilter(st)}
              className={`min-h-9 rounded-full px-3 text-xs font-medium transition-colors ${
                statusFilter === st
                  ? 'bg-[var(--color-crimson)] text-white'
                  : 'border border-[var(--color-border)] bg-[var(--color-surface)] text-[var(--color-ink-muted)] hover:bg-slate-50'
              }`}
            >
              {st ? t(`status.${st}`) : t('common.all')}
            </button>
          ))}
        </div>
        <PrimaryButton
          type="button"
          onClick={() => {
            setCityId((prev) => prev || cities[0]?.id || '');
            setAddOpen(true);
          }}
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>{t('admin.hospitals.add')}</span>
        </PrimaryButton>
      </div>

      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}

      {filtered.length === 0 ? <EmptyState title={t('common.noResults')} /> : null}

      <div className="space-y-3">
        {filtered.map((h) => (
          <Card key={h.id} className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-base font-semibold text-[var(--color-ink)]">{h.name}</h3>
                <StatusBadge status={h.status} />
              </div>
              <p className="text-xs text-[var(--color-ink-muted)]">
                {h.facility_type} · {h.city_slug} · {h.address_text}
              </p>
              {h.suspension_reason ? (
                <p className="text-xs text-[var(--color-crimson)]">{h.suspension_reason}</p>
              ) : null}
            </div>

            <div className="flex flex-wrap gap-2">
              {h.status !== 'VERIFIED' ? (
                <PrimaryButton
                  type="button"
                  disabled={busy}
                  onClick={() => void handleVerify(h.id)}
                >
                  {t('admin.hospitals.verify')}
                </PrimaryButton>
              ) : null}
              {h.status !== 'SUSPENDED' ? (
                <SecondaryButton
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    setSuspendTarget(h);
                    setSuspendReason('');
                  }}
                >
                  {t('admin.hospitals.suspend')}
                </SecondaryButton>
              ) : null}
            </div>
          </Card>
        ))}
      </div>

      <ModalDialog
        open={addOpen}
        title={t('admin.hospitals.add')}
        onClose={() => setAddOpen(false)}
      >
        <form onSubmit={(e) => void handleCreate(e)} className="space-y-3">
          <div>
            <label htmlFor="adm-h-city" className={fieldLabelClass}>
              {t('common.city')}
            </label>
            <select
              id="adm-h-city"
              value={cityId || cities[0]?.id || ''}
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
          <div>
            <label htmlFor="adm-h-name" className={fieldLabelClass}>
              {t('admin.hospitals.name')}
            </label>
            <input
              id="adm-h-name"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className={fieldInputClass}
            />
          </div>
          <div>
            <label htmlFor="adm-h-type" className={fieldLabelClass}>
              {t('admin.hospitals.type')}
            </label>
            <select
              id="adm-h-type"
              value={facilityType}
              onChange={(e) =>
                setFacilityType(e.target.value as 'HOSPITAL' | 'BLOOD_BANK' | 'CLINIC')
              }
              className={fieldInputClass}
            >
              <option value="HOSPITAL">HOSPITAL</option>
              <option value="BLOOD_BANK">BLOOD_BANK</option>
              <option value="CLINIC">CLINIC</option>
            </select>
          </div>
          <div>
            <label htmlFor="adm-h-addr" className={fieldLabelClass}>
              {t('admin.hospitals.address')}
            </label>
            <input
              id="adm-h-addr"
              required
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className={fieldInputClass}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="adm-h-phone" className={fieldLabelClass}>
                {t('admin.hospitals.phone')}
              </label>
              <input
                id="adm-h-phone"
                value={publicPhone}
                onChange={(e) => setPublicPhone(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <div>
              <label htmlFor="adm-h-lic" className={fieldLabelClass}>
                {t('admin.hospitals.license')}
              </label>
              <input
                id="adm-h-lic"
                value={licenseRef}
                onChange={(e) => setLicenseRef(e.target.value)}
                className={fieldInputClass}
              />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="adm-h-lat" className={fieldLabelClass}>
                {t('admin.hospitals.lat')}
              </label>
              <input
                id="adm-h-lat"
                type="number"
                step="any"
                required
                value={lat}
                onChange={(e) => setLat(e.target.value)}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="adm-h-lng" className={fieldLabelClass}>
                {t('admin.hospitals.lng')}
              </label>
              <input
                id="adm-h-lng"
                type="number"
                step="any"
                required
                value={lng}
                onChange={(e) => setLng(e.target.value)}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <SecondaryButton type="button" onClick={() => setAddOpen(false)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton type="submit" loading={busy}>
              {t('common.save')}
            </PrimaryButton>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(suspendTarget)}
        title={t('admin.hospitals.suspendTitle')}
        onClose={() => setSuspendTarget(null)}
      >
        <form onSubmit={(e) => void handleSuspend(e)} className="space-y-4">
          <div>
            <label htmlFor="suspend-reason" className={fieldLabelClass}>
              {t('admin.hospitals.suspendReason')}
            </label>
            <input
              id="suspend-reason"
              required
              maxLength={240}
              value={suspendReason}
              onChange={(e) => setSuspendReason(e.target.value)}
              className={fieldInputClass}
            />
          </div>
          <div className="flex justify-end gap-2">
            <SecondaryButton type="button" onClick={() => setSuspendTarget(null)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton type="submit" loading={busy}>
              {t('admin.hospitals.suspend')}
            </PrimaryButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
