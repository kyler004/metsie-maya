import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import App from '../App';
import { setAccessToken } from '../api/client';
import { setLocale } from '../i18n';

vi.mock('qrcode', () => ({
  default: {
    toDataURL: vi.fn(async () => 'data:image/png;base64,MOCKQR'),
  },
}));

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function getHeader(init: RequestInit | undefined, name: string): string | undefined {
  if (!init?.headers) {
    return undefined;
  }
  if (init.headers instanceof Headers) {
    return init.headers.get(name) ?? undefined;
  }
  if (Array.isArray(init.headers)) {
    const match = init.headers.find(([k]) => k.toLowerCase() === name.toLowerCase());
    return match?.[1];
  }
  const rec = init.headers as Record<string, string>;
  const key = Object.keys(rec).find((k) => k.toLowerCase() === name.toLowerCase());
  return key ? rec[key] : undefined;
}

describe('All four PWA surfaces', () => {
  beforeEach(() => {
    window.localStorage.clear();
    setAccessToken(null);
    setLocale('fr');
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    setAccessToken(null);
  });

  it('completes Family OTP -> ticket submission (with Idempotency-Key) -> live tracker view', async () => {
    let submittedIdempotencyKey: string | undefined;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/family/tickets/otp/request/')) {
        return jsonResponse({ challenge_id: 'chal-1', expires_in: 300 });
      }
      if (url.endsWith('/family/tickets/otp/verify/')) {
        return jsonResponse({ family_submit_token: 'fam-tok-1', expires_in: 900 });
      }
      if (url.includes('/cities/?')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'city-1',
              slug: 'yaounde',
              name_fr: 'Yaoundé',
              name_en: 'Yaounde',
              region: 'Centre',
            },
          ],
        });
      }
      if (url.includes('/cities/yaounde/hospitals/')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'hosp-1',
              name: 'Hôpital Central de Yaoundé',
              facility_type: 'HOSPITAL',
              address_text: 'Quartier Centre',
              public_phone: '+237222234020',
            },
          ],
        });
      }
      if (url.endsWith('/family/tickets/') && init?.method === 'POST') {
        submittedIdempotencyKey = getHeader(init, 'Idempotency-Key');
        return jsonResponse(
          {
            id: 'req-1',
            status: 'PENDING_HOSPITAL_APPROVAL',
            blood_group_needed: 'O+',
            units_needed: 2,
            urgency: 'URGENT',
            tracking_path: '/track/tok-abc123',
            tracking_token: 'tok-abc123',
          },
          201,
        );
      }
      if (url.endsWith('/family/tickets/track/tok-abc123/')) {
        return jsonResponse({
          status: 'ACTIVE',
          hospital_name: 'Hôpital Central de Yaoundé',
          blood_group_needed: 'O+',
          units_needed: 2,
          urgency: 'URGENT',
          active_pledge_count: 1,
          target_pledge_count: 4,
          completed_donation_count: 0,
          current_wave_number: 1,
          current_radius_km: 5,
          expires_at: '2026-12-30T12:00:00Z',
          rejection_reason: '',
        });
      }
      return jsonResponse({ code: 'not_found', message: url }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/request']}>
        <App />
      </MemoryRouter>,
    );

    // Step 1: Request OTP
    fireEvent.change(await screen.findByLabelText(/Téléphone/i), {
      target: { value: '+237677000111' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Envoyer le code SMS/i }));

    // Step 2: Verify OTP
    const otpInput = await screen.findByLabelText(/Code OTP/i);
    fireEvent.change(otpInput, { target: { value: '123456' } });
    fireEvent.click(screen.getByRole('button', { name: /Vérifier le code/i }));

    // Step 3: Fill ticket details & submit
    await screen.findByRole('option', { name: /Hôpital Central de Yaoundé/i });
    fireEvent.change(screen.getByLabelText(/Poches demandées/i), { target: { value: '2' } });
    fireEvent.click(screen.getByRole('button', { name: /Soumettre à l'hôpital/i }));

    // Done view with tracking link
    const trackerLink = await screen.findByRole('link', { name: /Ouvrir le suivi en direct/i });
    expect(submittedIdempotencyKey).toBeTruthy();
    expect(trackerLink).toHaveAttribute('href', '/track/tok-abc123');

    // Navigate to live tracker
    fireEvent.click(trackerLink);

    expect(await screen.findByText('Hôpital Central de Yaoundé')).toBeInTheDocument();
    expect(await screen.findByText('1 / 4')).toBeInTheDocument();
  });

  it('completes Donor OTP login, alert self-check modal, and displays PIN & QR code', async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh/')) {
        return jsonResponse({ code: 'unauthorized' }, 401);
      }
      if (url.endsWith('/auth/otp/request/')) {
        return jsonResponse({ challenge_id: 'donor-chal-1', expires_in: 300 });
      }
      if (url.endsWith('/auth/otp/verify/')) {
        return jsonResponse({
          access_token: 'donor-jwt-1',
          expires_in: 900,
          user: {
            id: 'user-d1',
            role: 'DONOR',
            display_name: 'Amadou',
            preferred_locale: 'fr',
            mfa_enabled: false,
            hospital_id: null,
          },
        });
      }
      if (url.includes('/donor/alerts/?')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'alert-1',
              request_id: 'req-1',
              hospital_name: 'CHU de Yaoundé',
              hospital_address: 'Melen',
              blood_group_needed: 'O+',
              urgency: 'CRITICAL',
              distance_band: '0-5 km',
              notes_public: 'Urgence bloc',
              response_status: 'PENDING',
              request_status: 'ACTIVE',
              sent_at: '2026-12-29T10:00:00Z',
            },
          ],
        });
      }
      if (url.endsWith('/donor/alerts/alert-1/accept/') && init?.method === 'POST') {
        const body = JSON.parse(String(init.body ?? '{}')) as { self_check_confirmed?: boolean };
        expect(body.self_check_confirmed).toBe(true);
        return jsonResponse(
          {
            id: 'pledge-1',
            checkin_code: 'ABCD-2345',
            qr_payload: 'MM1:req-1:ABCD2345',
            hospital_name: 'CHU de Yaoundé',
            hospital_address: 'Melen',
            status: 'PLEDGED',
          },
          201,
        );
      }
      return jsonResponse({ code: 'not_found', message: url }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/donor']}>
        <App />
      </MemoryRouter>,
    );

    const phoneInput = await screen.findByLabelText(/Téléphone/i);
    fireEvent.change(phoneInput, { target: { value: '+237699111222' } });
    fireEvent.click(screen.getByRole('button', { name: /Envoyer le code SMS/i }));

    const otpInput = await screen.findByLabelText(/Code OTP/i);
    fireEvent.change(otpInput, { target: { value: '654321' } });
    fireEvent.click(screen.getByRole('button', { name: /Vérifier le code/i }));

    expect(await screen.findByText('CHU de Yaoundé')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Je peux donner/i }));

    const confirmBtn = await screen.findByRole('button', { name: /^Confirmer$/i });
    expect(confirmBtn).toBeDisabled();

    fireEvent.click(screen.getByRole('checkbox'));
    expect(confirmBtn).toBeEnabled();
    fireEvent.click(confirmBtn);

    expect(await screen.findByText('ABCD-2345')).toBeInTheDocument();
    const qrImg = await screen.findByRole('img', { name: 'CHU de Yaoundé' });
    expect(qrImg).toHaveAttribute('src', 'data:image/png;base64,MOCKQR');
  });

  it('handles Hospital MFA login, queue approval, and PIN check-in desk (with Idempotency-Key)', async () => {
    let approved = false;
    let checkinIdempotencyKey: string | undefined;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh/')) {
        return jsonResponse({ code: 'unauthorized' }, 401);
      }
      if (url.endsWith('/auth/login/')) {
        return jsonResponse({
          mfa_required: true,
          mfa_challenge_token: 'mfa-chal-hosp',
        });
      }
      if (url.endsWith('/auth/mfa/verify/')) {
        return jsonResponse({
          access_token: 'hosp-jwt-1',
          expires_in: 900,
          user: {
            id: 'user-h1',
            role: 'HOSPITAL_STAFF',
            display_name: 'Dr. Ngono',
            preferred_locale: 'fr',
            mfa_enabled: true,
            hospital_id: 'hosp-1',
          },
        });
      }
      if (url.endsWith('/hospital/summary/')) {
        return jsonResponse({
          pending_approval_count: approved ? 0 : 1,
          active_requests_count: 1,
          paused_requests_count: 0,
          fulfilled_requests_count: 3,
          total_active_pledges: 2,
          total_completed_donations: 5,
        });
      }
      if (url.includes('/hospital/queue/?')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: approved
            ? []
            : [
                {
                  id: 'ticket-1',
                  source: 'FAMILY',
                  status: 'PENDING_HOSPITAL_APPROVAL',
                  blood_group_needed: 'A-',
                  units_needed: 1,
                  urgency: 'URGENT',
                  require_isogroup_only: false,
                  ward_bed_ref: 'Maternité Salle 4',
                  notes_public: '',
                  active_pledge_count: 0,
                  target_pledge_count: 2,
                  completed_donation_count: 0,
                  created_at: '2026-12-29T09:00:00Z',
                  expires_at: '2026-12-30T09:00:00Z',
                },
              ],
        });
      }
      if (url.endsWith('/hospital/queue/ticket-1/approve/') && init?.method === 'POST') {
        approved = true;
        return jsonResponse({
          id: 'ticket-1',
          status: 'ACTIVE',
        });
      }
      if (url.includes('/hospital/requests/?')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'req-active-1',
              source: 'HOSPITAL',
              status: 'ACTIVE',
              blood_group_needed: 'O-',
              units_needed: 1,
              urgency: 'CRITICAL',
              require_isogroup_only: false,
              ward_bed_ref: 'Urgences Lit 2',
              notes_public: '',
              active_pledge_count: 1,
              target_pledge_count: 2,
              completed_donation_count: 0,
              created_at: '2026-12-29T09:30:00Z',
              expires_at: '2026-12-30T09:30:00Z',
            },
          ],
        });
      }
      if (url.endsWith('/hospital/requests/req-active-1/')) {
        return jsonResponse({
          id: 'req-active-1',
          source: 'HOSPITAL',
          status: 'ACTIVE',
          blood_group_needed: 'O-',
          units_needed: 1,
          urgency: 'CRITICAL',
          require_isogroup_only: false,
          ward_bed_ref: 'Urgences Lit 2',
          notes_public: '',
          active_pledge_count: 1,
          target_pledge_count: 2,
          completed_donation_count: 0,
          created_at: '2026-12-29T09:30:00Z',
          expires_at: '2026-12-30T09:30:00Z',
          pledges: [
            {
              id: 'pledge-9',
              donor_alias: 'Donneur #9',
              blood_group_snapshot: 'O-',
              blood_group_status_snapshot: 'SELF_DECLARED',
              distance_band: '0-5 km',
              status: 'PLEDGED',
            },
          ],
        });
      }
      if (url.endsWith('/hospital/requests/req-active-1/checkin/') && init?.method === 'POST') {
        checkinIdempotencyKey = getHeader(init, 'Idempotency-Key');
        return jsonResponse({ donation_id: 'don-1', status: 'COMPLETED' }, 201);
      }
      return jsonResponse({ code: 'not_found', message: url }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/hospital']}>
        <App />
      </MemoryRouter>,
    );

    // Step 1: Login triggering MFA challenge
    fireEvent.change(await screen.findByLabelText(/Email professionnel/i), {
      target: { value: 'staff@hcy.cm' },
    });
    fireEvent.change(screen.getByLabelText(/Mot de passe/i), {
      target: { value: 'StrongPass!123' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Se connecter/i }));

    // Step 2: Submit TOTP code
    const totpInput = await screen.findByLabelText(/Code d'authentification/i);
    fireEvent.change(totpInput, { target: { value: '112233' } });
    fireEvent.click(screen.getByRole('button', { name: /Valider le code/i }));

    // Step 3: Approve pending family ticket in queue
    expect(await screen.findByText('Maternité Salle 4')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Valider & diffuser/i }));
    const modalApproveButtons = await screen.findAllByRole('button', {
      name: /Valider & diffuser/i,
    });
    fireEvent.click(modalApproveButtons[modalApproveButtons.length - 1]);

    await waitFor(() => {
      expect(approved).toBe(true);
    });

    // Step 4: Open active request detail and record PIN check-in
    fireEvent.click(screen.getByRole('tab', { name: /Demandes/i }));
    fireEvent.click(await screen.findByText(/Urgences Lit 2/i));

    const checkinInput = await screen.findByLabelText(/Code PIN/i);
    fireEvent.change(checkinInput, { target: { value: 'ABCD-2345' } });
    fireEvent.click(screen.getByRole('button', { name: /Valider le don/i }));

    await waitFor(() => {
      expect(checkinIdempotencyKey).toBeTruthy();
    });
  });

  it('handles Admin KPIs, hospital verification, and debounced audit log filtering', async () => {
    let verified = false;
    const auditUrls: string[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith('/auth/refresh/')) {
        return jsonResponse({ code: 'unauthorized' }, 401);
      }
      if (url.endsWith('/auth/login/')) {
        return jsonResponse({
          mfa_required: false,
          access_token: 'admin-jwt-1',
          expires_in: 900,
          user: {
            id: 'user-a1',
            role: 'PLATFORM_ADMIN',
            display_name: 'Admin',
            preferred_locale: 'fr',
            mfa_enabled: true,
            hospital_id: null,
          },
        });
      }
      if (url.endsWith('/admin/summary/')) {
        return jsonResponse({
          cities_active: 1,
          hospitals_verified: verified ? 2 : 1,
          hospitals_pending: verified ? 0 : 1,
          hospitals_suspended: 0,
          donors_available: 42,
          users_hospital_staff: 4,
        });
      }
      if (url.includes('/admin/cities/?')) {
        return jsonResponse({ next: null, previous: null, results: [] });
      }
      if (url.includes('/admin/hospitals/?')) {
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'hosp-pending',
              city_slug: 'yaounde',
              name: 'Clinique Pilote Biyem-Assi',
              facility_type: 'CLINIC',
              address_text: 'Biyem-Assi',
              status: verified ? 'VERIFIED' : 'PENDING',
              suspension_reason: '',
            },
          ],
        });
      }
      if (url.endsWith('/admin/hospitals/hosp-pending/verify/') && init?.method === 'POST') {
        verified = true;
        return jsonResponse({ id: 'hosp-pending', status: 'VERIFIED' });
      }
      if (url.includes('/admin/audit-logs/?')) {
        auditUrls.push(url);
        return jsonResponse({
          next: null,
          previous: null,
          results: [
            {
              id: 'log-1',
              created_at: '2026-12-29T10:15:00Z',
              action: 'HOSPITAL_VERIFIED',
              actor_role: 'PLATFORM_ADMIN',
              target_type: 'Hospital',
              target_id: 'hosp-pending-1234',
              metadata_json: { city: 'yaounde' },
            },
          ],
        });
      }
      return jsonResponse({ code: 'not_found', message: url }, 404);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(
      <MemoryRouter initialEntries={['/admin']}>
        <App />
      </MemoryRouter>,
    );

    fireEvent.change(await screen.findByLabelText(/Email professionnel/i), {
      target: { value: 'admin@metsiemaya.cm' },
    });
    fireEvent.change(screen.getByLabelText(/Mot de passe/i), {
      target: { value: 'AdminPass!123' },
    });
    fireEvent.click(screen.getByRole('button', { name: /Se connecter/i }));

    // KPI summary tile + pending hospital verification
    expect(await screen.findByText('42')).toBeInTheDocument();
    expect(await screen.findByText('Clinique Pilote Biyem-Assi')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /Vérifier/i }));

    await waitFor(() => {
      expect(verified).toBe(true);
    });

    // Switch to Audit Logs tab and filter with 250ms debounce
    fireEvent.click(screen.getByRole('tab', { name: /Journal d'audit/i }));
    expect(await screen.findByText('HOSPITAL_VERIFIED')).toBeInTheDocument();

    const filterInput = screen.getByLabelText(/Filtrer par action/i);
    fireEvent.change(filterInput, { target: { value: 'HOSPITAL_VERIFIED' } });

    await waitFor(
      () => {
        expect(auditUrls.some((u) => u.includes('action=HOSPITAL_VERIFIED'))).toBe(true);
      },
      { timeout: 1500 },
    );
  });
});
