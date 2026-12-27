/**
 * File-change preview for approvals (Round Z, Lane B).
 *
 * Before a person allows Sangam to write, edit or delete a file,
 * the approval must say WHICH folder, WHICH file, and show a plain
 * unified diff of what will change. This module is lazy: it is only
 * imported by the approval strip, the run log and Settings, never
 * by first load.
 *
 * Server-built approval field (docs/planning/ROUNDZ_FOLDER_UI.md):
 *   item.file_change = { path, folder, mode, diff, is_new,
 *                        truncated, outside_workspace, note }
 * sent on both approval paths (chat tray + code-agent inbox /
 * run log), diff bounded, secret-shaped targets excluded.
 * Fallbacks (older steps): item.diff / item.summary.diff, or a
 * diff built from item.tool_args — a content-only write fallback
 * is labelled new-text-only, never shown as if everything were
 * an addition to an empty file. When no diff can be built the
 * preview says so plainly instead of letting a blind Allow look
 * informed.
 */
import { escapeHtml } from './utils.js';

const WRITE_TOOLS = new Set([
  'write_file', 'edit_file', 'delete_file', 'remove_file',
  'create_file', 'append_file',
]);
const MAX_DIFF_CHARS = 20000;
const MAX_DIFF_LINES = 400;

export function isFileWriteTool(tool) {
  const raw = String(tool || '').trim().toLowerCase();
  const tail = raw.split(/[.:]/).pop().replace(/-/g, '_');
  return WRITE_TOOLS.has(tail);
}

/** File writes/deletes always ask — the UI never offers Always. */
export function canAlwaysAllow(tool, backendCanAlways) {
  if (isFileWriteTool(tool)) return false;
  return !!backendCanAlways;
}

function asObject(value) {
  if (value && typeof value === 'object') return value;
  if (typeof value === 'string') {
    const match = value.match(/\{[\s\S]*\}/);
    if (match) {
      try { return JSON.parse(match[0]); } catch { return null; }
    }
  }
  return null;
}

function firstString(...values) {
  for (const value of values) {
    if (typeof value === 'string' && value.trim()) return value.trim();
  }
  return '';
}

export function parentFolder(path) {
  const raw = String(path || '').trim();
  if (!raw) return '';
  const cut = Math.max(raw.lastIndexOf('/'), raw.lastIndexOf('\\'));
  if (cut < 0) return '';
  if (cut === 0) return raw.slice(0, 1);
  // Keep a Windows drive root readable: C:\file.txt -> C:\
  if (cut === 2 && /^[A-Za-z]:/.test(raw)) return raw.slice(0, 3);
  return raw.slice(0, cut);
}

function splitLines(text) {
  const raw = String(text ?? '');
  if (!raw) return [];
  const lines = raw.split(/\r\n|\r|\n/);
  if (lines.length && lines[lines.length - 1] === '') lines.pop();
  return lines;
}

/**
 * Plain unified diff (--- before / +++ after / @@ / - / + / context).
 * Bounded: very large inputs fall back to common prefix/suffix trim
 * so the browser never runs a huge LCS table on an approval card.
 */
