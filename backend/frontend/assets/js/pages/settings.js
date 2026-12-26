import { t } from '../i18n.js';
import { setLocale } from '../store.js';
import { card, escapeHtml, pageHeader } from '../ui.js';

export default function render(root, { profile, lang }) {
  const options = `<option value="en"${lang === 'en' ? ' selected' : ''}>English</option><option value="ar"${lang === 'ar' ? ' selected' : ''}>العربية</option>`;
  root.innerHTML = `${pageHeader(t('page.settings', lang), t('page.settingsSub', lang))}
    ${card(t('account.username', lang), `<dl class="metadata-grid"><div><dt>${escapeHtml(t('account.username', lang))}</dt><dd>${escapeHtml(profile.username)}</dd></div><div><dt>${escapeHtml(t('account.roles', lang))}</dt><dd>${escapeHtml(profile.roles.join(', '))}</dd></div></dl>`)}
    ${card(t('label.language', lang), `<label class="field"><span class="label">${escapeHtml(t('label.language', lang))}</span><select id="interface-language" class="select">${options}</select></label><p class="hint">${escapeHtml(t('account.langHelp', lang))}</p>`, { className: 'mt-4' })}`;
  root.querySelector('#interface-language').addEventListener('change', (event) => {
    setLocale(event.currentTarget.value);
    window.location.reload();
  });
}
