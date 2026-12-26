import { get, post } from '../api.js';
import { t } from '../i18n.js';
import { citationCard, emptyState, errorState, escapeHtml, filingPreviewDetails, pageHeader } from '../ui.js';

const detectLanguage = (text) => /[\u0600-\u06ff]/u.test(text) ? 'ar' : 'en';

function formHtml(documents, lang, query, allowFiling) {
  return `<form id="ask-form" class="card card-pad form-grid">
    <label class="field"><span class="label">${escapeHtml(t('label.question', lang))}</span><textarea class="textarea" name="question" id="question" maxlength="2000" required>${escapeHtml(query)}</textarea></label>
    <div class="form-grid-2">
      <label class="field"><span class="label">${escapeHtml(t('label.answerLanguage', lang))}</span><select class="select" name="locale" id="answer-locale"><option value="auto">${escapeHtml(t('label.auto', lang))}</option><option value="en">${escapeHtml(t('label.english', lang))}</option><option value="ar">${escapeHtml(t('label.arabic', lang))}</option></select></label>
      <label class="field"><span class="label">${escapeHtml(t('label.task', lang))}</span><select class="select" name="task" id="task"><option value="search">${escapeHtml(t('form.taskSearch', lang))}</option><option value="agreements">${escapeHtml(t('form.taskAgreements', lang))}</option><option value="followups">${escapeHtml(t('form.taskFollowups', lang))}</option>${allowFiling ? `<option value="filing">${escapeHtml(t('form.taskFiling', lang))}</option>` : ''}</select></label>
    </div>
    ${allowFiling ? `<label class="field hidden" id="filing-document-field"><span class="label">${escapeHtml(t('form.document', lang))}</span><select class="select" name="document_id" id="document-id"><option value="">${escapeHtml(t('form.noDocuments', lang))}</option>${documents.map((doc) => `<option value="${escapeHtml(doc.id)}">${escapeHtml(doc.title)} · ${escapeHtml(doc.id)}</option>`).join('')}</select></label>` : ''}
    <div class="form-actions"><button class="btn btn-primary" type="submit">${escapeHtml(t('button.ask', lang))}</button></div>
  </form><div id="answer-output" aria-live="polite"></div>`;
}

function answerHtml(result, lang, requestedLocale) {
  const stateKey = `state.${result.state}`;
  const title = t(stateKey, lang);
  const seenPreviousVersions = new Set();
  const citations = (result.citations || []).map((citation) => (
    citationCard(citation, lang, seenPreviousVersions)
  )).join('');
  const actualEvidenceLanguage = result.citations?.find((citation) => citation.language)?.language;
  const languageMismatch = result.answer_adapter === 'extractive'
    && actualEvidenceLanguage
    && actualEvidenceLanguage !== requestedLocale;
  const warnings = (result.warnings || []).map((warning) => `<p class="hint">${escapeHtml(warning.message)}</p>`).join('');
  const answerLines = (result.items || []).length
    ? result.items.map((item) => `<p>${escapeHtml(item.text)} ${(item.citation_ids || []).map((id) => {
      const number = String(id).replace(/^c/, '');
      return `<a class="answer-citation" href="#citation-${escapeHtml(id)}" aria-label="${lang === 'ar' ? 'المصدر' : 'Source'} ${escapeHtml(number)}">[${escapeHtml(number)}]</a>`;
    }).join(' ')}</p>`).join('')
    : escapeHtml(result.answer);
  const clarification = (result.clarification_options || []).length >= 2
    ? `<section class="clarification-options"><p>${lang === 'ar' ? 'أي سجل تقصد؟' : 'Which record do you mean?'}</p>${result.clarification_options.map((option) => `<button class="btn btn-ghost clarification-choice" type="button" data-document-id="${escapeHtml(option.document_id)}"><strong>${escapeHtml(option.record_id || option.document_id)}</strong> · ${escapeHtml(option.title)} · ${escapeHtml(option.status || '—')} · ${escapeHtml(option.date || '—')}</button>`).join('')}</section>`
    : '';
  const fallback = result.fallback_reason
    ? `<span class="fallback-label">${lang === 'ar' ? 'استخدمنا الإجابة المستخرجة محليًا' : 'Local extractive fallback used'}</span>`
    : '';
  const preview = result.preview ? `<section class="card card-pad"><h2 class="card-title">${escapeHtml(t('page.filing', lang))}</h2>${filingPreviewDetails(result.preview, lang)}<p class="hint">${escapeHtml(t('note.previewOnly', lang))}</p></section>` : '';
  return `<section class="answer-card answer-${escapeHtml(result.state)}">
    <div class="answer-heading"><h2>${escapeHtml(title)}</h2>${fallback}${result.elapsed_ms !== null && result.elapsed_ms !== undefined ? `<span class="hint">${escapeHtml(t('label.responseTime', lang))}: ${escapeHtml(result.elapsed_ms)} ms</span>` : ''}</div>
    ${languageMismatch ? `<p class="language-mismatch-note hint">${escapeHtml(t('note.noTranslation', lang))}</p><p class="source-excerpt-label">${escapeHtml(t('label.sourceText', lang))}</p>` : ''}
    ${result.state === 'insufficient' ? `<div class="no-answer-state">${escapeHtml(result.answer)}</div>` : `<div class="answer-text" dir="auto">${answerLines}</div>`}
    ${clarification}
    ${warnings}
    ${result.citations?.length ? `<h3>${escapeHtml(t('label.citations', lang))}</h3><div class="citation-list">${citations}</div>` : emptyState(t('empty.evidence', lang))}
    ${preview}
  </section>`;
}

