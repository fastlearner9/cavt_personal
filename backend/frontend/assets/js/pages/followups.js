import { get } from '../api.js';
import { t } from '../i18n.js';
import { citationCard, emptyState, escapeHtml, pageHeader, statusLabel } from '../ui.js';

export default async function render(root, { lang }) {
  const items = await get('/followups');
  const rows = items.map((item) => `<article class="card card-pad followup-card">
    <div class="followup-heading"><div><h2>${escapeHtml(item.title)}</h2><p class="hint">${escapeHtml(t('label.documentId', lang))}: ${escapeHtml(item.evidence?.document_id || item.document_id)}${item.reference ? ` · ${escapeHtml(t('label.reference', lang))}: ${escapeHtml(item.reference)}` : ''}</p></div><span class="status-pill">${escapeHtml(statusLabel(item.status, lang) || t('status.unknown', lang))}</span></div>
    <div class="followup-meta">${item.due_date ? `<span>${escapeHtml(t('label.date', lang))}: <bdi class="citation-date" dir="ltr">${escapeHtml(item.due_date)}</bdi></span>` : `<span>${escapeHtml(t('label.date', lang))}: —</span>`}${item.uncertain ? `<strong class="uncertain-flag">${escapeHtml(t('note.uncertain', lang))}</strong>` : ''}</div>
    ${item.evidence ? citationCard(item.evidence, lang) : emptyState(t('empty.evidence', lang))}
  </article>`).join('');
  root.innerHTML = `${pageHeader(t('page.followups', lang), t('page.followupsSub', lang))}${items.length ? `<div class="record-list">${rows}</div>` : emptyState(t('empty.followups', lang))}`;
}
