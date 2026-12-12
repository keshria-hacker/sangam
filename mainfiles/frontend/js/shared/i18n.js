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

// P8-LIFE-1: wider core-word set + Arabic (RTL) and Spanish packs.
// Still core words only — the rest of Sangam stays English, labelled
// honestly in Settings. No fake full-string coverage claim.
const EXTRA = {
  en: { work: "Work", overview: "Overview", calendar: "Calendar", email: "Email", workflows: "Workflows", reminders: "Reminders", money: "Money", shopping: "Shopping", places: "Places", health: "Health", add: "Add", edit: "Edit", done: "Done", today: "Today", overdue: "Overdue", export: "Export", import: "Import", publish: "Publish", share: "Share", revoke: "Revoke", history: "History", run: "Run", search_chats: "Search chats…", account: "Account", notifications: "Notifications" },
  hi: { work: "काम", overview: "अवलोकन", calendar: "कैलेंडर", email: "ईमेल", workflows: "वर्कफ़्लो", reminders: "रिमाइंडर", money: "पैसा", shopping: "ख़रीदारी", places: "जगहें", health: "स्वास्थ्य", add: "जोड़ें", edit: "बदलें", done: "हो गया", today: "आज", overdue: "समय बीत गया", export: "निर्यात", import: "आयात", publish: "प्रकाशित करें", share: "साझा करें", revoke: "रद्द करें", history: "इतिहास", run: "चलाएं", search_chats: "चैट खोजें…", account: "खाता", notifications: "सूचनाएं" },
  ur: { work: "کام", overview: "جائزہ", calendar: "کیلنڈر", email: "ای میل", workflows: "ورک فلو", reminders: "یاد دہانیاں", money: "رقم", shopping: "خریداری", places: "مقامات", health: "صحت", add: "شامل کریں", edit: "ترمیم", done: "مکمل", today: "آج", overdue: "تاخیر شدہ", export: "برآمد", import: "درآمد", publish: "شائع کریں", share: "بانٹیں", revoke: "منسوخ کریں", history: "تاریخ", run: "چلائیں", search_chats: "گفتگو تلاش کریں…", account: "کھاتا", notifications: "اطلاعات" },
  ar: { work: "العمل", overview: "نظرة عامة", calendar: "التقويم", email: "البريد", workflows: "سير العمل", reminders: "التذكيرات", money: "المال", shopping: "التسوق", places: "الأماكن", health: "الصحة", add: "إضافة", edit: "تعديل", done: "تم", today: "اليوم", overdue: "متأخر", export: "تصدير", import: "استيراد", publish: "نشر", share: "مشاركة", revoke: "إلغاء", history: "السجل", run: "تشغيل", search_chats: "ابحث في المحادثات…", account: "الحساب", notifications: "الإشعارات" },
  es: { work: "Trabajo", overview: "Resumen", calendar: "Calendario", email: "Correo", workflows: "Flujos", reminders: "Recordatorios", money: "Dinero", shopping: "Compras", places: "Lugares", health: "Salud", add: "Añadir", edit: "Editar", done: "Hecho", today: "Hoy", overdue: "Vencido", export: "Exportar", import: "Importar", publish: "Publicar", share: "Compartir", revoke: "Revocar", history: "Historial", run: "Ejecutar", search_chats: "Buscar chats…", account: "Cuenta", notifications: "Notificaciones" },
};
for (const [code, words] of Object.entries(EXTRA)) {
  STRINGS[code] = { ...(STRINGS[code] || {}), ...words };
}
STRINGS.ar = { new_chat: "محادثة جديدة", settings: "الإعدادات", send: "إرسال", stop: "إيقاف", close: "إغلاق", cancel: "إلغاء", delete: "حذف", save: "حفظ", search: "بحث", home: "الرئيسية", chat: "محادثة", agents: "الوكلاء", knowledge: "المعرفة", create: "إنشاء", code: "الكود", learn: "تعلّم", library: "المكتبة", insights: "رؤى", message_sangam: "راسل Sangam…", skip_to_conversation: "تخطَّ إلى المحادثة", toggle_theme: "تبديل المظهر", command_palette: "لوحة الأوامر", collapse_sidebar: "طي الشريط الجانبي", expand_sidebar: "توسيع الشريط الجانبي", ...STRINGS.ar };
STRINGS.es = { new_chat: "Nuevo chat", settings: "Ajustes", send: "Enviar", stop: "Detener", close: "Cerrar", cancel: "Cancelar", delete: "Eliminar", save: "Guardar", search: "Buscar", home: "Inicio", chat: "Chat", agents: "Agentes", knowledge: "Conocimiento", create: "Crear", code: "Código", learn: "Aprender", library: "Biblioteca", insights: "Ideas", message_sangam: "Escribe a Sangam…", skip_to_conversation: "Ir a la conversación", toggle_theme: "Cambiar tema", command_palette: "Paleta de comandos", collapse_sidebar: "Contraer barra lateral", expand_sidebar: "Expandir barra lateral", ...STRINGS.es };

const RTL_LANGS = new Set(['ur', 'ar', 'fa', 'he']);
let lang = 'en';
let labelOverrides = {};

export function setLang(l) {
  if (STRINGS[l]) {
    lang = l;
    document.documentElement.setAttribute('lang', l);
    document.documentElement.setAttribute('dir', RTL_LANGS.has(l) ? 'rtl' : 'ltr');
    applyI18n();
  }
}

/** Honest coverage: core words translated vs English core words. */
export function packCoverage() {
  const total = Object.keys(STRINGS.en).length;
  return Object.fromEntries(Object.entries(STRINGS).map(
    ([code, words]) => [code, { translated: Object.keys(words).length, total }]));
}

/** P8-LIFE-1: actually label the DOM. Elements opt in with
 * data-i18n (text), data-i18n-aria, data-i18n-placeholder. */
export function applyI18n(root = document) {
  if (!root || !root.querySelectorAll) return 0;
  let applied = 0;
  root.querySelectorAll('[data-i18n]').forEach((el) => {
    el.textContent = t(el.getAttribute('data-i18n')); applied += 1;
  });
  root.querySelectorAll('[data-i18n-aria]').forEach((el) => {
    el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria'))); applied += 1;
  });
  root.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
    el.setAttribute('placeholder', t(el.getAttribute('data-i18n-placeholder'))); applied += 1;
  });
  return applied;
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
