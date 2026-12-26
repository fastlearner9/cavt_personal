import { get, post } from '../api.js';
import { t } from '../i18n.js';
import { card, emptyState, errorState, escapeHtml, pageHeader, sourceLabel, statusLabel } from '../ui.js';

export default async function render(root, { lang }) {
  const params = new URLSearchParams(window.location.search);
  const documentId = Number(params.get('id'));
  if (!Number.isSafeInteger(documentId) || documentId <= 0) {
    root.innerHTML = errorState(new Error('Invalid document identifier.'), lang);
    return;
  }

  const document = await get(`/documents/${documentId}`);
  const versions = await get(`/documents/${documentId}/versions`);
  const current = versions.find((version) => version.document_id === documentId);
  const query = params.get('q') || document.title;
  const search = await post('/search', { query, page_number: 1, page_size: 100 });
  const passages = search.results.filter((result) => result.document_id === documentId);
  const sourceId = current?.source_record_id || document.id;
  const metadata = `<dl class="metadata-grid">
    <div><dt>${escapeHtml(t('label.documentId', lang))}</dt><dd class="mono">${escapeHtml(sourceId)} <span class="hint">(${escapeHtml(document.id)})</span></dd></div>
    <div><dt>${escapeHtml(t('label.title', lang))}</dt><dd>${escapeHtml(current?.title || document.title)}</dd></div>
    <div><dt>${escapeHtml(t('label.source', lang))}</dt><dd>${escapeHtml(sourceLabel(null, lang))}</dd></div>
    <div><dt>${escapeHtml(t('label.version', lang))}</dt><dd>${escapeHtml(current?.version || t('label.notSpecified', lang))}</dd></div>
    <div><dt>${escapeHtml(t('label.status', lang))}</dt><dd>${escapeHtml(statusLabel(current?.status, lang) || t('label.notSpecified', lang))}</dd></div>
    <div><dt>${escapeHtml(t('label.date', lang))}</dt><dd><bdi class="citation-date" dir="ltr">${escapeHtml(current?.date || t('label.notSpecified', lang))}</bdi></dd></div>
  </dl>`;
  const passagesHtml = passages.length
    ? passages.slice(0, 5).map((passage) => `<article class="document-passage"><div class="hint">${escapeHtml(t('label.page', lang))} ${escapeHtml(passage.page_number)}</div><blockquote class="citation-highlight"><mark>${escapeHtml(passage.citation_text)}</mark></blockquote></article>`).join('')
    : emptyState(t('empty.evidence', lang));
  const oldVersions = versions.filter((version) => version.document_id !== documentId);
  const versionHtml = oldVersions.length
    ? `<ul class="version-list">${oldVersions.map((version) => `<li><a class="previous-version-link" href="/document.html?id=${encodeURIComponent(version.document_id)}">${escapeHtml(version.title)} · ${escapeHtml(version.version)}</a><span class="previous-version-status">${escapeHtml(statusLabel(version.status, lang) || t('status.superseded', lang))}</span>${version.date ? `<bdi class="citation-date" dir="ltr">${escapeHtml(version.date)}</bdi>` : ''}<span class="mono">${escapeHtml(version.source_record_id || version.document_id)}</span></li>`).join('')}</ul>`
    : emptyState(t('empty.evidence', lang), t('label.previousVersions', lang));

  root.innerHTML = `${pageHeader(current?.title || document.title, `${t('label.documentId', lang)}: ${sourceId}`)}
    ${card(t('label.title', lang), metadata)}
    ${card(t('label.citations', lang), passagesHtml, { className: 'mt-4' })}
    ${card(t('label.previousVersions', lang), versionHtml, { className: 'mt-4' })}`;
}
