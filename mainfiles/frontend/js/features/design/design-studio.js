/**
 * Design tab — generate web prototypes with live preview (Sangam-native).
 * Uses the Code Agent backend with a design-focused brief; renders the
 * generated index.html in a sandboxed iframe with live refresh.
 */
import { ApiError, apiFetch, getApiBaseUrl, parseSSE } from '../../shared/http.js';
import { downloadBlob } from '../../shared/downloads.js';
import { showToast } from '../../shared/toast.js';
import { appendStep, clearLog } from '../../shared/runlog.js';
import { escapeHtml, setWorkspaceDraftStatus } from '../../shared/utils.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { getSetting, getSettingsAccount } from '../../shared/settings_store.js';
import { finishJob, startJob } from '../../core/jobs.js';
import { artifactGuardScript } from '../../shared/artifact_kv_bridge.js';
import { wireAllDetailsBack } from '../../shared/inline_editor_back.js';

// P25-UI18: validation marks and focuses the blamed field (the
// toast/status words stay); typing or picking clears it.
function markInvalid(field) {
  if (!field) return;
  field.setAttribute('aria-invalid', 'true');
  const clear = () => field.removeAttribute('aria-invalid');
  field.addEventListener('input', clear, { once: true });
  field.addEventListener('change', clear, { once: true });
  field.focus();
}


const projectKey = 'sangam:design-project';
const newProjectId = () => `proj-${Date.now().toString(36)}-${crypto.getRandomValues(new Uint32Array(1))[0].toString(36)}`;
const maxInlinePreviewBytes = 10 * 1024 * 1024;
const inlinePreviewPolicy = [
  "default-src 'none'", "script-src 'unsafe-inline' data:", "style-src 'unsafe-inline' data:",
  'img-src data:', 'font-src data:', 'media-src data:', "base-uri 'none'", "form-action 'none'",
].join('; ');

// Round V-C: the preview document reports its own health to this
// parent frame — loaded, anything visible, script/file/safety
// failures — in kinds only, never page content. The same reporter
// is injected by the backend for the same-host preview; keep the
// two copies saying the same thing. Sandbox stays allow-scripts
// with an opaque origin; messages are trusted only from the
// preview frame's own window.
const previewReporterScript = `<script>(function(){`
  + `function post(kind,extra){try{var m={__sangam_design_preview:kind};`
  + `if(extra)for(var k in extra)m[k]=extra[k];parent.postMessage(m,'*')}catch(e){}}`
  + `function hasContent(){try{var b=document.body;if(!b)return false;`
  + `if((b.innerText||'').trim())return true;`
  + `var els=b.querySelectorAll('*');`
  + `for(var i=0;i<els.length;i++){var t=els[i].tagName;`
  + `if(t!=='SCRIPT'&&t!=='STYLE'&&t!=='LINK'&&t!=='META'&&t!=='TITLE')return true}`
  + `return false}catch(e){return false}}`
  + `window.addEventListener('error',function(e){var t=e.target;`
  + `if(t&&t!==window&&t.tagName&&/^(IMG|SCRIPT|LINK|SOURCE|VIDEO|AUDIO)$/.test(t.tagName))`
  + `post('resource');else post('script')},true);`
  + `window.addEventListener('unhandledrejection',function(){post('script')});`
  + `document.addEventListener('securitypolicyviolation',function(){post('blocked')});`
  + `function ready(){post('ready',{content:hasContent()});`
  + `if(!hasContent()){var n=0;var iv=setInterval(function(){n++;`
  + `if(hasContent()){clearInterval(iv);post('content')}`
  + `else if(n>=10)clearInterval(iv)},500)}}`
  + `if(document.readyState==='loading')`
  + `document.addEventListener('DOMContentLoaded',ready);else ready();`
  + `})();<\/script>`;

// Plain-words document for an empty/unreadable design file, shown
// inside the frame instead of a blank preview (mirrors the
// backend's preview_error_document for the same-host preview).
function previewErrorDocument(reason) {
  const words = reason === 'empty'
    ? 'This design file is empty, so there is nothing to preview. Generate the design again, or refine it, and the preview will appear here.'
    : 'This design file is not a readable web page, so Sangam cannot preview it. Generate the design again, or refine it, and the preview will appear here. You can still download the original file.';
  return `<!doctype html><title>Design preview</title>`
    + `<style>body{font-family:system-ui,sans-serif;margin:2rem;line-height:1.5;color:#333}</style>`
    + `<p>${words}</p>`
    + `<script>try{parent.postMessage({__sangam_design_preview:'invalid',reason:'${reason}'},'*')}catch(e){}<\/script>`;
}

async function readInlinePreview(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let source = '';
  let bytes = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > maxInlinePreviewBytes) {
        await reader.cancel();
        throw new RangeError('The preview is over 10 MB. Download the original HTML or choose a smaller design.');
      }
      source += decoder.decode(value, { stream: true });
    }
  } finally {
    reader.releaseLock();
  }
  source += decoder.decode();
  // Round V-C: an empty or binary design file previews as plain
  // words, never a blank frame that reads as success.
  if (!source.trim()) return previewErrorDocument('empty');
  if (source.includes('\u0000')) return previewErrorDocument('invalid');
  const policy = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${inlinePreviewPolicy}">`;
  // SAFE-0: block link/form navigation out of the preview document.
  return `<!doctype html>${policy}${artifactGuardScript()}${previewReporterScript}${source.replace(/^\s*<!doctype[^>]*>/i, '')}`;
}

