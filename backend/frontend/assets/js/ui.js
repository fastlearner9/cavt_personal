import { t } from './i18n.js';

export const escapeHtml = (value) =>
  String(value ?? '').replace(/[&<>"']/g, (character) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  })[character]);

export function pageHeader(title, subtitle = '', action = '') {
  return `<div class="page-head"><div class="page-head-text"><h1 class="page-title">${escapeHtml(title)}</h1>${subtitle ? `<p class="page-sub">${escapeHtml(subtitle)}</p>` : ''}</div>${action ? `<div class="page-actions">${action}</div>` : ''}</div>`;
}

export function card(title, body, options = {}) {
  const cls = options.className ? ` ${escapeHtml(options.className)}` : '';
  const header = title
    ? `<div class="card-head"><div class="card-head-text"><h2 class="card-title">${escapeHtml(title)}</h2>${options.subtitle ? `<p class="card-sub">${escapeHtml(options.subtitle)}</p>` : ''}</div>${options.action || ''}</div>`
    : '';
  return `<section class="card${cls}">${header}<div class="card-body">${body}</div></section>`;
}

export function emptyState(message, title = '') {
  return `<div class="empty"><div class="empty-title">${escapeHtml(title || t('empty.title', document.documentElement.lang || 'en'))}</div><div class="empty-body">${escapeHtml(message)}</div></div>`;
}

export function errorState(error, lang) {
  let message = t('error.generic', lang);
  if (error?.status === 401) message = t('error.session', lang);
  else if (error?.status === 403) message = t('error.permission', lang);
  else if (error?.status === 404) message = t('error.notFound', lang);
  else if (error?.status >= 400 && error?.status < 500) message = t('error.request', lang);
  return `<div class="alert alert-danger" role="alert">${escapeHtml(message)}</div>`;
}

export function sourceLabel(source, lang) {
  if (source === 'diwan') return t('source.diwan', lang);
  if (source === 'shared') return t('source.shared', lang);
  return t('source.unknown', lang);
}

export function statusLabel(status, lang) {
  if (!status) return '';
  const labels = {
    approved: t('status.approved', lang),
    draft: t('status.draft', lang),
    superseded: t('status.superseded', lang),
    pending: t('status.pending', lang),
    unknown: t('status.unknown', lang),
    rejected: t('status.rejected', lang),
    confirmed: t('status.confirmed', lang),
  };
  return labels[String(status).toLowerCase()] || String(status);
}

export function citationCard(citation, lang) {
  const meta = [
    `<span>${escapeHtml(sourceLabel(citation.source, lang))}</span>`,
    `<span>${escapeHtml(statusLabel(citation.status, lang) || t('label.notSpecified', lang))}</span>`,
    `<span>${escapeHtml(t('label.version', lang))} ${escapeHtml(citation.version || t('label.notSpecified', lang))}</span>`,
    `<span>${escapeHtml(t('label.date', lang))}: <bdi class="citation-date" dir="ltr">${escapeHtml(citation.date || t('label.notSpecified', lang))}</bdi></span>`,
  ];
  const previous = (citation.previous_versions || []).map((version) => {
    const state = statusLabel(version.status, lang) || t('status.superseded', lang);
    const link = `<a class="previous-version-link" href="/document.html?id=${encodeURIComponent(version.document_id)}">${escapeHtml(version.title)} · ${escapeHtml(version.version)}</a>`;
    const date = version.date ? ` <bdi class="citation-date" dir="ltr">${escapeHtml(version.date)}</bdi>` : '';
    return `<li>${link}<span class="previous-version-status">${escapeHtml(state)}</span>${date}</li>`;
  }).join('');
  return `<article class="citation card card-pad" id="citation-${escapeHtml(citation.id)}" data-citation-id="${escapeHtml(citation.id)}">
    <details>
    <summary><span class="citation-title">${escapeHtml(citation.title)}</span> <span class="citation-number">[${escapeHtml(citation.id.replace(/^c/, ''))}]</span></summary>
    <div class="citation-source-meta"><span>${escapeHtml(t('label.documentId', lang))}: ${escapeHtml(citation.document_id)}</span>${citation.reference ? `<span>${escapeHtml(t('label.reference', lang))}: ${escapeHtml(citation.reference)}</span>` : ''}<span>${escapeHtml(t('label.page', lang))} ${escapeHtml(citation.page)}</span></div>
    <div class="citation-meta">${meta.join('')}</div>
    <blockquote class="citation-highlight"><mark>${escapeHtml(citation.quote)}</mark></blockquote>
    ${previous ? `<details class="previous-versions"><summary>${escapeHtml(t('label.previousVersions', lang))}</summary><ul>${previous}</ul></details>` : ''}
    </details>
  </article>`;
}
