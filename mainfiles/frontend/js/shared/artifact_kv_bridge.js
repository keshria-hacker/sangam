/**
 * Artifact KV bridge (P7-11) — persistent state for HTML mini-apps.
 *
 * The artifact runs in `sandbox="allow-scripts"` (opaque origin, no
 * credentials, no same-origin access). It never talks to the API
 * itself: a small injected script exposes
 *
 *   await sangam.kv.get(key)          -> value | null
 *   await sangam.kv.set(key, value)   -> {key, bytes, ...}
 *   await sangam.kv.delete(key)       -> {deleted}
 *   await sangam.kv.list(prefix?)     -> [{key, value, bytes, ...}]
 *   await sangam.kv.clear()           -> {deleted}
 *
 * and forwards each call to the parent page via postMessage. The
 * parent binds the artifact id itself — artifact code cannot name
 * another artifact or account — validates op/key/value size, and
 * makes the authenticated API call. Inbound messages are accepted
 * only from this exact frame window carrying this render's nonce.
 * The page CSP is unchanged; the bridge needs no connect-src from
 * inside the frame.
 */
import { apiDelete, apiGet, apiPost, apiPut } from './http.js';
import { ARTIFACT_FRAME_CSP, artifactGuardScript } from './artifact_ids.js';

export { ARTIFACT_FRAME_CSP, artifactGuardScript } from './artifact_ids.js';

const KEY_RE = /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/;
const MAX_VALUE_BYTES = 16 * 1024;
const MAX_IN_FLIGHT = 20;

function bridgeScript(nonce) {
  // Runs inside the sandboxed frame. No credentials, no fetch: it
  // can only ask the parent, which decides what is allowed.
  return `<script>(function(){
  var nonce = ${JSON.stringify(nonce)};
  var seq = 0; var pending = {};
  window.addEventListener('message', function (event) {
    var d = event.data;
    if (!d || d.__sangam_kv_reply !== nonce || !(d.id in pending)) return;
    var entry = pending[d.id]; delete pending[d.id];
    clearTimeout(entry.timer);
    if (d.ok) entry.resolve(d.result);
    else entry.reject(new Error(d.error || 'Storage request failed'));
  });
  function call(op, key, value) {
    return new Promise(function (resolve, reject) {
      var id = ++seq;
      var timer = setTimeout(function () {
        delete pending[id];
        reject(new Error('Storage request timed out'));
      }, 10000);
      pending[id] = { resolve: resolve, reject: reject, timer: timer };
      window.parent.postMessage(
        { __sangam_kv: nonce, id: id, op: op, key: key, value: value }, '*');
    });
  }
  var kv = {
    get: function (key) {
      return call('get', key).then(function (r) { return r ? r.value : null; });
    },
    set: function (key, value) { return call('set', key, value); },
    delete: function (key) { return call('delete', key); },
    list: function (prefix) {
      return call('list', prefix || '').then(function (r) { return r.entries; });
    },
    clear: function () { return call('clear'); },
  };
  window.sangam = window.sangam || {};
  window.sangam.kv = kv;
  // P8-CONN-2 live data: call an MCP tool the owner bound to this
  // artifact. The parent/server enforce the binding; unbound = error.
  window.sangam.mcp = {
    call: function (server, tool, args) {
      return call('mcp-call', String(server) + '/' + String(tool), args || {});
    },
  };
  window.sangamKV = kv;
})();<\/script>`;
}

/** Insert the guard (and bridge, when nonce given) as early as
 * possible without breaking doctype. */
export function buildArtifactSrcdoc(content, nonce) {
  const script = `<meta http-equiv="Content-Security-Policy" `
    + `content="${ARTIFACT_FRAME_CSP}">` + artifactGuardScript()
    + (nonce ? bridgeScript(nonce) : '');
  const html = String(content || '');
  const head = html.match(/<head[^>]*>/i);
  if (head) {
    const at = head.index + head[0].length;
    return html.slice(0, at) + script + html.slice(at);
  }
  const body = html.match(/<body[^>]*>/i);
  if (body) {
    const at = body.index + body[0].length;
    return html.slice(0, at) + script + html.slice(at);
  }
  const doctype = html.match(/^\s*<!doctype[^>]*>/i);
  if (doctype) return doctype[0] + script + html.slice(doctype[0].length);
  return script + html;
}

export function newKVNonce() {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  return [...bytes].map((b) => b.toString(16).padStart(2, '0')).join('');
}

