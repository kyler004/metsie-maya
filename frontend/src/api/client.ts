export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api/v1';

export interface ApiStatus {
  service: string;
  version: string;
  pilot_city: string;
  supported_locales: string[];
  timezone: string;
}

/**
 * Typed fetch wrapper scaffold. Domain endpoints will consume generated types
 * from `src/api/schema.d.ts` once exported via `make schema`.
 */
export async function fetchApiStatus(signal?: AbortSignal): Promise<ApiStatus> {
  const response = await fetch(`${API_BASE_URL}/status/`, {
    method: 'GET',
    credentials: 'include',
    headers: { Accept: 'application/json' },
    signal,
  });
  if (!response.ok) {
    throw new Error(`API status check failed (${response.status})`);
  }
  return (await response.json()) as ApiStatus;
}
