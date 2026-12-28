/**
 * Writing Studio — plain writing aids inside Create (Phase 3 P3-6, P3-20).
 *
 * Five small tools in one section:
 *  1. Clean pasted text — strip invisible format characters pasted in
 *     from the web or a PDF, and report how many were removed.
 *  2. Rewrite in a tone — paraphrase / style rewrite via the configured
 *     provider (concise / explanatory / formal / friendly).
 *  3. Citation — build a BibTeX entry from title / authors / year /
 *     venue / type.
 *  4. Rewrite code comments — rewrite only the comments and docstrings
 *     in source code; the backend refuses the result if any code
 *     outside the comments changed.
 *  5. Writing polish (P3-20) — a fast, offline grammar check over a
 *     draft (English only): underlines + suggestions in a preview, with
 *     Accept / Reject per suggestion. The check runs only when you press
 *     "Check writing"; nothing is stored. The checker is a small local
 *     rule set, not a full grammar engine.
 *
 * Plain writing-tool language throughout: this is an ordinary writing aid.
 */
import { apiPost } from '../../shared/http.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';
import {
  copyTextToClipboard, escapeHtml, setWorkspaceDraftStatus,
} from '../../shared/utils.js';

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

// P41-AUTO-AGENT: one idempotency key per rewrite intent, kept
// while the outcome is unknown and rotated after success.
const intentKeys = new Map();
function intentKey(scope) {
  if (!intentKeys.has(scope)) {
    intentKeys.set(scope, globalThis.crypto?.randomUUID?.()
      || `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
  }
  return intentKeys.get(scope);
}
function clearIntentKey(scope) { intentKeys.delete(scope); }

const TONES = [
  { id: 'concise', label: 'Concise' },
  { id: 'explanatory', label: 'Explanatory' },
  { id: 'formal', label: 'Formal' },
  { id: 'friendly', label: 'Friendly' },
];

const PERSONAS = [
  { id: 'concise', label: 'Concise' },
  { id: 'explanatory', label: 'Explanatory' },
  { id: 'tutorial', label: 'Tutorial' },
];

const LANGUAGES = [
  { id: 'python', label: 'Python' },
  { id: 'javascript', label: 'JavaScript / TypeScript' },
  { id: 'java', label: 'Java' },
  { id: 'go', label: 'Go' },
  { id: 'rust', label: 'Rust' },
  { id: 'generic', label: 'Other' },
];

const CITATION_TYPES = [
  { id: 'article', label: 'Journal article' },
  { id: 'book', label: 'Book' },
  { id: 'inproceedings', label: 'Conference paper' },
  { id: 'thesis', label: 'Thesis' },
  { id: 'misc', label: 'Other' },
];

async function copyText(text, button, stale = false) {
  let copied = false;
  try { await copyTextToClipboard(text); copied = true; } catch { /* label below */ }
  if (button) {
    // RAS-D: a second copy inside the feedback window captured
    // "Copied — earlier words" as the button's own label, so
    // it said that forever. Keep the first label and restart
    // the one restore timer.
    if (button.dataset.copyLabel === undefined) {
      button.dataset.copyLabel = button.textContent;
    }
    const label = button.dataset.copyLabel;
    // RAP-D: copying an earlier result said a plain "Copied",
    // like the reader Copy beside it already names stale words
    // in the text. Name them in the feedback too (the copied
    // BibTeX/code itself stays clean).
    button.textContent = copied
      ? (stale ? 'Copied — earlier words' : 'Copied')
      : 'Copy failed — select the text';
    clearTimeout(Number(button.dataset.copyTimer) || undefined);
    button.dataset.copyTimer = String(setTimeout(() => {
      button.textContent = label;
      delete button.dataset.copyLabel;
      delete button.dataset.copyTimer;
    }, 2000));
  }
}

function showError(out, err) {
  out.innerHTML = `<p class="team-error">${escapeHtml(err?.message || String(err))}</p>`;
}

export async function renderWritingStudio(bodyEl) {
  bodyEl.innerHTML = `
    <div class="writing-studio">
      <h3>Writing</h3>
      <p class="settings-hint">Everyday writing tools: clean up pasted text, rewrite a passage
        in a different tone, build a citation, rewrite the comments in a code file,
        or run a quick offline grammar check over a draft.</p>

      <section class="writing-panel" aria-label="Clean pasted text">
        <h4>Clean pasted text</h4>
        <p class="settings-hint">Removes invisible format characters (zero-width spaces and
          friends) that sneak in when text is copied from the web or a PDF.</p>
        <textarea class="provider-key-input writing-textarea" data-ws-purge-input rows="4"
          placeholder="Paste text here…" aria-label="Text to clean"></textarea>
        <div class="writing-actions">
          <button class="btn-primary btn-sm" type="button" data-ws-purge-run>Clean text</button>
          <button class="btn-secondary btn-sm" type="button" data-ws-purge-copy hidden>Copy cleaned text</button>
        </div>
        <p class="settings-hint" data-ws-purge-count role="status"></p>
        <pre class="writing-output" data-ws-purge-out hidden></pre>
      </section>

      <section class="writing-panel" aria-label="Rewrite in a tone">
        <h4>Rewrite in a tone</h4>
        <p class="settings-hint">Rewrites a passage in the tone you pick, keeping the meaning,
          facts and numbers intact. Uses your configured model.</p>
        <textarea class="provider-key-input writing-textarea" data-ws-rewrite-input rows="4"
          placeholder="Text to rewrite…" aria-label="Text to rewrite"></textarea>
        <div class="writing-actions">
          <select class="provider-key-input" data-ws-rewrite-tone aria-label="Tone">
            ${TONES.map((t) => `<option value="${t.id}">${t.label}</option>`).join('')}
          </select>
          <button class="btn-primary btn-sm" type="button" data-ws-rewrite-run>Rewrite</button>
        </div>
        <div data-ws-rewrite-out role="status"></div>
      </section>

      <section class="writing-panel" aria-label="Citation">
        <h4>Citation</h4>
        <p class="settings-hint">Build a BibTeX entry for a source. Authors are comma-separated;
          the citation key is built from the first author, year and title.</p>
        <div class="writing-form">
          <input type="text" class="provider-key-input" data-ws-cite-title placeholder="Title" aria-label="Title">
          <input type="text" class="provider-key-input" data-ws-cite-authors placeholder="Authors (comma-separated, e.g. Jane Doe, John Smith)" aria-label="Authors">
          <input type="number" class="provider-key-input" data-ws-cite-year placeholder="Year" aria-label="Year" min="1000" max="2100">
          <input type="text" class="provider-key-input" data-ws-cite-venue placeholder="Journal / publisher / venue (optional)" aria-label="Venue">
          <select class="provider-key-input" data-ws-cite-type aria-label="Type">
            ${CITATION_TYPES.map((t) => `<option value="${t.id}">${t.label}</option>`).join('')}
          </select>
        </div>
        <div class="writing-actions">
          <button class="btn-primary btn-sm" type="button" data-ws-cite-run>Build citation</button>
        </div>
        <div data-ws-cite-out role="status"></div>
      </section>

      <section class="writing-panel" aria-label="Rewrite code comments">
        <h4>Rewrite code comments</h4>
        <p class="settings-hint">Rewrites only the comments and docstrings in a code file — the
          code itself is checked afterwards and the rewrite is refused if anything
          outside the comments changed.</p>
        <textarea class="provider-key-input writing-textarea writing-code" data-ws-comments-input rows="8"
          placeholder="Paste source code here…" aria-label="Source code"></textarea>
        <div class="writing-actions">
          <select class="provider-key-input" data-ws-comments-language aria-label="Language">
            ${LANGUAGES.map((l) => `<option value="${l.id}">${l.label}</option>`).join('')}
          </select>
          <select class="provider-key-input" data-ws-comments-persona aria-label="Comment style">
            ${PERSONAS.map((p) => `<option value="${p.id}">${p.label}</option>`).join('')}
          </select>
          <button class="btn-primary btn-sm" type="button" data-ws-comments-run>Rewrite comments</button>
        </div>
        <div data-ws-comments-out role="status"></div>
      </section>

      <section class="writing-panel" aria-label="Writing polish">
        <h4>Writing polish</h4>
        <p class="settings-hint">Runs a fast, offline grammar check over a draft — English
          only — and shows underlines with a suggestion for each issue. Nothing
          leaves this machine and nothing runs until you press "Check writing".
          Accept a suggestion to apply its fix; reject it to dismiss it. This
          draft is not kept on this device, so Sangam will ask before you leave
          with words here. This is
          a small rule-based check, not a full grammar engine: it catches
          repeated words, common typos, spacing and punctuation slips, and a
          few agreement errors, and flags confusion candidates for you to judge.</p>
        <textarea class="provider-key-input writing-textarea" data-ws-polish-input rows="6"
          placeholder="Paste a draft here…" aria-label="Draft to polish"></textarea>
        <div class="writing-count-row">
          <span class="settings-hint" data-ws-word-count role="status">0 words · 0 characters</span>
          <label>Word target (optional)
            <input type="number" class="provider-key-input" data-ws-word-target min="1" placeholder="500" aria-label="Word target">
          </label>
        </div>
        <div class="writing-actions">
          <button class="btn-primary btn-sm" type="button" data-ws-polish-run>Check writing</button>
          <button class="btn-secondary btn-sm" type="button" data-ws-polish-accept-all hidden>Accept all fixes</button>
        </div>
        <p class="settings-hint" data-ws-polish-status role="status"></p>
        <div class="writing-output" data-ws-polish-preview hidden></div>
        <div data-ws-polish-list></div>
      </section>

      <section class="writing-panel" aria-label="Reader pass">
        <h4>Reader pass</h4>
        <p class="settings-hint">A simulated-reader scaffold over your draft: what a skimmer
          sees first, where attention is at risk passage by passage, and where a reader
          may stop. Report only — it never rewrites a word, and it is not a real reader.</p>
        <input type="text" class="provider-key-input" data-ws-reader-audience
          placeholder="Who is it for? (e.g. backend engineers)" aria-label="Audience">
        <textarea class="provider-key-input writing-textarea" data-ws-reader-input rows="6"
          placeholder="Paste a draft here…" aria-label="Draft for reader pass"></textarea>
        <div class="writing-actions">
          <button class="btn-primary btn-sm" type="button" data-ws-reader-run>Run reader pass</button>
        </div>
        <div data-ws-reader-out role="status"></div>
      </section>
    </div>`;

  const $ = (sel) => bodyEl.querySelector(sel);

  // RAB-D: typed words in these tools vanished on reload with
  // no warning (measured desktop + 390px), and closing the tab
  // never asked. Keep them on this device, account-scoped like
  // chat drafts, and mark the tab dirty so close asks first.
  // RAF-D: the word target beside the polish draft reset on
  // reload; keep the target (a number, not the words).
  // The polish draft is deliberately NOT kept: that panel
  // promises nothing is stored, so its words stay in memory
  // only. RAC-D: tone/citation/language/style picks were the
  // RAB-D residual — they reset on reload beside kept words
  // (measured: friendly tone came back concise). Keep them too.
  const draftFields = '[data-ws-purge-input], [data-ws-rewrite-input], '
    + '[data-ws-rewrite-tone], [data-ws-cite-title], '
    + '[data-ws-cite-authors], [data-ws-cite-year], '
    + '[data-ws-cite-venue], [data-ws-cite-type], '
    + '[data-ws-comments-input], [data-ws-comments-language], '
    + '[data-ws-comments-persona], '
    + '[data-ws-reader-audience], [data-ws-reader-input], '
    + '[data-ws-word-target]';
  // RAK-D: the polish draft stays unstored (above), but it
  // never marked the tab dirty or asked before leaving, so a
  // reload/close lost those words silently. Words there now
  // warn on unload; the kept drafts need no such warning
  // because reload brings them back.
  const syncDraft = () => {
    const polishWords = bodyEl
      .querySelector('[data-ws-polish-input]').value.trim() !== '';
    const keptDirty = [...bodyEl.querySelectorAll(draftFields)]
      .some((el) => (el.tagName === 'SELECT'
        ? el.value !== (el.querySelector('option[selected]')?.value
          ?? el.options[0]?.value ?? '')
        : el.value.trim() !== ''));
    setWorkspaceDraftStatus(bodyEl, keptDirty || polishWords,
      { warnOnUnload: polishWords });
  };
  bodyEl.addEventListener('input', syncDraft);
  bodyEl.addEventListener('change', syncDraft);
  wireFormDraft(bodyEl, 'writing', {
    only: draftFields, max: 200000, onRestore: syncDraft,
  });

  // RAO-D: a result was named stale only when words changed
  // while it ran. Editing after it landed left the earlier
  // result (and its Copy button) standing as current. Each
  // shown result keeps its snapshot; later edits name it the
  // earlier words, and editing back clears the word.
  function watchResultStale(panel, fields, snapshotOf, apply) {
    const watcher = { panel, snapshot: null, snapshotOf, apply };
    const sync = () => {
      if (watcher.snapshot !== null) {
        watcher.apply(snapshotOf() !== watcher.snapshot);
      }
    };
    for (const sel of fields) {
      $(sel).addEventListener('input', sync);
      $(sel).addEventListener('change', sync);
    }
    return watcher;
  }
  const staleNoteIn = (out) => (stale) => {
    out.querySelector('[data-ws-stale-note]')?.remove();
    if (stale) {
      out.insertAdjacentHTML('beforeend',
        '<p class="settings-hint" data-ws-stale-note>That result '
        + 'is for the earlier words — your newer edits were not '
        + 'included. Run it again for the current words.</p>');
    }
  };
  const readerWatcher = watchResultStale('reader',
    ['[data-ws-reader-input]', '[data-ws-reader-audience]'],
    () => JSON.stringify([ $('[data-ws-reader-input]').value,
      $('[data-ws-reader-audience]').value ]),
    staleNoteIn($('[data-ws-reader-out]')));
  let purgeBaseCount = '';
  const purgeWatcher = watchResultStale('purge',
    ['[data-ws-purge-input]'],
    () => $('[data-ws-purge-input]').value,
    (stale) => {
      if (!$('[data-ws-purge-out]').hidden) {
        $('[data-ws-purge-count]').textContent = purgeBaseCount
          + (stale ? ' That is for the earlier words — clean '
            + 'again for your newer edits.' : '');
      }
    });
  const rewriteWatcher = watchResultStale('rewrite',
    ['[data-ws-rewrite-input]', '[data-ws-rewrite-tone]'],
    () => JSON.stringify([ $('[data-ws-rewrite-input]').value,
      $('[data-ws-rewrite-tone]').value ]),
    staleNoteIn($('[data-ws-rewrite-out]')));
  const citeWatcher = watchResultStale('cite',
    ['[data-ws-cite-title]', '[data-ws-cite-authors]',
      '[data-ws-cite-year]', '[data-ws-cite-venue]',
      '[data-ws-cite-type]'],
    () => JSON.stringify([ $('[data-ws-cite-title]').value.trim(),
      $('[data-ws-cite-authors]').value,
      $('[data-ws-cite-year]').value.trim(),
      $('[data-ws-cite-venue]').value.trim(),
      $('[data-ws-cite-type]').value ]),
    staleNoteIn($('[data-ws-cite-out]')));
  const commentsWatcher = watchResultStale('comments',
    ['[data-ws-comments-input]', '[data-ws-comments-language]',
      '[data-ws-comments-persona]'],
    () => JSON.stringify([ $('[data-ws-comments-input]').value,
      $('[data-ws-comments-language]').value,
      $('[data-ws-comments-persona]').value ]),
    staleNoteIn($('[data-ws-comments-out]')));

  // ---- 6. Reader pass (P3-75): report-only, never rewrites.
  let readerBusy = false;
  $('[data-ws-reader-run]').addEventListener('click', async (ev) => {
    if (readerBusy) return;
    const btn = ev.currentTarget;
    const out = $('[data-ws-reader-out]');
    const text = $('[data-ws-reader-input]').value;
    const audience = $('[data-ws-reader-audience]').value;
    if (!text.trim()) { readerWatcher.snapshot = null; out.innerHTML = '<p class="settings-hint">Paste a draft first.</p>'; markInvalid($('[data-ws-reader-input]')); return; }
    readerBusy = true; btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Reading your draft…</p>';
    try {
      const data = await (await apiPost('/writing/first-reader', { text, audience })).json();
      const rows = (data.attention || []).map((a) =>
        `<div class="kn-mem-row"><strong>Passage ${a.passage}</strong> (${a.words} words)` +
        `${a.flags?.length ? ` — ${escapeHtml(a.flags.join(', '))}` : ''}` +
        `<p class="settings-hint">${escapeHtml(a.preview || '')}</p></div>`).join('');
      const quit = data.quit_risk_passages || [];
      const stale = $('[data-ws-reader-input]').value !== text
        || $('[data-ws-reader-audience]').value !== audience;
      out.innerHTML = `<p class="settings-hint">Skim view: ${escapeHtml(data.skim?.title || '(no title)')} · ` +
        `${data.skim?.word_count ?? 0} words` +
        `${quit.length ? ` · quit-risk passages: ${quit.join(', ')}` : ' · no quit-risk passages'}` +
        `</p>${rows}<p class="settings-hint">${escapeHtml(data.note || '')}</p>`
        // RAL-D: every other result here offers Copy; the
        // reader report had to be selected by hand, passage
        // by passage. Copy the whole shown report.
        + `<div class="writing-actions">
          <button class="btn-secondary btn-sm" type="button" data-ws-reader-copy>Copy reader report</button>
        </div>`;
      readerWatcher.snapshot = JSON.stringify([text, audience]);
      readerWatcher.apply(stale);
      out.querySelector('[data-ws-reader-copy]')
        .addEventListener('click', (ev) => {
          const staleNow = readerWatcher.snapshotOf()
            !== readerWatcher.snapshot;
          const lines = [
            `Reader pass${audience.trim() ? ` for ${audience.trim()}` : ''}`,
            `Skim view: ${data.skim?.title || '(no title)'} · ${data.skim?.word_count ?? 0} words`,
            quit.length ? `Quit-risk passages: ${quit.join(', ')}`
              : 'No quit-risk passages',
            ...(data.attention || []).map((a) =>
              `Passage ${a.passage} (${a.words} words)`
              + `${a.flags?.length ? ` — ${a.flags.join(', ')}` : ''}`
              + `\n${a.preview || ''}`),
            data.note || '',
            ...(staleNow ? ['That result is for the earlier words — your newer edits were not included.'] : []),
          ].filter(Boolean);
          // RAQ-D: feedback names earlier words too, like
          // every other Copy here (the report text already did).
          copyText(lines.join('\n\n'), ev.currentTarget, staleNow);
        });
    } catch (err) { readerWatcher.snapshot = null; showError(out, err); }
    finally { readerBusy = false; btn.disabled = false; if (document.activeElement === document.body) btn.focus(); }
  });

  // ---- 1. Clean pasted text
  let purgeBusy = false;
  $('[data-ws-purge-copy]').addEventListener('click', (ev) => {
    copyText($('[data-ws-purge-out]').textContent, ev.currentTarget,
      purgeWatcher.snapshot !== null
        && purgeWatcher.snapshotOf() !== purgeWatcher.snapshot);
  });
  $('[data-ws-purge-run]').addEventListener('click', async (ev) => {
    if (purgeBusy) return;
    const btn = ev.currentTarget;
    const input = $('[data-ws-purge-input]').value;
    const countEl = $('[data-ws-purge-count]');
    const out = $('[data-ws-purge-out]');
    if (!input.trim()) {
      purgeWatcher.snapshot = null;
      countEl.textContent = 'Paste some text first.';
      out.hidden = true;
      $('[data-ws-purge-copy]').hidden = true;
      markInvalid($('[data-ws-purge-input]'));
      return;
    }
    purgeBusy = true; btn.disabled = true;
    countEl.textContent = 'Cleaning…';
    try {
      const data = await (await apiPost('/writing/purge-invisible', { text: input })).json();
      purgeBaseCount = data.removed_count === 0
        ? 'No invisible characters found — the text is already clean.'
        : `Removed ${data.removed_count} invisible character${data.removed_count === 1 ? '' : 's'}.`;
      purgeWatcher.snapshot = input;
      countEl.textContent = purgeBaseCount
        + ($('[data-ws-purge-input]').value !== input
          ? ' That is for the earlier words — clean again for your newer edits.' : '');
      out.hidden = false;
      out.textContent = data.cleaned_text;
      // RAK-D: every other result here offers Copy; the
      // cleaned words had to be selected by hand. Copy exactly
      // what is shown (the count above names stale words), and
      // offer nothing when cleaning left no words at all.
      $('[data-ws-purge-copy]').hidden = !data.cleaned_text;
    } catch (err) {
      purgeWatcher.snapshot = null;
      out.hidden = true;
      $('[data-ws-purge-copy]').hidden = true;
      countEl.textContent = `Could not clean the text: ${err?.message || err} Your words are unchanged — try again.`;
    } finally { purgeBusy = false; btn.disabled = false; if (document.activeElement === document.body) btn.focus(); }
  });

  // ---- 2. Rewrite in a tone
  $('[data-ws-rewrite-run]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const input = $('[data-ws-rewrite-input]').value;
    const tone = $('[data-ws-rewrite-tone]').value;
    const out = $('[data-ws-rewrite-out]');
    if (!input.trim()) {
      rewriteWatcher.snapshot = null;
      out.innerHTML = '<p class="team-error">Enter some text to rewrite.</p>';
      markInvalid($('[data-ws-rewrite-input]'));
      return;
    }
    btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Rewriting…</p>';
    try {
      const scope = `writing-rewrite:${tone}:${input}`;
      const data = await (await apiPost('/writing/rewrite', {
        text: input, tone, idempotency_key: intentKey(scope),
      })).json();
      clearIntentKey(scope);
      // RAT-D: an empty rewrite showed a blank result whose Copy
      // copied nothing and said a plain "Copied".
      if (!String(data.rewritten_text || '').trim()) {
        rewriteWatcher.snapshot = null;
        out.innerHTML = '<p class="team-error">The rewrite came back empty, so there is nothing to copy. Your words are unchanged — try again.</p>';
        return;
      }
      out.innerHTML = `
        <pre class="writing-output">${escapeHtml(data.rewritten_text)}</pre>
        <div class="writing-actions">
          <button class="btn-secondary btn-sm" type="button" data-ws-rewrite-copy aria-label="Copy the rewrite">Copy</button>
        </div>`;
      rewriteWatcher.snapshot = JSON.stringify([input, tone]);
      rewriteWatcher.apply(rewriteWatcher.snapshotOf()
        !== rewriteWatcher.snapshot);
      out.querySelector('[data-ws-rewrite-copy]').addEventListener('click', (ev) => {
        copyText(data.rewritten_text, ev.currentTarget,
          rewriteWatcher.snapshotOf() !== rewriteWatcher.snapshot);
      });
    } catch (err) {
      rewriteWatcher.snapshot = null;
      showError(out, err);
    } finally {
      btn.disabled = false;
      if (document.activeElement === document.body) btn.focus();
    }
  });

  // ---- 3. Citation
  let citeBusy = false;
  $('[data-ws-cite-run]').addEventListener('click', async (ev) => {
    if (citeBusy) return;
    const btn = ev.currentTarget;
    const title = $('[data-ws-cite-title]').value.trim();
    const authorsRaw = $('[data-ws-cite-authors]').value;
    const yearRaw = $('[data-ws-cite-year]').value.trim();
    const venue = $('[data-ws-cite-venue]').value.trim();
    const type = $('[data-ws-cite-type]').value;
    const out = $('[data-ws-cite-out]');
    const authors = authorsRaw.split(',').map((a) => a.trim()).filter(Boolean);
    const year = yearRaw ? Number(yearRaw) : null;
    if (!title) { citeWatcher.snapshot = null; out.innerHTML = '<p class="team-error">Give the citation a title first.</p>'; markInvalid($('[data-ws-cite-title]')); return; }
    if (!authors.length) { citeWatcher.snapshot = null; out.innerHTML = '<p class="team-error">Add at least one author first.</p>'; markInvalid($('[data-ws-cite-authors]')); return; }
    if (yearRaw && (!Number.isInteger(year) || year < 1000 || year > 2100)) { out.innerHTML = '<p class="team-error">The year must be a whole number between 1000 and 2100, like 2026.</p>'; markInvalid($('[data-ws-cite-year]')); return; }
    const snapshot = JSON.stringify(
      [title, authorsRaw, yearRaw, venue, type]);
    citeBusy = true; btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Building citation…</p>';
    try {
      const data = await (await apiPost('/writing/citation', {
        title, authors, year, venue, type,
      })).json();
      // RAU-D: an empty citation showed a blank result whose
      // Copy BibTeX copied nothing and said a plain "Copied"
      // (rewrite/comments twins, RAT-D).
      if (!String(data.bibtex || '').trim()) {
        citeWatcher.snapshot = null;
        out.innerHTML = '<p class="team-error">The citation came back empty, so there is nothing to copy. Your words are unchanged — try again.</p>';
        return;
      }
      out.innerHTML = `
        <pre class="writing-output writing-code">${escapeHtml(data.bibtex)}</pre>
        <div class="writing-actions">
          <button class="btn-secondary btn-sm" type="button" data-ws-cite-copy>Copy BibTeX</button>
        </div>`;
      citeWatcher.snapshot = snapshot;
      citeWatcher.apply(citeWatcher.snapshotOf() !== snapshot);
      out.querySelector('[data-ws-cite-copy]').addEventListener('click', (ev) => {
        copyText(data.bibtex, ev.currentTarget,
          citeWatcher.snapshotOf() !== citeWatcher.snapshot);
      });
    } catch (err) {
      citeWatcher.snapshot = null;
      showError(out, err);
    } finally { citeBusy = false; btn.disabled = false; if (document.activeElement === document.body) btn.focus(); }
  });

  // ---- 4. Rewrite code comments
  $('[data-ws-comments-run]').addEventListener('click', async (ev) => {
    const btn = ev.currentTarget;
    if (btn.disabled) return;
    const code = $('[data-ws-comments-input]').value;
    const language = $('[data-ws-comments-language]').value;
    const persona = $('[data-ws-comments-persona]').value;
    const out = $('[data-ws-comments-out]');
    if (!code.trim()) {
      commentsWatcher.snapshot = null;
      out.innerHTML = '<p class="team-error">Paste some source code first.</p>';
      markInvalid($('[data-ws-comments-input]'));
      return;
    }
    btn.disabled = true;
    out.innerHTML = '<p class="settings-hint">Rewriting comments…</p>';
    try {
      const scope = `writing-comments:${persona}:${language}:${code}`;
      const data = await (await apiPost('/writing/rewrite-comments', {
        code, persona, language, idempotency_key: intentKey(scope),
      })).json();
      clearIntentKey(scope);
      // RAT-D: same empty-result refusal as the rewrite above.
      if (!String(data.code || '').trim()) {
        commentsWatcher.snapshot = null;
        out.innerHTML = '<p class="team-error">The comment rewrite came back empty, so there is nothing to copy. Your code is unchanged — try again.</p>';
        return;
      }
      out.innerHTML = `
        <p class="settings-hint">Code outside the comments verified unchanged.</p>
        <pre class="writing-output writing-code">${escapeHtml(data.code)}</pre>
        <div class="writing-actions">
          <button class="btn-secondary btn-sm" type="button" data-ws-comments-copy aria-label="Copy the comments">Copy</button>
        </div>`;
      commentsWatcher.snapshot = JSON.stringify(
        [code, language, persona]);
      commentsWatcher.apply(commentsWatcher.snapshotOf()
        !== commentsWatcher.snapshot);
      out.querySelector('[data-ws-comments-copy]').addEventListener('click', (ev) => {
        copyText(data.code, ev.currentTarget,
          commentsWatcher.snapshotOf() !== commentsWatcher.snapshot);
      });
    } catch (err) {
      commentsWatcher.snapshot = null;
      showError(out, err);
    } finally {
      btn.disabled = false;
      if (document.activeElement === document.body) btn.focus();
    }
  });

  // ---- 5. Writing polish (P3-20)
  // Diagnostics + code actions: the check returns suggestions with spans
  // and replacements; Accept applies one (or all fixes at once) through
  // /writing/polish/apply and the panel re-runs the check so offsets
  // stay fresh. Reject remembers (rule, quote) for this panel session so
  // a re-check after an accept does not resurrect it; an explicit
  // "Check writing" click starts a fresh check and clears the set.
  // P8-DESIGN-1 word-count control: live, deterministic, no model.
  // Reading time assumes ~200 words a minute and says so.
  function updateWordCount() {
    const text = $('[data-ws-polish-input]').value;
    const words = (text.match(/\S+/g) || []).length;
    const target = Number($('[data-ws-word-target]').value) || 0;
    const mins = words ? Math.max(1, Math.round(words / 200)) : 0;
    let label = `${words} word${words === 1 ? '' : 's'} · ${text.length} characters`;
    if (words) label += ` · about ${mins} min to read`;
    if (target > 0) {
      label += words >= target
        ? ` · target reached (${words} of ${target} words)`
        : ` · ${words} of ${target} words (${target - words} to go)`;
    }
    $('[data-ws-word-count]').textContent = label;
  }
  $('[data-ws-polish-input]').addEventListener('input', updateWordCount);
  $('[data-ws-word-target]').addEventListener('input', updateWordCount);
  updateWordCount();

  let polishSuggestions = [];
  let polishDismissed = new Set();
  let polishBusy = false;
  let checkedText = null;
  function syncPolishBusy() {
    $('[data-ws-polish-run]').disabled = polishBusy;
    $('[data-ws-polish-accept-all]').disabled = polishBusy;
    bodyEl.querySelectorAll('[data-polish-accept],[data-polish-reject]')
      .forEach((b) => { b.disabled = polishBusy; });
  }
  $('[data-ws-polish-input]').addEventListener('input', () => {
    if (checkedText !== null && !polishBusy
      && $('[data-ws-polish-input]').value !== checkedText) {
      // RAP-D: a clean check ("No issues found") is a result
      // too — it stood over newer edits because only a check
      // with suggestions was cleared.
      const hadSuggestions = polishSuggestions.length > 0;
      polishSuggestions = [];
      checkedText = null;
      $('[data-ws-polish-status]').textContent = hadSuggestions
        ? 'Draft changed since the check, so the old suggestions were cleared. Press Check writing again.'
        : 'That check was for the earlier words — press Check writing again for the current draft.';
      polishRender();
    }
  });
  const polishKey = (s) => `${s.rule}|${s.quote}`;
  const polishVisible = () => polishSuggestions.filter((s) => !polishDismissed.has(polishKey(s)));

  function polishRender() {
    syncDraft();
    const activeId = document.activeElement?.dataset?.polishAccept
      || document.activeElement?.dataset?.polishReject || null;
    const activeKind = document.activeElement?.dataset?.polishAccept ? 'accept' : 'reject';
    updateWordCount();
    const preview = $('[data-ws-polish-preview]');
    const list = $('[data-ws-polish-list]');
    const acceptAll = $('[data-ws-polish-accept-all]');
    const input = $('[data-ws-polish-input]').value;
    const visible = polishVisible();
    if (!visible.length) {
      preview.hidden = true;
      preview.innerHTML = '';
      list.innerHTML = '';
      acceptAll.hidden = true;
      if (activeId) $('[data-ws-polish-run]').focus();
      return;
    }
    // Preview with underlines. Suggestions are non-overlapping and in
    // offset order, so a single left-to-right walk renders them all.
    let html = '';
    let pos = 0;
    for (const s of visible) {
      html += escapeHtml(input.slice(pos, s.offset));
      html += `<span class="polish-underline ${s.kind === 'fix' ? 'polish-fix' : 'polish-review'}" data-polish-id="${escapeHtml(s.id)}">${escapeHtml(input.slice(s.offset, s.offset + s.length))}</span>`;
      pos = s.offset + s.length;
    }
    html += escapeHtml(input.slice(pos));
    preview.hidden = false;
    preview.innerHTML = html;
    acceptAll.hidden = !visible.some((s) => s.kind === 'fix');
    list.innerHTML = visible.map((s) => `
      <div class="polish-suggestion" data-polish-item="${escapeHtml(s.id)}">
        <p><span class="polish-quote">${escapeHtml(s.quote)}</span> — ${escapeHtml(s.message)}</p>
        ${s.replacement != null
          ? `<p class="settings-hint">Suggested fix: ${s.replacement === '' ? 'remove it' : `“${escapeHtml(s.replacement)}”`}</p>`
          : '<p class="settings-hint">No automatic fix — review this yourself.</p>'}
        <div class="writing-actions">
          <button class="btn-secondary btn-sm" type="button" data-polish-accept="${escapeHtml(s.id)}" aria-label="Accept suggestion for ${escapeHtml(s.quote)}">Accept</button>
          <button class="btn-secondary btn-sm" type="button" data-polish-reject="${escapeHtml(s.id)}" aria-label="Reject suggestion for ${escapeHtml(s.quote)}">Reject</button>
        </div>
      </div>`).join('');
    list.querySelectorAll('[data-polish-accept]').forEach((btn) => {
      btn.addEventListener('click', () => polishAccept(btn.dataset.polishAccept));
    });
    list.querySelectorAll('[data-polish-reject]').forEach((btn) => {
      btn.addEventListener('click', () => polishReject(btn.dataset.polishReject));
    });
    syncPolishBusy();
    if (activeId) {
      const next = list.querySelector(`[data-polish-${activeKind}="${CSS.escape(activeId)}"]`)
        || list.querySelector('[data-polish-accept]');
      (next || $('[data-ws-polish-run]')).focus();
    }
  }

  async function polishCheck(keepDismissed = false) {
    if (polishBusy) return;
    const input = $('[data-ws-polish-input]').value;
    const status = $('[data-ws-polish-status]');
    if (!input.trim()) {
      status.textContent = 'Paste a draft first.';
      markInvalid($('[data-ws-polish-input]'));
      return;
    }
    if (!keepDismissed) polishDismissed = new Set();
    polishBusy = true; syncPolishBusy();
    status.textContent = 'Checking…';
    try {
      const data = await (await apiPost('/writing/polish', { text: input })).json();
      if ($('[data-ws-polish-input]').value !== input) {
        polishSuggestions = []; checkedText = null;
        status.textContent = 'Your draft changed while checking, so those suggestions were not shown. Press Check writing again for the current words.';
        polishRender();
        return;
      }
      checkedText = input;
      polishSuggestions = data.suggestions || [];
      const visible = polishVisible();
      const fixes = visible.filter((s) => s.kind === 'fix').length;
      const reviews = visible.length - fixes;
      status.textContent = visible.length === 0
        ? 'No issues found — the check leaves this draft alone.'
        : `Found ${visible.length} suggestion${visible.length === 1 ? '' : 's'} `
          + `(${fixes} fix${fixes === 1 ? '' : 'es'}, ${reviews} to review).`;
      polishRender();
    } catch (err) {
      status.textContent = `Could not check the draft: ${err?.message || err} Your words are unchanged — try again.`;
    } finally { polishBusy = false; syncPolishBusy(); }
  }

  async function polishAccept(id) {
    if (polishBusy) return;
    const s = polishSuggestions.find((x) => x.id === id);
    if (!s) return;
    const status = $('[data-ws-polish-status]');
    if (s.kind !== 'fix') {
      // Review-only: Accept marks it reviewed; the text is unchanged.
      polishDismissed.add(polishKey(s));
      status.textContent = 'Marked as reviewed — the text is unchanged.';
      polishRender();
      return;
    }
    const snapshot = $('[data-ws-polish-input]').value;
    polishBusy = true; syncPolishBusy();
    try {
      const data = await (await apiPost('/writing/polish/apply', {
        text: snapshot, accepted: [s],
      })).json();
      if ($('[data-ws-polish-input]').value !== snapshot) {
        polishSuggestions = []; checkedText = null;
        status.textContent = 'Your newer words were kept, so that fix was not applied. Press Check writing again.';
        polishRender();
        return;
      }
      if (!data.text?.trim()) {
        // RAV-D: an empty reply replaced the whole draft
        // with nothing and said "Applied".
        status.textContent = 'That fix came back empty, so your draft is unchanged. Press Check writing again.';
      } else if (data.skipped?.length) {
        status.textContent = 'That fix no longer matches the text — re-run the check.';
      } else {
        $('[data-ws-polish-input]').value = data.text;
        checkedText = data.text;
        status.textContent = `Applied: ${s.quote} → ${s.replacement === '' ? '(removed)' : s.replacement}.`;
      }
    } catch (err) {
      status.textContent = `Could not apply that fix: ${err?.message || err} Your words are unchanged.`;
      return;
    } finally { polishBusy = false; syncPolishBusy(); }
    await polishCheck(true);
  }

  function polishReject(id) {
    if (polishBusy) return;
    const s = polishSuggestions.find((x) => x.id === id);
    if (!s) return;
    polishDismissed.add(polishKey(s));
    $('[data-ws-polish-status]').textContent = 'Dismissed — the text is unchanged.';
    polishRender();
  }

  async function polishAcceptAll() {
    if (polishBusy) return;
    const fixes = polishVisible().filter((s) => s.kind === 'fix');
    if (!fixes.length) return;
    const status = $('[data-ws-polish-status]');
    const snapshot = $('[data-ws-polish-input]').value;
    polishBusy = true; syncPolishBusy();
    try {
      const data = await (await apiPost('/writing/polish/apply', {
        text: snapshot, accepted: fixes,
      })).json();
      if ($('[data-ws-polish-input]').value !== snapshot) {
        polishSuggestions = []; checkedText = null;
        status.textContent = 'Your newer words were kept, so those fixes were not applied. Press Check writing again.';
        polishRender();
        return;
      }
      if (!data.text?.trim()) {
        // RAV-D: same empty-reply guard as one fix above.
        status.textContent = 'Those fixes came back empty, so your draft is unchanged. Press Check writing again.';
        polishRender();
        return;
      }
      $('[data-ws-polish-input]').value = data.text;
      checkedText = data.text;
      status.textContent = `Applied ${data.applied_count} fix${data.applied_count === 1 ? '' : 'es'}`
        + (data.skipped?.length ? `, ${data.skipped.length} skipped.` : '.');
    } catch (err) {
      status.textContent = `Could not apply those fixes: ${err?.message || err} Your words are unchanged.`;
      return;
    } finally { polishBusy = false; syncPolishBusy(); }
    await polishCheck(true);
  }

  $('[data-ws-polish-run]').addEventListener('click', () => polishCheck(false));
  $('[data-ws-polish-accept-all]').addEventListener('click', polishAcceptAll);
}
