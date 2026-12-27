/**
 * Centralized HTTP client for API communication.
 * Handles auth headers, CSRF tokens, and error normalization.
 */

import { STORAGE_KEYS } from './constants.js';


// Store ref to API base for quick access
let _apiBase = null;

/**
 * Get the current API base URL from localStorage or default.
 */
export function getApiBaseUrl() {
  if (_apiBase) return _apiBase;
  const override = localStorage.getItem(STORAGE_KEYS.API_BASE);
  if (override) { _apiBase = override; return _apiBase; }
  // P7-2b D1: when the backend serves the frontend same-origin
  // (phone on LAN, or desktop via :8001), the API is same-origin —
  // no CORS, and 127.0.0.1 would point at the phone itself.
  const { hostname, port } = window.location;
  const loopback = hostname === 'localhost' || hostname === '127.0.0.1' || hostname === '::1';
  // :5500 is the standalone frontend server; any other port means
  // the backend itself served this page (8001, TLS, custom ports).
  _apiBase = (port !== '5500' || !loopback) ? '/api' : 'http://127.0.0.1:8001/api';
  return _apiBase;
}


// FIX9-SEC
export function apiIsCrossOrigin() {
  try { return new URL(getApiBaseUrl(), location.href).origin !== location.origin; } catch { return false; }
}
function getAuthToken() {
  if (!apiIsCrossOrigin()) return null;
  return localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
}

/**
 * Build auth headers including Bearer token and CSRF token.
 */
export function buildAuthHeaders() {
  const headers = {};
  const token = getAuthToken();
  if (token) {
    headers.Authorization = `Bearer ${token}`;
  }
  // CSRF token from cookie (for cookie-based sessions)
  const csrf = document.cookie
    .split('; ')
    .find((row) => row.startsWith('sangam_csrf='))
    ?.split('=')[1];
  if (csrf) {
    headers['X-CSRF-Token'] = csrf;
  }
  // Request ID for distributed tracing
  headers['X-Request-ID'] = generateRequestId();
  return headers;
}

/**
 * Generate a short request ID for tracing.
 * Uses a simple random hex string.
 */
function generateRequestId() {
  return Math.random().toString(16).slice(2, 14); // 12 chars
}

/**
 * Custom error class for API errors with status and detail.
 */
