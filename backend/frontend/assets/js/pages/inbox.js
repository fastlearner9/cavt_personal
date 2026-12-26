import { get, patch, post } from '../api.js';
import { t } from '../i18n.js';
import { citationCard, emptyState, errorState, escapeHtml, pageHeader } from '../ui.js';

function previewRow(item, lang) {
  return `<button class="review-item" type="button" data-preview-id="${escapeHtml(item.id)}"><strong>${escapeHtml(t('label.documentId', lang))}: ${escapeHtml(item.document_id)}</strong><span>${escapeHtml(item.category || '')}</span><span>${escapeHtml(t('label.revision', lang))}: ${escapeHtml(item.revision)}</span></button>`;
}

function renderPreviewDetail(detail, lang) {
  const preview = detail.preview;
  const tags = (preview.tags || []).join(', ');
  return `<section class="card card-pad" id="preview-detail-panel">
    <div class="followup-heading"><div><h2>${escapeHtml(t('review.details', lang))} · ${escapeHtml(preview.id)}</h2><p class="hint">${escapeHtml(t('label.revision', lang))}: ${escapeHtml(preview.revision)} · ${escapeHtml(t('label.documentId', lang))}: ${escapeHtml(preview.document_id)}</p></div><span class="status-pill">${escapeHtml(preview.state)}</span></div>
    <form id="preview-edit-form" class="form-grid">
      <label class="field"><span class="label">${escapeHtml(t('label.category', lang))}</span><input class="input" name="category" value="${escapeHtml(preview.category || '')}" required></label>
      <div class="form-grid-2"><label class="field"><span class="label">${escapeHtml(t('label.department', lang))}</span><input class="input" name="department" value="${escapeHtml(preview.department || '')}"></label><label class="field"><span class="label">${escapeHtml(t('label.owner', lang))}</span><input class="input" name="owner" value="${escapeHtml(preview.owner || '')}"></label></div>
      <label class="field"><span class="label">${escapeHtml(t('label.folder', lang))}</span><input class="input" name="folder" value="${escapeHtml(preview.folder || '')}" required></label>
      <label class="field"><span class="label">${escapeHtml(t('label.tags', lang))}</span><input class="input" name="tags" value="${escapeHtml(tags)}"></label>
      <button class="btn btn-secondary" type="submit">${escapeHtml(t('button.save', lang))}</button>
    </form>
    <div class="form-grid-2 mt-4"><button class="btn btn-primary" id="approve-preview" type="button">${escapeHtml(t('button.approve', lang))}</button><form id="reject-preview-form" class="form-grid"><label class="field"><span class="label">${escapeHtml(t('label.reason', lang))}</span><textarea class="textarea" name="reason" required maxlength="2000"></textarea></label><button class="btn btn-danger" type="submit">${escapeHtml(t('button.reject', lang))}</button></form></div>
    <p class="hint">${escapeHtml(t('note.previewOnly', lang))}</p>
    <h3>${escapeHtml(t('label.citations', lang))}</h3>${(detail.citations || []).map((citation) => citationCard(citation, lang)).join('') || emptyState(t('empty.evidence', lang))}
    <p id="preview-message" role="status" class="hint"></p>
  </section>`;
}

export default async function render(root, { profile, lang }) {
  if (!profile.roles.includes('reviewer')) {
    root.innerHTML = `${pageHeader(t('page.inbox', lang), t('page.inboxSub', lang))}${errorState({ status: 403 }, lang)}`;
    return;
  }
  root.innerHTML = `${pageHeader(t('page.inbox', lang), t('page.inboxSub', lang), `<button id="refresh-inbox" class="btn btn-secondary" type="button">${escapeHtml(t('button.refresh', lang))}</button>`)}
    <div class="inbox-layout"><div class="card card-pad" id="preview-list"></div><div id="preview-detail"></div></div>`;

  const listRoot = root.querySelector('#preview-list');
  const detailRoot = root.querySelector('#preview-detail');
  const loadQueue = async () => {
    const previews = await get('/previews?state=pending');
    listRoot.innerHTML = previews.length ? previews.map((item) => previewRow(item, lang)).join('') : emptyState(t('empty.previews', lang));
    listRoot.querySelectorAll('.review-item').forEach((button) => {
      button.addEventListener('click', () => void loadDetail(Number(button.dataset.previewId)));
    });
    return previews;
  };
  const loadDetail = async (id) => {
    try {
      const detail = await get(`/previews/${id}`);
      detailRoot.innerHTML = renderPreviewDetail(detail, lang);
      bindDetailActions(detail);
    } catch (error) {
      detailRoot.innerHTML = errorState(error, lang);
    }
  };
  const bindDetailActions = (detail) => {
    const { preview } = detail;
    const message = root.querySelector('#preview-message');
    root.querySelector('#preview-edit-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      if (!window.confirm(t('review.confirmEdit', lang))) return;
      const form = new FormData(event.currentTarget);
      const tags = String(form.get('tags') || '').split(',').map((tag) => tag.trim()).filter(Boolean);
      try {
        const updated = await patch(`/previews/${preview.id}`, {
          revision: preview.revision,
          category: String(form.get('category') || '').trim(),
          department: String(form.get('department') || '').trim() || null,
          owner: String(form.get('owner') || '').trim() || null,
          folder: String(form.get('folder') || '').trim(),
          tags,
        });
        detailRoot.innerHTML = renderPreviewDetail(updated, lang);
        root.querySelector('#preview-message').textContent = t('review.saved', lang);
        bindDetailActions(updated);
      } catch (error) {
        message.replaceChildren();
        message.append(document.createRange().createContextualFragment(errorState(error, lang)));
      }
    });
    root.querySelector('#approve-preview').addEventListener('click', async () => {
      if (!window.confirm(t('review.confirm', lang))) return;
      try {
        await post(`/previews/${preview.id}/confirm`, { revision: preview.revision, confirmed: true });
        detailRoot.textContent = t('review.approved', lang);
        await loadQueue();
      } catch (error) {
        detailRoot.innerHTML = errorState(error, lang);
      }
    });
    root.querySelector('#reject-preview-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      const reason = String(new FormData(event.currentTarget).get('reason') || '').trim();
      if (!reason) {
        message.textContent = t('review.noReason', lang);
        return;
      }
      if (!window.confirm(t('review.confirmReject', lang))) return;
      try {
        await post(`/previews/${preview.id}/reject`, { revision: preview.revision, reason });
        detailRoot.textContent = t('review.rejected', lang);
        await loadQueue();
      } catch (error) {
        detailRoot.innerHTML = errorState(error, lang);
      }
    });
  };
  root.querySelector('#refresh-inbox').addEventListener('click', async () => {
    try {
      await loadQueue();
      detailRoot.replaceChildren();
    } catch (error) {
      listRoot.innerHTML = errorState(error, lang);
    }
  });
  try {
    await loadQueue();
  } catch (error) {
    listRoot.innerHTML = errorState(error, lang);
  }
}
