/**
 * Sangam string catalogue, eager part (P9-I18N; P51-PERF-MOBILE
 * lazy split). English is the source catalogue and the universal
 * fallback, so it stays in the first-load graph; every other pack
 * (hi/bn/ta/te/mr/gu/kn/ml/pa/or/as/ur full; sa/ne/sd/kok/mai/doi/
 * sat/ks/mni/brx core; ar/es legacy core) lives in
 * ./i18n_packs/<code>.js and loads on demand when that language is
 * chosen — first load no longer ships 24 packs nobody picked.
 * PACK_META carries each pack's translated-key count and greeting
 * so coverage and the language picker stay honest without loading
 * every pack; regenerate with scripts/generate_i18n_meta.mjs after
 * editing any pack (its --check pins this file to the packs).
 */
export const EN = {
  "new_chat": "New chat",
  "settings": "Settings",
  "send": "Send message",
  "stop": "Stop generating",
  "close": "Close",
  "cancel": "Cancel",
  "delete": "Delete",
  "save": "Save",
  "search": "Search",
  "home": "Home",
  "chat": "Chat",
  "agents": "Agents",
  "knowledge": "Knowledge",
  "create": "Create",
  "code": "Code",
  "learn": "Learn",
  "library": "Library",
  "insights": "Insights",
  "message_sangam": "Message Sangam…",
  "skip_to_conversation": "Skip to conversation",
  "toggle_theme": "Toggle theme",
  "command_palette": "Command palette",
  "collapse_sidebar": "Collapse sidebar",
  "expand_sidebar": "Expand sidebar",
  "work": "Work",
  "overview": "Overview",
  "calendar": "Calendar",
  "email": "Email",
  "workflows": "Workflows",
  "reminders": "Reminders",
  "money": "Money",
  "shopping": "Shopping",
  "places": "Places",
  "health": "Health",
  "add": "Add",
  "edit": "Edit",
  "done": "Done",
  "today": "Today",
  "overdue": "Overdue",
  "export": "Export",
  "import": "Import",
  "publish": "Publish",
  "share": "Share",
  "revoke": "Revoke",
  "history": "History",
  "run": "Run",
  "search_chats": "Search chats…",
  "account": "Account",
  "notifications": "Notifications",
  "greeting": "Hello",
  "welcome_title": "Where should we start?",
  "welcome_sub": "Ask anything. You can switch models in the middle of a chat — Sangam remembers the conversation.",
  "welcome_art_caption": "Sri Krishna teaching the Bhagavad Gita",
  "welcome_motif_caption": "A diya for new beginnings",
  "welcome_tagline": "Sangam means a confluence — many languages, many models, one place.",
  "welcome_language": "Language",
  "welcome_create_account": "Create your Sangam account",
  "welcome_sign_in": "Sign in to Sangam",
  "welcome_create": "Create account",
  "welcome_signin_btn": "Sign in",
  "welcome_begin": "Begin",
  "welcome_back": "Back to welcome",
  "welcome_tap_hint": "Click or tap anywhere, or press Enter, to continue",
  "sign_in": "Sign in",
  "sign_out": "Sign out",
  "create_account": "Create account",
  "username": "Username",
  "password": "Password",
  "confirm_password": "Confirm password",
  "forgot_password": "Forgot password?",
  "private_workspace": "Your private AI workspace",
  "sign_in_desc": "Sign in with your account on this device to pick up your chats.",
  "session_on_device": "Your session stays on this device.",
  "reset_password": "Reset password",
  "connecting": "Connecting to Sangam…",
  "language": "Language",
  "choose_language": "Choose your language",
  "language_hint": "Sangam speaks your language. Anything not translated yet stays in English — we show exactly how much is ready.",
  "search_languages": "Search languages…",
  "reply_language": "Reply language",
  "reply_auto": "Automatic (match me)",
  "reply_follow": "Follow my interface language",
  "fully_translated": "Fully translated",
  "partly_translated": "{percent}% translated — the rest stays in English for now",
  "back": "Back",
  "retry": "Retry",
  "loading": "Loading…",
  "yes": "Yes",
  "no": "No",
  "confirm": "Confirm",
  "copy": "Copy",
  "copied": "Copied",
  "rename": "Rename",
  "archive": "Archive",
  "refresh": "Refresh",
  "open_settings": "Open Settings",
  "open_menu": "Open menu",
  "close_menu": "Close menu",
  "filters": "Filters",
  "chat_history": "Chat history",
  "personal_workspace": "Personal workspace",
  "local_account": "Local account",
  "usage": "Usage",
  "keyboard_shortcuts": "Keyboard shortcuts",
  "privacy_data": "Privacy & data",
  "tools": "Tools",
  "tune": "Tune",
  "background": "Background",
  "temporary": "Temporary",
  "activity": "Activity",
  "attach_files": "Attach files",
  "knowledge_sources": "Knowledge sources",
  "dictate": "Dictate message",
  "generate_image": "Generate image",
  "choose_model": "Choose a model",
  "search_models": "Search models or providers…",
  "my_sources_only": "My sources only",
  "suggestion_model": "Help me choose the right AI model",
  "suggestion_code": "Help me write some code",
  "suggestion_summarize": "Summarize a document for me",
  "suggestion_explain": "Explain a tricky topic simply",
  "link_provider": "Connect a model to chat",
  "link_provider_hint": "Connect a model in Settings with its key (API key), or start Ollama for a free model on this computer. Notes, documents and automations already work without AI — and a draft you type below is saved.",
  "offline_banner": "You are offline — Sangam cannot reach its server right now.",
  "scroll_latest": "Scroll to latest",
  "find_in_chat": "Find in chat",
  "chat_instructions": "Chat instructions",
  "branches": "Branches",
  "compare_conversations": "Compare conversations",
  "temporary_banner": "Temporary chat — nothing in this conversation is saved.",
  "error_dropped": "The connection dropped.",
  "error_not_sent": "Your message wasn't sent. Check the connection or try again.",
  "show_details": "Show details",
  "commands": "Commands",
  "open_new_tab": "Open a new tab",
  "saved": "Saved",
  "something_wrong": "Something went wrong. Please try again.",
  "cat_general": "General",
  "cat_appearance": "Appearance",
  "cat_chat": "Chat & Composer",
  "cat_writing": "Writing",
  "cat_models": "Providers & routing",
  "cat_usage": "Usage",
  "cat_agents": "Agents & Safety",
  "cat_knowledge": "Knowledge & Memory",
  "cat_research": "Research & Web",
  "cat_voice_output": "Voice & Output",
  "cat_privacy": "Privacy & Data",
  "cat_devices": "Devices",
  "chats_count.one": "{count} chat",
  "chats_count.other": "{count} chats",
};

