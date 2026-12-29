import { apiFetch } from './client';
import type { components } from './schema';

export type Schemas = components['schemas'];

export type UserSummary = Schemas['UserSummary'];
export type SessionResponse = Schemas['SessionResponse'];
export type LoginResponse = Schemas['LoginResponse'];
export type PublicCity = Schemas['PublicCity'];
export type PublicHospital = Schemas['PublicHospital'];
export type FamilyTicketSubmitted = Schemas['FamilyTicketSubmitted'];
export type FamilyTicketTrack = Schemas['FamilyTicketTrack'];
export type DonorProfile = Schemas['DonorProfile'];
export type DonorAlert = Schemas['DonorAlert'];
export type DonorPledge = Schemas['DonorPledge'];
export type DonorPledgeCreated = Schemas['DonorPledgeCreated'];
export type DonorDonation = Schemas['DonorDonation'];
export type PushSubscriptionSummary = Schemas['PushSubscription'];
export type DonorExport = Schemas['DonorExport'];
export type HospitalSummary = Schemas['HospitalSummary'];
export type HospitalRequest = Schemas['HospitalRequest'];
export type HospitalRequestDetail = Schemas['HospitalRequestDetail'];
export type HospitalCheckinResponse = Schemas['HospitalCheckinResponse'];
export type HospitalDeferPledgeResponse = Schemas['HospitalDeferPledgeResponse'];
export type AdminSummary = Schemas['AdminSummary'];
export type AdminCity = Schemas['AdminCity'];
export type AdminHospital = Schemas['AdminHospital'];
export type AuditLog = Schemas['AuditLog'];

function withQuery(path: string, params: Record<string, string | undefined | null>): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v) {
      sp.set(k, v);
    }
  }
  const qs = sp.toString();
  return qs ? `${path}?${qs}` : path;
}

function cursorParam(nextUrl: string | null | undefined): string | undefined {
  if (!nextUrl) {
    return undefined;
  }
  try {
    const parsed = new URL(nextUrl, 'http://localhost');
    return parsed.searchParams.get('cursor') ?? undefined;
  } catch {
    return undefined;
  }
}

export { cursorParam };

