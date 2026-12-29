/**
 * Folders on this computer (Round Z, Lane B) — Settings section.
 *
 * Plain UI to let Sangam use a folder the person chooses on their
 * own computer: type or paste the folder path (a browser cannot
 * reliably hand Sangam a native folder picker, so path entry +
 * server validation is the honest route), pick read-only or
 * read + write, see every grant, and remove a grant at any time.
 *
 * Real API (docs/planning/ROUNDZ_FOLDER_UI.md):
 *   GET    /folder-grants
 *          -> { grants: [{ id, path, label,
 *                          permission: "read" | "write", exists,
 *                          revoked, created_at, updated_at }],
 *               workspace_root }
 *   POST   /folder-grants/validate { path, permission }
 *          -> { ok, path, exists, is_dir, writable, warnings }
 *   POST   /folder-grants { path, permission, label? }
 *          -> 201 { grant, undo_journal_id, message };
 *             200 with the same shape when the folder was
 *             already shared (adding it again updates it,
 *             never a duplicate)
 *   PATCH  /folder-grants/{id} { permission?, label? }
 *   DELETE /folder-grants/{id}  (revoke; idempotent)
 *
 * Safety words shown in the UI, and enforced by Lane A: the
 * file tools are confined to the workspace + added folders and
 * a write in an added folder always asks (never "Always");
 * command/code tools are NOT confined to added folders — the
 * approval policy is their control, and the words say so
 * plainly (RZ-F). A paired phone cannot widen folder access.
 * Lazy module: loaded only when Settings or Code opens.
 */
import { apiFetch } from '../../shared/http.js';
import { escapeHtml } from '../../shared/utils.js';
import { showToast } from '../../shared/toast.js';
import { showConfirmDialog } from '../../shared/confirm.js';
import { wireFormDraft } from '../../shared/inline_editor_back.js';

const BASES = [
  '/folder-grants',
  ];
let workingBase = null;

export const FOLDER_SAFETY_WORDS = [
  'The file tools can only use Sangam’s own workspace and folders you add here.',
  'Read only means the file tools can look in that folder, but cannot change files there.',
  'Read + write still asks you before every file-tool write in that folder, and shows you the change first. There is no “Always” for writing in a folder you added.',
  'Command and code tools are not confined to added folders: they run on this computer with your own permissions, so your approval settings are the only control. If you set them to “Always” or automatic, an ordinary command that writes a file can run without asking. Sangam recognises common deleting, publishing and sending commands (for example rm, git push and npm publish) and still asks for those every time — but a program or script set to “Always” can itself delete files or send data without a separate ask, because Sangam cannot see inside every program.',
  'A paired phone cannot add folders or widen this access. Only this computer can.',
  'Remove a folder here and the file tools lose access to it straight away. That does not confine command or code tools — use their approval settings for those.',
];

/**
 * Clean a pasted path the way a beginner pastes it (RAA-A,
 * RAB-B): Windows "Copy as path" adds double quotes, a path
 * copied from a document or chat may carry curly “smart”
 * quotes, a folder dragged into a browser gives a file:///
 * address, and a trailing slash is common. All are cleaned to
 * the plain path; the server still checks the cleaned path
 * before anything is shared, so cleaning never bypasses a
 * refusal (root/home/system/data/install stay refused).
 */
const QUOTE_PAIRS = { '"': '"', "'": "'", '“': '”', '‘': '’', '`': '`',
  '„': '“', '‚': '‘', '’': '’', '”': '”', '»': '«', '›': '‹', '《': '》',
  '〔': '〕', '〖': '〗', '❝': '❞', '⟨': '⟩', '〝': '〞',
  '〚': '〛', '〘': '〙', '❮': '❯', '⟦': '⟧', '⟪': '⟫',
  '❰': '❱', '❴': '❵', '⦃': '⦄', '⦅': '⦆', '⁅': '⁆', '❲': '❳', '❬': '❭', '❨': '❩', '❪': '❫',
  '⸢': '⸣', '⸤': '⸥', '⸨': '⸩', '⟬': '⟭', '❛': '❜', '（': '）', '［': '］', '｛': '｝', '﹙': '﹚', '﹛': '﹜', '﹝': '﹞', '｢': '｣', '﹁': '﹂', '﹃': '﹄', '＂': '＂', '＇': '＇', '｀': '｀', '＜': '＞', '﹤': '﹥', '︵': '︶', '︷': '︸', '︹': '︺', '︻': '︼', '︽': '︾', '︿': '﹀', '⁽': '⁾', '₍': '₎', '﹇': '﹈' };  // RBA-B  // RAX-B/judge, RAY-B, RAZ-B
// RAW-B: mixed smart/straight + low quotes both sides.
const RAW_WRAPS = [['‘', '"'], ['"', '‘'], ['“', "'"], ["'", '”'],
  ['‚', '‚'], ['„', '„']];
const rawWrap = (s) => RAW_WRAPS.some(
  ([o, c]) => s[0] === o && s[s.length - 1] === c);

function looksLikeFullPath(text) {
  return ['/', '\\', '~', '%'].includes(text[0])
    || /^[A-Za-z]:[\\/]/.test(text);
}

