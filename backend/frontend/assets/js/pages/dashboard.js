import { get } from '../api.js';
import { t } from '../i18n.js';
import { card, emptyState, escapeHtml, pageHeader } from '../ui.js';

export default async function render(root, { profile, lang }) {
  const reviewer = profile.roles.includes('reviewer');
  const [documents, followups, previews] = await Promise.all([
    get('/documents'),
    get('/followups'),
    reviewer ? get('/previews?state=pending') : Promise.resolve([]),
  ]);
  const questions = [
    ['dashboard.latest', 'Which procurement procedure is currently approved?', 'ما إجراء المشتريات المعتمد حاليًا؟'],
    ['dashboard.partner', 'Summarize the accessible agreement, minutes, and correspondence about Partner Delta.', 'لخص الاتفاقية والمحاضر والمراسلات المتاحة بشأن Partner Delta.'],
    ['dashboard.training', 'Where should a completed training report be filed?', 'أين يجب أرشفة تقرير التدريب المكتمل؟'],
    ['dashboard.followup', 'Which accessible correspondence needs a reply?', 'أي المراسلات المتاحة تتطلب ردًا؟'],
  ];
  root.innerHTML = `${pageHeader(t('page.dashboard', lang), t('page.dashboardSub', lang))}
    <div class="stat-grid">
      <div class="stat-card" data-accent="brand"><div class="stat-label">${escapeHtml(t('stat.documents', lang))}</div><div class="stat-value">${documents.length}</div></div>
      <div class="stat-card" data-accent="amber"><div class="stat-label">${escapeHtml(t('stat.followups', lang))}</div><div class="stat-value">${followups.length}</div></div>
      ${reviewer ? `<div class="stat-card" data-accent="violet"><div class="stat-label">${escapeHtml(t('stat.previews', lang))}</div><div class="stat-value">${previews.length}</div></div>` : ''}
      <div class="stat-card" data-accent="green"><div class="stat-label">${escapeHtml(t('stat.role', lang))}</div><div class="stat-value">${escapeHtml(profile.roles.join(', '))}</div></div>
    </div>
    ${card(t('dashboard.ask', lang), `<div class="quick-links">${questions.map(([key, english, arabic]) => `<a class="btn btn-secondary" href="/assistant.html?q=${encodeURIComponent(lang === 'ar' ? arabic : english)}">${escapeHtml(t(key, lang))}</a>`).join('')}</div>`)}
    ${card(t('dashboard.browse', lang), documents.length
      ? `<div class="record-list">${documents.slice(0, 8).map((doc) => `<a class="record-row" href="/document.html?id=${encodeURIComponent(doc.id)}"><span>${escapeHtml(doc.title)}</span><span class="mono">${escapeHtml(doc.id)}</span></a>`).join('')}</div><p class="hint"><a href="/documents.html">${escapeHtml(t('nav.documents', lang))}</a></p>`
      : emptyState(t('empty.documents', lang)), { className: 'mt-4' })}
    ${!reviewer && profile.roles.includes('staff') ? `<p class="hint">${escapeHtml(t('note.previewOnly', lang))}</p>` : ''}`;
}
