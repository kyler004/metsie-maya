export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';

export interface ApiStatus {
  service: string;
  version: string;
  pilot_city: string;
  supported_locales: string[];
  timezone: string;
}

export interface ApiErrorBody {
  code?: string;
  message?: string;
  details?: Record<string, unknown>;
  request_id?: string;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  readonly requestId: string;

  constructor(status: number, body: ApiErrorBody | null, fallbackMessage: string) {
    super(body?.message || fallbackMessage);
    this.name = 'ApiError';
    this.status = status;
    this.code = body?.code ?? 'error';
    this.details = body?.details ?? {};
    this.requestId = body?.request_id ?? '';
  }
}

let inMemoryAccessToken: string | null = null;
let inflightRefresh: Promise<string | null> | null = null;
let onUnauthorizedHandler: (() => void) | null = null;

export function setAccessToken(token: string | null): void {
  inMemoryAccessToken = token;
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorizedHandler = handler;
}

export function createIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `mm-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

async function performTokenRefresh(): Promise<string | null> {
  if (inflightRefresh) {
    return inflightRefresh;
  }
  inflightRefresh = (async () => {
    try {
      const response = await fetch(`${API_BASE_URL}/auth/refresh/`, {
        method: 'POST',
        credentials: 'include',
        headers: { Accept: 'application/json' },
      });
      if (!response.ok) {
        inMemoryAccessToken = null;
        return null;
      }
      const data = (await response.json()) as { access_token?: string };
      const token = data.access_token ?? null;
      inMemoryAccessToken = token;
      return token;
    } catch {
      return null;
    } finally {
      inflightRefresh = null;
    }
  })();
  return inflightRefresh;
}

export interface ApiFetchOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  body?: unknown;
  idempotencyKey?: string;
  signal?: AbortSignal;
  /** Disable automatic Bearer header and 401 refresh retry (for public endpoints). */
  skipAuth?: boolean;
  _retried?: boolean;
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { method = 'GET', body, idempotencyKey, signal, skipAuth = false, _retried = false } =
    options;

  const headers: Record<string, string> = {
    Accept: 'application/json',
  };
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  if (idempotencyKey) {
    headers['Idempotency-Key'] = idempotencyKey;
  }
  if (!skipAuth && inMemoryAccessToken) {
    headers.Authorization = `Bearer ${inMemoryAccessToken}`;
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    method,
    credentials: 'include',
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
    signal,
  });

  if (response.status === 401 && !skipAuth && !_retried) {
    const refreshed = await performTokenRefresh();
    if (refreshed) {
      return apiFetch<T>(path, { ...options, _retried: true });
    }
    onUnauthorizedHandler?.();
  }

  if (!response.ok) {
    let parsed: ApiErrorBody | null = null;
    try {
      parsed = (await response.json()) as ApiErrorBody;
    } catch {
      parsed = null;
    }
    throw new ApiError(response.status, parsed, `Request failed (${response.status})`);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function extractErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    const details = err.details;
    if (details && Object.keys(details).length > 0) {
      const firstKey = Object.keys(details)[0];
      const firstVal = details[firstKey];
      if (Array.isArray(firstVal) && firstVal.length > 0) {
        return `${firstKey}: ${String(firstVal[0])}`;
      }
      if (typeof firstVal === 'string') {
        return `${firstKey}: ${firstVal}`;
      }
    }
    return err.message || fallback;
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export async function fetchApiStatus(signal?: AbortSignal): Promise<ApiStatus> {
  return apiFetch<ApiStatus>('/status/', { skipAuth: true, signal });
}