/**
 * Mediate KV calls from `frame` for exactly `artifactId`.
 * Returns a dispose function removing the listener.
 */
export function attachArtifactKV(frame, artifactId, nonce) {
  let inFlight = 0;
  const base = `/artifacts/${encodeURIComponent(artifactId)}/kv`;
  const onMessage = async (event) => {
    if (event.source !== frame.contentWindow) return;
    const data = event.data;
    if (!data || data.__sangam_kv !== nonce || !Number.isInteger(data.id)) return;
    const reply = (ok, payload) => {
      frame.contentWindow?.postMessage(
        { __sangam_kv_reply: nonce, id: data.id, ok, ...payload }, '*');
    };
    if (inFlight >= MAX_IN_FLIGHT) {
      reply(false, { error: 'Too many storage requests at once' });
      return;
    }
    const { op, key, value } = data;
    try {
      if (!['get', 'set', 'delete', 'list', 'clear', 'mcp-call'].includes(op)) {
        throw new Error(`Unknown storage operation: ${String(op).slice(0, 32)}`);
      }
      if (op !== 'clear' && op !== 'list' && op !== 'mcp-call' && !KEY_RE.test(key || '')) {
        throw new Error('Invalid storage key');
      }
      if (op === 'set') {
        const encoded = JSON.stringify(value ?? null);
        if (encoded === undefined || encoded.length > MAX_VALUE_BYTES) {
          throw new Error(`Value must be JSON data up to ${MAX_VALUE_BYTES} bytes`);
        }
      }
      inFlight += 1;
      try {
        let result;
        if (op === 'get') {
          try {
            result = await (await apiGet(
              `${base}/entry?key=${encodeURIComponent(key)}`)).json();
          } catch (err) {
            if (err?.status === 404) result = null;
            else throw err;
          }
        } else if (op === 'set') {
          result = await (await apiPut(
            `${base}/entry?key=${encodeURIComponent(key)}`,
            { value: value ?? null })).json();
        } else if (op === 'delete') {
          result = await (await apiDelete(
            `${base}/entry?key=${encodeURIComponent(key)}`)).json();
        } else if (op === 'list') {
          const prefix = typeof key === 'string' ? key.slice(0, 128) : '';
          result = await (await apiGet(
            `${base}${prefix ? `?prefix=${encodeURIComponent(prefix)}` : ''}`)).json();
        } else if (op === 'mcp-call') {
          const [server, ...rest] = String(key || '').split('/');
          const tool = rest.join('/');
          if (!server || !tool) throw new Error('mcp.call needs a server and tool');
          const encodedArgs = JSON.stringify(value ?? {});
          if (encodedArgs.length > MAX_VALUE_BYTES) {
            throw new Error('Tool arguments are too large');
          }
          result = await (await apiPost(
            `/artifacts/${encodeURIComponent(artifactId)}/mcp/call`,
            { server, tool, arguments: value ?? {} })).json();
        } else {
          result = await (await apiDelete(base)).json();
        }
        reply(true, { result });
      } finally {
        inFlight -= 1;
      }
    } catch (err) {
      reply(false, { error: err?.message || 'Storage request failed' });
    }
  };
  window.addEventListener('message', onMessage);
  return () => window.removeEventListener('message', onMessage);
}

export function guardArtifactFrame(frame, { onBlocked } = {}) {
  let loads = 0, done = false;
  const dispose = () => { frame.removeEventListener('load', onLoad);
    window.removeEventListener('message', onMessage); };
  const block = () => {
    if (done) return; done = true; dispose();
    const restore = frame.cloneNode(), notice = document.createElement('div');
    notice.className = 'artifact-nav-blocked'; notice.setAttribute('role', 'status');
    const text = document.createElement('p');
    text.textContent = 'This preview tried to open another page, so Sangam '
      + 'stopped it. A preview can never take you to a sign-in page or '
      + 'collect what you type.';
    const button = document.createElement('button');
    button.type = 'button'; button.className = 'btn-secondary btn-sm';
    button.textContent = 'Show the preview again';
    button.addEventListener('click', () => { notice.replaceWith(restore);
      guardArtifactFrame(restore, { onBlocked }); });
    notice.append(text, button); frame.replaceWith(notice); onBlocked?.();
  };
  const onLoad = () => { if (++loads > 1) block(); };
  const onMessage = (e) => { if (e.source === frame.contentWindow
    && e.data?.__sangam_artifact_nav_blocked) block(); };
  frame.addEventListener('load', onLoad);
  window.addEventListener('message', onMessage);
  return dispose;
}
