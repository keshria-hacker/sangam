/**
 * P9-WELCOME — the welcome before sign-up, and the calm greeting after.
 *
 * Design (restraint is the design): a framed painting panel is the heart
 * of the screen — Sri Krishna teaching the Bhagavad Gita, hand-painted
 * style (Abhishek, 2026-12-12: the dry-chalk version, "Lovely bro, fix
 * this image"). The chalk artwork is the framed heart; an oil version
 * and the diya/lotus motif are Appearance choices. Originals live in
 * ~/workspace/sangam-welcome/; repo copies are optimized (960px wide,
 * <=150 KB) under assets/welcome/.
 *
 * Around it, quietly: "Namaste" (नमस्ते) with the chosen language's own
 * greeting beside it, a language picker covering English + all 22
 * scheduled Indian languages (so the first screen already speaks the
 * visitor's language; interface words follow via shared/i18n.js t()
 * with honest English fallback until each pack lands), one plain line
 * on what "Sangam" means, and a daily shloka with transliteration and
 * plain translation. A quiet ॐ sits as a typographic element, not a
 * logo stamp. Everything here is optional: Settings → Appearance →
 * "Welcome greeting" turns the artwork/shloka/greeting off, sign-in is
 * never blocked, and returning users get a brief greeting, not the
 * full ceremony every time.
 */
import { t, setLang, getLang } from '../../shared/i18n.js';
import { artworkSrcset, artworkUrl } from '../../shared/artwork.js';

console.log('[Module] welcome.js loaded');

/** Artwork choices (Appearance → Welcome artwork). '' = motif. */
export const WELCOME_ART = {
  chalk: 'welcome-krishna-chalk',
  oil: 'welcome-krishna-oil',
  motif: '',
};
export const WELCOME_ART_KEY = 'sangam:welcome-art';
export function storedWelcomeArt() {
  try {
    const v = localStorage.getItem(WELCOME_ART_KEY);
    if (v && v in WELCOME_ART) return v;
  } catch { /* ok */ }
  return 'chalk';
}
export const WELCOME_ART_SRC = WELCOME_ART.chalk;
export const WELCOME_ART_CAPTION_KEY = 'welcome_art_caption';

export const WELCOME_LANG_KEY = 'sangam:welcome-lang';
export const WELCOME_GREETING_KEY = 'sangam:welcome-greeting';
export const WELCOME_KNOWN_KEY = 'sangam:welcome-known-user';

const RTL = new Set(['ur', 'sd', 'ks', 'ar']);

/** English + the 22 scheduled languages, each in its own script.
 *  `greeting` is that language's warm everyday greeting. */
export const WELCOME_LANGUAGES = [
  { code: 'en', name: 'English', greeting: 'Hello' },
  { code: 'hi', name: 'हिन्दी', greeting: 'नमस्ते' },
  { code: 'bn', name: 'বাংলা', greeting: 'নমস্কার' },
  { code: 'ta', name: 'தமிழ்', greeting: 'வணக்கம்' },
  { code: 'te', name: 'తెలుగు', greeting: 'నమస్కారం' },
  { code: 'mr', name: 'मराठी', greeting: 'नमस्कार' },
  { code: 'gu', name: 'ગુજરાતી', greeting: 'નમસ્તે' },
  { code: 'kn', name: 'ಕನ್ನಡ', greeting: 'ನಮಸ್ಕಾರ' },
  { code: 'ml', name: 'മലയാളം', greeting: 'നമസ്കാരം' },
  { code: 'pa', name: 'ਪੰਜਾਬੀ', greeting: 'ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ' },
  { code: 'or', name: 'ଓଡ଼ିଆ', greeting: 'ନମସ୍କାର' },
  { code: 'as', name: 'অসমীয়া', greeting: 'নমস্কাৰ' },
  { code: 'ur', name: 'اردو', greeting: 'السلام علیکم' },
  { code: 'sa', name: 'संस्कृतम्', greeting: 'नमस्ते' },
  { code: 'ne', name: 'नेपाली', greeting: 'नमस्ते' },
  { code: 'kok', name: 'कोंकणी', greeting: 'नमस्कार' },
  { code: 'mai', name: 'मैथिली', greeting: 'नमस्कार' },
  { code: 'doi', name: 'डोगरी', greeting: 'नमस्ते' },
  { code: 'brx', name: 'बड़ो', greeting: 'खुलुमबाय' },
  { code: 'sat', name: 'ᱥᱟᱱᱛᱟᱲᱤ', greeting: 'ᱡᱚᱦᱟᱨ' },
  { code: 'mni', name: 'মৈতৈলোন্', greeting: 'ꯈꯨꯔꯨꯝꯖꯔꯤ' },
  { code: 'ks', name: 'کٔشیر', greeting: 'السلام علیکم' },
  { code: 'sd', name: 'سنڌي', greeting: 'السلام عليڪم' },
];