export const CATALOGUE_KEYS = ["new_chat","settings","send","stop","close","cancel","delete","save","search","home","chat","agents","knowledge","create","code","learn","library","insights","message_sangam","skip_to_conversation","toggle_theme","command_palette","collapse_sidebar","expand_sidebar","work","overview","calendar","email","workflows","reminders","money","shopping","places","health","add","edit","done","today","overdue","export","import","publish","share","revoke","history","run","search_chats","account","notifications","greeting","welcome_title","welcome_sub","welcome_art_caption","welcome_motif_caption","welcome_tagline","welcome_language","welcome_create_account","welcome_sign_in","welcome_create","welcome_signin_btn","welcome_begin","welcome_back","welcome_tap_hint","sign_in","sign_out","create_account","username","password","confirm_password","forgot_password","private_workspace","sign_in_desc","session_on_device","reset_password","connecting","language","choose_language","language_hint","search_languages","reply_language","reply_auto","reply_follow","fully_translated","partly_translated","back","retry","loading","yes","no","confirm","copy","copied","rename","archive","refresh","open_settings","open_menu","close_menu","filters","chat_history","personal_workspace","local_account","usage","keyboard_shortcuts","privacy_data","tools","tune","background","temporary","activity","attach_files","knowledge_sources","dictate","generate_image","choose_model","search_models","my_sources_only","suggestion_model","suggestion_code","suggestion_summarize","suggestion_explain","link_provider","link_provider_hint","offline_banner","scroll_latest","find_in_chat","chat_instructions","branches","compare_conversations","temporary_banner","error_dropped","error_not_sent","show_details","commands","open_new_tab","saved","something_wrong","cat_general","cat_appearance","cat_chat","cat_writing","cat_models","cat_usage","cat_agents","cat_knowledge","cat_research","cat_voice_output","cat_privacy","cat_devices","chats_count.one","chats_count.other"];

export const PACK_META = {
  "en": {
    "translated": 151,
    "greeting": "Hello"
  },
  "hi": {
    "translated": 151,
    "greeting": "नमस्ते"
  },
  "bn": {
    "translated": 151,
    "greeting": "নমস্কার"
  },
  "ta": {
    "translated": 151,
    "greeting": "வணக்கம்"
  },
  "te": {
    "translated": 151,
    "greeting": "నమస్కారం"
  },
  "mr": {
    "translated": 151,
    "greeting": "नमस्कार"
  },
  "gu": {
    "translated": 151,
    "greeting": "નમસ્તે"
  },
  "kn": {
    "translated": 151,
    "greeting": "ನಮಸ್ಕಾರ"
  },
  "ml": {
    "translated": 151,
    "greeting": "നമസ്കാരം"
  },
  "pa": {
    "translated": 151,
    "greeting": "ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ"
  },
  "or": {
    "translated": 151,
    "greeting": "ନମସ୍କାର"
  },
  "as": {
    "translated": 151,
    "greeting": "নমস্কাৰ"
  },
  "ur": {
    "translated": 151,
    "greeting": "آداب"
  },
  "sa": {
    "translated": 38,
    "greeting": "नमस्ते"
  },
  "ne": {
    "translated": 38,
    "greeting": "नमस्ते"
  },
  "sd": {
    "translated": 38,
    "greeting": "سلام"
  },
  "kok": {
    "translated": 38,
    "greeting": "नमस्कार"
  },
  "mai": {
    "translated": 38,
    "greeting": "प्रणाम"
  },
  "doi": {
    "translated": 38,
    "greeting": "नमस्ते"
  },
  "sat": {
    "translated": 38,
    "greeting": "ᱡᱚᱦᱟᱨ"
  },
  "ks": {
    "translated": 38,
    "greeting": "آداب"
  },
  "mni": {
    "translated": 38,
    "greeting": "খুরুমজরি"
  },
  "brx": {
    "translated": 38,
    "greeting": "खुलुमबाय"
  },
  "ar": {
    "translated": 54,
    "greeting": "مرحباً"
  },
  "es": {
    "translated": 54,
    "greeting": "Hola"
  }
};
