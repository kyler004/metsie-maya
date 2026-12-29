export type Locale = 'fr' | 'en';

export const APP_TIMEZONE = 'Africa/Douala';

export const BLOOD_GROUPS = ['O+', 'O-', 'A+', 'A-', 'B+', 'B-', 'AB+', 'AB-'] as const;
export type RequiredBloodGroupValue = (typeof BLOOD_GROUPS)[number];

export const DONOR_BLOOD_GROUPS = [...BLOOD_GROUPS, 'UNKNOWN'] as const;
export type DonorBloodGroupValue = (typeof DONOR_BLOOD_GROUPS)[number];

export const URGENCY_LEVELS = ['CRITICAL', 'URGENT', 'PLANNED'] as const;
export type UrgencyValue = (typeof URGENCY_LEVELS)[number];

export interface NeighborhoodPreset {
  id: string;
  label: string;
  lat: number;
  lng: number;
}

/** Coarse Yaoundé neighborhood presets (~330 m privacy grid aligned). */
export const YAOUNDE_NEIGHBORHOODS: NeighborhoodPreset[] = [
  { id: 'centre', label: 'Mfoundi / Centre', lat: 3.867, lng: 11.511 },
  { id: 'bastos', label: 'Bastos', lat: 3.888, lng: 11.514 },
  { id: 'biyem-assi', label: 'Biyem-Assi', lat: 3.837, lng: 11.484 },
  { id: 'essos', label: 'Essos', lat: 3.867, lng: 11.544 },
  { id: 'mendong', label: 'Mendong', lat: 3.843, lng: 11.469 },
  { id: 'ngousso', label: 'Ngousso', lat: 3.897, lng: 11.541 },
  { id: 'nlongkak', label: 'Nlongkak', lat: 3.882, lng: 11.52 },
  { id: 'mvan', label: 'Mvan', lat: 3.822, lng: 11.52 },
];

export function formatDateTime(iso: string | null | undefined, locale: Locale): string {
  if (!iso) {
    return '—';
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return '—';
  }
  return new Intl.DateTimeFormat(locale === 'en' ? 'en-GB' : 'fr-FR', {
    timeZone: APP_TIMEZONE,
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date);
}

export function formatDate(iso: string | null | undefined, locale: Locale): string {
  if (!iso) {
    return '—';
  }
  const normalized = iso.length === 10 ? `${iso}T12:00:00Z` : iso;
  const date = new Date(normalized);
  if (Number.isNaN(date.getTime())) {
    return '—';
  }
  return new Intl.DateTimeFormat(locale === 'en' ? 'en-GB' : 'fr-FR', {
    timeZone: APP_TIMEZONE,
    day: '2-digit',
    month: 'short',
    year: 'numeric',
  }).format(date);
}

export function toLocale(lang: string | undefined): Locale {
  return lang?.toLowerCase().startsWith('en') ? 'en' : 'fr';
}
