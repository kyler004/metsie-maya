import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { extractErrorMessage } from '../../api/client';
import {
  type HospitalRequest,
  approveFamilyTicket,
  rejectFamilyTicket,
} from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  EmptyState,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  UrgencyBadge,
  fieldInputClass,
  fieldLabelClass,
} from '../../components/ui';
import {
  BLOOD_GROUPS,
  type RequiredBloodGroupValue,
  URGENCY_LEVELS,
  type UrgencyValue,
  formatDateTime,
  toLocale,
} from '../../utils/format';

interface HospitalQueueTabProps {
  queue: HospitalRequest[];
  onChanged: () => Promise<void>;
}

export function HospitalQueueTab({ queue, onChanged }: HospitalQueueTabProps) {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [approveTarget, setApproveTarget] = useState<HospitalRequest | null>(null);
  const [bloodGroup, setBloodGroup] = useState<RequiredBloodGroupValue>('O+');
  const [unitsNeeded, setUnitsNeeded] = useState(1);
  const [urgency, setUrgency] = useState<UrgencyValue>('URGENT');
  const [isogroupOnly, setIsogroupOnly] = useState(false);

  const [rejectTarget, setRejectTarget] = useState<HospitalRequest | null>(null);
  const [rejectReason, setRejectReason] = useState('');

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const openApprove = (ticket: HospitalRequest) => {
    setApproveTarget(ticket);
    setBloodGroup(ticket.blood_group_needed as RequiredBloodGroupValue);
    setUnitsNeeded(ticket.units_needed);
    setUrgency(ticket.urgency as UrgencyValue);
    setIsogroupOnly(Boolean(ticket.require_isogroup_only));
    setError(null);
  };

  const handleApprove = async (event: FormEvent) => {
    event.preventDefault();
    if (!approveTarget) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await approveFamilyTicket(approveTarget.id, {
        blood_group_needed: bloodGroup,
        units_needed: Number(unitsNeeded),
        urgency,
        require_isogroup_only: isogroupOnly,
      });
      setApproveTarget(null);
      await onChanged();
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  const handleReject = async (event: FormEvent) => {
    event.preventDefault();
    if (!rejectTarget) {
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await rejectFamilyTicket(rejectTarget.id, rejectReason.trim());
      setRejectTarget(null);
      setRejectReason('');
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

      {queue.length === 0 ? <EmptyState title={t('hospital.queue.empty')} /> : null}

      <div className="space-y-3">
        {queue.map((ticket) => (
          <Card key={ticket.id} className="space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <BloodGroupBadge group={ticket.blood_group_needed} />
                  <UrgencyBadge urgency={ticket.urgency} />
                  <span className="tabular-nums text-xs font-medium text-[var(--color-ink-muted)]">
                    {ticket.units_needed} u
                  </span>
                </div>
                {ticket.ward_bed_ref ? (
                  <div className="text-sm font-medium text-[var(--color-ink)]">
                    {ticket.ward_bed_ref}
                  </div>
                ) : null}
                {ticket.notes_public ? (
                  <p className="text-sm text-[var(--color-ink-muted)]">{ticket.notes_public}</p>
                ) : null}
              </div>
              <span className="tabular-nums text-xs text-[var(--color-ink-muted)]">
                {formatDateTime(ticket.created_at, locale)}
              </span>
            </div>

            <div className="flex flex-wrap gap-2">
              <PrimaryButton type="button" onClick={() => openApprove(ticket)}>
                {t('hospital.queue.approve')}
              </PrimaryButton>
              <SecondaryButton
                type="button"
                onClick={() => {
                  setRejectTarget(ticket);
                  setRejectReason('');
                  setError(null);
                }}
              >
                {t('hospital.queue.reject')}
              </SecondaryButton>
            </div>
          </Card>
        ))}
      </div>

      <ModalDialog
        open={Boolean(approveTarget)}
        title={t('hospital.queue.approveTitle')}
        onClose={() => setApproveTarget(null)}
      >
        <form onSubmit={(e) => void handleApprove(e)} className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-3">
            <div>
              <label htmlFor="approve-bg" className={fieldLabelClass}>
                {t('common.bloodGroup')}
              </label>
              <select
                id="approve-bg"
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
              <label htmlFor="approve-units" className={fieldLabelClass}>
                {t('common.units')}
              </label>
              <input
                id="approve-units"
                type="number"
                min={1}
                max={20}
                value={unitsNeeded}
                onChange={(e) => setUnitsNeeded(Number(e.target.value))}
                className={`${fieldInputClass} tabular-nums`}
              />
            </div>
            <div>
              <label htmlFor="approve-urg" className={fieldLabelClass}>
                {t('common.urgency')}
              </label>
              <select
                id="approve-urg"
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

          <label className="flex cursor-pointer items-center gap-2.5 text-sm text-[var(--color-ink)]">
            <input
              type="checkbox"
              checked={isogroupOnly}
              onChange={(e) => setIsogroupOnly(e.target.checked)}
              className="h-5 w-5 accent-[var(--color-crimson)]"
            />
            <span>{t('hospital.queue.isogroupOnly')}</span>
          </label>

          <div className="flex justify-end gap-2">
            <SecondaryButton type="button" onClick={() => setApproveTarget(null)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton type="submit" loading={busy}>
              {t('hospital.queue.approve')}
            </PrimaryButton>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(rejectTarget)}
        title={t('hospital.queue.rejectTitle')}
        onClose={() => setRejectTarget(null)}
      >
        <form onSubmit={(e) => void handleReject(e)} className="space-y-4">
          <div>
            <label htmlFor="reject-reason" className={fieldLabelClass}>
              {t('hospital.queue.rejectReason')}
            </label>
            <input
              id="reject-reason"
              type="text"
              required
              maxLength={240}
              value={rejectReason}
              onChange={(e) => setRejectReason(e.target.value)}
              className={fieldInputClass}
            />
          </div>
          <div className="flex justify-end gap-2">
            <SecondaryButton type="button" onClick={() => setRejectTarget(null)}>
              {t('common.cancel')}
            </SecondaryButton>
            <PrimaryButton type="submit" loading={busy}>
              {t('hospital.queue.reject')}
            </PrimaryButton>
          </div>
        </form>
      </ModalDialog>
    </div>
  );
}
