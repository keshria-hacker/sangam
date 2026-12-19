/** Full language registry — lazy (Settings picker only).
 * FIX43-D: split out of ./i18n.js; first load keeps only the
 * compact script/dir/locale table boot actually needs. The
 * welcome screen keeps its own compact language table.
 * Manipuri core strings use Bengali script (long used for
 * Manipuri alongside Meetei Mayek, shown as its native name);
 * Sindhi and Kashmiri use Arabic script and therefore
 * right-to-left layout. */
export const LANGUAGES = [
  { code: 'en', native: 'English', english: 'English', script: 'latin', dir: 'ltr', locale: 'en-IN', scheduled: false },
  { code: 'hi', native: 'हिन्दी', english: 'Hindi', script: 'devanagari', dir: 'ltr', locale: 'hi-IN', scheduled: true },
  { code: 'bn', native: 'বাংলা', english: 'Bengali (Bangla)', script: 'bengali', dir: 'ltr', locale: 'bn-IN', scheduled: true },
  { code: 'ta', native: 'தமிழ்', english: 'Tamil', script: 'tamil', dir: 'ltr', locale: 'ta-IN', scheduled: true },
  { code: 'te', native: 'తెలుగు', english: 'Telugu', script: 'telugu', dir: 'ltr', locale: 'te-IN', scheduled: true },
  { code: 'mr', native: 'मराठी', english: 'Marathi', script: 'devanagari', dir: 'ltr', locale: 'mr-IN', scheduled: true },
  { code: 'gu', native: 'ગુજરાતી', english: 'Gujarati', script: 'gujarati', dir: 'ltr', locale: 'gu-IN', scheduled: true },
  { code: 'kn', native: 'ಕನ್ನಡ', english: 'Kannada', script: 'kannada', dir: 'ltr', locale: 'kn-IN', scheduled: true },
  { code: 'ml', native: 'മലയാളം', english: 'Malayalam', script: 'malayalam', dir: 'ltr', locale: 'ml-IN', scheduled: true },
  { code: 'pa', native: 'ਪੰਜਾਬੀ', english: 'Punjabi', script: 'gurmukhi', dir: 'ltr', locale: 'pa-IN', scheduled: true },
  { code: 'or', native: 'ଓଡ଼ିଆ', english: 'Odia', script: 'odia', dir: 'ltr', locale: 'or-IN', scheduled: true },
  { code: 'as', native: 'অসমীয়া', english: 'Assamese', script: 'bengali', dir: 'ltr', locale: 'as-IN', scheduled: true },
  { code: 'ur', native: 'اردو', english: 'Urdu', script: 'nastaliq', dir: 'rtl', locale: 'ur-IN', scheduled: true },
  { code: 'sa', native: 'संस्कृतम्', english: 'Sanskrit', script: 'devanagari', dir: 'ltr', locale: 'sa-IN', scheduled: true },
  { code: 'ne', native: 'नेपाली', english: 'Nepali', script: 'devanagari', dir: 'ltr', locale: 'ne-IN', scheduled: true },
  { code: 'sd', native: 'سنڌي', english: 'Sindhi', script: 'arabic', dir: 'rtl', locale: 'sd-IN', scheduled: true },
  { code: 'kok', native: 'कोंकणी', english: 'Konkani', script: 'devanagari', dir: 'ltr', locale: 'kok-IN', scheduled: true },
  { code: 'mai', native: 'मैथिली', english: 'Maithili', script: 'devanagari', dir: 'ltr', locale: 'mai-IN', scheduled: true },
  { code: 'doi', native: 'डोगरी', english: 'Dogri', script: 'devanagari', dir: 'ltr', locale: 'doi-IN', scheduled: true },
  { code: 'sat', native: 'ᱥᱟᱱᱛᱟᱲᱤ', english: 'Santali', script: 'olchiki', dir: 'ltr', locale: 'sat-IN', scheduled: true },
  { code: 'ks', native: 'کٔشیر', english: 'Kashmiri', script: 'arabic', dir: 'rtl', locale: 'ks-IN', scheduled: true },
  { code: 'mni', native: 'ꯃꯩꯇꯩꯂꯣꯟ', english: 'Manipuri (Meitei)', script: 'bengali', dir: 'ltr', locale: 'mni-IN', scheduled: true },
  { code: 'brx', native: 'बड़ो', english: 'Bodo', script: 'devanagari', dir: 'ltr', locale: 'brx-IN', scheduled: true },
  { code: 'ar', native: 'العربية', english: 'Arabic', script: 'arabic', dir: 'rtl', locale: 'ar-SA', scheduled: false },
  { code: 'es', native: 'Español', english: 'Spanish', script: 'latin', dir: 'ltr', locale: 'es-ES', scheduled: false },
];
