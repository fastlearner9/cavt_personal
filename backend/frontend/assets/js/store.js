const LOCALE_KEY = 'cavt-ui-locale';

export function getLocale() {
  try {
    const saved = JSON.parse(localStorage.getItem(LOCALE_KEY) || '{}');
    return saved.lang === 'ar' ? 'ar' : 'en';
  } catch {
    return 'en';
  }
}

export function setLocale(lang) {
  const locale = lang === 'ar' ? 'ar' : 'en';
  localStorage.setItem(LOCALE_KEY, JSON.stringify({ lang: locale }));
  return locale;
}
