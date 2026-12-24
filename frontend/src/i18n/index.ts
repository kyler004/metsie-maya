import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';

import en from './en.json';
import fr from './fr.json';

const STORAGE_KEY = 'metsie-maya-locale';

function resolveInitialLocale(): 'fr' | 'en' {
  if (typeof window !== 'undefined') {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === 'fr' || stored === 'en') {
      return stored;
    }
  }
  const envDefault = import.meta.env.VITE_DEFAULT_LOCALE;
  if (envDefault === 'en' || envDefault === 'fr') {
    return envDefault;
  }
  if (typeof navigator !== 'undefined' && navigator.language.toLowerCase().startsWith('en')) {
    return 'en';
  }
  return 'fr';
}

export const resources = {
  fr: { translation: fr },
  en: { translation: en },
} as const;

export function setLocale(locale: 'fr' | 'en'): void {
  void i18n.changeLanguage(locale);
  if (typeof window !== 'undefined') {
    window.localStorage.setItem(STORAGE_KEY, locale);
    document.documentElement.lang = locale;
  }
}

void i18n.use(initReactI18next).init({
  resources,
  lng: resolveInitialLocale(),
  fallbackLng: 'fr',
  interpolation: {
    escapeValue: false,
  },
});

export default i18n;
