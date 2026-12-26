import { get } from '../api.js';
import { t } from '../i18n.js';
import { emptyState, errorState, escapeHtml, pageHeader } from '../ui.js';

function eventHtml(event, lang) {
  const details = Object.entries(event.details || {})
    .map(([key, value]) => `${key}: ${Array.isArray(value) ? value.join(', ') : value}`)
    .join(' · ');
  return `<tr><td><bdi dir="ltr">${escapeHtml(event.created_at)}</bdi></td><td>${escapeHtml(event.actor_username || '—')}</td><td>${escapeHtml(event.action)}</td><td>${escapeHtml(event.resource_type)} · ${escapeHtml(event.resource_id)}</td><td>${escapeHtml(details || '—')}</td></tr>`;
}

export default async function render(root, { profile, lang }) {
  if (!profile.roles.includes('reviewer')) {
    root.innerHTML = `${pageHeader(t('page.audit', lang), t('page.auditSub', lang))}${errorState({ status: 403 }, lang)}`;
    return;
  }
  const events = await get('/audit?limit=100');
  root.innerHTML = `${pageHeader(t('page.audit', lang), t('page.auditSub', lang))}
    <label class="field audit-filter"><span class="label">${escapeHtml(t('label.search', lang))}</span><input class="input" id="audit-filter" type="search" autocomplete="off"></label>
    <div id="audit-results"></div>`;
  const output = root.querySelector('#audit-results');
  const draw = (query = '') => {
    const filtered = events.filter((event) => `${event.created_at} ${event.actor_username || ''} ${event.action} ${event.resource_type} ${event.resource_id} ${JSON.stringify(event.details)}`.toLowerCase().includes(query.toLowerCase()));
    output.innerHTML = filtered.length
      ? `<div class="table-wrap"><table class="data-table"><thead><tr><th>${escapeHtml(t('label.time', lang))}</th><th>${escapeHtml(t('label.actor', lang))}</th><th>${escapeHtml(t('label.action', lang))}</th><th>${escapeHtml(t('label.resource', lang))}</th><th>Details</th></tr></thead><tbody>${filtered.map((event) => eventHtml(event, lang)).join('')}</tbody></table></div>`
      : emptyState(t('empty.audit', lang));
  };
  root.querySelector('#audit-filter').addEventListener('input', (event) => draw(event.currentTarget.value));
  draw();
}
