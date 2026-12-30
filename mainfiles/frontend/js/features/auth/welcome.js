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
 *
 * P9-FLOW (Abhishek, 2026-12-12): the first screen is pure welcome —
 * empty chalk scene, artwork, Namaste/shloka, language, one gentle
 * "Begin", no form fields. Click/tap anywhere sensible (or Enter)
 * shows sign-in/sign-up with the chosen language carried through;
 * "Back to welcome" returns. Greeting off = plain sign-in directly.
 * A live session never sees either step (auth.js goes straight home).
 */
import { t, setLang, getLang, ensureLang } from '../../shared/i18n.js';
import {
  popOverlayHistory, pushOverlayHistory,
} from '../../shared/focus_trap.js';
import { artworkSrcset, artworkUrl } from '../../shared/artwork.js';
// FIX18-SPEED: storage helpers live in the tiny eager welcome_store.js
// so this panel can lazy-load; re-exported for existing importers.
import {
  WELCOME_KNOWN_KEY, WELCOME_LANG_KEY,
  isReturningUser, markKnownUser, storedWelcomeLang,
} from './welcome_store.js';

export {
  WELCOME_KNOWN_KEY, WELCOME_LANG_KEY,
  isReturningUser, markKnownUser, storedWelcomeLang,
};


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

export const WELCOME_GREETING_KEY = 'sangam:welcome-greeting';
export const WELCOME_SHLOKA_KEY = 'sangam:welcome-shloka';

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

export function welcomeShlokaOn() {
  try { return localStorage.getItem(WELCOME_SHLOKA_KEY) !== 'off'; }
  catch { return true; }
}