export function buildUnifiedDiff(oldText, newText, path = 'file') {
  const before = splitLines(oldText);
  const after = splitLines(newText);
  const header = [`--- before: ${path}`, `+++ after: ${path}`];
  if (!before.length && !after.length) {
    return [...header, '@@ no text change @@'].join('\n');
  }
  let ops;
  if (before.length * after.length <= 120000) {
    // LCS table, small inputs only.
    const dp = Array.from({ length: before.length + 1 },
      () => new Uint32Array(after.length + 1));
    for (let i = before.length - 1; i >= 0; i -= 1) {
      for (let j = after.length - 1; j >= 0; j -= 1) {
        dp[i][j] = before[i] === after[j]
          ? dp[i + 1][j + 1] + 1
          : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    ops = [];
    let i = 0; let j = 0;
    while (i < before.length && j < after.length) {
      if (before[i] === after[j]) { ops.push([' ', before[i]]); i += 1; j += 1; }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { ops.push(['-', before[i]]); i += 1; }
      else { ops.push(['+', after[j]]); j += 1; }
    }
    while (i < before.length) { ops.push(['-', before[i]]); i += 1; }
    while (j < after.length) { ops.push(['+', after[j]]); j += 1; }
  } else {
    let start = 0;
    while (start < before.length && start < after.length
        && before[start] === after[start]) start += 1;
    let endB = before.length; let endA = after.length;
    while (endB > start && endA > start
        && before[endB - 1] === after[endA - 1]) { endB -= 1; endA -= 1; }
    ops = [
      ...before.slice(0, start).map((line) => [' ', line]),
      ...before.slice(start, endB).map((line) => ['-', line]),
      ...after.slice(start, endA).map((line) => ['+', line]),
      ...before.slice(endB).map((line) => [' ', line]),
    ];
  }
  // Keep 3 context lines around changes; collapse long unchanged runs.
  const keep = new Set();
  ops.forEach(([kind], idx) => {
    if (kind === ' ') return;
    for (let k = Math.max(0, idx - 3);
      k <= Math.min(ops.length - 1, idx + 3); k += 1) keep.add(k);
  });
  const body = [`@@ -${before.length} +${after.length} @@`];
  let skipped = 0;
  ops.forEach(([kind, line], idx) => {
    if (keep.has(idx)) {
      if (skipped) { body.push(`… ${skipped} unchanged line${skipped === 1 ? '' : 's'} …`); skipped = 0; }
      body.push(`${kind}${line}`);
    } else skipped += 1;
  });
  if (skipped) body.push(`… ${skipped} unchanged line${skipped === 1 ? '' : 's'} …`);
  return [...header, ...body].join('\n');
}

export function diffCounts(diff) {
  let added = 0; let removed = 0;
  for (const line of String(diff || '').split('\n')) {
    if (line.startsWith('+') && !line.startsWith('+++')) added += 1;
    else if (line.startsWith('-') && !line.startsWith('---')) removed += 1;
  }
  return { added, removed };
}

/**
 * Normalise whatever the approval carries into one preview shape,
 * or null when this is not a file write/edit/delete at all.
 */
export function extractFileChange(item) {
  if (!item || typeof item !== 'object') return null;
  const tool = item.tool || item.tool_name || '';
  const change = asObject(item.file_change) || asObject(item.change) || {};
  const args = asObject(item.tool_args) || asObject(item.args)
    || asObject(item.args_preview) || {};
  const summary = asObject(item.summary) || {};
  if (!isFileWriteTool(tool) && !Object.keys(change).length) return null;

  const path = firstString(change.path, change.file_path, args.path,
    args.file_path, item.path, item.subject);
  const folder = firstString(change.folder, change.grant_path,
    change.root, args.folder, args.grant_path, item.folder,
    parentFolder(path));
  const mode = firstString(change.mode, change.access, item.grant_mode);
  const isDelete = !!(change.is_delete || change.deleted
    || /delete|remove/.test(String(tool).toLowerCase()));
  const isNew = !!(change.is_new || change.created);

  let diff = firstString(change.diff, item.diff, summary.diff);
  let truncated = !!change.truncated;
  let snippetOnly = false;
  if (!diff) {
    const oldText = change.old_text ?? change.before ?? args.old_text
      ?? args.old_string ?? (isDelete ? (change.content ?? args.content) : undefined);
    const newText = change.new_text ?? change.after ?? args.new_text
      ?? args.new_string ?? (isDelete ? '' : (change.content ?? args.content));
    // A delete with no known content must not fake an empty diff:
    // it falls through to the plain no-preview warning instead.
    const known = isDelete ? typeof oldText === 'string'
      : (typeof oldText === 'string' || typeof newText === 'string');
    if (known) {
      diff = buildUnifiedDiff(oldText || '', newText || '', path || 'file');
      // RZ-E: an overwrite shown from the new content alone is
      // not an all-additions diff — label it honestly.
      snippetOnly = !isDelete && !isNew
        && typeof oldText !== 'string' && typeof newText === 'string';
    }
  }
  if (diff.length > MAX_DIFF_CHARS) {
    diff = diff.slice(0, MAX_DIFF_CHARS);
    truncated = true;
  }
  const lines = diff ? diff.split('\n') : [];
  if (lines.length > MAX_DIFF_LINES) {
    diff = lines.slice(0, MAX_DIFF_LINES).join('\n');
    truncated = true;
  }
  return {
    tool, path, folder, mode, diff, truncated, isNew, isDelete,
    snippetOnly,
    note: firstString(change.note),
    counts: diffCounts(diff),
  };
}

function modeWords(mode) {
  const raw = String(mode || '').toLowerCase();
  if (raw.includes('write')) return 'read + write';
  if (raw.includes('read')) return 'read only';
  return '';
}

/** Escaped HTML preview block for an approval card. */
export function fileChangePreviewHtml(item) {
  const change = extractFileChange(item);
  if (!change) return '';
  const verb = change.isDelete ? 'Delete this file'
    : change.isNew ? 'Create this file' : 'Change this file';
  const where = [
    change.folder ? `Folder: ${change.folder}` : 'Folder: a folder you allowed',
    modeWords(change.mode) ? `(${modeWords(change.mode)})` : '',
  ].filter(Boolean).join(' ');
  const fileLine = change.path ? `File: ${change.path}` : 'File: not named';
  const counts = change.diff
    ? ` · +${change.counts.added} −${change.counts.removed} lines` : '';
  const diffHtml = change.diff
    ? `<pre class="file-diff" tabindex="0" role="region"
         aria-label="Preview of the change, line by line">${change.diff.split('\n').map((line) => {
        const kind = line.startsWith('+') && !line.startsWith('+++') ? 'add'
          : line.startsWith('-') && !line.startsWith('---') ? 'del'
            : line.startsWith('@@') ? 'hunk' : 'ctx';
        return `<span class="file-diff-${kind}">${escapeHtml(line) || ' '}</span>`;
      }).join('\n')}</pre>`
    : `<p class="settings-hint file-diff-missing">Sangam could not show a preview of this change. If you are not sure, tap Deny — nothing
       changes until you allow it.</p>`;
  return `<div class="file-change-preview" data-file-change-preview>
    <p class="file-change-where"><strong>${escapeHtml(verb)}${escapeHtml(counts)}</strong><br>
    <span>${escapeHtml(where)}</span><br><span>${escapeHtml(fileLine)}</span></p>
    ${change.note ? `<p class="settings-hint">${escapeHtml(change.note)}</p>` : ''}
    ${change.snippetOnly ? '<p class="settings-hint">This shows the new text only — Sangam could not show what it replaces here.</p>' : ''}
    ${diffHtml}
    ${change.truncated ? '<p class="settings-hint">Preview shortened — it shows the first part of the change only.</p>' : ''}
    <p class="settings-hint">Writing and deleting always ask you first.
    There is no “Always” for this.</p>
  </div>`;
}
