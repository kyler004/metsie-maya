import { ArrowLeft, CheckCircle2 } from 'lucide-react';
import { type FormEvent, useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';

import { createIdempotencyKey, extractErrorMessage } from '../../api/client';
import {
  type HospitalRequest,
  type HospitalRequestDetail,
  checkinDonorDonation,
  closeHospitalRequest,
  createHospitalRequest,
  deferHospitalPledge,
  extendHospitalRequest,
  fulfillHospitalRequest,
  getHospitalRequestDetail,
} from '../../api/endpoints';
import {
  AlertBanner,
  BloodGroupBadge,
  Card,
  EmptyState,
  LoadingBlock,
  ModalDialog,
  PrimaryButton,
  SecondaryButton,
  StatusBadge,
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

export function HospitalNewRequestTab({ onCreated }: { onCreated: (req: HospitalRequest) => void }) {
  const { t } = useTranslation();
  const [bloodGroup, setBloodGroup] = useState<RequiredBloodGroupValue>('O+');
  const [unitsNeeded, setUnitsNeeded] = useState(1);
  const [urgency, setUrgency] = useState<UrgencyValue>('URGENT');
  const [isogroupOnly, setIsogroupOnly] = useState(false);
  const [wardRef, setWardRef] = useState('');
  const [notesPublic, setNotesPublic] = useState('');
  const [idemKey, setIdemKey] = useState(() => createIdempotencyKey());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const created = await createHospitalRequest(
        {
          blood_group_needed: bloodGroup,
          units_needed: Number(unitsNeeded),
          urgency,
          require_isogroup_only: isogroupOnly,
          ward_bed_ref: wardRef.trim(),
          notes_public: notesPublic.trim(),
        },
        idemKey,
      );
      setIdemKey(createIdempotencyKey());
      setWardRef('');
      setNotesPublic('');
      onCreated(created);
    } catch (err) {
      setError(extractErrorMessage(err, t('common.errorGeneric')));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="max-w-2xl space-y-4">
      <h2 className="text-base font-semibold text-[var(--color-ink)]">
        {t('hospital.requests.createTitle')}
      </h2>
      {error ? (
        <AlertBanner tone="error" message={error} onDismiss={() => setError(null)} />
      ) : null}
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
        <div className="grid gap-4 sm:grid-cols-3">
          <div>
            <label htmlFor="hosp-bg" className={fieldLabelClass}>
              {t('common.bloodGroup')}
            </label>
            <select
              id="hosp-bg"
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
            <label htmlFor="hosp-units" className={fieldLabelClass}>
              {t('common.units')}
            </label>
            <input
              id="hosp-units"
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
            <label htmlFor="hosp-urg" className={fieldLabelClass}>
              {t('common.urgency')}
            </label>
            <select
              id="hosp-urg"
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
          <label htmlFor="hosp-ward" className={fieldLabelClass}>
            {t('common.wardRef')} ({t('common.optional')})
          </label>
          <input
            id="hosp-ward"
            type="text"
            maxLength={64}
            value={wardRef}
            onChange={(e) => setWardRef(e.target.value)}
            className={fieldInputClass}
          />
        </div>

        <div>
          <label htmlFor="hosp-notes" className={fieldLabelClass}>
            {t('common.notesPublic')} ({t('common.optional')})
          </label>
          <textarea
            id="hosp-notes"
            rows={3}
            maxLength={280}
            value={notesPublic}
            onChange={(e) => setNotesPublic(e.target.value)}
            className={fieldInputClass}
          />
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

        <PrimaryButton type="submit" loading={busy}>
          {t('hospital.requests.createCta')}
        </PrimaryButton>
      </form>
    </Card>
  );
}

export function HospitalRequestsTab({
  requests,
  onChanged,
  initialSelectedId,
  onClearSelected,
}: {
  requests: HospitalRequest[];
  onChanged: () => Promise<void>;
  initialSelectedId?: string | null;
  onClearSelected?: () => void;
}) {
  const { t, i18n } = useTranslation();
  const locale = toLocale(i18n.language);

  const [selectedId, setSelectedId] = useState<string | null>(initialSelectedId ?? null);
  const [detail, setDetail] = useState<HospitalRequestDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);

  const [checkinCode, setCheckinCode] = useState('');
  const [verifiedBg, setVerifiedBg] = useState<string>('');
  const [checkinIdemKey, setCheckinIdemKey] = useState(() => createIdempotencyKey());
  const [extendHours, setExtendHours] = useState(6);

  const [deferPledgeId, setDeferPledgeId] = useState<string | null>(null);
  const [deferDate, setDeferDate] = useState('');

  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: 'success' | 'error'; msg: string } | null>(null);

  useEffect(() => {
    if (initialSelectedId) {
      setSelectedId(initialSelectedId);
    }
  }, [initialSelectedId]);

  const loadDetail = useCallback(
    async (id: string) => {
      setLoadingDetail(true);
      try {
        const data = await getHospitalRequestDetail(id);
        setDetail(data);
      } catch (err) {
        setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
      } finally {
        setLoadingDetail(false);
      }
    },
    [t],
  );

  useEffect(() => {
    if (selectedId) {
      void loadDetail(selectedId);
    } else {
      setDetail(null);
    }
  }, [selectedId, loadDetail]);

  const handleCheckin = async (event: FormEvent) => {
    event.preventDefault();
    if (!detail) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await checkinDonorDonation(
        detail.id,
        {
          code: checkinCode.trim(),
          ...(verifiedBg ? { verified_blood_group: verifiedBg as RequiredBloodGroupValue } : {}),
        },
        checkinIdemKey,
      );
      setCheckinCode('');
      setVerifiedBg('');
      setCheckinIdemKey(createIdempotencyKey());
      setFeedback({ tone: 'success', msg: t('hospital.requests.checkinSuccess') });
      await Promise.all([loadDetail(detail.id), onChanged()]);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const handleDefer = async (event: FormEvent) => {
    event.preventDefault();
    if (!detail || !deferPledgeId) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      await deferHospitalPledge(detail.id, {
        pledge_id: deferPledgeId,
        eligible_after: deferDate || null,
      });
      setDeferPledgeId(null);
      setDeferDate('');
      await Promise.all([loadDetail(detail.id), onChanged()]);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  const handleLifecycle = async (action: 'extend' | 'fulfill' | 'close') => {
    if (!detail) {
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      if (action === 'extend') {
        await extendHospitalRequest(detail.id, Number(extendHours));
      } else if (action === 'fulfill') {
        await fulfillHospitalRequest(detail.id);
      } else {
        await closeHospitalRequest(detail.id);
      }
      await Promise.all([loadDetail(detail.id), onChanged()]);
    } catch (err) {
      setFeedback({ tone: 'error', msg: extractErrorMessage(err, t('common.errorGeneric')) });
    } finally {
      setBusy(false);
    }
  };

  if (selectedId) {
    const canOperate =
      detail && (detail.status === 'ACTIVE' || detail.status === 'PAUSED_TARGET_MET');

    return (
      <div className="space-y-4">
        <SecondaryButton
          type="button"
          onClick={() => {
            setSelectedId(null);
            onClearSelected?.();
          }}
        >
          <ArrowLeft className="h-4 w-4" aria-hidden="true" />
          <span>{t('hospital.requests.backToList')}</span>
        </SecondaryButton>

        {feedback ? (
          <AlertBanner
            tone={feedback.tone}
            message={feedback.msg}
            onDismiss={() => setFeedback(null)}
          />
        ) : null}

        {loadingDetail || !detail ? (
          <LoadingBlock />
        ) : (
          <div className="space-y-5">
            <Card className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge status={detail.status} />
                    <BloodGroupBadge group={detail.blood_group_needed} />
                    <UrgencyBadge urgency={detail.urgency} />
                  </div>
                  {detail.ward_bed_ref ? (
                    <div className="text-base font-semibold text-[var(--color-ink)]">
                      {detail.ward_bed_ref}
                    </div>
                  ) : null}
                  {detail.notes_public ? (
                    <p className="text-sm text-[var(--color-ink-muted)]">{detail.notes_public}</p>
                  ) : null}
                </div>
                <div className="tabular-nums text-right text-xs text-[var(--color-ink-muted)]">
                  <div>
                    {detail.active_pledge_count} / {detail.target_pledge_count} pledges
                  </div>
                  <div>{detail.completed_donation_count} donations</div>
                  <div>{formatDateTime(detail.expires_at, locale)}</div>
                </div>
              </div>

              {canOperate ? (
                <div className="flex flex-wrap items-center gap-2 border-t border-[var(--color-border)] pt-4">
                  <input
                    type="number"
                    min={1}
                    max={72}
                    value={extendHours}
                    onChange={(e) => setExtendHours(Number(e.target.value))}
                    aria-label={t('hospital.requests.extend')}
                    className="min-h-11 w-20 rounded-lg border border-[var(--color-border)] px-2 text-sm tabular-nums"
                  />
                  <SecondaryButton
                    type="button"
                    disabled={busy}
                    onClick={() => void handleLifecycle('extend')}
                  >
                    {t('hospital.requests.extend')}
                  </SecondaryButton>
                  <PrimaryButton
                    type="button"
                    disabled={busy}
                    onClick={() => void handleLifecycle('fulfill')}
                  >
                    <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
                    <span>{t('hospital.requests.fulfill')}</span>
                  </PrimaryButton>
                  <SecondaryButton
                    type="button"
                    disabled={busy}
                    onClick={() => void handleLifecycle('close')}
                  >
                    {t('hospital.requests.close')}
                  </SecondaryButton>
                </div>
              ) : null}
            </Card>

            {canOperate ? (
              <Card className="space-y-4">
                <h3 className="text-base font-semibold text-[var(--color-ink)]">
                  {t('hospital.requests.checkinTitle')}
                </h3>
                <form
                  onSubmit={(e) => void handleCheckin(e)}
                  className="grid gap-3 sm:grid-cols-3 sm:items-end"
                >
                  <div className="sm:col-span-1">
                    <label htmlFor="checkin-code" className={fieldLabelClass}>
                      {t('hospital.requests.checkinLabel')}
                    </label>
                    <input
                      id="checkin-code"
                      type="text"
                      required
                      placeholder="XXXX-XXXX"
                      value={checkinCode}
                      onChange={(e) => setCheckinCode(e.target.value)}
                      className={`${fieldInputClass} font-mono uppercase tracking-wider`}
                    />
                  </div>
                  <div>
                    <label htmlFor="checkin-verified-bg" className={fieldLabelClass}>
                      {t('hospital.requests.verifiedGroup')}
                    </label>
                    <select
                      id="checkin-verified-bg"
                      value={verifiedBg}
                      onChange={(e) => setVerifiedBg(e.target.value)}
                      className={fieldInputClass}
                    >
                      <option value="">—</option>
                      {BLOOD_GROUPS.map((bg) => (
                        <option key={bg} value={bg}>
                          {bg}
                        </option>
                      ))}
                    </select>
                  </div>
                  <PrimaryButton type="submit" loading={busy}>
                    {t('hospital.requests.checkinCta')}
                  </PrimaryButton>
                </form>
              </Card>
            ) : null}

            <Card className="space-y-3">
              <h3 className="text-base font-semibold text-[var(--color-ink)]">
                {t('hospital.requests.pledgesTitle')}
              </h3>
              {detail.pledges.length === 0 ? (
                <p className="text-sm text-[var(--color-ink-muted)]">
                  {t('hospital.requests.noPledges')}
                </p>
              ) : (
                <ul className="divide-y divide-[var(--color-border)] rounded-xl border border-[var(--color-border)]">
                  {detail.pledges.map((pledge) => (
                    <li
                      key={pledge.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 text-sm"
                    >
                      <div className="space-y-0.5">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-medium text-[var(--color-ink)]">
                            {pledge.donor_alias || 'Donor'}
                          </span>
                          {pledge.blood_group_snapshot ? (
                            <BloodGroupBadge group={pledge.blood_group_snapshot} />
                          ) : null}
                          <StatusBadge status={pledge.status} />
                        </div>
                        <div className="text-xs text-[var(--color-ink-muted)]">
                          {pledge.distance_band || '—'} ·{' '}
                          {t(`status.${pledge.blood_group_status_snapshot}`, pledge.blood_group_status_snapshot)}
                        </div>
                      </div>
                      {pledge.status === 'PLEDGED' || pledge.status === 'CHECKED_IN' ? (
                        <SecondaryButton
                          type="button"
                          onClick={() => {
                            setDeferPledgeId(pledge.id);
                            setDeferDate('');
                          }}
                        >
                          {t('hospital.requests.defer')}
                        </SecondaryButton>
                      ) : null}
                    </li>
                  ))}
                </ul>
              )}
            </Card>
          </div>
        )}

        <ModalDialog
          open={Boolean(deferPledgeId)}
          title={t('hospital.requests.deferTitle')}
          onClose={() => setDeferPledgeId(null)}
        >
          <form onSubmit={(e) => void handleDefer(e)} className="space-y-4">
            <div>
              <label htmlFor="defer-date" className={fieldLabelClass}>
                {t('hospital.requests.deferDate')}
              </label>
              <input
                id="defer-date"
                type="date"
                value={deferDate}
                onChange={(e) => setDeferDate(e.target.value)}
                className={fieldInputClass}
              />
            </div>
            <div className="flex justify-end gap-2">
              <SecondaryButton type="button" onClick={() => setDeferPledgeId(null)}>
                {t('common.cancel')}
              </SecondaryButton>
              <PrimaryButton type="submit" loading={busy}>
                {t('common.confirm')}
              </PrimaryButton>
            </div>
          </form>
        </ModalDialog>
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {requests.length === 0 ? <EmptyState title={t('hospital.requests.empty')} /> : null}
      {requests.map((req) => (
        <button
          key={req.id}
          type="button"
          onClick={() => setSelectedId(req.id)}
          className="flex w-full flex-wrap items-center justify-between gap-3 rounded-2xl border border-[var(--color-border)] bg-[var(--color-surface)] p-4 text-left transition-colors hover:border-slate-300"
        >
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <BloodGroupBadge group={req.blood_group_needed} />
              <UrgencyBadge urgency={req.urgency} />
              <StatusBadge status={req.status} />
            </div>
            <div className="text-xs text-[var(--color-ink-muted)]">
              {req.ward_bed_ref || req.source} · {formatDateTime(req.created_at, locale)}
            </div>
          </div>
          <div className="tabular-nums text-right text-xs text-[var(--color-ink-muted)]">
            <div className="font-semibold text-[var(--color-ink)]">
              {req.active_pledge_count} / {req.target_pledge_count} pledges
            </div>
            <div>{req.completed_donation_count} donations</div>
          </div>
        </button>
      ))}
    </div>
  );
}