/** Curated shlokas — accurate text, transliteration, plain meaning.
 *  Source named only where it is certain. One per day, rotating. */
export const SHLOKAS = [
  { devanagari: 'वसुधैव कुटुम्बकम्', translit: 'vasudhaiva kuṭumbakam',
    meaning: 'The world is one family.', source: 'Mahā Upaniṣad' },
  { devanagari: 'तमसो मा ज्योतिर्गमय', translit: 'tamaso mā jyotir gamaya',
    meaning: 'Lead me from darkness to light.', source: 'Bṛhadāraṇyaka Upaniṣad' },
  { devanagari: 'सर्वे भवन्तु सुखिनः', translit: 'sarve bhavantu sukhinaḥ',
    meaning: 'May all be happy.', source: 'Traditional śānti prayer' },
  { devanagari: 'असतो मा सद्गमय', translit: 'asato mā sad gamaya',
    meaning: 'Lead me from the unreal to the real.', source: 'Bṛhadāraṇyaka Upaniṣad' },
  { devanagari: 'योगः कर्मसु कौशलम्', translit: 'yogaḥ karmasu kauśalam',
    meaning: 'Yoga is excellence in action.', source: 'Bhagavad Gītā 2.50' },
  { devanagari: 'कर्मण्येवाधिकारस्ते मा फलेषु कदाचन',
    translit: 'karmaṇy evādhikāras te mā phaleṣu kadācana',
    meaning: 'Your right is to action alone, never to its fruits.',
    source: 'Bhagavad Gītā 2.47' },
  { devanagari: 'शान्तिः शान्तिः शान्तिः', translit: 'śāntiḥ śāntiḥ śāntiḥ',
    meaning: 'Peace, peace, peace.', source: 'Upaniṣadic closing' },
];

/** Friendly first prompt, in the chosen language where we can say it
 *  well; honest English fallback elsewhere (never machine-guessed). */
const FIRST_PROMPTS = {
  en: 'Namaste! Tell me one useful thing Sangam can do for me today.',
  hi: 'नमस्ते! आज संगम मेरे लिए एक उपयोगी काम क्या कर सकता है, बताइए।',
  bn: 'নমস্কার! আজ সঙ্গম আমার জন্য একটি উপকারী কাজ কী করতে পারে, বলুন।',
  ta: 'வணக்கம்! இன்று சங்கம் எனக்கு ஒரு பயனுள்ள விஷயம் என்ன செய்ய முடியும், சொல்லுங்கள்.',
  te: 'నమస్కారం! ఈరోజు సంగం నాకు ఒక ఉపయోగకరమైన పని ఏమి చేయగలదో చెప్పండి.',
  mr: 'नमस्कार! आज संगम माझ्यासाठी एक उपयुक्त गोष्ट काय करू शकतो, सांगा.',
  gu: 'નમસ્તે! આજે સંગમ મારા માટે એક ઉપયોગી કામ શું કરી શકે, કહો.',
  kn: 'ನಮಸ್ಕಾರ! ಇಂದು ಸಂಗಮ ನನಗಾಗಿ ಒಂದು ಉಪಯುಕ್ತ ಕೆಲಸ ಏನು ಮಾಡಬಹುದು, ಹೇಳಿ.',
  ml: 'നമസ്കാരം! ഇന്ന് സംഗം എനിക്കായി ഒരു ഉപകാരപ്രദമായ കാര്യം എന്ത് ചെയ്യാനാകും, പറയൂ.',
  pa: 'ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ! ਅੱਜ ਸੰਗਮ ਮੇਰੇ ਲਈ ਇੱਕ ਲਾਭਦਾਇਕ ਕੰਮ ਕੀ ਕਰ ਸਕਦਾ ਹੈ, ਦੱਸੋ।',
  ur: 'السلام علیکم! آج سنگم میرے لیے ایک مفید کام کیا کر سکتا ہے، بتائیے۔',
};

