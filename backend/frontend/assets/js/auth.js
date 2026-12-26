import { get, post, TOKEN_KEY } from './api.js';
import { t } from './i18n.js';
import { getLocale, setLocale } from './store.js';

const form = document.querySelector('#login-form');
const message = document.querySelector('#login-message');
const status = document.querySelector('#system-status');
const languageButton = document.querySelector('#locale-toggle');
let locale = getLocale();

function applyLanguage() {
  document.documentElement.lang = locale;
  document.documentElement.dir = locale === 'ar' ? 'rtl' : 'ltr';
  document.querySelectorAll('[data-i18n]').forEach((element) => {
    element.textContent = t(element.dataset.i18n, locale);
  });
  languageButton.textContent = locale === 'ar' ? 'English' : 'العربية';
  languageButton.setAttribute(
    'aria-label',
    locale === 'ar' ? t('auth.switchToEnglish', locale) : t('auth.switchToArabic', locale),
  );
  form.querySelector('button[type="submit"]').disabled = false;
}

async function checkReadiness() {
  try {
    const response = await fetch('/api/ready');
    const result = response.ok ? await response.json() : { ready: false };
    const key = result.ready ? 'auth.ready' : 'auth.unavailable';
    status.textContent = t(key, locale);
    status.dataset.ready = String(Boolean(result.ready));
  } catch {
    status.textContent = t('auth.unavailable', locale);
    status.dataset.ready = 'false';
  }
}

languageButton.addEventListener('click', () => {
  locale = setLocale(locale === 'ar' ? 'en' : 'ar');
  applyLanguage();
  void checkReadiness();
});

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  message.textContent = '';
  const button = form.querySelector('button[type="submit"]');
  const formData = new FormData(form);
  const username = String(formData.get('username') || '').trim();
  const password = String(formData.get('password') || '');
  button.disabled = true;
  button.querySelector('[data-i18n]').textContent = t('auth.signingIn', locale);

  try {
    const result = await post('/auth/login', { username, password });
    sessionStorage.setItem(TOKEN_KEY, result.access_token);
    window.location.replace('/dashboard.html');
  } catch (error) {
    message.textContent = error?.status === 401
      ? t('auth.invalidCredentials', locale)
      : t('auth.loginFailed', locale);
    button.disabled = false;
    button.querySelector('[data-i18n]').textContent = t('auth.signIn', locale);
  }
});

applyLanguage();
form.dataset.authReady = 'true';
void checkReadiness();

if (sessionStorage.getItem(TOKEN_KEY)) {
  get('/auth/me')
    .then(() => window.location.replace('/dashboard.html'))
    .catch(() => sessionStorage.removeItem(TOKEN_KEY));
}
