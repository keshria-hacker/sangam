/**
 * Live run-event stream client — Phase F P3-76 (D-P3-76-4).
 *
 * One shared WebSocket to /runs/events/ws; subscribers get pushed
 * run/approval events so the Runs UI and approval strip refresh on
 * push instead of relying on their 5s polls (polls stay as fallback
 * when the socket is down). Auth: first message carries the session
 * token (browser WebSockets cannot set Authorization headers, and a
 * token in the URL would leak into logs). Reconnects with backoff.
 */
import { getApiBaseUrl } from './http.js';
import { STORAGE_KEYS } from './constants.js';

console.log('[Module] shared/live_events.js loaded');

const listeners = new Set();
let socket = null;
let reconnectMs = 1000;
let started = false;

function wsUrl() {
  const base = getApiBaseUrl().replace(/^http/, 'ws');
  return `${base}/runs/events/ws`;
}

function connect() {
  try {
    socket = new WebSocket(wsUrl());
  } catch {
    scheduleReconnect();
    return;
  }
  socket.addEventListener('open', () => {
    reconnectMs = 1000;
    const token = localStorage.getItem(STORAGE_KEYS.ACCESS_TOKEN);
    if (token) socket.send(JSON.stringify({ type: 'auth', token }));
  });
  socket.addEventListener('message', (event) => {
    let data = null;
    try { data = JSON.parse(event.data); } catch { return; }
    for (const listener of [...listeners]) {
      try { listener(data); } catch { /* one listener never breaks others */ }
    }
  });
  socket.addEventListener('close', scheduleReconnect);
  socket.addEventListener('error', () => { try { socket.close(); } catch { /* noop */ } });
}

function scheduleReconnect() {
  socket = null;
  if (!started) return;
  const delay = reconnectMs;
  reconnectMs = Math.min(reconnectMs * 2, 30000);
  window.setTimeout(() => { if (started && !socket) connect(); }, delay);
}

/** Subscribe to live events; returns an unsubscribe function. */
export function onLiveEvent(listener) {
  listeners.add(listener);
  if (!started) {
    started = true;
    connect();
  }
  return () => listeners.delete(listener);
}