export default async function render(root, { profile, lang }) {
  const query = new URLSearchParams(window.location.search).get('q') || '';
  const documents = await get('/documents');
  const questions = [
    ['dashboard.latest', 'Which procurement procedure is currently approved?', 'ما إجراء المشتريات المعتمد حاليًا؟'],
    ['dashboard.partner', 'Summarize the accessible agreement, minutes, and correspondence about Partner Delta.', 'لخص الاتفاقية والمحاضر والمراسلات المتاحة بشأن Partner Delta.'],
    ['dashboard.training', 'Where should a completed training report be filed?', 'أين يجب أرشفة تقرير التدريب المكتمل؟'],
    ['dashboard.followup', 'Which accessible correspondence needs a reply?', 'أي المراسلات المتاحة تتطلب ردًا؟', 'followups'],
  ];
  root.innerHTML = `${pageHeader(t('page.assistant', lang), t('page.assistantSub', lang))}
    ${formHtml(documents, lang, query, profile.roles.includes('staff'))}
    <div class="quick-links">${questions.map(([key, english, arabic, selectedTask]) => `<button type="button" class="btn btn-ghost example-question" data-question="${escapeHtml(lang === 'ar' ? arabic : english)}"${selectedTask ? ` data-task="${escapeHtml(selectedTask)}"` : ''}>${escapeHtml(t(key, lang))}</button>`).join('')}</div>`;

  const taskSelect = root.querySelector('#task');
  const filingDocumentField = root.querySelector('#filing-document-field');
  root.querySelectorAll('.example-question').forEach((button) => {
    button.addEventListener('click', () => {
      root.querySelector('#question').value = button.dataset.question;
      if (button.dataset.task) taskSelect.value = button.dataset.task;
      root.querySelector('#question').focus();
    });
  });
  if (filingDocumentField) {
    taskSelect.addEventListener('change', () => filingDocumentField.classList.toggle('hidden', taskSelect.value !== 'filing'));
  }
  root.querySelector('#ask-form').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const question = String(form.get('question') || '').trim();
    const selectedLocale = String(form.get('locale') || 'auto');
    const locale = selectedLocale === 'auto' ? detectLanguage(question) : selectedLocale;
    const body = {
      task: String(form.get('task')),
      question,
      locale,
    };
    if (body.task === 'filing') {
      const id = Number(form.get('document_id'));
      if (!Number.isSafeInteger(id) || id <= 0) {
        root.querySelector('#answer-output').innerHTML = errorState(new Error('Choose an accessible document.'), lang);
        return;
      }
      body.document_id = id;
    }
    const output = root.querySelector('#answer-output');
    const sendAsk = async (askBody) => {
      output.innerHTML = `<p class="hint" role="status">${escapeHtml(t('loading', lang) || 'Loading…')}</p>`;
      try {
        const result = await post('/ask', askBody);
        output.innerHTML = answerHtml(result, lang, locale);
        output.querySelectorAll('.clarification-choice').forEach((button) => {
          button.addEventListener('click', () => sendAsk({ ...body, document_id: Number(button.dataset.documentId) }));
        });
      } catch (error) {
        output.innerHTML = errorState(error, lang);
      }
    };
    await sendAsk(body);
  });
}
