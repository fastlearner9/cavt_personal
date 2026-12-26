import { get, post } from '../api.js';
import { t } from '../i18n.js';
import { citationCard, errorState, escapeHtml, pageHeader } from '../ui.js';

const detectLanguage = (text) => /[\u0600-\u06ff]/u.test(text) ? 'ar' : 'en';

function previewHtml(result, lang) {
  const preview = result.preview;
  const fields = preview
    ? Object.entries(preview).map(([key, value]) => `<div><dt>${escapeHtml(key)}</dt><dd>${escapeHtml(Array.isArray(value) ? value.join(', ') : value)}</dd></div>`).join('')
    : '';
  return `<section class="card card-pad filing-result"><h2>${escapeHtml(t('filing.done', lang))}</h2>${preview ? `<dl class="metadata-grid">${fields}</dl>` : ''}<p class="hint">${escapeHtml(t('note.previewOnly', lang))}</p>${(result.citations || []).map((citation) => citationCard(citation, lang)).join('')}</section>`;
}

export default async function render(root, { profile, lang }) {
  if (!profile.roles.includes('staff')) {
    root.innerHTML = `${pageHeader(t('page.filing', lang), t('page.filingSub', lang))}${errorState({ status: 403 }, lang)}`;
    return;
  }
  const documents = await get('/documents');
  const options = documents.map((doc) => `<option value="${escapeHtml(doc.id)}">${escapeHtml(doc.title)} · ${escapeHtml(doc.id)}</option>`).join('');
  root.innerHTML = `${pageHeader(t('page.filing', lang), t('page.filingSub', lang))}
    <form id="filing-form" class="card card-pad form-grid">
      <label class="field"><span class="label">${escapeHtml(t('form.document', lang))}</span><select class="select" name="document_id" required>${options || `<option value="">${escapeHtml(t('form.noDocuments', lang))}</option>`}</select></label>
      <label class="field"><span class="label">${escapeHtml(t('label.question', lang))}</span><textarea class="textarea" name="question" maxlength="2000" required>${escapeHtml(lang === 'ar' ? 'أين يجب أرشفة هذا التقرير؟' : 'Where should this report be filed?')}</textarea></label>
      <label class="field"><span class="label">${escapeHtml(t('label.answerLanguage', lang))}</span><select class="select" name="locale"><option value="auto">${escapeHtml(t('label.auto', lang))}</option><option value="en">${escapeHtml(t('label.english', lang))}</option><option value="ar">${escapeHtml(t('label.arabic', lang))}</option></select></label>
      <button class="btn btn-primary" type="submit" ${documents.length ? '' : 'disabled'}>${escapeHtml(t('button.preview', lang))}</button>
      <p class="hint">${escapeHtml(t('note.previewOnly', lang))}</p>
    </form><div id="filing-result"></div>`;
  root.querySelector('#filing-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const question = String(form.get('question') || '').trim();
    const selected = String(form.get('locale') || 'auto');
    const locale = selected === 'auto' ? detectLanguage(question) : selected;
    const output = root.querySelector('#filing-result');
    output.innerHTML = `<p class="hint" role="status">…</p>`;
    try {
      const result = await post('/ask', {
        task: 'filing',
        question,
        locale,
        document_id: Number(form.get('document_id')),
      });
      output.innerHTML = previewHtml(result, lang);
    } catch (error) {
      output.innerHTML = errorState(error, lang);
    }
  });
}
