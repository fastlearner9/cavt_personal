import { get, post } from '../api.js';
import { t } from '../i18n.js';
import { card, emptyState, errorState, escapeHtml, pageHeader } from '../ui.js';

function searchResults(results, documents, lang) {
  if (!results.length) return emptyState(t('empty.search', lang));
  const titles = new Map(documents.map((doc) => [doc.id, doc.title]));
  return `<div class="table-wrap"><table class="data-table"><thead><tr><th>${escapeHtml(t('label.documentId', lang))}</th><th>${escapeHtml(t('label.title', lang))}</th><th>${escapeHtml(t('label.page', lang))}</th><th>${escapeHtml(t('label.citations', lang))}</th><th></th></tr></thead><tbody>${results.map((result) => `<tr><td class="mono">${escapeHtml(result.document_id)}</td><td>${escapeHtml(titles.get(result.document_id) || t('label.title', lang))}</td><td>${escapeHtml(result.page_number)}</td><td><blockquote class="search-passage"><mark>${escapeHtml(result.citation_text)}</mark></blockquote></td><td><a class="btn btn-secondary btn-sm" href="/document.html?id=${encodeURIComponent(result.document_id)}">${escapeHtml(t('button.view', lang))}</a></td></tr>`).join('')}</tbody></table></div>`;
}

function listRows(documents, lang) {
  if (!documents.length) return emptyState(t('empty.documents', lang));
  return `<div class="table-wrap"><table class="data-table"><thead><tr><th>${escapeHtml(t('label.documentId', lang))}</th><th>${escapeHtml(t('label.title', lang))}</th><th></th></tr></thead><tbody>${documents.map((doc) => `<tr><td class="mono">${escapeHtml(doc.id)}</td><td>${escapeHtml(doc.title)}</td><td><a class="btn btn-secondary btn-sm" href="/document.html?id=${encodeURIComponent(doc.id)}">${escapeHtml(t('button.view', lang))}</a></td></tr>`).join('')}</tbody></table></div>`;
}

function uploadForm(lang) {
  return `<form id="upload-form" class="form-grid">
    <label class="field"><span class="label">${escapeHtml(t('label.title', lang))}</span><input class="input" name="title" required maxlength="512"></label>
    <div class="form-grid-2">
      <label class="field"><span class="label">${escapeHtml(t('label.type', lang))}</span><input class="input" name="document_type" value="report" required maxlength="100"></label>
      <label class="field"><span class="label">${escapeHtml(t('label.language', lang))}</span><select class="select" name="language"><option value="en">English</option><option value="ar">العربية</option></select></label>
    </div>
    <label class="field"><span class="label">${escapeHtml(t('label.source', lang))}</span><select class="select" name="source"><option value="shared">${escapeHtml(t('source.shared', lang))}</option><option value="diwan">${escapeHtml(t('source.diwan', lang))}</option></select></label>
    <label class="field"><span class="label">${escapeHtml(t('label.file', lang))}</span><input class="input" name="file" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" required></label>
    <p class="hint">${escapeHtml(t('note.upload', lang))}</p>
    <button class="btn btn-primary" type="submit">${escapeHtml(t('button.upload', lang))}</button>
    <p id="upload-result" role="status" class="hint"></p>
  </form>`;
}

export default async function render(root, { profile, lang }) {
  const documents = await get('/documents');
  const query = new URLSearchParams(window.location.search).get('q') || '';
  root.innerHTML = `${pageHeader(t('page.documents', lang), t('page.documentsSub', lang))}
    <form id="document-search" class="search-box"><label class="sr-only" for="document-query">${escapeHtml(t('label.search', lang))}</label><input class="input" id="document-query" name="q" type="search" value="${escapeHtml(query)}" placeholder="${escapeHtml(t('shell.searchPlaceholder', lang))}"><button class="btn btn-primary" type="submit">${escapeHtml(t('button.search', lang))}</button></form>
    <div id="search-results"></div>
    ${card(`${t('page.documents', lang)} (${documents.length})`, listRows(documents, lang), { className: 'mt-4' })}
    ${profile.roles.includes('staff') ? card(t('button.upload', lang), uploadForm(lang), { className: 'mt-4' }) : ''}`;

  const runSearch = async (value) => {
    const output = root.querySelector('#search-results');
    if (!value.trim()) {
      output.replaceChildren();
      return;
    }
    output.innerHTML = `<p class="hint" role="status">${escapeHtml(t('loading', lang) || 'Loading…')}</p>`;
    try {
      const response = await post('/search', { query: value.trim(), page_number: 1, page_size: 20 });
      output.innerHTML = card(t('button.search', lang), searchResults(response.results, documents, lang));
    } catch (error) {
      output.innerHTML = errorState(error, lang);
    }
  };
  root.querySelector('#document-search').addEventListener('submit', (event) => {
    event.preventDefault();
    const value = String(new FormData(event.currentTarget).get('q') || '');
    const url = new URL(window.location.href);
    if (value.trim()) url.searchParams.set('q', value.trim());
    else url.searchParams.delete('q');
    history.replaceState(null, '', url);
    void runSearch(value);
  });
  if (query) await runSearch(query);

  const upload = root.querySelector('#upload-form');
  if (upload) {
    upload.addEventListener('submit', async (event) => {
      event.preventDefault();
      const output = root.querySelector('#upload-result');
      const submit = upload.querySelector('button[type="submit"]');
      submit.disabled = true;
      output.textContent = '';
      try {
        const result = await post('/documents/upload', new FormData(upload));
        output.textContent = `${t('upload.done', lang)} (${result.status}, ${result.page_count} ${t('label.page', lang).toLowerCase()}, ${result.chunk_count} chunks)`;
        upload.reset();
        window.setTimeout(() => window.location.reload(), 700);
      } catch (error) {
        output.replaceChildren();
        output.append(document.createRange().createContextualFragment(errorState(error, lang)));
      } finally {
        submit.disabled = false;
      }
    });
  }
}