export function cleanFolderPathInput(raw) {
  // RAH-B: mirror the server cleaning (RAG-B) on the page —
  // invisible characters and bold / angle / paren / bracket
  // wrapping were refused here as a "short name" and never
  // reached the server that already cleans them. ZWJ/ZWNJ stay:
  // they are part of real emoji/script folder names.
  let path = String(raw || '')
    .replace(/[\ufeff\u200b\u2060\u00ad]/g, '').trim();
  // RAN-B: mirror the server's list / sentence / env / cd /
  // label cleaning — those pastes died here as a "short name"
  // and never reached the server that already cleans them.
  // Only when a full path follows, so a relative name is
  // never widened.
  const fullish = (text) => looksLikeFullPath(text)
    || text.startsWith('$');
  // RAU-B: bullet with its space lost, only before a full path.
  path = path.replace(/^•(?=[/\\~%$]|[A-Za-z]:[\\/])/, '');
  // RAO-B: an italic/underscore-bold folder label mirrors the
  // server; the label step below still needs a full path.
  path = path.replace(
    // RAQ-B: "workspace:"/"project folder:" labels,
    // spoiler/CJK wrapping mirror the server.
    /^(?:\*\*|__|\*)((?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location)\s*[:=：]?)(?:\*\*|__|\*)\s*/i,
    '$1 ');
  for (const shape of [
    // RAN judge: mirror the server — quote marker and a
    // "Location: /path" label; a full path must follow.
    /^(?:#{1,6}|[-*+]\s+\[[ xX]\]|[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)]|[\u{1f300}-\u{1faff}\u2600-\u27ff]\ufe0f?)\s+(.+)$/su,
    // RAP-B: table row, "Folder is …", "Use this folder: …",
    // "open /path", "cd /path && ls" and semicolon/arrow
    // labels mirror the server; a full path must follow.
    /^\|(?:[^|]*\|)?\s*([^|]+?)\s*\|$/s,
    /^(?:(?:your|my)\s+)?(?:folder|directory|path|location|workspace)\s+is\s+(.+)$/is,
    /^use\s+this\s+(?:folder|directory|path)\s*(?:\s*(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*)(.+)$/is,
    // RAP judge: "(Folder: /path)" and bullet/numbered
    // label lines mirror the server.
    /^\((?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location)\s*[:=：;|]?\s*(.+)\)$/is,
    /^‹(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs)\s*[:=：;|]?\s*(.+)›$/is,
    // RAT-B: low-quote whole label + project/documents/data
    // labels mirror the server; a full path must follow.
    /^„(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|project\s+path|documents\s+folder|my\s+documents|data\s+folder|local\s+folder|directory\s+path)\s*[:=：;|]?\s*(.+)“$/is,
    // RAU-B: closing-quote whole label + new labels mirror.
    /^’(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|project\s+path|documents\s+folder|my\s+documents|data\s+folder|local\s+folder|directory\s+path|folder\s+address|selected\s+folder|working\s+directory|storage\s+folder|files\s+folder|your\s+folder)\s*[:=：;|]?\s*(.+)’$/is,
    // RAV-B: opening-quote whole label + new labels mirror.
    /^‘(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|project\s+path|documents\s+folder|my\s+documents|data\s+folder|local\s+folder|directory\s+path|folder\s+address|selected\s+folder|working\s+directory|storage\s+folder|files\s+folder|your\s+folder|project\s+directory|main\s+folder|downloads?\s+folder|desktop\s+folder|backup\s+folder|pictures\s+folder)\s*[:=：;|]?\s*(.+)‘$/is,
    // RAW-B: reversed-guillemet whole label + new labels.
    /^»(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|project\s+path|documents\s+folder|my\s+documents|data\s+folder|local\s+folder|directory\s+path|folder\s+address|selected\s+folder|working\s+directory|storage\s+folder|files\s+folder|your\s+folder|project\s+directory|main\s+folder|downloads?\s+folder|desktop\s+folder|backup\s+folder|pictures\s+folder|code\s+folder|app\s+folder|sangam\s+folder|user\s+folder|personal\s+folder|music\s+folder|videos\s+folder)\s*[:=：;|]?\s*(.+)«$/is,
    // RAX-B: fresh-wrap whole label + new labels mirror.
    /^[〔〖❝⟨〝〚〘❮⟦⟪❰❴⦃⦅⁅❲❬❨❪⸢⸤⸨⟬❛（［｛﹙﹛﹝｢﹁﹃＂＇｀＜﹤︵︷︹︻︽︿⁽₍﹇](?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|photos?\s+folder|images?\s+folder|songs?\s+folder|movies?\s+folder|college\s+folder|school\s+folder|office\s+folder|study\s+folder|camera\s+folder|gallery\s+folder|whatsapp\s+folder|code\s+folder|app\s+folder|sangam\s+folder|video\s+folder|picture\s+folder|root\s+folder|folder\s+directory|storage\s+path|audio\s+folder|notes\s+folder|books?\s+folder|exam\s+folder|family\s+folder|file\s+folder|document\s+folder|private\s+folder|media\s+folder|library\s+folder|archive\s+folder|drive\s+folder|target\s+folder|destination\s+folder|source\s+folder|output\s+folder|input\s+folder|uploads?\s+folder|received\s+folder|sent\s+folder|important\s+folder|recent\s+folder|saved\s+folder|secret\s+folder|hidden\s+folder|common\s+folder|team\s+folder|group\s+folder|public\s+folder|allowed\s+folder|approved\s+folder|access\s+folder|granted\s+folder|class\s+folder|(?:primary|official|guest|partner|vendor|agent|developer|internal|external|general|special|custom|our|new|fresh|latest|current|active)\s+folder|(?:chosen|selected|main|home|personal|workspace|team|group|shared|public)\s+directory)\s*[:=：;|]?\s*(.+?)[〕〗❞⟩〞〛〙❯⟧⟫❱❵⦄⦆⁆❳❭❩❫⸣⸥⸩⟭❜）］｝﹚﹜﹞｣﹂﹄＂＇｀＞﹥︶︸︺︼︾﹀⁾₎﹈]$/is,
    /^(?:[-*+•·→➜>▶⇒»›◦▪–—]|\d+[.)])\s+(?:folder(?:\s+path)?|path|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs)\s*(?:[:=：;|]\s*|\s*(?:->|=>|→|➜|⇒)\s*)(.+)$/is,
    /^open\s+(.+)$/is,
    /^(?:export\s+)?[A-Za-z_][A-Za-z0-9_]*_PATH\s*=\s*(.+)$/s,
    /^cd\s+(\S+)\s+&&\s+.+$/is,
    /^cd\s+(.+)$/is,
    /^(?:folder\s+path|path|folder|directory|dir|location|workspace|project\s+folder|chosen\s+folder|folder\s+location|documents|home\s+folder|docs\s+folder|my\s+docs|project\s+path|documents\s+folder|my\s+documents|data\s+folder|local\s+folder|directory\s+path|save\s+folder|workspace\s+folder|work\s+folder|my\s+folder|shared\s+folder|working\s+folder|folder\s+address|selected\s+folder|working\s+directory|storage\s+folder|files\s+folder|your\s+folder|project\s+directory|main\s+folder|downloads?\s+folder|desktop\s+folder|backup\s+folder|pictures\s+folder|code\s+folder|app\s+folder|sangam\s+folder|user\s+folder|personal\s+folder|music\s+folder|videos\s+folder|work\s+directory|photos?\s+folder|images?\s+folder|songs?\s+folder|movies?\s+folder|college\s+folder|school\s+folder|office\s+folder|study\s+folder|camera\s+folder|gallery\s+folder|whatsapp\s+folder|video\s+folder|picture\s+folder|root\s+folder|folder\s+directory|storage\s+path|audio\s+folder|notes\s+folder|books?\s+folder|exam\s+folder|family\s+folder|file\s+folder|document\s+folder|private\s+folder|media\s+folder|library\s+folder|archive\s+folder|drive\s+folder|target\s+folder|destination\s+folder|source\s+folder|output\s+folder|input\s+folder|uploads?\s+folder|received\s+folder|sent\s+folder|important\s+folder|recent\s+folder|saved\s+folder|secret\s+folder|hidden\s+folder|common\s+folder|team\s+folder|group\s+folder|public\s+folder|allowed\s+folder|approved\s+folder|access\s+folder|granted\s+folder|class\s+folder|(?:primary|official|guest|partner|vendor|agent|developer|internal|external|general|special|custom|our|new|fresh|latest|current|active)\s+folder|(?:chosen|selected|main|home|personal|workspace|team|group|shared|public)\s+directory)\s*(?:(?:->|=>|→|➜|⇒)\s*|[:=：;|]\s*|>\s*|[-–—]\s+)(.+)$/is,
  ]) {
    const match = path.match(shape);
    if (match) {
      const inner = match[1].trim().replace(/^["']|["']$/g, '');
      if (fullish(inner)) { path = match[1].trim(); break; }
      // RAP judge: fall through to label shapes (server).
    }
  }
  // RAI-B: markdown link paste ([Docs](/path)) mirrors server.
  const mdLink = path.match(/^\[[^\]]*\]\((.+)\)$/s);
  if (mdLink && (looksLikeFullPath(mdLink[1].trim())
      || mdLink[1].trim().startsWith('$'))) {
    path = mdLink[1].trim();
  }
  // RAH judge: wrapping can nest (**<(/path)>**) — loop the
  // quote + wrapper cleaning like the server, bounded. Only
  // when the inside already looks like a full path (after
  // unwrapping) — a folder really named **x** is untouched.
  const unwrapProbe = (text) => {
    let probe = text;
    for (let i = 0; i < 6; i += 1) {
      let stripped = probe;
      while (stripped.length >= 2
          && (QUOTE_PAIRS[stripped[0]] === stripped[stripped.length - 1]
            // RAV-B: opening quotes on both sides mirror.
            || ('‘“'.includes(stripped[0])
              && stripped[stripped.length - 1] === stripped[0])
            || rawWrap(stripped))) {
        stripped = stripped.slice(1, -1).trim();
      }
      for (const [op, cl] of [['**', '**'], ['__', '__'],
          ['<', '>'], ['(', ')'], ['[', ']'], ['{', '}'], ['«', '»'],
          ['【', '】'], ['~~', '~~'], ['||', '||'],
          ['==', '=='], ['「', '」'], ['『', '』'],
          ['〈', '〉'], ['‹', '›'],
          ['〔', '〕'], ['〖', '〗'], ['❝', '❞'],
          ['⟨', '⟩'], ['〝', '〞'], ['〚', '〛'],
          ['〘', '〙'], ['❮', '❯'], ['⟦', '⟧'], ['⟪', '⟫'],
          ['❰', '❱'], ['❴', '❵'], ['⦃', '⦄'], ['⦅', '⦆'], ['⁅', '⁆'], ['❲', '❳'], ['❬', '❭'], ['❨', '❩'], ['❪', '❫'],
          ['⸢', '⸣'], ['⸤', '⸥'], ['⸨', '⸩'], ['⟬', '⟭'], ['❛', '❜'], ['（', '）'], ['［', '］'], ['｛', '｝'], ['﹙', '﹚'], ['﹛', '﹜'], ['﹝', '﹞'], ['｢', '｣'], ['﹁', '﹂'], ['﹃', '﹄'], ['＂', '＂'], ['＇', '＇'], ['｀', '｀'], ['＜', '＞'], ['﹤', '﹥'], ['︵', '︶'], ['︷', '︸'], ['︹', '︺'], ['︻', '︼'], ['︽', '︾'], ['︿', '﹀'], ['⁽', '⁾'], ['₍', '₎'], ['﹇', '﹈']]) {  // RAX-B/judge, RAY-B, RAZ-B
        if (stripped.length > op.length + cl.length
            && stripped.startsWith(op) && stripped.endsWith(cl)) {
          stripped = stripped.slice(op.length, -cl.length).trim();
          break;
        }
      }
      if (stripped === probe) break;
      probe = stripped;
    }
    return probe;
  };
  // RAQ-B: "(/path)." / "[/path]," sentence wrapping.
  // RAS-B: wrapped-plus-sentence mirrors the server.
  path = path.replace(/(["'`*)\]}〉】»›“‘])[.,;]+$/, '$1');  // RAT-B
  for (let round = 0; round < 6; round += 1) {
    const before = path;
    while (path.length >= 2 && (QUOTE_PAIRS[path[0]] === path[path.length - 1]
        || ('‘“'.includes(path[0])  // RAV-B opening quotes
          && path[path.length - 1] === path[0])
        || rawWrap(path))) {  // RAW-B mixed/low wraps
      path = path.slice(1, -1).trim();
    }
    for (const [opener, closer] of [['**', '**'], ['__', '__'],
        ['<', '>'], ['(', ')'], ['[', ']'], ['{', '}'], ['«', '»'],
        ['【', '】'], ['~~', '~~'], ['||', '||'],
        ['==', '=='], ['「', '」'], ['『', '』'],
        ['〈', '〉'], ['‹', '›'],
        ['〔', '〕'], ['〖', '〗'], ['❝', '❞'],
        ['⟨', '⟩'], ['〝', '〞'], ['〚', '〛'],
        ['〘', '〙'], ['❮', '❯'], ['⟦', '⟧'], ['⟪', '⟫'],
        ['❰', '❱'], ['❴', '❵'], ['⦃', '⦄'], ['⦅', '⦆'], ['⁅', '⁆'], ['❲', '❳'], ['❬', '❭'], ['❨', '❩'], ['❪', '❫'],
          ['⸢', '⸣'], ['⸤', '⸥'], ['⸨', '⸩'], ['⟬', '⟭'], ['❛', '❜'], ['（', '）'], ['［', '］'], ['｛', '｝'], ['﹙', '﹚'], ['﹛', '﹜'], ['﹝', '﹞'], ['｢', '｣'], ['﹁', '﹂'], ['﹃', '﹄'], ['＂', '＂'], ['＇', '＇'], ['｀', '｀'], ['＜', '＞'], ['﹤', '﹥'], ['︵', '︶'], ['︷', '︸'], ['︹', '︺'], ['︻', '︼'], ['︽', '︾'], ['︿', '﹀'], ['⁽', '⁾'], ['₍', '₎'], ['﹇', '﹈']]) {  // RAX-B/judge, RAY-B, RAZ-B
      if (path.length > opener.length + closer.length
          && path.startsWith(opener) && path.endsWith(closer)) {
        const inner = path.slice(opener.length, -closer.length).trim();
        if (looksLikeFullPath(unwrapProbe(inner))) path = inner;
        break;
      }
    }
    if (path === before) break;
  }
  const fileUrl = /^file:\/\//i.test(path);
  if (fileUrl) {
    // file:///D:/projects/my%20app, file:///home/you/app,
    // file://server/shared/app (a network folder).
    let rest = path.replace(/^file:\/\//i, '');
    let host = '';
    if (!rest.startsWith('/')) {
      const slash = rest.indexOf('/');
      host = slash === -1 ? rest : rest.slice(0, slash);
      rest = slash === -1 ? '' : rest.slice(slash);
    }
    try { rest = decodeURIComponent(rest); } catch { /* keep as pasted */ }
    if (host && host.toLowerCase() !== 'localhost') {
      path = `\\\\${host}${rest.replace(/\//g, '\\')}`;
    } else {
      path = /^\/[A-Za-z]:[\\/]/.test(rest) ? rest.slice(1) : rest;
    }
  }
  const trimmed = path.replace(/[\\/]+$/, '');
  if (trimmed && !/^[A-Za-z]:$/.test(trimmed)) path = trimmed;
  return path;
}

/** Same folder? Windows/UNC paths compare case-insensitively. */
export function sameFolderPath(a, b) {
  const norm = (value) => {
    const cleaned = cleanFolderPathInput(value).replace(/[\\/]+$/, '');
    return /^[A-Za-z]:[\\/]/.test(cleaned) || cleaned.startsWith('\\\\')
      ? cleaned.replace(/\//g, '\\').toLowerCase()
      : cleaned;
  };
  return Boolean(a && b) && norm(a) === norm(b);
}

/** Client-side path check: instant plain feedback, server decides. */
export function validateFolderPathInput(raw) {
  const path = cleanFolderPathInput(raw);
  if (!path) {
    return { ok: false, message: 'Paste the folder path first — for example D:\\projects\\my-project on Windows, or /home/you/my-project.' };
  }
  if (path.length > 1024 || /[\0\r\n]/.test(path)) {
    return { ok: false, message: 'That is too long, or it has a line break in it. Paste one folder path on one line — for example D:\\projects\\my-project.' };
  }
  if (/^[A-Za-z]:[^\\/]/.test(path) || /^[A-Za-z]:$/.test(path)) {
    const drive = path[0].toUpperCase();
    return { ok: false, message: `That path is missing a backslash after ${drive}: — write ${drive}:\\ and then the folder, for example ${drive}:\\projects\\my-project.` };
  }
  if (/^\\\\[^\\]*$/.test(path)) {
    return { ok: false, message: 'That network path is incomplete. It needs the computer name and the shared folder — for example \\\\server\\shared\\my-project.' };
  }
  const isWindows = /^[A-Za-z]:[\\/]/.test(path) || /^\\\\[^\\]+\\[^\\]+/.test(path);
  if (isWindows && /[<>"|?*]/.test(path)) {
    return { ok: false, message: 'That path contains a character Windows folder names cannot have (one of < > " | ? *). Copy the path again from File Explorer and paste it as it is.' };
  }
  if (/^%[A-Za-z]+%[^\\/]/.test(path)) {
    return { ok: false, message: 'That path is missing a backslash after the %…% part — write it like %USERPROFILE%\\Documents\\my-project, or paste the full path from File Explorer with “Copy as path”.' };
  }
  const isHomeShortcut = path === '~' || path.startsWith('~/') || path.startsWith('~\\')
    // Any %NAME% shape goes to the server, which expands the
    // known Windows folders (%LOCALAPPDATA%…) and refuses an
    // unknown shortcut by name — never the wrong "short name".
    || /^%[A-Za-z][A-Za-z0-9_]*%([\\/]|$)/.test(path)
    || /^\$\{HOME\}([\\/]|$)/.test(path) || /^\$HOME([\\/]|$)/.test(path)
    // RAI-B: PowerShell $env:NAME\… goes to the server too.
    || /^\$env:[A-Za-z][A-Za-z0-9_]*([\\/]|$)/i.test(path);
  const isPosix = path.startsWith('/');
  if (!isWindows && !isPosix && !isHomeShortcut) {
    return { ok: false, message: 'That is a short name, not the full path. Sangam needs the full path from the start — for example D:\\projects\\my-project, not just projects\\my-project. In Windows File Explorer, Shift + right-click the folder, choose “Copy as path”, and paste it here (the quotes Windows adds are fine).' };
  }
  const trimmed = path.replace(/[\\/]+$/, '');
  if (/^%[A-Za-z][A-Za-z0-9_]*%$/.test(trimmed)) {
    return { ok: false, message: 'That shortcut on its own is a whole folder of folders — too much to share. Add the one project folder inside it, like %USERPROFILE%\\Documents\\my-project.' };
  }
  if (!trimmed || trimmed === '~' || /^[A-Za-z]:$/.test(trimmed)
      || /^\$\{?HOME\}?$/.test(trimmed)) {
    return { ok: false, message: 'That is the whole drive or your whole home folder — too much to share. Choose one specific folder inside it, like D:\\projects\\my-project.' };
  }
  return { ok: true, path };
}

export function normalizeSuggestions(data) {
  const rows = Array.isArray(data?.suggestions) ? data.suggestions : [];
  const items = rows.filter((row) => row && typeof row.path === 'string' && row.path)
    .map((row) => ({
      label: String(row.label || row.path),
      path: String(row.path),
    })).slice(0, 6);
  // Two "projects" buttons (home and D:\) look identical; name
  // the full path on duplicates so the tap is an informed one.
  const counts = new Map();
  for (const item of items) counts.set(item.label, (counts.get(item.label) || 0) + 1);
  return items.map((item) => (counts.get(item.label) > 1
    ? { ...item, label: `${item.label} — ${item.path}` }
    : item));
}

export function normalizeMode(value, writable) {
  const raw = String(value || '').toLowerCase().replace(/-/g, '_');
  if (raw.includes('write') || writable === true) return 'read_write';
  return 'read';
}

export function modeLabel(mode) {
  return normalizeMode(mode) === 'read_write' ? 'Read + write' : 'Read only';
}

export function normalizeGrants(data) {
  const rows = Array.isArray(data) ? data
    : (data?.grants || data?.folders || data?.items || data?.data || []);
  if (!Array.isArray(rows)) return [];
  return rows.filter((row) => row && typeof row === 'object').map((row) => ({
    id: String(row.id ?? row.grant_id ?? row.path ?? row.folder_path ?? ''),
    path: String(row.path ?? row.folder_path ?? row.root ?? ''),
    label: String(row.label ?? row.name ?? ''),
    mode: normalizeMode(row.mode ?? row.access ?? row.permission, row.writable),
    exists: row.exists !== false && row.missing !== true,
    revoked: row.revoked === true,
    createdAt: row.created_at || row.createdAt || '',
    updatedAt: row.updated_at || row.updatedAt || '',
  })).filter((grant) => grant.path);
}

/** Plain words for every failure; raw server text never leads. */
export function plainFolderError(error) {
  const status = error?.status;
  const detail = typeof error?.message === 'string' ? error.message : '';
  if (status === 403) {
    return 'This cannot be changed from here. Folder access can only be added or widened on the computer Sangam is running on — a paired phone cannot widen it.';
  }
  if (status === 404) {
    // The server's own plain sentence (that folder could not be
    // found / may have been removed) is the fix; only a bare
    // 404 means the route itself is missing in this copy. A raw
    // machine code is never words for the person.
    const authored = detail && detail.length < 240
      && detail.includes(' ') && !detail.includes('_');
    return authored
      ? `${detail} Nothing was changed just now.`
      : 'Folder access is not available in this copy of Sangam yet. Nothing was changed.';
  }
  if (status === 409) {
    // Adding an already-shared folder updates it (the server
    // answers 200); a 409 is some other conflict.
    return 'That folder is already added — adding it again updates read-only / read + write. Nothing was changed just now; try again.';
  }
  if (status === 422 || status === 400) {
    // Authored server sentences are the fix the person needs.
    return detail && detail.length < 240
      ? detail
      : 'That folder could not be accepted. Check the path exists and is a folder, then try again.';
  }
  if (status === 0) return 'Cannot reach Sangam. Is it still running? Nothing was changed.';
  return detail && detail.length < 240
    ? detail
    : 'Something went wrong. Nothing was changed — try again.';
}

async function callApi(path, options = {}) {
  const bases = workingBase ? [workingBase, ...BASES.filter((b) => b !== workingBase)] : BASES;
  let lastError = null;
  for (const base of bases) {
    try {
      const res = await apiFetch(`${base}${path}`, options);
      workingBase = base;
      return res;
    } catch (error) {
      lastError = error;
      // Only a 404 (route not there, nothing changed) may fall
      // through to the next assumed base.
      if (error?.status !== 404) throw error;
    }
  }
  throw lastError;
}

async function jsonOrEmpty(res) {
  return res.json().catch(() => ({}));
}

export async function fetchFolderGrants() {
  const res = await callApi('');
  return normalizeGrants(await jsonOrEmpty(res));
}

/** Settings view: active + removed-earlier grants, suggestions. */
export async function fetchFolderGrantsFull() {
  const res = await callApi('?include_revoked=true');
  const data = await jsonOrEmpty(res);
  return {
    grants: normalizeGrants(data),
    suggestions: normalizeSuggestions(data),
  };
}

export async function changeFolderGrantMode(id, mode) {
  const res = await callApi(`/${encodeURIComponent(id)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      permission: mode === 'read_write' ? 'write' : 'read',
    }),
  });
  return jsonOrEmpty(res);
}

export async function validateFolderGrant(path, mode) {
  const res = await callApi('/validate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path, permission: mode === 'read_write' ? 'write' : 'read' }),
  });
  const data = await jsonOrEmpty(res);
  return {
    ok: data.ok !== false && data.valid !== false,
    path: data.path || data.normalized_path || path,
    exists: data.exists,
    isDir: data.is_dir ?? data.is_directory,
    writable: data.writable,
    warnings: Array.isArray(data.warnings) ? data.warnings : [],
    message: data.message || data.detail || '',
  };
}

export async function addFolderGrant(path, mode) {
  const post = (body) => callApi('', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  return jsonOrEmpty(await post({
    path,
    permission: mode === 'read_write' ? 'write' : 'read',
  }));
}

export async function revokeFolderGrant(id) {
  // DELETE is the real revoke route (idempotent). There is no
  // fallback route; a 404 means the grant is not there.
  await callApi(`/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

function modePlainWords(mode) {
  return normalizeMode(mode) === 'read_write'
    ? 'Read + write — Sangam may propose file changes here, and asks you before every write. No “Always”.'
    : 'Read only — Sangam can look at files here, and cannot change them.';
}

function grantRowHtml(grant) {
  const widen = normalizeMode(grant.mode) !== 'read_write';
  return `<li class="folder-grant-row" data-grant-id="${escapeHtml(grant.id)}">
    <div class="folder-grant-main">
      <strong>${escapeHtml(grant.label || grant.path)}</strong>
      ${grant.label ? `<span class="settings-hint">${escapeHtml(grant.path)}</span>` : ''}
      <span class="settings-hint">${escapeHtml(modePlainWords(grant.mode))}${
        grant.exists ? '' : ' This folder was not found just now — it may have been moved or renamed, so Sangam cannot use it until it is back.'}</span>
    </div>
    <div class="folder-grant-row-actions">
      <button type="button" class="btn-secondary btn-sm" data-change-mode
        aria-label="${widen ? 'Allow writing in' : 'Make read only'} ${escapeHtml(grant.path)}">${
        widen ? 'Allow writing' : 'Make read only'}</button>
      <button type="button" class="btn-secondary btn-sm" data-revoke-grant
        aria-label="Remove access to ${escapeHtml(grant.path)}">Remove</button>
    </div>
  </li>`;
}

function removedRowHtml(grant) {
  return `<li class="folder-grant-row" data-removed-id="${escapeHtml(grant.id)}">
    <div class="folder-grant-main">
      <strong>${escapeHtml(grant.label || grant.path)}</strong>
      ${grant.label ? `<span class="settings-hint">${escapeHtml(grant.path)}</span>` : ''}
      <span class="settings-hint">Removed earlier (was ${escapeHtml(modeLabel(grant.mode).toLowerCase())}) — Sangam cannot use this folder now.${
        grant.exists ? '' : ' It was not found just now; it may have been moved or renamed.'}</span>
    </div>
    <button type="button" class="btn-secondary btn-sm" data-readd-grant
      aria-label="Add again: ${escapeHtml(grant.path)}">Add again</button>
  </li>`;
}

export async function renderFolderGrantsSection(container) {
  container.innerHTML = `
    <h3 class="sp-section-title"><i class="fa-solid fa-folder-open" aria-hidden="true"></i>
      Folders on this computer</h3>
    <p class="settings-hint">Let Sangam work in a folder you choose — for
      example your project folder — so Agent and Code can read its files,
      and, only if you allow it, change them with your approval each time.</p>
    <ul class="folder-safety-list">
      ${FOLDER_SAFETY_WORDS.map((line) => `<li>${escapeHtml(line)}</li>`).join('')}
    </ul>
    <form class="folder-grant-form" data-folder-form novalidate>
      <div class="folder-howto">
        <p class="settings-hint"><strong>How to add a folder (1 minute):</strong></p>
        <ol class="folder-steps">
          <li>Open the folder in Windows File Explorer (or Finder / Files).</li>
          <li>On Windows: hold <strong>Shift</strong>, right-click the folder,
            and choose <strong>“Copy as path”</strong>. On Mac: right-click,
            hold Option, choose “Copy … as Pathname”.</li>
          <li>Paste it in the box below exactly as copied — quotes like
            <code>"D:\\projects\\my-project"</code>, curly quotes, backticks or
            <strong>bold</strong> from a document or chat, a <code>file:///</code> address, and
            a slash at the end are all fine, Sangam cleans them. Then tap
            <strong>Check folder</strong>.</li>
        </ol>
        <p class="settings-hint">Examples: <code>D:\\projects\\college-app</code>,
          <code>C:\\Users\\you\\Documents\\college-app</code>,
          <code>/home/you/college-app</code>. Sangam cannot open your
          computer's folder picker from the browser, so there is no
          Browse button — pasting the path is the honest way, and Sangam
          checks the folder on this computer before adding it.</p>
      </div>
      <div data-folder-suggestions></div>
      <label class="settings-field">Folder path on this computer
        <input type="text" class="provider-key-input" data-folder-path
          autocomplete="off" spellcheck="false" inputmode="text"
          placeholder="D:\\projects\\my-project  or  /home/you/my-project"
          aria-describedby="folderGrantStatus">
      </label>
      <p class="settings-hint">If you leave and come back, Sangam keeps the
        path you typed on this device until you add the folder or clear the
        box — nothing is shared until you tap Add.</p>
      <fieldset class="folder-mode-fieldset">
        <legend>What may Sangam do in this folder?</legend>
        <label class="approval-option">
          <input type="radio" name="folder-mode" value="read" checked>
          Read only — look at files, change nothing (safest)
        </label>
        <label class="approval-option">
          <input type="radio" name="folder-mode" value="read_write">
          Read + write — change files only after you approve each change
        </label>
      </fieldset>
      <div class="folder-grant-actions">
        <button type="button" class="btn-secondary btn-sm" data-check-folder>Check folder</button>
        <button type="submit" class="btn-primary btn-sm" data-add-folder>Add this folder</button>
      </div>
      <p class="settings-hint" id="folderGrantStatus" role="status" data-folder-status></p>
    </form>
    <h4 class="sp-section-subtitle">Folders Sangam may use now</h4>
    <div data-grant-list><p class="settings-hint">Loading…</p></div>
    <div data-removed-list></div>`;

  const form = container.querySelector('[data-folder-form]');
  const pathInput = container.querySelector('[data-folder-path]');
  const status = container.querySelector('[data-folder-status]');
  const listEl = container.querySelector('[data-grant-list]');
  const removedEl = container.querySelector('[data-removed-list]');
  const suggestionsEl = container.querySelector('[data-folder-suggestions]');
  const checkBtn = container.querySelector('[data-check-folder]');
  const addBtn = container.querySelector('[data-add-folder]');
  let busy = false;
  // Last loaded grants, so Check/Add can say "already added"
  // (and never silently downgrade read + write to read only).
  let knownGrants = [];

  const chosenMode = () => form.querySelector(
    'input[name="folder-mode"]:checked')?.value || 'read';
  const setStatus = (text) => { status.textContent = text; };
  const setBusy = (value) => {
    busy = value;
    // aria-disabled, not disabled: disabling the tapped button
    // dropped keyboard/screen-reader focus to the page body
    // (measured desktop + 390px). The busy guard above the
    // handlers still refuses a second tap.
    for (const btn of [checkBtn, addBtn]) {
      if (value) btn.setAttribute('aria-disabled', 'true');
      else btn.removeAttribute('aria-disabled');
    }
  };
  // RAB-B: the typed path survives Back/reload/return (per
  // account, this device). Only the path is kept — the mode is
  // always born read only, never restored as read + write.
  wireFormDraft(form, 'folder-grant', {
    only: '[data-folder-path]',
    onRestore: () => setStatus(
      'Your typed folder path was kept. Nothing is shared yet — '
      + 'choose read only or read + write, then tap Check folder.'),
  });
  const fillPath = (value) => {
    pathInput.value = value;
    // Programmatic fills must reach the draft keeper too.
    pathInput.dispatchEvent(new Event('input', { bubbles: true }));
  };

  function renderSuggestions(suggestions) {
    if (!suggestions.length) { suggestionsEl.innerHTML = ''; return; }
    suggestionsEl.innerHTML = `
      <p class="settings-hint">Common folders found on this computer just now.
        Tap one to fill the box — nothing is shared yet. If you can, edit it
        to the one project folder inside; sharing one project is safer than
        sharing everything in Documents or Downloads.</p>
      <div class="folder-suggestion-list">${suggestions.map((item) => `
        <button type="button" class="btn-secondary btn-sm" data-suggestion
          data-path="${escapeHtml(item.path)}"
          aria-label="Use ${escapeHtml(item.path)} as the folder path">${escapeHtml(item.label)}</button>`).join('')}
      </div>`;
    suggestionsEl.querySelectorAll('[data-suggestion]').forEach((btn) => {
      btn.addEventListener('click', () => {
        fillPath(btn.dataset.path || '');
        pathInput.removeAttribute('aria-invalid');
        setStatus(`Filled in: ${pathInput.value}. Edit it to one project folder inside if you can, choose read only or read + write, then tap Check folder. Nothing is shared yet.`);
        pathInput.focus();
      });
    });
  }

  async function loadGrants(focusGrantId = null) {
    try {
      const { grants, suggestions } = await fetchFolderGrantsFull();
      if (!container.isConnected) return;
      knownGrants = grants;
      renderSuggestions(suggestions);
      const active = grants.filter((g) => !g.revoked);
      // Most recently removed first: "Add again" for the folder
      // just removed must not be buried under older ones.
      const removed = grants.filter((g) => g.revoked)
        .sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
      listEl.innerHTML = active.length
        ? `<ul class="folder-grant-list">${active.map(grantRowHtml).join('')}</ul>`
        : `<p class="settings-hint">No folders added yet. Sangam can only
           use its own workspace until you add one above.</p>`;
      removedEl.innerHTML = removed.length
        ? `<h4 class="sp-section-subtitle">Removed earlier</h4>
           <p class="settings-hint">Sangam cannot use these folders now.
             “Add again” fills the path box above so you do not have to
             type it again — you still choose read only or read + write,
             and Sangam checks the folder before adding it.</p>
           <ul class="folder-grant-list">${removed.map(removedRowHtml).join('')}</ul>`
        : '';
      removedEl.querySelectorAll('[data-readd-grant]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const row = btn.closest('[data-removed-id]');
          const grant = removed.find((g) => g.id === row?.dataset.removedId);
          if (!grant) return;
          fillPath(grant.path);
          const readRadio = form.querySelector(
            'input[name="folder-mode"][value="read"]');
          if (readRadio) readRadio.checked = true;
          setStatus(`Filled in: ${grant.path}. It is set to read only (safest) — change it above if you want read + write, then tap Check folder. Nothing is shared yet.`);
          pathInput.focus();
          pathInput.scrollIntoView({ block: 'center' });
        });
      });
      listEl.querySelectorAll('[data-change-mode]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const row = btn.closest('[data-grant-id]');
          const grant = active.find((g) => g.id === row?.dataset.grantId);
          if (!grant || busy) return;
          const widen = normalizeMode(grant.mode) !== 'read_write';
          const sure = await showConfirmDialog({
            title: widen ? 'Allow writing in this folder?' : 'Make this folder read only?',
            message: widen
              ? `Sangam may propose changes to files in ${grant.path}, and will still ask you before every write, showing the change first. There is no “Always” for writing here.`
              : `Sangam will only look at files in ${grant.path} and will not change them. You can allow writing again later.`,
            confirmLabel: widen ? 'Allow writing' : 'Make read only',
          });
          if (!sure) return;
          setBusy(true);
          try {
            await changeFolderGrantMode(grant.id, widen ? 'read_write' : 'read');
            setStatus(widen
              ? `Now read + write: ${grant.path}. The file tools will still ask you before every write there.`
              : `Now read only: ${grant.path}. The file tools cannot change files there.`);
            showToast({ type: 'success', title: widen ? 'Writing allowed.' : 'Now read only.' });
            await loadGrants(grant.id);
          } catch (error) {
            setStatus(plainFolderError(error));
          } finally { setBusy(false); }
        });
      });
      listEl.querySelectorAll('[data-revoke-grant]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const row = btn.closest('[data-grant-id]');
          const grant = active.find((g) => g.id === row?.dataset.grantId);
          if (!grant || busy) return;
          const sure = await showConfirmDialog({
            title: 'Remove this folder?',
            message: `Sangam will lose access to ${grant.path} straight away. Your files are not deleted. You can add it again later from “Removed earlier” below, without typing the path again.`,
            confirmLabel: 'Remove access',
          });
          if (!sure) return;
          setBusy(true);
          try {
            await revokeFolderGrant(grant.id);
            setStatus(`Removed. Sangam can no longer use ${grant.path}. Your files were not deleted. To use it again, tap “Add again” under Removed earlier.`);
            showToast({ type: 'success', title: 'Folder removed.' });
            await loadGrants(grant.id);
          } catch (error) {
            setStatus(plainFolderError(error));
          } finally { setBusy(false); }
        });
      });
      if (focusGrantId) {
        // The tapped row was re-rendered; land focus on its new
        // button (or its Add-again after removal), never on the
        // page body where keyboard/screen-reader place is lost.
        const row = container.querySelector(
          `[data-grant-id="${CSS.escape(focusGrantId)}"], `
          + `[data-removed-id="${CSS.escape(focusGrantId)}"]`);
        row?.querySelector('button')?.focus({ preventScroll: true });
      }
    } catch (error) {
      if (!container.isConnected) return;
      listEl.innerHTML = `<p class="settings-hint">${escapeHtml(plainFolderError(error))}</p>
        <button type="button" class="btn-secondary btn-sm" data-retry-grants>Try again</button>`;
      listEl.querySelector('[data-retry-grants]')
        ?.addEventListener('click', () => loadGrants());
    }
  }

  function checkedInput() {
    const result = validateFolderPathInput(pathInput.value);
    if (!result.ok) {
      pathInput.setAttribute('aria-invalid', 'true');
      setStatus(result.message);
      pathInput.focus();
      return null;
    }
    pathInput.removeAttribute('aria-invalid');
    // Show the cleaned path (quotes/trailing slash removed) so
    // the person sees exactly what Sangam will check.
    if (pathInput.value !== result.path) fillPath(result.path);
    return result.path;
  }

  const knownGrantFor = (path) => knownGrants.find(
    (grant) => sameFolderPath(grant.path, path)) || null;

  async function checkFolder() {
    const path = checkedInput();
    if (!path || busy) return null;
    setBusy(true);
    setStatus('Checking that folder…');
    try {
      const result = await validateFolderGrant(path, chosenMode());
      if (!result.ok || result.exists === false || result.isDir === false) {
        setStatus(result.message
          || 'That folder was not found, or it is a file, not a folder. Check the path and try again.');
        return null;
      }
      const warnings = result.warnings.filter(Boolean).join(' ');
      const cannotWrite = chosenMode() === 'read_write'
        && result.writable === false;
      const known = knownGrantFor(result.path);
      let lead;
      if (known && !known.revoked) {
        lead = `Already added: ${result.path} (${modeLabel(known.mode)}).`
          + (normalizeMode(known.mode) === normalizeMode(chosenMode())
            ? ' Adding it again would change nothing.'
            : ` Adding it now would change it to ${modeLabel(chosenMode()).toLowerCase()} — Sangam will ask you first.`);
      } else if (known?.revoked) {
        lead = `Found it: ${result.path}. You removed this folder earlier, so Sangam cannot use it now; adding it shares it again.`;
      } else if (cannotWrite) {
        lead = `Found it: ${result.path}. Sangam cannot write there, so read + write would not work — choose read only above, and Sangam can still look at the files.`;
      } else {
        lead = `Found it: ${result.path}. ${modeLabel(chosenMode())} is fine to add.`;
      }
      setStatus(`${lead}${warnings ? ` ${warnings}` : ''}`);
      return result;
    } catch (error) {
      if (error?.status === 404) {
        // No validate route in this build: adding still validates
        // on the server, so say that plainly instead of blocking.
        setStatus('This copy of Sangam cannot check the folder first. Adding it will check the path and refuse it if it is wrong.');
        return { ok: true, unverified: true, path };
      }
      setStatus(plainFolderError(error));
      return null;
    } finally { setBusy(false); }
  }

  checkBtn.addEventListener('click', checkFolder);
  pathInput.addEventListener('input', () => {
    pathInput.removeAttribute('aria-invalid');
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const path = checkedInput();
    if (!path || busy) return;
    const checked = await checkFolder();
    if (!checked) return;
    const known = knownGrantFor(checked.path || path);
    if (known && !known.revoked
        && normalizeMode(known.mode) === normalizeMode(chosenMode())) {
      setStatus(`Already added: ${known.path} (${modeLabel(known.mode)}). Nothing was changed.`);
      return;
    }
    const narrowing = known && !known.revoked
      && normalizeMode(known.mode) === 'read_write'
      && chosenMode() !== 'read_write';
    if (chosenMode() === 'read_write' || narrowing) {
      const sure = await showConfirmDialog(narrowing ? {
        title: 'Make this folder read only?',
        message: `${known.path} is already added with writing allowed. Adding it as read only means Sangam will only look at files there and will not change them. You can allow writing again later.`,
        confirmLabel: 'Make read only',
      } : {
        title: 'Add this folder with writing allowed?',
        message: `Sangam may propose changes to files in ${path}, and will still ask you before every write, showing the change first. There is no “Always” for writing in a folder you added. You can make it read only or remove it later.`,
        confirmLabel: 'Add with writing',
      });
      if (!sure) {
        setStatus(narrowing
          ? 'Not changed. The folder stays read + write.'
          : 'Not added. Nothing was shared — choose read only above if you only want Sangam to look.');
        return;
      }
    }
    setBusy(true);
    setStatus('Adding that folder…');
    const mode = chosenMode();
    try {
      const added = await addFolderGrant(path, mode);
      const shownPath = added?.grant?.path || path;
      fillPath('');
      // The next folder starts safest: read only, empty box,
      // focus back in the box (never lost to the page body).
      const readRadio = form.querySelector(
        'input[name="folder-mode"][value="read"]');
      if (readRadio) readRadio.checked = true;
      setStatus(`${added?.created === false ? 'Already added — updated' : 'Added'}: ${shownPath} (${modeLabel(mode)}). `
        + (mode === 'read_write'
          ? 'The file tools will still ask you before every write there.'
          : 'The file tools can read there, and cannot change files there.'));
      showToast({ type: 'success', title: 'Folder added.' });
      await loadGrants();
      pathInput.focus({ preventScroll: true });
    } catch (error) {
      setStatus(plainFolderError(error));
    } finally { setBusy(false); }
  });

  await loadGrants();
}

/** Read-only summary for the Code page: which folders, no widening. */
export async function renderFolderGrantsSummary(container) {
  container.innerHTML = '<p class="settings-hint">Loading folders…</p>';
  try {
    const grants = await fetchFolderGrants();
    if (!container.isConnected) return;
    container.innerHTML = grants.length
      ? `<ul class="folder-grant-list">${grants.map((grant) => `
          <li class="folder-grant-row"><div class="folder-grant-main">
            <strong>${escapeHtml(grant.path)}</strong>
            <span class="settings-hint">${escapeHtml(modeLabel(grant.mode))}${
              grant.exists ? '' : ' · not found just now'}</span>
          </div></li>`).join('')}</ul>
         <p class="settings-hint">Change these in Settings → Agents &amp; Safety →
           Folders on this computer. A file-tool write in an added folder always asks you first; command and code tools are not confined to these folders — their approval settings are the control.</p>`
      : `<p class="settings-hint">No computer folders added yet — the agent
         file tools can only use Sangam's own workspace. Command and code tools are not confined to added folders — their approval settings are the control. Add a folder in Settings →
         Agents &amp; Safety → Folders on this computer.</p>`;
    // One tap to the exact Settings section (beginners should
    // not have to hunt through Settings from the Code page).
    const openBtn = document.createElement('button');
    openBtn.type = 'button';
    openBtn.className = 'btn-secondary btn-sm';
    openBtn.textContent = 'Open folder settings';
    openBtn.addEventListener('click', async () => {
      const { showToolSection } = await import('../tabs/tabs.js');
      showToolSection('settings', 'folder-grants');
    });
    container.append(openBtn);
  } catch (error) {
    if (!container.isConnected) return;
    container.innerHTML = `<p class="settings-hint">${escapeHtml(plainFolderError(error))}</p>`;
  }
}
