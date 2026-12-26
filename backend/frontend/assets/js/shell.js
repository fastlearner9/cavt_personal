import { icon } from './icons.js';
import { t } from './i18n.js';
import { setLocale } from './store.js';
import { escapeHtml } from './ui.js';
import { TOKEN_KEY } from './api.js';

const links = [
  ['dashboard', 'nav.dashboard', '/dashboard.html', 'dashboard'],
  ['assistant', 'nav.ask', '/assistant.html', 'sparkles'],
  ['documents', 'nav.documents', '/documents.html', 'files'],
  ['agreements', 'nav.agreements', '/agreements.html', 'scale'],
  ['followups', 'nav.followups', '/followups.html', 'history'],
  ['filing', 'nav.filing', '/filing.html', 'folderInput'],
  ['settings', 'nav.settings', '/settings.html', 'settings'],
];

export function renderShell(profile, active, lang) {
  const reviewer = profile.roles.includes('reviewer');
  const visibleLinks = links.filter(([page]) =>
    page !== 'filing' || profile.roles.includes('staff'));
  if (reviewer) {
    visibleLinks.push(
      ['inbox', 'nav.inbox', '/inbox.html', 'inbox'],
      ['audit', 'nav.audit', '/audit.html', 'listChecks'],
    );
  }
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';

  const sidebar = document.querySelector('#sidebar');
  sidebar.innerHTML = `<div class="sb-brand"><a href="/dashboard.html" class="brand">${icon('dashboard', 22)}<span><strong>CAVT</strong><small>${escapeHtml(t('shell.subtitle', lang))}</small></span></a></div>
    <nav class="sb-nav" aria-label="${escapeHtml(t('shell.navigation', lang))}">
      <div class="sb-group"><div class="sb-section">${escapeHtml(t('shell.workspace', lang))}</div><div class="sb-group-items">
        ${visibleLinks.map(([page, key, href, glyph]) => `<a class="nav-item${page === active ? ' active' : ''}" href="${href}" hx-get="${href}" hx-target="#page-body" hx-select="#page-body" hx-swap="outerHTML" hx-push-url="true" ${page === active ? 'aria-current="page"' : ''}><span class="nav-icon">${icon(glyph, 18)}</span><span class="nav-label">${escapeHtml(t(key, lang))}</span></a>`).join('')}
      </div></div>
    </nav>
    <div class="sb-bottom"><div class="sb-user"><span class="avatar avatar-staff">${escapeHtml(profile.username.slice(0, 1).toUpperCase())}</span><div><strong>${escapeHtml(profile.username)}</strong><small>${escapeHtml(profile.roles.join(', '))}</small></div></div><button id="logout-button" class="btn btn-ghost btn-sm">${icon('logOut', 16)} ${escapeHtml(t('shell.signOut', lang))}</button></div>`;

  const topbar = document.querySelector('#topbar');
  topbar.innerHTML = `<button class="icon-btn bordered" id="menu-button" type="button" aria-label="${escapeHtml(t('shell.menu', lang))}">${icon('menu', 18)}</button>
    <form class="top-search" id="global-search"><label class="sr-only" for="global-search-query">${escapeHtml(t('shell.search', lang))}</label>${icon('search', 17)}<input class="input" id="global-search-query" name="q" type="search" placeholder="${escapeHtml(t('shell.searchPlaceholder', lang))}"><button class="btn btn-secondary btn-sm" type="submit">${escapeHtml(t('shell.search', lang))}</button></form>
    <div class="topbar-right"><span class="role-pill">${escapeHtml(profile.roles.join(' · '))}</span><button id="locale-toggle" class="btn btn-secondary btn-sm" type="button">${lang === 'ar' ? 'English' : 'العربية'}</button></div>`;

  document.querySelector('#logout-button').addEventListener('click', () => {
    sessionStorage.removeItem(TOKEN_KEY);
    window.location.assign('/');
  });
  document.querySelector('#locale-toggle').addEventListener('click', () => {
    setLocale(lang === 'ar' ? 'en' : 'ar');
    window.location.reload();
  });
  document.querySelector('#global-search').addEventListener('submit', (event) => {
    event.preventDefault();
    const query = new FormData(event.currentTarget).get('q');
    window.location.assign(`/documents.html?q=${encodeURIComponent(String(query || '').trim())}`);
  });
  document.querySelector('#menu-button').addEventListener('click', () => {
    document.body.classList.toggle('nav-open');
  });
  document.querySelector('#sidebar-scrim')?.addEventListener('click', () => {
    document.body.classList.remove('nav-open');
  });
}