function openInlinePreview(html) {
  // Round V-C: the opened preview says plainly when part of the
  // design did not work, instead of a silent blank/broken page.
  const banner = `<script>window.addEventListener('message',function(e){`
    + `var d=e.data;if(!d||!d.__sangam_design_preview)return;`
    + `var words={'script':'Part of this design\\'s script hit an error, so some of it may not work.',`
    + `'resource':'Some pictures or files this design needs could not be loaded.',`
    + `'blocked':'Some parts loaded from the internet were blocked in this preview for safety, so it may look plainer than the downloaded file.',`
    + `'invalid':'This design file could not be previewed. Go back to Sangam and generate or refine it again.'}[d.__sangam_design_preview];`
    + `if(!words)return;var bar=document.getElementById('dsViewerNote');`
    + `if(bar&&bar.textContent.indexOf(words)<0)bar.textContent=(bar.textContent?bar.textContent+' ':'')+words;`
    + `if(bar)bar.hidden=false});<\/script>`;
  const viewer = `<!doctype html><title>Design preview</title>
    <style>html,body,iframe{height:100%;width:100%;margin:0;border:0}body{display:flex;flex-direction:column;font-family:system-ui,sans-serif}#dsViewerNote{margin:0;padding:.6rem 1rem;background:#fff8e1;color:#333}iframe{flex:1}</style>
    <p id="dsViewerNote" role="status" hidden></p>
    <iframe title="Design preview" sandbox="allow-scripts" srcdoc="${escapeHtml(html)}"></iframe>${banner}`;
  const url = URL.createObjectURL(new Blob([viewer], { type: 'text/html' }));
  const win = window.open(url, '_blank', 'noopener,noreferrer');
  if (!win) {
    URL.revokeObjectURL(url);
    showToast({ type: 'error', title: 'Preview window blocked', message: 'Allow pop-ups for Sangam to open the preview in a new tab.' });
    return;
  }
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function readProjectId(key) {
  try {
    const saved = key && localStorage.getItem(key);
    if (/^proj-[a-z0-9-]+$/i.test(saved || '')) return saved;
  } catch { /* Browser storage may be unavailable. */ }
  return null;
}

function saveProjectId(key, id) {
  try { if (key) localStorage.setItem(key, id); } catch { /* Browser storage may be unavailable. */ }
}

function clearProjectId(key) {
  try { if (key) localStorage.removeItem(key); } catch { /* Browser storage may be unavailable. */ }
}

// RL-D: typed words survive a reload — the brief, refinement and
// guide used to vanish when the page refreshed, unlike chat drafts.
function readDesignDraft(key) {
  try {
    const draft = JSON.parse(localStorage.getItem(key) || 'null');
    if (draft && typeof draft === 'object') return draft;
  } catch { /* Browser storage may be unavailable. */ }
  return {};
}

function saveDesignDraft(key, draft) {
  try {
    if (!key) return true;
    if (draft.brief || draft.refine || draft.guide || draft.guideId) {
      localStorage.setItem(key, JSON.stringify(draft));
    } else localStorage.removeItem(key);
    return true;
  } catch { return false; }
}

/**
 * Render the Design tab into a tab body.
 */
export function renderDesignTab(bodyEl) {
  const account = getSettingsAccount();
  const cacheKey = account ? `${projectKey}:${account.cacheKey}` : null;
  const draftKey = account ? `sangam:design-draft:${account.cacheKey}` : null;
  const savedProject = readProjectId(cacheKey);
  let projectId = savedProject || newProjectId();
  const lifetime = new AbortController();
  bodyEl.innerHTML = `
    <div class="design-studio">
      <h3 class="sr-only">Design a page</h3>
      <div class="ds-main">
        <div class="ds-brief-row">
          <label for="dsBrief">Design brief</label>
          <span class="sr-only" id="dsBriefHelp">Describe a page or pick an example brief above the design guide. The preview appears below on a phone, beside this form on a wide screen.</span>
          <textarea id="dsBrief" aria-describedby="dsBriefHelp" name="brief" rows="4" placeholder="Describe the page, e.g. a coffee subscription site" aria-label="Design brief"></textarea>
          <div class="ds-brief-actions">
            <button class="btn-secondary" id="dsNew" type="button" title="Start a new design project"><i class="fa-solid fa-plus" aria-hidden="true"></i> New design</button>
            <button class="btn-secondary hidden" id="dsStop" type="button" aria-label="Stop generating this design"><i class="fa-solid fa-stop" aria-hidden="true"></i> Stop</button>
            <button class="btn-primary" id="dsGenerate" type="button" aria-label="Generate this design"><i class="fa-solid fa-wand-magic-sparkles" aria-hidden="true"></i> Generate</button>
          </div>
        </div>
        <div class="ds-examples" role="group" aria-label="Try an example brief">
          <span class="settings-hint">Example briefs</span>
          <button class="btn-secondary btn-sm" type="button" data-ds-example="A landing page for a coffee subscription with pricing tiers">Coffee subscription landing page</button>
          <button class="btn-secondary btn-sm" type="button" data-ds-example="A dashboard for a small bakery showing today's orders and stock">Bakery dashboard</button>
          <button class="btn-secondary btn-sm" type="button" data-ds-example="A portfolio page for a photographer with a gallery and contact section">Photographer portfolio</button>
        </div>
        <details class="ds-guide" id="dsGuide">
          <summary>Design guide</summary>
          <p class="settings-hint">Paste a design guide (a Markdown file naming colours, type, spacing and do/do-not rules), or pick the file. Sangam checks it here, without AI, and can save it as your design system to download as CSS, colour tokens or a guide.</p>
          <textarea id="dsGuideText" rows="6" aria-label="Design guide text" placeholder="# My style&#10;&#10;## Colour roles&#10;- \`accent\`: #b7791f&#10;- \`background\`: #fffaf0&#10;- \`text\`: #2b2118"></textarea>
          <div class="ds-guide-row">
            <label class="btn-secondary btn-sm">Pick a file<input type="file" id="dsGuideFile" accept=".md,.markdown,.txt" class="sr-only" aria-label="Pick a design guide file"></label>
            <button class="btn-secondary" id="dsGuideCheck" type="button">Check guide</button>
            <button class="btn-primary" id="dsGuideSave" type="button">Save as design system</button>
          </div>
          <p class="settings-hint" id="dsGuideStatus" role="status" hidden></p>
          <ul class="ds-guide-findings" id="dsGuideFindings"></ul>
          <div class="ds-guide-row hidden" id="dsGuideExport">
            <span class="settings-hint">Download your style values:</span>
            <button class="btn-secondary btn-sm" type="button" data-ds-export="css">CSS</button>
            <button class="btn-secondary btn-sm" type="button" data-ds-export="json">Colours (JSON)</button>
            <button class="btn-secondary btn-sm" type="button" data-ds-export="markdown">Design guide</button>
          </div>
        </details>
        <div class="ds-log" id="dsLog"></div>
        <p class="sr-only" id="dsRunStatus" role="status"></p>
        <div class="ds-refine-row hidden" id="dsRefineRow">
          <input type="text" id="dsRefine" class="provider-key-input" aria-label="Refinement request" placeholder="Refine — e.g. 'make the header sticky and darker'…">
          <button class="btn-secondary" id="dsRefineBtn" type="button">Refine</button>
        </div>
      </div>
      <div class="ds-preview">
        <div class="ds-preview-bar">
          <span><i class="fa-solid fa-eye" aria-hidden="true"></i> Preview</span>
          <label class="ds-preview-width">Preview width
            <select class="provider-key-input" disabled title="Available after you generate a design">
              <option value="">Fit workspace</option>
              <option value="390">Phone (390 px)</option>
              <option value="768">Tablet (768 px)</option>
              <option value="1280">Desktop (1280 px)</option>
            </select>
          </label>
          <div class="ds-preview-actions">
            <button class="icon-btn" id="dsRefresh" title="Generate a design first" aria-label="Refresh preview" disabled><i class="fa-solid fa-rotate" aria-hidden="true"></i></button>
            <button class="icon-btn" id="dsOpen" title="Generate a design first" aria-label="Open in new window" disabled><i class="fa-solid fa-up-right-from-square" aria-hidden="true"></i></button>
            <button class="icon-btn" id="dsDownload" title="Generate a design first" aria-label="Download HTML" disabled><i class="fa-solid fa-download" aria-hidden="true"></i></button>
          </div>
        </div>
        <p class="settings-hint ds-export-note">Download gives one HTML file you own, with the design's own style, script and pictures packed into it. Pictures or fonts the design loads from the internet stay as links in that file, so it needs internet for those parts.</p>
        <p class="settings-hint" id="dsPreviewStatus" role="status" hidden></p>
        <p class="settings-hint" id="dsDownloadStatus" role="status" hidden></p>
        <div class="ds-preview-viewport" role="region" aria-label="Design preview viewport" data-empty="true">
          <div class="ds-preview-empty" id="dsPreviewEmpty">Generate a design to preview it here.</div>
          <iframe id="dsFrame" class="ds-frame" sandbox="allow-scripts" title="Design preview"></iframe>
        </div>
      </div>
    </div>`;

  wireAllDetailsBack(bodyEl); // RX-B: Back closes the design guide
  const briefEl = bodyEl.querySelector('#dsBrief');
  const exampleBtns = [...bodyEl.querySelectorAll('[data-ds-example]')];
  let exampleConfirmOpen = false;
  exampleBtns.forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (exampleConfirmOpen) return;
      const typed = briefEl.value;
      if (typed.trim() && typed !== btn.dataset.dsExample) {
        // RAW-D: guard before the confirm — a double press
        // opened two replace confirms (document RAV-D twin).
        exampleConfirmOpen = true;
        exampleBtns.forEach((b) => { b.disabled = true; });
        let ok;
        try {
          ok = await showConfirmDialog({
            title: 'Replace the brief you typed?',
            message: 'The example will replace your brief. Your typed words will be removed.',
            confirmLabel: 'Replace brief',
          });
        } finally {
          exampleConfirmOpen = false;
          exampleBtns.forEach((b) => { b.disabled = false; });
        }
        if (!ok) return;
        if (briefEl.value !== typed) {
          showToast({ type: 'info', message: 'Your brief changed while you were deciding, so the example was not used. Your newer words are kept.' });
          return;
        }
      }
      briefEl.value = btn.dataset.dsExample;
      briefEl.dispatchEvent(new Event('input', { bubbles: true }));
      // G4: an example only fills the brief — say so, or the
      // empty preview reads as "the example did nothing".
      showToast({ type: 'info', message: 'Example brief filled in. Press Generate to build it — generating needs a model connected.' });
      briefEl.focus();
    });
  });
  const genBtn = bodyEl.querySelector('#dsGenerate');
  const stopBtn = bodyEl.querySelector('#dsStop');
  const logEl = bodyEl.querySelector('#dsLog');
  const runStatusEl = bodyEl.querySelector('#dsRunStatus');
  // SG-0033: announce only terminal outcomes, in this sr-only live
  // region — never role="log" on #dsLog, which would announce every
  // tool call/result (results are truncated at 3000 chars). Mid-stream
  // steps stay silent; runAgent sets the text on done / failed only,
  // mirroring media.js announceJobOutcome() / #mjCreateStatus.
  function announceRunOutcome(text) {
    if (runStatusEl) runStatusEl.textContent = text;
  }
  // P51B103-C: stopping left a blank log and no words at all —
  // the run just vanished. Say it plainly, keep the brief named.
  function showStopped() {
    if (!bodyEl.isConnected) return;
    const words = 'Stopped. Your brief is kept — press Generate to try again.';
    if (logEl.querySelector('.rl-step')) {
      appendStep(logEl, { kind: 'thought', content: words });
    } else {
      logEl.innerHTML = `<div class="no-results">${words}</div>`;
    }
    announceRunOutcome('Design stopped');
  }
  const frame = bodyEl.querySelector('#dsFrame');
  // Round V-C: watch each preview load until the document itself
  // reports ready/visible or a plain failure is named — a blank,
  // broken or never-loading preview must never read as success.
  const defaultEmptyText = 'Generate a design to preview it here.';
  let previewWatch = null;
  let lastGoodPreview = null;
  function previewProblemWords(errors) {
    const parts = [];
    if (errors.has('script')) parts.push("part of this design's script hit an error, so some of it may not work");
    if (errors.has('resource')) parts.push('some pictures or files this design needs could not be loaded');
    if (errors.has('blocked')) parts.push('some parts loaded from the internet were blocked in this preview for safety, so it may look plainer than the downloaded file');
    return parts;
  }
  function stopPreviewWatch() {
    if (!previewWatch) return;
    previewWatch.timers.forEach(clearTimeout);
    previewWatch = null;
  }
  function snapshotPreview() {
    return { srcdoc: frame.getAttribute('srcdoc'), src: frame.src, inline: inlinePreview };
  }
  function failPreview(words, { keepFrame = false } = {}) {
    const errors = previewWatch ? previewProblemWords(previewWatch.errors) : [];
    stopPreviewWatch();
    const detail = errors.length ? ` Also, ${errors.join('; ')}.` : '';
    const current = snapshotPreview();
    if (lastGoodPreview
        && (lastGoodPreview.srcdoc !== current.srcdoc || lastGoodPreview.src !== current.src)) {
      inlinePreview = lastGoodPreview.inline;
      if (lastGoodPreview.srcdoc != null) {
        frame.removeAttribute('src');
        frame.srcdoc = lastGoodPreview.srcdoc;
      } else {
        frame.src = lastGoodPreview.src;
        frame.removeAttribute('srcdoc');
      }
      previewWidth.disabled = openBtn.disabled = downloadBtn.disabled = false;
      syncPreviewTitles();
      syncPreviewEmpty();
      showPreviewStatus(`${words}${detail} The preview still shows the previous design and may be out of date.`);
      return;
    }
    if (!keepFrame) {
      inlinePreview = null;
      frame.removeAttribute('srcdoc');
      frame.src = 'about:blank';
      const emptyEl = bodyEl.querySelector('#dsPreviewEmpty');
      if (emptyEl) emptyEl.textContent = `${words}${detail}`;
    }
    refreshBtn.disabled = false;
    downloadBtn.disabled = false;
    openBtn.disabled = true;
    previewWidth.disabled = !keepFrame;
    syncPreviewTitles();
    syncPreviewEmpty();
    showPreviewStatus(`${words}${detail}`);
  }
  function previewLooksGood() {
    if (!previewWatch) return;
    previewWatch.content = true;
    previewWatch.timers.forEach(clearTimeout);
    previewWatch.timers = [];
    lastGoodPreview = snapshotPreview();
    const emptyEl = bodyEl.querySelector('#dsPreviewEmpty');
    if (emptyEl) emptyEl.textContent = defaultEmptyText;
    previewWidth.disabled = openBtn.disabled = downloadBtn.disabled = false;
    syncPreviewTitles();
    const problems = previewProblemWords(previewWatch.errors);
    showPreviewStatus(problems.length
      ? `Preview is showing, but ${problems.join('; ')}. You can keep using it, press Refresh preview, ask for a refine, or download the HTML.`
      : '');
  }
  function startPreviewWatch() {
    stopPreviewWatch();
    const watch = { errors: new Set(), ready: false, content: false, timers: [] };
    previewWatch = watch;
    showPreviewStatus('Loading preview…');
    watch.timers.push(setTimeout(() => {
      if (previewWatch === watch && !watch.ready) {
        failPreview('The preview took too long to load, so Sangam stopped waiting. Use Refresh preview to try again, refine or generate the design again, or download the HTML.');
      }
    }, 12000));
  }
  frame.addEventListener('load', () => {
    const watch = previewWatch;
    if (!watch || watch.ready) return;
    // The document loaded but never reported in (for example it is
    // not the design page at all): say it could not be checked
    // rather than calling the blank frame a success.
    watch.timers.push(setTimeout(() => {
      if (previewWatch === watch && !watch.ready) {
        watch.ready = true;
        watch.timers.forEach(clearTimeout);
        showPreviewStatus('Preview loaded, but Sangam could not check it for errors. If it looks blank or broken, use Refresh preview, refine or generate the design again, or download the HTML.');
      }
    }, 2500));
  });
  // SAFE-0: a preview link/form trying to leave its document is
  // blocked by the guard script; say so plainly.
  const onPreviewMessage = (event) => {
    if (event.source !== frame.contentWindow) return;
    if (event.data?.__sangam_artifact_nav_blocked) {
      showToast({ type: 'info', title: 'Preview stayed put',
        message: 'The design tried to open another page. Previews cannot take you to a sign-in page or collect what you type.' });
      return;
    }
    const kind = event.data?.__sangam_design_preview;
    const watch = previewWatch;
    if (!kind || !watch) return;
    if (kind === 'script' || kind === 'resource' || kind === 'blocked') {
      const isNew = !watch.errors.has(kind);
      watch.errors.add(kind);
      if (isNew && watch.content) previewLooksGood();
    } else if (kind === 'ready') {
      watch.ready = true;
      if (event.data.content) previewLooksGood();
      else {
        showPreviewStatus('Preview loaded but looks blank so far — waiting a moment in case it is still drawing…');
        watch.timers.push(setTimeout(() => {
          if (previewWatch === watch && !watch.content) {
            failPreview('This design preview is blank — the page loaded but nothing is showing. Its script may have failed, or the design may be empty. Use Refresh preview to try again, refine or generate the design again, or download the HTML.');
          }
        }, 6000));
      }
    } else if (kind === 'content') {
      watch.ready = true;
      previewLooksGood();
    } else if (kind === 'invalid') {
      failPreview(event.data.reason === 'empty'
        ? 'This design file is empty, so there is nothing to preview. Generate the design again, or refine it, and the preview will appear here. You can still download the original file.'
        : 'This design file is not a readable web page, so Sangam cannot preview it. Generate the design again, or refine it, and the preview will appear here. You can still download the original file.',
      { keepFrame: true });
    }
  };
  window.addEventListener('message', onPreviewMessage);
  const previewViewport = bodyEl.querySelector('.ds-preview-viewport');
  const previewWidth = bodyEl.querySelector('.ds-preview-width select');
  const refineRow = bodyEl.querySelector('#dsRefineRow');
  const refineEl = bodyEl.querySelector('#dsRefine');
  const refineBtn = bodyEl.querySelector('#dsRefineBtn');
  const newBtn = bodyEl.querySelector('#dsNew');
  const guideEl = bodyEl.querySelector('#dsGuideText');
  const guideStatus = bodyEl.querySelector('#dsGuideStatus');
  const guideFindings = bodyEl.querySelector('#dsGuideFindings');
  const guideExport = bodyEl.querySelector('#dsGuideExport');
  const savedDraft = readDesignDraft(draftKey);
  if (typeof savedDraft.brief === 'string') briefEl.value = savedDraft.brief;
  if (typeof savedDraft.refine === 'string') refineEl.value = savedDraft.refine;
  if (typeof savedDraft.guide === 'string') guideEl.value = savedDraft.guide;
  // RM-D: a saved design system used to lose its download row on
  // reload — the guide words came back but nothing said a saved
  // copy existed, so the customer had to save again to download.
  // The saved id + the exact saved words ride in the same
  // account-scoped draft; the export endpoint still checks the
  // copy belongs to this account.
  let savedGuideId = (typeof savedDraft.guideId === 'string'
    && /^[A-Za-z0-9_-]{1,128}$/.test(savedDraft.guideId))
    ? savedDraft.guideId : null;
  let savedGuideText = savedGuideId && typeof savedDraft.guideSavedText === 'string'
    ? savedDraft.guideSavedText : '';
  // RX-B: every keystroke rewrote the whole draft (a guide
  // can be 262,144 characters) to storage — typing jank on a
  // phone. Typing schedules the write; explicit saves and
  // leaving the page flush it at once, so no words are lost.
  let persistTimer = null;
  let draftKeepFailed = false;
  const persistDraft = () => {
    clearTimeout(persistTimer);
    persistTimer = null;
    const kept = saveDesignDraft(draftKey,
      { brief: briefEl.value, refine: refineEl.value, guide: guideEl.value,
        guideId: savedGuideId || '', guideSavedText: savedGuideText });
    // RAO judge: a draft storage refused vanished on reload in
    // silence, unlike poster/motion. Say it plainly, once per
    // failure streak; the words stay on screen.
    if (!kept && !draftKeepFailed) {
      showToast({ type: 'error',
        title: 'This draft could not be kept on this device',
        message: 'Your words stay here for now, but they may not come back after a reload. Copy them somewhere safe.' });
    }
    draftKeepFailed = !kept;
  };
  const schedulePersistDraft = () => {
    clearTimeout(persistTimer);
    persistTimer = setTimeout(persistDraft, 250);
  };
  const flushPersistOnHide = () => persistDraft();
  window.addEventListener('pagehide', flushPersistOnHide);
  if (savedGuideId) {
    // RP-C: the download row + status came back inside the
    // closed guide section, so after a reload nothing on screen
    // said a saved design system existed. Open the section.
    bodyEl.querySelector('#dsGuide').open = true;
    guideExport.classList.remove('hidden');
    // Status words are set below, once showGuideStatus exists.
  }
  let guideBusy = false;
  const guideBtns = [bodyEl.querySelector('#dsGuideCheck'), bodyEl.querySelector('#dsGuideSave'),
    ...guideExport.querySelectorAll('[data-ds-export]')];
  function syncGuideBusy() { guideBtns.forEach((b) => { b.disabled = guideBusy; }); }
  function showGuideStatus(message) {
    guideStatus.hidden = !message;
    guideStatus.textContent = message;
  }
  if (savedGuideId) {
    showGuideStatus(guideEl.value.trim() === savedGuideText
      ? 'Your saved design system is ready — download its style values below, or keep editing.'
      : 'You have a saved design system from earlier words. Save the guide again before downloading, so the download matches what is on screen.');
  }
  // P46-UI39: a malformed findings answer (non-list, null rows,
  // non-string words) renders plainly instead of crashing the tab.
  function normalizeGuideFindings(findings) {
    if (!Array.isArray(findings)) return [];
    return findings.filter((f) => f && typeof f === 'object')
      .map((f) => ({ severity: String(f.severity || ''),
        message: String(f.message || 'A guide problem with no words given.'),
        fix: f.fix ? String(f.fix) : '' }));
  }
  function renderGuideFindings(findings) {
    guideFindings.innerHTML = normalizeGuideFindings(findings).map((f) =>
      `<li>${escapeHtml(f.severity === 'error' ? 'Must fix: ' : 'Worth fixing: ')}${escapeHtml(f.message)}${f.fix ? ` ${escapeHtml(f.fix)}` : ''}</li>`).join('');
  }
  async function runGuide(save) {
    if (guideBusy || lifetime.signal.aborted) return;
    const markdown = guideEl.value.trim();
    if (!markdown) { showGuideStatus('Paste your design guide first, or pick its file.'); markInvalid(guideEl); return; }
    // Round W-C: an over-long paste was refused with a generic
    // "too long" naming neither the limit nor the box.
    if (markdown.length > 262144) {
      showGuideStatus(`That guide is too long — it can be up to 262,144 characters, and this is ${markdown.length.toLocaleString()}. Shorten it, then try again. Nothing was saved.`);
      markInvalid(guideEl);
      return;
    }
    guideBusy = true;
    syncGuideBusy();
    showGuideStatus(save ? 'Saving your design guide…' : 'Checking your design guide…');
    try {
      const res = await apiFetch('/design-systems/import-markdown', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ markdown, save }), signal: lifetime.signal,
      });
      const body = await res.json();
      renderGuideFindings(body?.findings);
      const stats = (body?.stats && typeof body.stats === 'object') ? body.stats : {};
      const changedDuring = guideEl.value.trim() !== markdown;
      if (save) {
        savedGuideId = (typeof body.contract?.id === 'string' && body.contract.id) || null;
        savedGuideText = markdown;
        persistDraft();
        guideExport.classList.toggle('hidden', !savedGuideId);
        const savedCount = Number(stats.token_count) || 0;
        showGuideStatus(`Saved “${typeof body.contract?.name === 'string' && body.contract.name ? body.contract.name : 'design system'}” with ${savedCount} style ${savedCount === 1 ? 'value' : 'values'}.`
          + (changedDuring ? ' That is the earlier words — your newer edits are not saved yet.' : ' Download them below, or keep editing — your words stay here.'));
      } else {
        const foundCount = Number(stats.token_count) || 0;
        const colourCount = Number(stats.color_count) || 0;
        const sectionCount = Number(stats.section_count) || 0;
        showGuideStatus(`Found ${foundCount} style ${foundCount === 1 ? 'value' : 'values'} (${colourCount} ${colourCount === 1 ? 'colour' : 'colours'}) in ${sectionCount} ${sectionCount === 1 ? 'section' : 'sections'}. Nothing is saved yet.`
          + (changedDuring ? ' That check was for the earlier words, not your newer edits.' : ''));
      }
    } catch (err) {
      if (lifetime.signal.aborted) return;
      // P46-UI39: a failed check keeps the findings already shown,
      // labelled — wiping them read as "no problems found".
      const shown = guideFindings.children.length;
      showGuideStatus(String(err?.message || err)
        + (shown ? ' The findings below are from the last good check and may be out of date.' : ''));
    } finally { guideBusy = false; syncGuideBusy(); }
  }
  bodyEl.querySelector('#dsGuideCheck').addEventListener('click', () => runGuide(false));
  bodyEl.querySelector('#dsGuideSave').addEventListener('click', () => runGuide(true));
  bodyEl.querySelector('#dsGuideFile').addEventListener('change', async (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (!file) return;
    if (guideBusy) { showGuideStatus('Wait for the current guide check or save to finish, then pick the file again — it was not loaded.'); return; }
    if (file.size > 262144) { showGuideStatus('That file is larger than 256 KB. A design guide should be one small Markdown file.'); return; }
    const typed = guideEl.value;
    let text;
    try { text = await file.text(); } catch {
      showGuideStatus('That file could not be read. Your typed guide is unchanged — try picking it again.');
      return;
    }
    // Round W-C: a picture or other binary file renamed .md
    // loaded as gibberish with a success message. Refuse it
    // plainly and keep the typed guide.
    if (text.includes('\u0000')
        || (text.match(/\uFFFD/g) || []).length > 8) {
      showGuideStatus(`“${file.name}” does not look like a text guide — it may be a picture or another kind of file. Your typed guide is unchanged. Pick a Markdown or text file.`);
      return;
    }
    if (!text.trim()) {
      showGuideStatus(`“${file.name}” is empty, so there is no guide in it. Your typed guide is unchanged.`);
      return;
    }
    if (typed.trim() && typed !== text) {
      // RAW-D: guard before the confirm — a second file pick
      // opened a second confirm, and Check/Save stayed live
      // while deciding.
      guideBusy = true;
      syncGuideBusy();
      let ok;
      try {
        ok = await showConfirmDialog({
          title: 'Replace the design guide you typed?',
          message: `“${file.name}” will replace your typed guide. Your typed words will be removed.`,
          confirmLabel: 'Replace guide',
        });
      } finally { guideBusy = false; syncGuideBusy(); }
      if (!ok) { showGuideStatus('Kept your typed guide. The file was not loaded.'); return; }
    }
    if (guideEl.value !== typed) {
      showGuideStatus('Your guide changed while you were deciding, so the file was not loaded. Your newer words are kept.');
      return;
    }
    guideEl.value = text;
    guideEl.dispatchEvent(new Event('input', { bubbles: true }));
    showGuideStatus(`Loaded ${file.name}. Press Check guide to see what Sangam found.`);
  });
  guideExport.querySelectorAll('[data-ds-export]').forEach((btn) => {
    btn.addEventListener('click', async () => {
      if (!savedGuideId || guideBusy) return;
      if (guideEl.value.trim() !== savedGuideText) {
        showGuideStatus('Your guide has changed since it was saved, so the download would be the earlier version. Save the guide again before downloading.');
        markInvalid(guideEl);
        return;
      }
      guideBusy = true;
      syncGuideBusy();
      // RAN judge: the guide can be edited while the export
      // fetches; snapshot what was pressed so the success
      // words can name the earlier version honestly.
      const exportedGuideText = guideEl.value.trim();
      try {
        const format = btn.dataset.dsExport;
        const res = await apiFetch(`/design-systems/${savedGuideId}/export?format=${format}`, { signal: lifetime.signal });
        const blob = await res.blob();
        if (!blob.size) throw new Error('The download came back empty.');
        // RAV judge: a 200 HTML error page saved as the
        // tokens/DESIGN.md file; refuse it plainly instead.
        // RAW-D: a JSON error page did the same — JSON is
        // the real file only for the Colours pick.
        if (blob.type.startsWith('text/html')
            || (blob.type.startsWith('application/json')
              && format !== 'json')
            // RAX-D: problem/xhtml/plain-XML error pages too
            // (problem+json is an error even for Colours).
            || blob.type.startsWith('application/problem+json')
            || blob.type.startsWith('application/problem+xml')
            || blob.type.startsWith('application/xhtml+xml')
            || blob.type.startsWith('application/xml')
            || blob.type.startsWith('text/xml')
            || blob.type.startsWith('text/json')  // RAX judge
            || /\+json(;|$)/.test(blob.type)
            || /\+xml(;|$)/.test(blob.type)
            || (blob.type.startsWith('text/plain')
              && format === 'json')
            || blob.type === '') {
          throw new Error('That file came back as an error page, '
            + 'so nothing was downloaded. Sign in again, then retry.');
        }
        downloadBlob(blob, format === 'markdown' ? 'DESIGN.md' : `tokens.${format}`);
        const what = format === 'markdown' ? 'Design guide'
          : format === 'css' ? 'CSS' : 'Colours';
        showGuideStatus(guideEl.value.trim() !== exportedGuideText
          ? `${what} downloaded — it is the earlier saved guide, not the words you just edited. Save the guide again to download the newer words.`
          : `${what} downloaded.`);
      } catch (err) {
        // RAC-D: a bare reason left it unclear whether a file
        // had landed; say plainly that nothing was downloaded.
        if (!lifetime.signal.aborted) {
          const reason = String(err?.message || err);
          showGuideStatus(`Could not download. ${reason}`
            + (reason.includes('Nothing was downloaded')
              ? '' : ' Nothing was downloaded.'));
        }
      } finally { guideBusy = false; syncGuideBusy(); }
    });
  });
  const refreshBtn = bodyEl.querySelector('#dsRefresh');
  const openBtn = bodyEl.querySelector('#dsOpen');
  const downloadBtn = bodyEl.querySelector('#dsDownload');
  const downloadStatus = bodyEl.querySelector('#dsDownloadStatus');
  const previewStatus = bodyEl.querySelector('#dsPreviewStatus');
  // Disabled preview controls say why; enabled ones say what they do.
  const syncPreviewTitles = () => {
    refreshBtn.title = refreshBtn.disabled ? 'Generate a design first' : 'Refresh preview';
    openBtn.title = openBtn.disabled ? 'Generate a design first' : 'Open in new window';
    downloadBtn.title = downloadBtn.disabled ? 'Generate a design first' : 'Download HTML';
    previewWidth.title = previewWidth.disabled ? 'Available after you generate a design' : '';
  };
  let abort = null;
  // RAM judge: counts generate/refine runs so a download can
  // tell a run started while it fetched (RAM-D only refused a
  // download pressed during a run, not the reverse order).
  let designRunSeq = 0;
  let downloadRequest = null;
  let previewRequest = null;
  let completedBrief = '';
  let inlinePreview = null;
  let refreshTimer;
  const syncDraft = () => setWorkspaceDraftStatus(bodyEl,
    (Boolean(briefEl.value.trim()) && briefEl.value.trim() !== completedBrief) || Boolean(refineEl.value.trim()) || Boolean(guideEl.value.trim()));
  syncDraft();
  let briefStaleShown = false;
  briefEl.addEventListener('input', () => {
    syncDraft();
    schedulePersistDraft();
    // P46-UI39: editing the brief after a generate leaves the old
    // preview on screen unlabelled — name it as the earlier brief's.
    const hasPreview = frame.hasAttribute('srcdoc')
      || (frame.src && !frame.src.endsWith('about:blank'));
    if (completedBrief && briefEl.value.trim() !== completedBrief && hasPreview
        && !(previewWatch && !previewWatch.content)) {
      briefStaleShown = true;
      showPreviewStatus('The preview is for the earlier brief. Press Generate to build the words now in the brief box.');
    } else if (briefStaleShown && briefEl.value.trim() === completedBrief) {
      briefStaleShown = false;
      showPreviewStatus('');
    }
  });
  refineEl.addEventListener('input', () => { syncDraft(); schedulePersistDraft(); });
  guideEl.addEventListener('input', () => { syncDraft(); schedulePersistDraft(); });

  function syncPreviewScroll() {
    if (previewViewport.clientWidth > 0 && previewViewport.scrollWidth > previewViewport.clientWidth) {
      previewViewport.tabIndex = 0;
    } else {
      previewViewport.removeAttribute('tabindex');
    }
  }
  const previewResize = new ResizeObserver(syncPreviewScroll);
  previewResize.observe(previewViewport);
  function applyPreviewWidth() {
    if (previewWidth.value) frame.style.setProperty('--ds-preview-width', `${previewWidth.value}px`);
    else frame.style.removeProperty('--ds-preview-width');
    previewViewport.scrollLeft = 0;
    syncPreviewScroll();
  }
  previewWidth.addEventListener('change', applyPreviewWidth);
  // P46-UI39: opening preview width is the user's setting; the
  // select on the screen still changes it for that visit.
  const savedPreviewWidth = getSetting('designPreviewWidth');
  if (['390', '768', '1280'].includes(savedPreviewWidth)) {
    previewWidth.value = savedPreviewWidth;
  }
  applyPreviewWidth();

  const designPath = (id) => `/designs/${id}/index.html`;
  function showPreviewStatus(message) {
    previewStatus.hidden = !message;
    previewStatus.textContent = message;
  }

  function syncPreviewEmpty() {
    const hasContent = frame.hasAttribute('srcdoc')
      || (frame.src && frame.src !== 'about:blank' && !frame.src.endsWith('about:blank'));
    previewViewport.dataset.empty = hasContent ? 'false' : 'true';
    // G4: CSS hid the frame while empty but never hid the
    // empty-state words once a design arrived — they sat above
    // the finished preview saying it would appear here.
    const emptyEl = bodyEl.querySelector('#dsPreviewEmpty');
    if (emptyEl) emptyEl.hidden = hasContent;
  }

  function clearPreview() {
    stopPreviewWatch();
    inlinePreview = null;
    frame.removeAttribute('srcdoc');
    frame.src = 'about:blank';
    syncPreviewEmpty();
  }

  async function refreshPreview() {
    if (!frame.isConnected || lifetime.signal.aborted) return;
    previewRequest?.abort();
    stopPreviewWatch();
    const controller = new AbortController();
    previewRequest = controller;
    // Round V-C: a preview check that never answers used to sit on
    // "Checking preview…" forever with no way out named.
    const timeoutSignal = AbortSignal.timeout(20000);
    const signal = AbortSignal.any([controller.signal, lifetime.signal, timeoutSignal]);
    const path = designPath(projectId);
    refreshBtn.disabled = false;
    showPreviewStatus('Checking preview…');
    syncPreviewTitles();
    try {
      const backendBase = getApiBaseUrl();
      const backend = new URL(backendBase, window.location.href);
      const options = { signal, cache: 'no-store', redirect: 'error' };
      let useInline = backend.hostname !== window.location.hostname || backend.protocol !== window.location.protocol;
      if (!useInline) {
        const probe = await fetch(`${backendBase}${path}`, { ...options, method: 'HEAD', credentials: 'include' });
        if (probe.status === 401) useInline = true;
        else if (!probe.ok) throw new ApiError('Could not check the preview.', probe.status);
      }
      if (useInline) {
        const response = await apiFetch(`${path}?preview=1&inline_assets=1`, options);
        const html = await readInlinePreview(response);
        if (signal.aborted || !frame.isConnected) return;
        inlinePreview = html;
        // Round V seam: refreshing an unchanged design set the
        // identical srcdoc, so the frame never reloaded and the
        // health reporter never spoke — the watch then falsely
        // said the preview could not be checked. A refresh
        // comment forces a real reload; downloads keep the
        // untouched html above.
        frame.srcdoc = `${html}\n<!-- preview refresh ${Date.now()} -->`;
      } else {
        if (signal.aborted || !frame.isConnected) return;
        inlinePreview = null;
        frame.src = `${backendBase}${path}?preview=1&t=${Date.now()}`;
        frame.removeAttribute('srcdoc');
      }
      previewWidth.disabled = openBtn.disabled = downloadBtn.disabled = false;
    syncPreviewTitles();
      syncPreviewEmpty();
      // Round V-C: not done yet — the document must report ready
      // and visible, or the watch names the failure plainly.
      startPreviewWatch();
    } catch (error) {
      if (!frame.isConnected || controller.signal.aborted || lifetime.signal.aborted) return;
      if (timeoutSignal.aborted) {
        const hasPreview = frame.hasAttribute('srcdoc')
          || (frame.src && !frame.src.endsWith('about:blank'));
        openBtn.disabled = !hasPreview;
        downloadBtn.disabled = !hasPreview;
        previewWidth.disabled = !hasPreview;
        syncPreviewTitles();
        showPreviewStatus('Checking the preview took too long, so Sangam stopped waiting. Use Refresh preview to try again.'
          + (hasPreview ? ' The preview still shows the previous design and may be out of date.' : ''));
        if (previewRequest === controller) previewRequest = null;
        return;
      }
      // P46-UI39: a failed refresh keeps the shown preview usable
      // and labelled — disabling Open/Download stranded a preview
      // that was still on screen, and unlabelled it read as current.
      const hasPreview = frame.hasAttribute('srcdoc')
        || (frame.src && !frame.src.endsWith('about:blank'));
      openBtn.disabled = !hasPreview;
      downloadBtn.disabled = !(hasPreview || error instanceof RangeError);
      previewWidth.disabled = !hasPreview;
      syncPreviewTitles();
      if (error instanceof RangeError) showPreviewStatus(error.message
        + (hasPreview ? ' The preview still shows the previous design and may be out of date.' : ''));
      else if (error.status === 404) showPreviewStatus('Design not found. It may belong to another account — sign in with the owning account or start a new design.');
      else showPreviewStatus('Could not check the preview. Use Refresh preview to try again.'
        + (hasPreview ? ' The preview still shows the previous design and may be out of date.' : ''));
    } finally {
      if (previewRequest === controller) previewRequest = null;
    }
  }

  function showCompletedPreview() {
    refineRow.classList.remove('hidden');
    void refreshPreview();
  }

  async function runAgent(field, refining = false) {
    if (abort || lifetime.signal.aborted) return;
    const description = field.value.trim();
    if (!description) { showToast({ type: 'info', message: 'Describe the page first.' }); markInvalid(field); return; }
    const target = `designs/${projectId}/index.html`;
    const task = refining
      ? `Refine the prototype at ${target}. Keep changes inside designs/${projectId}/.\n\n${description}`
      : `Build a responsive HTML prototype for this brief. Save the entry page at ${target} and keep prototype assets inside designs/${projectId}/.\n\n${description}`;
    // P33-AUTO-AGENT: one idempotency key per design-run intent
    // (scoped to the exact task), kept while the outcome is
    // unknown (network failure, status 0, dropped stream).
    const intentScope = JSON.stringify([task]);
    if (!runAgent.intent || runAgent.intent.scope !== intentScope) {
      runAgent.intent = { scope: intentScope, key: globalThis.crypto?.randomUUID?.()
        || `k-${Date.now()}-${Math.random().toString(36).slice(2)}` };
    }
    if (!refining) clearLog(logEl);
    const focusWasAction = [genBtn, refineBtn, stopBtn].includes(document.activeElement);
    // P51B103-C: Generate hides and the neighbours disable, so a
    // keyboard press dropped focus to the body and Stop — the one
    // control that matters while running — sat unfocused. Hand
    // focus to Stop when the pressed control goes away.
    const focusGoesAway = [genBtn, refineBtn, newBtn, ...exampleBtns]
      .includes(document.activeElement);
    genBtn.classList.add('hidden');
    refineBtn.disabled = newBtn.disabled = true;
    exampleBtns.forEach((b) => { b.disabled = true; });
    stopBtn.classList.remove('hidden');
    if (focusGoesAway) stopBtn.focus();
    const controller = new AbortController();
    abort = controller;
    designRunSeq += 1;
    const jobId = startJob({
      kind: 'code-agent', title: 'Design prototype', workspaceId: bodyEl.closest('.tool-tab-body')?.id,
      abort: () => controller.abort(),
    });
    try {
      const res = await apiFetch('/code-agent/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ task, max_iterations: 15, require_approval: getSetting('requireApproval') || [], idempotency_key: runAgent.intent.key }),
        signal: controller.signal,
      });
      let completed = false;
      let ended = false;
      let lastError = '';
      for await (const { event, data } of parseSSE(res.body)) {
        if (controller.signal.aborted || !bodyEl.isConnected) break;
        if (event === 'error') throw new Error(data);
        if (!data) continue;
        const step = JSON.parse(data);
        if (step.kind === 'end') { ended = true; break; }
        if (step.kind === 'done') completed = true;
        if (step.kind === 'error') lastError = step.content || '';
        appendStep(logEl, step, { signal: controller.signal });
        if (step.kind === 'tool_result' && ['write_file', 'edit_file'].includes(step.tool)) {
          clearTimeout(refreshTimer);
          refreshTimer = setTimeout(refreshPreview, 800);
        }
      }
      if (controller.signal.aborted || !bodyEl.isConnected) {
        runAgent.intent = null;
        if (controller.signal.aborted) showStopped();
        finishJob(jobId, 'stopped');
        return;
      }
      if (ended) runAgent.intent = null;
      if (!ended || !completed) throw new Error(lastError || 'The design stream ended before a prototype was confirmed.');
      saveProjectId(cacheKey, projectId);
      if (!refining) completedBrief = description;
      else if (field.value.trim() === description) {
        field.value = '';
        // RM-D: clearing only the box let a reload resurrect the
        // refinement words that had just been applied.
        persistDraft();
      }
      syncDraft();
      announceRunOutcome('Design ready');
      showCompletedPreview();
      finishJob(jobId, 'done');
    } catch (err) {
      if (err?.status && err.status !== 0) runAgent.intent = null;
      if (controller.signal.aborted) {
        runAgent.intent = null;
        showStopped();
        finishJob(jobId, 'stopped');
      }
      else if (bodyEl.isConnected) {
        if (frame.hasAttribute('srcdoc') || (frame.src && !frame.src.endsWith('about:blank'))) {
          showPreviewStatus('This run did not finish, so the preview still shows the previous design.');
        }
        const message = String(err?.message || err);
        appendStep(logEl, { kind: 'error', content: message });
        announceRunOutcome(`Design failed: ${message}`);
        finishJob(jobId, 'failed', message);
      } else finishJob(jobId, 'stopped');
    } finally {
      clearTimeout(refreshTimer);
      genBtn.classList.remove('hidden');
      refineBtn.disabled = newBtn.disabled = false;
      exampleBtns.forEach((b) => { b.disabled = false; });
      stopBtn.classList.add('hidden');
      abort = null;
      if ((focusWasAction || focusGoesAway) && bodyEl.isConnected
        && [document.body, stopBtn].includes(document.activeElement)) genBtn.focus();
    }
  }

  genBtn.addEventListener('click', () => runAgent(briefEl));
  refineBtn.addEventListener('click', () => runAgent(refineEl, true));
  stopBtn.addEventListener('click', () => abort?.abort());
  let newBusy = false;
  newBtn.addEventListener('click', async () => {
    if (newBusy || abort) return;
    const unsaved = (briefEl.value.trim() && briefEl.value.trim() !== completedBrief)
      || refineEl.value.trim();
    if (unsaved) {
      const snapshot = [briefEl.value, refineEl.value];
      newBusy = true;
      newBtn.disabled = true;
      let approvedDiscard;
      try {
        approvedDiscard = await showConfirmDialog({
          title: 'Discard unsaved design changes?',
          message: 'Your brief and refinement words will be permanently removed. Your design guide stays as it is.',
          confirmLabel: 'Discard changes',
        });
      } finally { newBusy = false; newBtn.disabled = false; }
      if (!approvedDiscard) return;
      if (briefEl.value !== snapshot[0] || refineEl.value !== snapshot[1]) {
        showToast({ type: 'info', message: 'Your words changed while you were deciding, so nothing was discarded. Press New again if you still want a fresh design.' });
        return;
      }
    }
    previewRequest?.abort();
    previewRequest = null;
    downloadRequest?.abort();
    downloadRequest = null;
    downloadBtn.removeAttribute('aria-disabled');
    projectId = newProjectId();
    // RM-D: "New design" cleared the screen but not the saved
    // project pointer, so a reload brought the old prototype
    // back as if New had never happened. The old design files
    // stay on disk; only the pointer to them is dropped.
    clearProjectId(cacheKey);
    completedBrief = briefEl.value = refineEl.value = '';
    persistDraft();
    syncDraft();
    clearLog(logEl);
    lastGoodPreview = null;
    clearPreview();
    const emptyEl = bodyEl.querySelector('#dsPreviewEmpty');
    if (emptyEl) emptyEl.textContent = defaultEmptyText;
    previewWidth.value = ['390', '768', '1280'].includes(getSetting('designPreviewWidth'))
      ? getSetting('designPreviewWidth') : '';
    applyPreviewWidth();
    previewWidth.disabled = true;
    refreshBtn.disabled = openBtn.disabled = downloadBtn.disabled = true;
    syncPreviewTitles();
    showPreviewStatus('');
    downloadStatus.hidden = true;
    refineRow.classList.add('hidden');
    showToast({ type: 'info', message: 'New design project started.' });
    briefEl.focus();
  });
  refreshBtn.addEventListener('click', refreshPreview);
  openBtn.addEventListener('click', () => {
    if (inlinePreview) openInlinePreview(inlinePreview);
    else if (!window.open(frame.src, '_blank', 'noopener,noreferrer')) {
      showToast({ type: 'error', title: 'Preview window blocked', message: 'Allow pop-ups for Sangam to open the preview in a new tab.' });
    }
  });
  downloadBtn.addEventListener('click', async () => {
    if (downloadRequest || lifetime.signal.aborted) return;
    // RAM-D: Download stayed live while a generate/refine
    // run was rewriting the design files, so it could save
    // a half-written or earlier design as "HTML downloaded."
    // Refuse plainly until the run finishes.
    if (abort) {
      downloadStatus.hidden = false;
      downloadStatus.textContent = 'Your design is still being made — wait for it to finish, then download. Nothing was downloaded.';
      return;
    }
    const controller = new AbortController();
    downloadRequest = controller;
    const requested = projectId;
    const requestedRunSeq = designRunSeq;
    const signal = AbortSignal.any([lifetime.signal, controller.signal]);
    downloadBtn.setAttribute('aria-disabled', 'true');
    downloadStatus.hidden = false;
    downloadStatus.textContent = 'Preparing HTML download…';
    try {
      // Round S-B: the download was the bare index.html, so a
      // design split into style.css / app.js / pictures opened
      // broken from disk — its own files stayed behind with no
      // word. Pack local assets into the one file, exactly as
      // the inline preview already does.
      const response = await apiFetch(`${designPath(requested)}?preview=1&inline_assets=1`, { signal, cache: 'no-store', redirect: 'error' });
      const html = await response.blob();
      if (signal.aborted || !frame.isConnected || requested !== projectId) return;
      // RAM judge: a run that started while this fetched may
      // have rewritten the files under it — the blob could be
      // half-written or the earlier design. Refuse it plainly;
      // downloading again after the run gets the finished one.
      if (designRunSeq !== requestedRunSeq) {
        downloadStatus.textContent = 'Your design started changing while the download was preparing, so nothing was downloaded. Wait for it to finish, then download again.';
        return;
      }
      if (!html.size) throw new Error('empty download');
      // RAW-D: a 200 JSON error page saved as index.html;
      // HTML is the real file here, JSON never is.
      if (html.type.startsWith('application/json')
          // RAX-D: problem/xhtml/plain-XML error pages too.
          || html.type.startsWith('application/problem+json')
          || html.type.startsWith('application/problem+xml')
          || html.type.startsWith('application/xhtml+xml')
          || html.type.startsWith('application/xml')
          || html.type.startsWith('text/xml')
          || html.type.startsWith('text/json')  // RAX judge
          || /\+json(;|$)/.test(html.type)
          || /\+xml(;|$)/.test(html.type)) {
        downloadStatus.textContent = 'That file came back as an error page, so nothing was downloaded. Sign in again, then retry.';
        return;
      }
      downloadBlob(html, 'index.html');
      downloadStatus.textContent = 'HTML downloaded.';
    } catch (error) {
      if (!signal.aborted && requested === projectId) downloadStatus.textContent = error?.status === 404
        ? 'Design not found. It may belong to another account. Nothing was downloaded.'
        : 'Could not download HTML. Nothing was downloaded. Try again.';
    } finally {
      if (downloadRequest === controller) {
        downloadRequest = null;
        downloadBtn.removeAttribute('aria-disabled');
      }
    }
  });
  function dispose() {
    persistDraft();
    window.removeEventListener('pagehide', flushPersistOnHide);
    window.removeEventListener('message', onPreviewMessage);
    lifetime.abort();
    abort?.abort();
    clearTimeout(refreshTimer);
    previewResize.disconnect();
    clearPreview();
    account?.signal.removeEventListener('abort', dispose);
  }
  account?.signal.addEventListener('abort', dispose, { once: true });
  if (savedProject) {
    logEl.textContent = 'Refine the saved prototype or start a new design.';
    showCompletedPreview();
  }
  // FIX2-SCREENS: fine pointer only (phone keyboard would cover the tab).
  if (matchMedia('(pointer:fine)').matches && briefEl.getClientRects().length) briefEl.focus();
  return dispose;
}
