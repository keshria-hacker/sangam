/**
 * Minimal i18n — t() with en/hi dictionaries (Sangam-native, Phase 5).
 *
 * Usage: t('new_chat') → "New chat" (or Hindi if lang is 'hi').
 * Wire: setLang(getSetting('language')) on app start.
 */
const STRINGS = {
  en: {
    new_chat: 'New chat',
    settings: 'Settings',
    send: 'Send message',
    stop: 'Stop generating',
    close: 'Close',
    cancel: 'Cancel',
    delete: 'Delete',
    save: 'Save',
    search: 'Search',
    home: 'Home',
    chat: 'Chat',
    agents: 'Agents',
    knowledge: 'Knowledge',
    create: 'Create',
    code: 'Code',
    learn: 'Learn',
    library: 'Library',
    insights: 'Insights',
    message_sangam: 'Message Sangam…',
    skip_to_conversation: 'Skip to conversation',
    toggle_theme: 'Toggle theme',
    command_palette: 'Command palette',
    collapse_sidebar: 'Collapse sidebar',
    expand_sidebar: 'Expand sidebar',
  },
  hi: {
    new_chat: 'नई चैट',
    settings: 'सेटिंग्स',
    send: 'संदेश भेजें',
    stop: 'रोकें',
    close: 'बंद करें',
    cancel: 'रद्द करें',
    delete: 'हटाएं',
    save: 'सहेजें',
    search: 'खोजें',
    home: 'होम',
    chat: 'चैट',
    agents: 'एजेंट',
    knowledge: 'ज्ञान',
    create: 'बनाएं',
    code: 'कोड',
    learn: 'सीखें',
    library: 'लाइब्रेरी',
    insights: 'इनसाइट्स',
    message_sangam: 'संगम को संदेश…',
    skip_to_conversation: 'वार्तालाप पर जाएं',
    toggle_theme: 'थीम बदलें',
    command_palette: 'कमांड पैलेट',
    collapse_sidebar: 'साइडबार छिपाएं',
    expand_sidebar: 'साइडबार दिखाएं',
  },
  // P8-PREF-1: Urdu core-word pack + RTL direction foundation. Only
  // these core words are translated; the rest of Sangam stays English
  // for now (labelled honestly in Settings) — no fake full coverage.
  ur: {
    new_chat: 'نئی گفتگو', settings: 'ترتیبات', send: 'پیغام بھیجیں',
    stop: 'روکیں', close: 'بند کریں', cancel: 'منسوخ کریں',
    delete: 'حذف کریں', save: 'محفوظ کریں', search: 'تلاش کریں',
    home: 'ہوم', chat: 'گفتگو', agents: 'ایجنٹ', knowledge: 'علم',
    create: 'بنائیں', code: 'کوڈ', learn: 'سیکھیں', library: 'لائبریری',
    insights: 'بصیرت', message_sangam: 'سنگم کو پیغام…',
    skip_to_conversation: 'گفتگو پر جائیں', toggle_theme: 'تھیم بدلیں',
    command_palette: 'کمانڈ پیلیٹ', collapse_sidebar: 'سائڈبار چھپائیں',
    expand_sidebar: 'سائڈبار دکھائیں',
  },
};

const RTL_LANGS = new Set(['ur', 'ar', 'fa', 'he']);
let lang = 'en';
let labelOverrides = {};

export function setLang(l) {
  if (STRINGS[l]) {
    lang = l;
    document.documentElement.setAttribute('lang', l);
    document.documentElement.setAttribute('dir', RTL_LANGS.has(l) ? 'rtl' : 'ltr');
  }
}

export function getLang() { return lang; }
export function isRtl() { return RTL_LANGS.has(lang); }

/** P8-PREF-1: the person's own words for core buttons win over packs. */
export function setLabelOverrides(raw) {
  try {
    const parsed = typeof raw === 'string' ? JSON.parse(raw || '{}') : (raw || {});
    labelOverrides = {};
    for (const [k, v] of Object.entries(parsed)) {
      if (k in STRINGS.en && typeof v === 'string' && v.trim()) {
        labelOverrides[k] = v.trim().slice(0, 40);
      }
    }
  } catch { labelOverrides = {}; }
}

export function t(key) {
  return labelOverrides[key]
    || (STRINGS[lang] && STRINGS[lang][key]) || STRINGS.en[key] || key;
}