export function greetingFor(code) {
  return WELCOME_LANGUAGES.find((l) => l.code === code)?.greeting || 'Hello';
}

export function firstPromptFor(code) {
  return FIRST_PROMPTS[code] || FIRST_PROMPTS.en;
}

/** Deterministic daily rotation (local calendar day). */
export function shlokaForDay(date = new Date()) {
  const day = Math.floor(Date.UTC(date.getFullYear(), date.getMonth(), date.getDate()) / 86400000);
  return SHLOKAS[((day % SHLOKAS.length) + SHLOKAS.length) % SHLOKAS.length];
}

export function storedWelcomeLang() {
  try {
    const v = localStorage.getItem(WELCOME_LANG_KEY);
    if (v && WELCOME_LANGUAGES.some((l) => l.code === v)) return v;
  } catch { /* storage unavailable */ }
  const nav = (navigator.language || 'en').slice(0, 2).toLowerCase();
  return WELCOME_LANGUAGES.some((l) => l.code === nav) ? nav : 'en';
}

export function welcomeGreetingOn() {
  try { return localStorage.getItem(WELCOME_GREETING_KEY) !== 'off'; }
  catch { return true; }
}

export function isReturningUser() {
  try { return localStorage.getItem(WELCOME_KNOWN_KEY) === '1'; }
  catch { return false; }
}

export function markKnownUser() {
  try { localStorage.setItem(WELCOME_KNOWN_KEY, '1'); } catch { /* ok */ }
}

/** Apply a language choice everywhere it can apply today: stored for
 *  the next visit, i18n pack if one exists (t() falls back to English
 *  honestly until then), and document lang/dir for assistive tech. */
export function applyWelcomeLang(code) {
  const lang = WELCOME_LANGUAGES.some((l) => l.code === code) ? code : 'en';
  try { localStorage.setItem(WELCOME_LANG_KEY, lang); } catch { /* ok */ }
  setLang(lang); // no-op until a pack for `lang` exists (P9-I18N)
  if (getLang() !== lang) {
    document.documentElement.setAttribute('lang', lang);
    document.documentElement.setAttribute('dir', RTL.has(lang) ? 'rtl' : 'ltr');
  }
  return lang;
}

/** Hand-drawn-feel diya over a lotus, single-colour line art.
 *  The flame breathes only when motion is welcome (CSS media query
 *  and the app's reduce-motion setting both still it). */
export function diyaLotusSvg() {
  return `<svg class="welcome-motif" viewBox="0 0 200 190" fill="none"
      stroke="currentColor" stroke-width="2.4" stroke-linecap="round"
      stroke-linejoin="round" aria-hidden="true" focusable="false">
    <path class="welcome-flame" d="M100 22c7 12 12 20 12 30a12 12 0 1 1-24 0c0-10 5-18 12-30z"/>
    <path d="M100 44c3 5 5 8 5 12a5 5 0 1 1-10 0c0-4 2-7 5-12z"/>
    <path d="M42 82h116c-4 20-26 34-58 34S46 102 42 82z"/>
    <path d="M58 94c12 8 26 12 42 12s30-4 42-12"/>
    <path d="M78 128h44M88 138h24"/>
    <path d="M100 150c-6 8-6 16 0 24 6-8 6-16 0-24z"/>
    <path d="M72 154c2 10 10 17 22 20-2-10-10-17-22-20z"/>
    <path d="M128 154c-2 10-10 17-22 20 2-10 10-17 22-20z"/>
    <path d="M40 162c8 8 20 13 34 14-6-9-18-14-34-14z"/>
    <path d="M160 162c-8 8-20 13-34 14 6-9 18-14 34-14z"/>
  </svg>`;
}

/**
 * Fill the welcome panel inside the auth card. Returns handles the
 * auth flow uses to refresh text when the language changes.
 * `root` is the auth <form>; panel markup lives in index.html so the
 * frame is present (and calm) even before JS runs.
 */
