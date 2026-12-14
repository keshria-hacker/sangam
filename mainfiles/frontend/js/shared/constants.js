/**
 * Shared constants and configuration.
 * Centralized to avoid duplication across modules.
 */

// Provider color mapping for UI indicators
export const PROVIDER_COLORS = {
  anthropic: '#D97757',
  openai: '#10A37F',
  nvidia: '#76B900',
  together: '#7C5CFC',
  groq: '#F55036',
  openrouter: '#6C6BF5',
  deepseek: '#4C6FFF',
  mistral: '#FF7000',
  gemini: '#4285F4',
  ollama: '#9A9A9A',
  gateway: '#22C55E',
};

// File extension to icon/color mapping
export const FILE_ICON_MAP = {
  pdf:  { icon: 'fa-file-pdf',     color: '#F26D6D' },
  docx: { icon: 'fa-file-word',    color: '#2F80ED' },
  doc:  { icon: 'fa-file-word',    color: '#2F80ED' },
  txt:  { icon: 'fa-file-lines',   color: '#9AA1AC' },
  md:   { icon: 'fa-file-lines',   color: '#9AA1AC' },
  csv:  { icon: 'fa-file-csv',     color: '#4ADE80' },
  xlsx: { icon: 'fa-file-excel',   color: '#4ADE80' },
  pptx: { icon: 'fa-file-powerpoint', color: '#F5A623' },
  odt:  { icon: 'fa-file-word',    color: '#2F80ED' },
  ods:  { icon: 'fa-file-excel',   color: '#4ADE80' },
  odp:  { icon: 'fa-file-powerpoint', color: '#F5A623' },
  json: { icon: 'fa-file-code',    color: '#F5A623' },
  html: { icon: 'fa-file-code',    color: '#F55036' },
  xml:  { icon: 'fa-file-code',    color: '#F55036' },
  py:   { icon: 'fa-file-code',    color: '#4C6FFF' },
  java: { icon: 'fa-file-code',    color: '#D97757' },
  js:   { icon: 'fa-file-code',    color: '#F5A623' },
  c:    { icon: 'fa-file-code',    color: '#6C6BF5' },
  cpp:  { icon: 'fa-file-code',    color: '#6C6BF5' },
  cs:   { icon: 'fa-file-code',    color: '#7C5CFC' },
  go:   { icon: 'fa-file-code',    color: '#00B8A9' },
  rs:   { icon: 'fa-file-code',    color: '#F55036' },
  php:  { icon: 'fa-file-code',    color: '#7C5CFC' },
  sql:  { icon: 'fa-file-code',    color: '#4285F4' },
  r:    { icon: 'fa-file-code',    color: '#2F80ED' },
};

export const SUPPORTED_FILE_EXTENSIONS = Object.keys(FILE_ICON_MAP);

// Code highlighting themes — vendored (stabilisation batch 8), same versions
// the app used from CDN: github-dark/github at 11.11.0, atom-one-dark/nord
// at 11.9.0. No 'dracula' entry: highlight.js ships no top-level
// dracula.min.css at either version (only base16/dracula), so that URL
// 404'd on both CDNs and the theme never worked; it is removed, not vendored.
// The settings UI only offers auto/github/github-dark in any case.
export const CODE_THEME_URLS = {
  'github-dark': 'js/vendor/highlight/github-dark.min.css',
  'atom-one-dark': 'js/vendor/highlight/atom-one-dark.min.css',
  'nord': 'js/vendor/highlight/nord.min.css',
  'github': 'js/vendor/highlight/github.min.css',
};

// Toast types
export const TOAST_TYPES = {
  SUCCESS: 'success',
  ERROR: 'error',
  INFO: 'info',
  WARNING: 'warning',
};

// Toast icons
export const TOAST_ICONS = {
  success: 'fa-circle-check',
  error: 'fa-circle-exclamation',
  info: 'fa-circle-info',
  warning: 'fa-triangle-exclamation',
};

// Phase 8 B3: legacy DEFAULT_SETTINGS removed — defaults now come from
// shared/settings_schema.js via the typed settings store.

// Chat date bucketing
export const CHAT_BUCKETS = ['Today', 'Yesterday', 'Previous 7 days', 'Previous 30 days', 'Older'];

// Non-chat model markers (for filtering provider model lists)
export const NON_CHAT_MARKERS = [
  'whisper', 'dall-e', 'dall_e', 'tts', 'embedding', 'embed',
  'moderation', 'rerank', 'reranker',
];

// Storage keys
export const STORAGE_KEYS = {
  API_BASE: 'sangam-api-base',
  ACCESS_TOKEN: 'sangam-access-token',
  // Phase 8 B3: SETTINGS ('sangam-settings') removed — /user/settings is the source of truth.
};

// Auth settings