export class ApiError extends Error {
  constructor(message, status, detail = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

// Generic server wording / raw 5xx detail must not reach
// beginners verbatim (streaming path too). Authored 4xx detail
// wins; raw stays on error.detail. A 422 fallback states only
// the rule, never the field name (jargon / echoed keys).
function plainFieldMessage(errors) {
  const msg = Array.isArray(errors) ? errors[0]?.msg : null;
  if (typeof msg !== 'string') return null;
  const tooLong = msg.match(/at most (\d+) characters/);
  if (tooLong) return `That is too long — use at most ${tooLong[1]} characters.`;
  const tooShort = msg.match(/at least (\d+) characters?/);
  if (tooShort) {
    return `That is too short — use at least ${tooShort[1]} character${tooShort[1] === '1' ? '' : 's'}.`;
  }
  if (/field required/i.test(msg)) {
    return 'Something needed is missing. Fill it in and try again.';
  }
  if (/valid (integer|number)/i.test(msg)) return 'That must be a number.';
  return null;
}

export function plainApiMessage(status, detail, statusText, errors, envelopeMessage) {
  const GENERIC = {
    400: 'That request could not be understood. Check it and try again.',
    401: 'Your sign-in has ended. Sign in again, then retry — your message is kept.',
    403: 'You do not have permission to do that.',
    404: 'That could not be found. It may have been deleted.',
    409: 'That changed while you were working. Reload and try again.',
    413: 'That is too large to send.',
    422: 'That could not be accepted. Check what you entered and try again.',
    429: 'Too many requests just now. Wait a moment and try again.',
    500: 'Something went wrong in Sangam. Try again.',
    502: 'Sangam could not reach a service it needs. Try again.',
    503: 'Sangam is not ready for that yet. Try again in a moment.',
  };
  const raw = typeof detail?.message === 'string' ? detail.message : detail;
  // H5: an authored plain-sentence 502/503 detail is the fix the
  // person needs; "try again" alone sent them retrying forever.
  // Raw exception text still never shows.
  if ((status === 502 || status === 503) && typeof raw === 'string'
      && raw.length >= 20 && raw.length <= 320 && /^[A-Z]/.test(raw)
      && raw.trimEnd().endsWith('.')
      && !/[_/\\{}<>=]|:\/\/|traceback|exception|errno|\.py\b|sql/i.test(raw)) {
    return raw;
  }
  // RV-B: a bare machine code (device_revoked, auth_invalid, …)
  // is the pinned detail the UI branches on, never words for the
  // person — the envelope's plain sentence wins when present,
  // else the plain status sentence below.
  if (typeof raw === 'string'
      && /^[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)+$/.test(raw.trim())) {
    return (typeof envelopeMessage === 'string'
      && envelopeMessage.trim() && envelopeMessage.trim() !== raw.trim()
      && !/^[A-Za-z][A-Za-z0-9]*(_[A-Za-z0-9]+)+$/.test(envelopeMessage.trim()))
      ? envelopeMessage.trim()
      : (GENERIC[status] || 'Something went wrong in Sangam. Try again.');
  }
  const generic = status >= 500
    || typeof raw !== 'string' || !raw.trim()
    || ['Request validation failed', 'Internal Server Error',
      'Internal server error', 'Not found', 'Not Found',
      'Method Not Allowed', statusText].includes(raw.trim());
  if (!generic) return raw;
  return (status === 422 && plainFieldMessage(errors))
    || GENERIC[status] || 'Something went wrong in Sangam. Try again.';
}

/**
 * Check if response is OK, otherwise throw ApiError with details.
 */
async function handleResponse(response, authorization, signal) {
  // P40-PERF: 304 is the conditional-poll answer (unchanged), not an
  // error — callers that sent X-Sangam-If-None-Match handle it.
  if (response.status === 304) return response;
  if (!response.ok) {
    let detail = response.statusText;
    let fieldErrors = null;
    let envelopeMessage = null;
    try {
      const body = await response.json();
      detail = body.detail || detail;
      fieldErrors = body.error?.details?.errors || null;
      envelopeMessage = body.error?.message || null;
    } catch {
      // Non-JSON error body
    }
    const activeToken = getAuthToken();
    if (response.status === 401 && !signal?.aborted && activeToken
        && authorization === `Bearer ${activeToken}`) {
      localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
    }
    const message = plainApiMessage(response.status, detail, response.statusText, fieldErrors, envelopeMessage);
    if (response.status === 401 && ['device_revoked', 'device_expired', 'lan_disabled'].includes(detail)) {
      window.dispatchEvent(new CustomEvent('sangam:device-auth', { detail }));
    }
    throw new ApiError(message, response.status, detail);
  }
  return response;
}

/**
 * Core fetch wrapper with error handling and auth headers.
 * @param {string} path - API path (e.g., '/models', '/chat/stream')
 * @param {RequestInit} options - Fetch options
 * @param {boolean} throwOnError - Throw on non-OK response (default: true)
 * @returns {Promise<Response>}
 */
export async function apiFetch(path, options = {}, throwOnError = true) {
  const url = `${getApiBaseUrl()}${path}`;
  const headers = {
    ...buildAuthHeaders(),
    ...(options.headers || {}),
  };

  try {
    const response = await fetch(url, { credentials: 'include', ...options, headers });
    if (throwOnError) {
      return handleResponse(response, headers.Authorization, options.signal);
    }
    return response;
  } catch (error) {
    if (error instanceof ApiError) throw error;
    // Network error
    throw new ApiError("Can't reach Sangam. Is it still running? Check the connection, then try again.", 0, error.message);
  }
}

/**
 * GET request helper.
 */
export async function apiGet(path, throwOnError = true) {
  return apiFetch(path, { method: 'GET' }, throwOnError);
}

/**
 * POST request helper with JSON body.
 */
export async function apiPost(path, body, throwOnError = true) {
  return apiFetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }, throwOnError);
}

/**
 * PUT request helper with JSON body.
 */
export async function apiPut(path, body, throwOnError = true) {
  return apiFetch(path, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }, throwOnError);
}

/**
 * PATCH request helper with JSON body (OPT-7: file rename).
 */
export async function apiPatch(path, body, throwOnError = true) {
  return apiFetch(path, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }, throwOnError);
}

/**
 * DELETE request helper.
 */
export async function apiDelete(path, throwOnError = true) {
  return apiFetch(path, { method: 'DELETE' }, throwOnError);
}

/**
 * POST with FormData (for file uploads).
 */
export async function apiPostForm(path, formData, throwOnError = true) {
  return apiFetch(path, {
    method: 'POST',
    body: formData,
  }, throwOnError);
}

/**
 * Stream chat completion via SSE.
 * @param {Object} body - Request body for /chat/stream
 * @param {AbortSignal} signal - Abort signal for cancellation
 * @param {string} contentType - JSON request media type
 * @returns {Promise<ReadableStream>} SSE stream
 */