export function initWelcomePanel(root, { registering }) {
  const art = root.querySelector('#authWelcomeArt');
  const greetingEl = root.querySelector('#authWelcomeGreeting');
  const taglineEl = root.querySelector('#authWelcomeTagline');
  const captionEl = root.querySelector('#authWelcomeCaption');
  const shlokaEl = root.querySelector('#authWelcomeShloka');
  const langSelect = root.querySelector('#authWelcomeLang');
  const frameEl = root.querySelector('#authWelcomeFrame');
  if (!art || !langSelect) return null;

  const returning = isReturningUser() && !registering;
  root.classList.toggle('auth-card--returning', returning);
  root.classList.toggle('auth-card--plain', !welcomeGreetingOn());

  // Artwork: chosen painting in the frame, motif as the quiet option.
  const artSrc = WELCOME_ART[storedWelcomeArt()];
  if (artSrc && frameEl && !frameEl.querySelector('img')) {
    const img = document.createElement('img');
    img.src = artworkUrl(artSrc, 768);
    img.srcset = artworkSrcset(artSrc, [480, 768, 960]);
    img.sizes = '(max-width: 720px) 92vw, 520px';
    img.alt = t(WELCOME_ART_CAPTION_KEY);
    img.className = 'auth-welcome-painting';
    img.addEventListener('error', () => img.remove(), { once: true });
    frameEl.prepend(img);
  } else if (frameEl && !frameEl.querySelector('svg')) {
    frameEl.insertAdjacentHTML('afterbegin', diyaLotusSvg());
  }

  if (!langSelect.options.length) {
    for (const l of WELCOME_LANGUAGES) {
      const opt = document.createElement('option');
      opt.value = l.code;
      opt.textContent = l.name;
      opt.lang = l.code;
      langSelect.append(opt);
    }
  }

  const shloka = shlokaForDay();
  function render(code) {
    const own = greetingFor(code);
    if (greetingEl) {
      // Namaste leads; the visitor's own greeting stands beside it
      // (once, when it is not already Namaste itself).
      greetingEl.innerHTML = '';
      const main = document.createElement('span');
      main.className = 'auth-welcome-namaste';
      main.textContent = 'नमस्ते · Namaste';
      greetingEl.append(main);
      if (own !== 'नमस्ते' && own !== 'नमस्ते'.normalize()) {
        const side = document.createElement('span');
        side.className = 'auth-welcome-own';
        side.lang = code;
        side.textContent = own;
        greetingEl.append(side);
      }
    }
    if (taglineEl) taglineEl.textContent = t('welcome_tagline');
    if (captionEl) captionEl.textContent = t(WELCOME_ART[storedWelcomeArt()] ? WELCOME_ART_CAPTION_KEY : 'welcome_motif_caption');
    if (shlokaEl && !returning) {
      shlokaEl.innerHTML = '';
      const dev = document.createElement('p');
      dev.className = 'auth-welcome-shloka-dev';
      dev.lang = 'sa';
      dev.textContent = shloka.devanagari;
      const tr = document.createElement('p');
      tr.className = 'auth-welcome-shloka-tr';
      tr.textContent = shloka.translit;
      const mean = document.createElement('p');
      mean.className = 'auth-welcome-shloka-mean';
      mean.textContent = `“${shloka.meaning}” — ${shloka.source}`;
      shlokaEl.append(dev, tr, mean);
    }
    const langLabel = root.querySelector('#authWelcomeLangLabel');
    if (langLabel) langLabel.textContent = t('welcome_language');
  }

  let code = applyWelcomeLang(storedWelcomeLang());
  langSelect.value = code;
  render(code);

  langSelect.addEventListener('change', () => {
    code = applyWelcomeLang(langSelect.value);
    render(code);
    root.dispatchEvent(new CustomEvent('sangam:welcome-lang', {
      bubbles: true, detail: { lang: code },
    }));
  });

  return { getLangCode: () => code, render: () => render(code) };
}

/** Mirror the Appearance setting to this device so the pre-sign-in
 *  screen (which runs before settings load) honours it. */
document.addEventListener('sangam:settings-changed', (e) => {
  if (e.detail?.key === 'welcomeArt') {
    try { localStorage.setItem(WELCOME_ART_KEY, e.detail.value); } catch { /* ok */ }
  }
  if (e.detail?.key === 'welcomeGreeting') {
    try {
      localStorage.setItem(WELCOME_GREETING_KEY, e.detail.value ? 'on' : 'off');
    } catch { /* ok */ }
  }
});
