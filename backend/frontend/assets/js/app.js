import { get } from './api.js';
import { getLocale } from './store.js';
import { renderShell } from './shell.js';
import { errorState } from './ui.js';

const pages = {
  dashboard: () => import('./pages/dashboard.js'),
  assistant: () => import('./pages/assistant.js'),
  documents: () => import('./pages/documents.js'),
  document: () => import('./pages/document.js'),
  agreements: () => import('./pages/agreements.js'),
  followups: () => import('./pages/followups.js'),
  filing: () => import('./pages/filing.js'),
  inbox: () => import('./pages/inbox.js'),
  audit: () => import('./pages/audit.js'),
  settings: () => import('./pages/settings.js'),
};

let profile;
async function activatePage() {
  const root = document.querySelector('#page-body');
  if (!root) return;
  const pageName = root.dataset.page;
  const loadPage = pages[pageName];
  if (!loadPage) {
    root.innerHTML = errorState(new Error('Page not found'), getLocale());
    return;
  }

  const lang = getLocale();
  renderShell(profile, pageName, lang);
  root.replaceChildren();
  try {
    const pageModule = await loadPage();
    await pageModule.default(root, { profile, lang });
  } catch (error) {
    root.innerHTML = errorState(error, lang);
  }
}

async function start() {
  const token = sessionStorage.getItem('cavt-demo-access-token');
  if (!token) {
    window.location.replace('/');
    return;
  }
  try {
    profile = await get('/auth/me');
  } catch (error) {
    const root = document.querySelector('#page-body');
    if (root) root.innerHTML = errorState(error, getLocale());
    return;
  }
  await activatePage();

  document.body.addEventListener('htmx:afterSwap', (event) => {
    if (event.detail.target?.id === 'page-body') void activatePage();
  });
  window.addEventListener('popstate', () => {
    const root = document.querySelector('#page-body');
    if (root) {
      const file = window.location.pathname.split('/').pop().replace('.html', '');
      if (pages[file]) {
        root.dataset.page = file;
        void activatePage();
      }
    }
  });
}

void start();
