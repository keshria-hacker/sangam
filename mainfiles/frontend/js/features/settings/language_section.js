/**
 * P9-I18N Language section — the picker for all 22 scheduled
 * languages, in Settings › General › Personalization. The picker
 * itself (shared/i18n.js renderLanguagePicker) is reusable: the
 * welcome screen can embed it before sign-in, where onPick only
 * calls setLang() (persisted on the device); here it also writes the
 * per-account `language` setting so the choice follows the account.
 */
import { getSetting, setSetting } from '../../shared/settings_store.js';
import { getLang, renderLanguagePicker, setLang, t } from '../../shared/i18n.js';
import { showToast } from '../../shared/toast.js';

console.log('[Module] settings/language_section.js loaded');

export function renderLanguageSection(container) {
  container.textContent = '';

  const heading = document.createElement('h3');
  heading.textContent = `${t('greeting')} — ${t('choose_language')}`;
  const hint = document.createElement('p');
  hint.className = 'settings-note';
  hint.textContent = t('language_hint');

  const host = document.createElement('div');
  host.dataset.languagePicker = '';

  const replyLabel = document.createElement('label');
  replyLabel.className = 'settings-field';
  const replyText = document.createElement('span');
  replyText.textContent = t('reply_language');
  const replySelect = document.createElement('select');
  replySelect.dataset.replyLanguage = '';
  for (const [value, key] of [['auto', 'reply_auto'], ['follow', 'reply_follow']]) {
    const opt = document.createElement('option');
    opt.value = value;
    opt.textContent = t(key);
    replySelect.appendChild(opt);
  }
  const currentReply = getSetting('replyLanguage') || 'auto';
  replySelect.value = ['auto', 'follow'].includes(currentReply) ? currentReply : 'follow';
  replySelect.addEventListener('change', () => {
    setSetting('replyLanguage', replySelect.value);
    showToast({ type: 'success', title: t('saved') });
  });
  replyLabel.append(replyText, replySelect);

  container.append(heading, hint, host, replyLabel);

  renderLanguagePicker(host, {
    value: getSetting('language') || getLang(),
    onPick(code) {
      setSetting('language', code);
      setLang(code);
      showToast({ type: 'success', title: t('greeting'), message: t('saved') });
      // Re-render so every label in this section speaks the new language.
      renderLanguageSection(container);
    },
  });
}