export function welcomeGreetingOn() {
  try { return localStorage.getItem(WELCOME_GREETING_KEY) !== 'off'; }
  catch { return true; }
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
export function initWelcomePanel(root, { registering, startAtSignin = false } = {}) {
  const art = root.querySelector('#authWelcomeArt');
  const greetingEl = root.querySelector('#authWelcomeGreeting');
  const taglineEl = root.querySelector('#authWelcomeTagline');
  const captionEl = root.querySelector('#authWelcomeCaption');
  const shlokaEl = root.querySelector('#authWelcomeShloka');
  const langSelect = root.querySelector('#authWelcomeLang');
  const frameEl = root.querySelector('#authWelcomeFrame');
  if (!art || !langSelect) return null;

  const returning = isReturningUser() && !registering;
  const greetingOn = welcomeGreetingOn();
  root.classList.toggle('auth-card--returning', returning);
  root.classList.toggle('auth-card--plain', !welcomeGreetingOn());

  // Artwork: chosen painting in the frame, motif as the quiet option.
  // P51B108-C: greeting off means plain sign-in — do not download
  // the painting into a stage that will never be shown.
  const artSrc = greetingOn ? WELCOME_ART[storedWelcomeArt()] : '';
  if (artSrc && frameEl && !frameEl.querySelector('img')) {
    const img = document.createElement('img');
    img.src = artworkUrl(artSrc, 768);
    // P39-MOBILE: phones cap at 768 (106 KB); DPR 3 otherwise
    // pulled the 960 painting (151 KB) into a 92vw frame.
    img.srcset = artworkSrcset(artSrc, window.innerWidth <= 480 ? [480, 768] : [480, 768, 960]);
    img.sizes = '(max-width: 720px) 92vw, 520px';
    // P51B117-C: the figcaption already names the artwork; the same
    // words as alt made screen readers say it twice.
    img.alt = '';
    img.className = 'auth-welcome-painting';
    img.addEventListener('error', () => img.remove(), { once: true });
    frameEl.prepend(img);
  } else if (greetingOn && frameEl && !frameEl.querySelector('svg')) {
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

  // Custom listbox over the native select: the OS dropdown opened
  // upward over the artwork in native blue. The select stays as the
  // form value (hidden); this button+listbox is what people see and
  // drive, opening inside the viewport with full keyboard support.
  langSelect.classList.add('auth-lang-native');
  langSelect.tabIndex = -1;
  langSelect.setAttribute('aria-hidden', 'true');
  const langPicker = document.createElement('div');
  langPicker.className = 'auth-lang-picker';
  const langBtn = document.createElement('button');
  langBtn.type = 'button';
  langBtn.className = 'auth-lang-btn';
  langBtn.id = 'authWelcomeLangBtn';
  langBtn.setAttribute('aria-haspopup', 'listbox');
  langBtn.setAttribute('aria-expanded', 'false');
  langBtn.setAttribute('aria-labelledby', 'authWelcomeLangLabel authWelcomeLangBtn');
  const langBtnText = document.createElement('span');
  langBtn.append(langBtnText);
  const langList = document.createElement('ul');
  langList.className = 'auth-lang-list';
  langList.setAttribute('role', 'listbox');
  langList.setAttribute('aria-labelledby', 'authWelcomeLangLabel');
  langList.hidden = true;
  const langOptions = WELCOME_LANGUAGES.map((l) => {
    const li = document.createElement('li');
    li.className = 'auth-lang-option';
    li.setAttribute('role', 'option');
    li.setAttribute('aria-selected', 'false');
    li.tabIndex = -1;
    li.lang = l.code;
    li.dataset.langCode = l.code;
    li.textContent = l.name;
    li.addEventListener('click', () => pickLang(l.code));
    langList.append(li);
    return li;
  });
  langPicker.append(langBtn, langList);
  langSelect.after(langPicker);
  const syncLangPicker = (picked) => {
    langBtnText.textContent =
      WELCOME_LANGUAGES.find((l) => l.code === picked)?.name || picked;
    for (const li of langOptions) {
      li.setAttribute('aria-selected', String(li.dataset.langCode === picked));
    }
  };
  const closeLangForBack = () => closeLangList(true);
  const closeLangList = (focusBtn = false) => {
    popOverlayHistory(closeLangForBack);
    langList.hidden = true;
    langBtn.setAttribute('aria-expanded', 'false');
    if (focusBtn) langBtn.focus();
  };
  const openLangList = () => {
    const rect = langBtn.getBoundingClientRect();
    const below = window.innerHeight - rect.bottom;
    langList.classList.toggle('opens-up', below < 240 && rect.top > below);
    langList.hidden = false;
    pushOverlayHistory(closeLangForBack); // RR-E: Back closes list only
    langBtn.setAttribute('aria-expanded', 'true');
    const current = langOptions.find(
      (li) => li.getAttribute('aria-selected') === 'true') || langOptions[0];
    current?.focus();
    current?.scrollIntoView({ block: 'nearest' });
  };
  function pickLang(picked) {
    closeLangList(true);
    if (langSelect.value !== picked) {
      langSelect.value = picked;
      langSelect.dispatchEvent(new Event('change', { bubbles: true }));
    }
  }
  langBtn.addEventListener('click', () => {
    if (langList.hidden) openLangList(); else closeLangList();
  });
  langBtn.addEventListener('keydown', (e) => {
    if (['ArrowDown', 'ArrowUp'].includes(e.key)) {
      e.preventDefault(); openLangList();
    }
  });
  langList.addEventListener('keydown', (e) => {
    const i = langOptions.indexOf(document.activeElement);
    const move = (j) => {
      e.preventDefault();
      const li = langOptions[(j + langOptions.length) % langOptions.length];
      li.focus(); li.scrollIntoView({ block: 'nearest' });
    };
    if (e.key === 'ArrowDown') move(i + 1);
    else if (e.key === 'ArrowUp') move(i - 1);
    else if (e.key === 'Home') move(0);
    else if (e.key === 'End') move(langOptions.length - 1);
    else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (i >= 0) pickLang(langOptions[i].dataset.langCode);
    } else if (e.key === 'Escape') { e.preventDefault(); closeLangList(true); }
    else if (e.key === 'Tab') closeLangList();
    else if (e.key.length === 1) {
      const hit = langOptions.findIndex((li, j) => j > i
        && li.textContent.toLowerCase().startsWith(e.key.toLowerCase()));
      if (hit >= 0) move(hit);
    }
  });
  document.addEventListener('click', (e) => {
    if (!langList.hidden && !langPicker.contains(e.target)) closeLangList();
  });
  root.querySelector('#authWelcomeLangLabel')
    ?.addEventListener('click', (e) => { e.preventDefault(); langBtn.focus(); });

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
      // English needs no second greeting: "Namaste · Hello" said the
      // same thing twice. Other languages keep their own beside it.
      if (code !== 'en' && own !== 'नमस्ते' && own !== 'नमस्ते'.normalize()) {
        const side = document.createElement('span');
        side.className = 'auth-welcome-own';
        side.lang = code;
        side.textContent = own;
        greetingEl.append(side);
      }
    }
    if (taglineEl) taglineEl.textContent = t('welcome_tagline');
    if (captionEl) captionEl.textContent = t(WELCOME_ART[storedWelcomeArt()] ? WELCOME_ART_CAPTION_KEY : 'welcome_motif_caption');
    // P51B108-C: shloka off (or returning) left an empty 7.5rem
    // reserved block under the artwork — hide it, do not reserve it.
    if (shlokaEl) {
      shlokaEl.classList.toggle('hidden', returning || !welcomeShlokaOn());
    }
    if (shlokaEl && !returning && welcomeShlokaOn()) {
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
    syncLangPicker(code);
    const beginBtn = root.querySelector('#authBegin');
    if (beginBtn) beginBtn.textContent = t('welcome_begin');
    const hint = root.querySelector('#authWelcomeHint');
    if (hint) hint.textContent = t('welcome_tap_hint');
    const backBtn = root.querySelector('#authBackToWelcome');
    if (backBtn) backBtn.textContent = `← ${t('welcome_back')}`;
  }

  let code = applyWelcomeLang(storedWelcomeLang());
  langSelect.value = code;
  render(code);
  // P51B97-C: a non-English pack loads on demand, so the first
  // render above (and auth.js painting its title on the event
  // below) still reads English. When the pack lands, repaint the
  // welcome words and tell auth.js again — otherwise picking
  // Hindi on the pure-welcome screen changed nothing visible
  // until a reload. A stale arrival never repaints over a newer
  // choice.
  const repaintWhenPackArrives = (picked) => {
    void ensureLang(picked).then((ok) => {
      if (!ok || code !== picked) return;
      render(code);
      root.dispatchEvent(new CustomEvent('sangam:welcome-lang', {
        bubbles: true, detail: { lang: code },
      }));
    });
  };
  repaintWhenPackArrives(code);

  langSelect.addEventListener('change', () => {
    code = applyWelcomeLang(langSelect.value);
    render(code);
    root.dispatchEvent(new CustomEvent('sangam:welcome-lang', {
      bubbles: true, detail: { lang: code },
    }));
    repaintWhenPackArrives(code);
  });

  // --- P9-FLOW: welcome -> click -> sign-in, and back. ---
  const welcomeStage = root.querySelector('#authWelcomeStage');
  const signinStage = root.querySelector('#authSigninStage');
  const beginBtn = root.querySelector('#authBegin');
  const backRow = root.querySelector('#authBackRow');
  const backBtn = root.querySelector('#authBackToWelcome');
  const overlay = root.closest('#authOverlay');
  let stage = 'auth';
  // RJ
  let lastAuthField = null;
  signinStage?.addEventListener('focusin', (e) => {
    if (e.target.matches?.('input')) lastAuthField = e.target;
  });

  function setStage(next, { focus = true } = {}) {
    stage = next;
    root.dataset.stage = next;
    const welcome = next === 'welcome';
    if (welcome) {
      // P51B97-C: going back to the pure welcome ends the failed
      // attempt — its error must not greet the person again when
      // they press Begin, before they have tried anything new.
      const errorEl = root.querySelector('#authError');
      if (errorEl) {
        errorEl.textContent = '';
        errorEl.classList.add('hidden');
      }
      for (const field of signinStage?.querySelectorAll('[aria-invalid]') || []) {
        field.removeAttribute('aria-invalid');
        const rest = (field.getAttribute('aria-describedby') || '')
          .split(/\s+/).filter((id) => id && id !== 'authError');
        if (rest.length) field.setAttribute('aria-describedby', rest.join(' '));
        else field.removeAttribute('aria-describedby');
      }
    }
    welcomeStage?.classList.toggle('hidden', !welcome);
    signinStage?.classList.toggle('hidden', welcome);
    // Empty chalk scene behind the pure-welcome step only; the plain
    // (greeting-off) sign-in never fetches it.
    overlay?.classList.toggle('auth-overlay--welcome-scene', welcome && greetingOn);
    overlay?.setAttribute('aria-labelledby', welcome ? 'authWelcomeGreeting' : 'authTitle');
    if (backRow) backRow.classList.toggle('hidden', !greetingOn);
    // Hidden required fields must not block validation or tab order.
    for (const el of signinStage?.querySelectorAll('input, button, a[href]') || []) {
      if ('disabled' in el) el.disabled = welcome;
    }
    const shown = welcome ? welcomeStage : signinStage;
    if (shown && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
        && !document.body.hasAttribute('data-reduce-motion')) {
      shown.classList.remove('auth-stage--enter');
      void shown.offsetWidth; // restart the gentle fade/rise
      shown.classList.add('auth-stage--enter');
    }
    if (focus) {
      const userField = root.querySelector('#authUsername');
      const target = welcome ? beginBtn
        : (lastAuthField && !lastAuthField.disabled ? lastAuthField
          : userField?.value ? root.querySelector('#authPassword')
          : userField);
      // P51B108-C: on a short screen Begin sits below the fold;
      // preventScroll left the focused primary action invisible.
      // Keep the artwork-first calm only when Begin is on screen.
      const r = welcome ? target?.getBoundingClientRect() : null;
      const beginOffscreen = r && r.height > 0
        && (r.bottom > window.innerHeight || r.top < 0);
      target?.focus({ preventScroll: welcome && !beginOffscreen });
      if (!welcome && target === lastAuthField && target?.value) {
        try { target.setSelectionRange(target.value.length, target.value.length); } catch { /* ok */ }
      }
    }
  }
  // RL-E: phone Back from sign-in returns to the welcome step
  // (the on-screen "Back to welcome" twin), never leaves Sangam.
  const back = () => {
    popOverlayHistory(back);
    if (overlay?.classList.contains('hidden')) return;
    if (stage === 'auth' && greetingOn) setStage('welcome');
  };
  window.addEventListener('sangam:auth-hidden',
    () => popOverlayHistory(back));
  const advance = () => {
    if (stage !== 'welcome') return;
    setStage('auth');
    pushOverlayHistory(back);
  };

  beginBtn?.addEventListener('click', advance);
  backBtn?.addEventListener('click', back);
  // Tap anywhere continues — the hint says "anywhere", so the empty
  // chalk scene outside the card counts too (P51B124-C: a corner
  // click did nothing and dropped focus to <body>). The language
  // picker (and its label) stays a picker, never a trap door.
  overlay?.addEventListener('click', (e) => {
    if (stage !== 'welcome') return;
    if (e.target.closest('select, label, button, a, input, .auth-lang-picker')) return;
    advance();
  });
  // Enter continues from anywhere on the welcome step except while
  // choosing a language (the select keeps its own Enter behaviour).
  // On document, not the form: focus can sit on <body> (P51B124-C),
  // where a form listener never hears the key the hint promises.
  document.addEventListener('keydown', (e) => {
    if (stage !== 'welcome' || e.key !== 'Enter') return;
    if (!overlay || overlay.classList.contains('hidden')) return;
    if (e.target.closest?.('select, button, a, input, textarea, .auth-lang-picker')) return;
    e.preventDefault();
    advance();
  });

  // First screen: pure welcome, unless greeting is off (plain sign-in
  // directly) or auth.js must surface a message on the form at once
  // (e.g. a revoked paired device) — never trap, never hide a warning.
  if (greetingOn && !startAtSignin) {
    setStage('welcome');
  } else {
    setStage('auth', { focus: window.innerWidth > 720 });
  }

  return {
    getLangCode: () => code,
    render: () => render(code),
    advance,
    back,
    showSignin: () => setStage('auth'),
    // auth.js unhides the card after init; focus/animation only take
    // once it is actually on screen.
    present: () => setStage(stage, { focus: stage === 'welcome' || window.innerWidth > 720 }),
    stage: () => stage,
  };
}

/** Mirror the Appearance setting to this device so the pre-sign-in
 *  screen (which runs before settings load) honours it. */
document.addEventListener('sangam:settings-changed', (e) => {
  if (e.detail?.key === 'welcomeArt') {
    try { localStorage.setItem(WELCOME_ART_KEY, e.detail.value); } catch { /* ok */ }
  }
  if (e.detail?.key === 'welcomeShloka') {
    try {
      localStorage.setItem(WELCOME_SHLOKA_KEY, e.detail.value ? 'on' : 'off');
    } catch { /* ok */ }
  }
  if (e.detail?.key === 'welcomeGreeting') {
    try {
      localStorage.setItem(WELCOME_GREETING_KEY, e.detail.value ? 'on' : 'off');
    } catch { /* ok */ }
  }
});