export async function streamChatCompletion(body, signal, contentType = 'application/json') {
  const sentToken = getAuthToken();
  const response = await apiFetch('/chat/stream', {
    method: 'POST',
    headers: {
      'Content-Type': contentType,
      ...buildAuthHeaders(),
    },
    body: JSON.stringify(body),
    signal,
  }, false); // Don't throw on error - handle in caller

  if (!response.ok || !response.body) {
    let detail = response.statusText;
    let envelopeMessage = null;
    try {
      const err = await response.json();
      detail = err.detail || detail;
      envelopeMessage = err.error?.message || null;
    } catch {
      // ignore
    }
    // FIX46-A: the stream path bypassed handleResponse, so a 401
    // (sign-in superseded/expired) kept a dead token and never
    // raised the device-auth signal other calls raise.
    if (response.status === 401 && !signal?.aborted) {
      if (sentToken && getAuthToken() === sentToken) {
        localStorage.removeItem(STORAGE_KEYS.ACCESS_TOKEN);
      }
      if (['device_revoked', 'device_expired', 'lan_disabled'].includes(detail)) {
        window.dispatchEvent(new CustomEvent('sangam:device-auth', { detail }));
      }
    }
    throw new ApiError(
      plainApiMessage(response.status, detail, response.statusText, null, envelopeMessage),
      response.status, detail);
  }

  return response.body;
}

/**
 * Parse SSE stream into events.
 * @param {ReadableStream} stream - Response body stream
 * @returns {AsyncGenerator<{event: string, data: string}>}
 */
export async function* parseSSE(stream, { acceptFinalFrame = false } = {}) {
  const reader = stream.getReader();
  const decoder = new TextDecoder('utf-8', { fatal: false });
  let buffer = '';

  function parseFrame(frame) {
    let eventType = 'message';
    const dataLines = [];

    frame.replace(/\r\n/g, '\n').replace(/\r/g, '\n').split('\n').forEach((line) => {
      if (!line || line.startsWith(':')) return;
      if (line.startsWith('event:')) {
        eventType = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        // FIX7-CHAT: keep empty data lines — joining with a
        // conditional newline dropped a leading empty line.
        dataLines.push(line.slice(5).replace(/^ /, ''));
      }
    });

    return { event: eventType, data: dataLines.join('\n') };
  }

  let finished = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) finished = true;
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      // FIX7-CHAT: a BOM before the first frame made its event line
      // unrecognisable, so the frame fell through as a legacy
      // message and raw JSON landed in the reply.
      if (buffer.charCodeAt(0) === 0xFEFF) buffer = buffer.slice(1);
      // A CR at the end of a chunk may be the first half of CRLF.
      const trailingCR = !done && buffer.endsWith('\r');
      const complete = trailingCR ? buffer.slice(0, -1) : buffer;
      buffer = complete.replace(/\r\n/g, '\n').replace(/\r/g, '\n') + (trailingCR ? '\r' : '');

      let frameEnd;
      while ((frameEnd = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, frameEnd);
        buffer = buffer.slice(frameEnd + 2);
        const parsed = parseFrame(frame);
        if (parsed.data || parsed.event !== 'message') yield parsed;
      }
      if (done) break;
    }

    if (buffer.trim()) {
      // FIX7-CHAT: a cut-off heartbeat comment is nothing at all.
      // FIX7 seam: a final data frame missing its blank line is
      // accepted only where the caller opts in (chat, whose
      // terminal content validates itself); agent/team/code
      // streams rely on the missing terminator to detect a
      // truncated run, so the default stays strict.
      const lines = buffer.split('\n').filter((line) => line.trim());
      const commentOnly = lines.every((line) => line.startsWith(':'));
      const wellFormed = lines.every((line) => line.startsWith(':')
        || /^(event|data|id|retry):/.test(line));
      if (commentOnly) {
        // heartbeat tail: nothing to yield
      } else if (wellFormed && acceptFinalFrame) {
        const parsed = parseFrame(buffer);
        if (parsed.data || parsed.event !== 'message') yield parsed;
      } else {
        yield { event: 'error', data: 'Sangam stopped receiving that reply. Try again.' };
      }
    }
  } finally {
    // FIX4-CHAT-VOICE: an early break (chat switch, superseded
    // generation) must cancel the underlying stream — releasing the
    // lock alone left the server generating (and spending) unseen.
    if (!finished) { try { await reader.cancel(); } catch { /* already closed */ } }
    reader.releaseLock();
  }
}