// --- Auth ---
export const requestDonorOtp = (body: Schemas['OtpRequest']) =>
  apiFetch<Schemas['OtpRequestResponse']>('/auth/otp/request/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const verifyDonorOtp = (body: Schemas['OtpVerify']) =>
  apiFetch<SessionResponse>('/auth/otp/verify/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const staffLogin = (body: Schemas['StaffLogin']) =>
  apiFetch<LoginResponse>('/auth/login/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const verifyMfaLogin = (body: { mfa_challenge_token: string; code: string }) =>
  apiFetch<SessionResponse>('/auth/mfa/verify/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const enrollMfa = () =>
  apiFetch<Schemas['MfaEnrollResponse']>('/auth/mfa/enroll/', { method: 'POST' });

export const verifyMfaEnrollment = (code: string) =>
  apiFetch<Schemas['MfaVerifyResponse']>('/auth/mfa/verify/', {
    method: 'POST',
    body: { code },
  });

export const refreshSession = () =>
  apiFetch<SessionResponse>('/auth/refresh/', { method: 'POST', skipAuth: true });

export const logoutSession = () => apiFetch<void>('/auth/logout/', { method: 'POST' });

export const fetchMe = (signal?: AbortSignal) => apiFetch<UserSummary>('/auth/me/', { signal });

// --- Public Reference ---
export const listCities = (cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedPublicCityList']>(withQuery('/cities/', { cursor, limit: '50' }), {
    skipAuth: true,
    signal,
  });

export const listCityHospitals = (slug: string, cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedPublicHospitalList']>(
    withQuery(`/cities/${encodeURIComponent(slug)}/hospitals/`, { cursor, limit: '50' }),
    { skipAuth: true, signal },
  );

// --- Family Tickets ---
export const requestFamilyOtp = (body: Schemas['FamilyOtpRequest']) =>
  apiFetch<Schemas['FamilyOtpRequestResponse']>('/family/tickets/otp/request/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const verifyFamilyOtp = (body: Schemas['FamilyOtpVerify']) =>
  apiFetch<Schemas['FamilyOtpVerifyResponse']>('/family/tickets/otp/verify/', {
    method: 'POST',
    body,
    skipAuth: true,
  });

export const submitFamilyTicket = (body: Schemas['FamilyTicketCreate'], idempotencyKey: string) =>
  apiFetch<FamilyTicketSubmitted>('/family/tickets/', {
    method: 'POST',
    body,
    idempotencyKey,
    skipAuth: true,
  });

export const trackFamilyTicket = (token: string, signal?: AbortSignal) =>
  apiFetch<FamilyTicketTrack>(`/family/tickets/track/${encodeURIComponent(token)}/`, {
    skipAuth: true,
    signal,
  });

// --- Donor ---
export const getDonorProfile = (signal?: AbortSignal) =>
  apiFetch<DonorProfile>('/donor/profile/', { signal });

export const updateDonorProfile = (body: Schemas['PatchedDonorProfileUpdate']) =>
  apiFetch<DonorProfile>('/donor/profile/', { method: 'PATCH', body });

export const setDonorAvailability = (is_available: boolean) =>
  apiFetch<DonorProfile>('/donor/availability/', { method: 'PUT', body: { is_available } });

export const updateDonorLocation = (body: Schemas['DonorLocationUpdate']) =>
  apiFetch<DonorProfile>('/donor/location/', { method: 'PUT', body });

export const listDonorAlerts = (status?: string, cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedDonorAlertList']>(
    withQuery('/donor/alerts/', { status, cursor, limit: '25' }),
    { signal },
  );

export const acceptDonorAlert = (alertId: string, self_check_confirmed: boolean) =>
  apiFetch<DonorPledgeCreated>(`/donor/alerts/${encodeURIComponent(alertId)}/accept/`, {
    method: 'POST',
    body: { self_check_confirmed },
  });

export const declineDonorAlert = (alertId: string) =>
  apiFetch<DonorAlert>(`/donor/alerts/${encodeURIComponent(alertId)}/decline/`, {
    method: 'POST',
  });

export const listDonorPledges = (cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedDonorPledgeList']>(
    withQuery('/donor/pledges/', { cursor, limit: '25' }),
    { signal },
  );

export const cancelDonorPledge = (pledgeId: string) =>
  apiFetch<DonorPledge>(`/donor/pledges/${encodeURIComponent(pledgeId)}/cancel/`, {
    method: 'POST',
  });

export const listDonorDonations = (cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedDonorDonationList']>(
    withQuery('/donor/donations/', { cursor, limit: '25' }),
    { signal },
  );

export const listPushSubscriptions = (signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedPushSubscriptionList']>('/donor/push-subscriptions/?limit=25', {
    signal,
  });

export const registerPushSubscription = (body: Schemas['PushSubscriptionCreate']) =>
  apiFetch<PushSubscriptionSummary>('/donor/push-subscriptions/', { method: 'POST', body });

export const deletePushSubscription = (id: string) =>
  apiFetch<void>(`/donor/push-subscriptions/${encodeURIComponent(id)}/`, { method: 'DELETE' });

export const exportDonorData = () => apiFetch<DonorExport>('/donor/export/');

export const eraseDonorAccount = () => apiFetch<void>('/donor/me/', { method: 'DELETE' });

// --- Hospital ---
export const getHospitalSummary = (signal?: AbortSignal) =>
  apiFetch<HospitalSummary>('/hospital/summary/', { signal });

export const listHospitalQueue = (cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedHospitalRequestList']>(
    withQuery('/hospital/queue/', { cursor, limit: '25' }),
    { signal },
  );

export const approveFamilyTicket = (id: string, body: Schemas['HospitalTicketApprove']) =>
  apiFetch<HospitalRequest>(`/hospital/queue/${encodeURIComponent(id)}/approve/`, {
    method: 'POST',
    body,
  });

export const rejectFamilyTicket = (id: string, reason: string) =>
  apiFetch<HospitalRequest>(`/hospital/queue/${encodeURIComponent(id)}/reject/`, {
    method: 'POST',
    body: { reason },
  });

export const listHospitalRequests = (status?: string, cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedHospitalRequestList']>(
    withQuery('/hospital/requests/', { status, cursor, limit: '25' }),
    { signal },
  );

export const createHospitalRequest = (
  body: Schemas['HospitalRequestCreate'],
  idempotencyKey: string,
) =>
  apiFetch<HospitalRequest>('/hospital/requests/', {
    method: 'POST',
    body,
    idempotencyKey,
  });

export const getHospitalRequestDetail = (id: string, signal?: AbortSignal) =>
  apiFetch<HospitalRequestDetail>(`/hospital/requests/${encodeURIComponent(id)}/`, { signal });

export const checkinDonorDonation = (
  requestId: string,
  body: Schemas['HospitalCheckin'],
  idempotencyKey: string,
) =>
  apiFetch<HospitalCheckinResponse>(
    `/hospital/requests/${encodeURIComponent(requestId)}/checkin/`,
    {
      method: 'POST',
      body,
      idempotencyKey,
    },
  );

export const deferHospitalPledge = (requestId: string, body: Schemas['HospitalDeferPledge']) =>
  apiFetch<HospitalDeferPledgeResponse>(
    `/hospital/requests/${encodeURIComponent(requestId)}/defer-pledge/`,
    {
      method: 'POST',
      body,
    },
  );

export const extendHospitalRequest = (requestId: string, extend_hours: number) =>
  apiFetch<HospitalRequest>(`/hospital/requests/${encodeURIComponent(requestId)}/extend/`, {
    method: 'POST',
    body: { extend_hours },
  });

export const fulfillHospitalRequest = (requestId: string) =>
  apiFetch<HospitalRequest>(`/hospital/requests/${encodeURIComponent(requestId)}/fulfill/`, {
    method: 'POST',
  });

export const closeHospitalRequest = (requestId: string) =>
  apiFetch<HospitalRequest>(`/hospital/requests/${encodeURIComponent(requestId)}/close/`, {
    method: 'POST',
  });

// --- Admin ---
export const getAdminSummary = (signal?: AbortSignal) =>
  apiFetch<AdminSummary>('/admin/summary/', { signal });

export const listAdminCities = (cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedAdminCityList']>(
    withQuery('/admin/cities/', { cursor, limit: '50' }),
    { signal },
  );

export const createAdminCity = (body: Schemas['AdminCity']) =>
  apiFetch<AdminCity>('/admin/cities/', { method: 'POST', body });

export const updateAdminCity = (id: string, body: Schemas['PatchedAdminCity']) =>
  apiFetch<AdminCity>(`/admin/cities/${encodeURIComponent(id)}/`, { method: 'PATCH', body });

export const listAdminHospitals = (status?: string, cursor?: string, signal?: AbortSignal) =>
  apiFetch<Schemas['PaginatedAdminHospitalList']>(
    withQuery('/admin/hospitals/', { status, cursor, limit: '50' }),
    { signal },
  );

export const createAdminHospital = (body: Schemas['AdminHospitalCreate']) =>
  apiFetch<AdminHospital>('/admin/hospitals/', { method: 'POST', body });

export const verifyAdminHospital = (id: string) =>
  apiFetch<AdminHospital>(`/admin/hospitals/${encodeURIComponent(id)}/verify/`, {
    method: 'POST',
  });

export const suspendAdminHospital = (id: string, reason: string) =>
  apiFetch<AdminHospital>(`/admin/hospitals/${encodeURIComponent(id)}/suspend/`, {
    method: 'POST',
    body: { reason },
  });

export const listAdminAuditLogs = (
  filters: { action?: string; hospital_id?: string; cursor?: string },
  signal?: AbortSignal,
) =>
  apiFetch<Schemas['PaginatedAuditLogList']>(
    withQuery('/admin/audit-logs/', {
      action: filters.action,
      hospital_id: filters.hospital_id,
      cursor: filters.cursor,
      limit: '25',
    }),
    { signal },
  );
