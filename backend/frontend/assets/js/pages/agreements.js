import { post } from '../api.js';
import { t } from '../i18n.js';
import { citationCard, emptyState, errorState, escapeHtml, pageHeader } from '../ui.js';

const detectLanguage = (text) => /[\u0600-\u06ff]/u.test(text) ? 'ar' : 'en';

function agreementResult(result, lang) {
  const citationById = new Map((result.citations || []).map((citation) => [citation.id, citation]));
  const timeline = (result.items || []).map((item) => {
    const linked = item.citation_ids.map((id) => citationById.get(id)).filter(Boolean);
    const date = item.date || linked.find((citation) => citation.date)?.date;
    const status = item.status || linked.find((citation) => citation.status)?.status;
    return `<article class="timeline-item"><div class="timeline-date">${date ? `<bdi class="citation-date" dir="ltr">${escapeHtml(date)}</bdi>` : escapeHtml(t('empty.timeline', lang))}</div><div class="timeline-content"><p>${escapeHtml(item.text)}</p>${status ? `<span class="status-pill">${escapeHtml(status)}</span>` : ''}<div class="inline-citations">${linked.map((citation) => `<a href="#citation-${encodeURIComponent(citation.id)}">${escapeHtml(citation.document_id)} · ${escapeHtml(citation.title)}</a>`).join('')}</div></div></article>`;
  }).join('');
  const evidence = (result.citations || []).map((citation) => `<div id="citation-${escapeHtml(citation.id)}">${citationCard(citation, lang)}</div>`).join('');
  return `<section class="answer-card answer-${escapeHtml(result.state)}"><h2>${escapeHtml(t(`state.${result.state}`, lang))}</h2><p class="answer-text" dir="auto">${escapeHtml(result.answer)}</p>${result.state === 'conflict' ? `<p class="alert alert-warn">${escapeHtml(t('state.conflict', lang))}</p>` : ''}${result.items?.length ? `<h3>${escapeHtml(t('page.agreements', lang))}</h3><div class="timeline">${timeline}</div>` : emptyState(t('empty.timeline', lang))}<p class="hint">${escapeHtml(t('note.agreements', lang))}</p><h3>${escapeHtml(t('label.citations', lang))}</h3>${evidence || emptyState(t('empty.evidence', lang))}</section>`;
}

export default async function render(root, { lang }) {
  const initialQuestion = new URLSearchParams(window.location.search).get('q') || '';
  root.innerHTML = `${pageHeader(t('page.agreements', lang), t('page.agreementsSub', lang))}
    <form id="agreement-form" class="card card-pad form-grid">
      <label class="field"><span class="label">${escapeHtml(t('label.question', lang))}</span><textarea class="textarea" name="question" id="agreement-question" maxlength="2000" required>${escapeHtml(initialQuestion)}</textarea></label>
      <div class="form-grid-2"><label class="field"><span class="label">${escapeHtml(t('label.answerLanguage', lang))}</span><select class="select" name="locale"><option value="auto">${escapeHtml(t('label.auto', lang))}</option><option value="en">${escapeHtml(t('label.english', lang))}</option><option value="ar">${escapeHtml(t('label.arabic', lang))}</option></select></label><div class="form-actions"><button class="btn btn-primary" type="submit">${escapeHtml(t('button.ask', lang))}</button></div></div>
    </form><div id="agreement-result"></div>`;
  root.querySelector('#agreement-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const question = String(form.get('question') || '').trim();
    const selected = String(form.get('locale') || 'auto');
    const locale = selected === 'auto' ? detectLanguage(question) : selected;
    const resultRoot = root.querySelector('#agreement-result');
    resultRoot.innerHTML = `<p class="hint" role="status">…</p>`;
    try {
      const result = await post('/ask', { task: 'agreements', question, locale });
      resultRoot.innerHTML = agreementResult(result, lang);
    } catch (error) {
      resultRoot.innerHTML = errorState(error, lang);
    }
  });
  if (initialQuestion) root.querySelector('#agreement-form').requestSubmit();
}
