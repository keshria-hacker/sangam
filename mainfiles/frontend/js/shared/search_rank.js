/**
 * FIX28-E first-load trim: palette-only search dedupe + ranking,
 * split out of ./search.js. Only the command palette (lazy-loaded
 * on first open) merges/ranks content-search sources; the eager
 * sidebar search needs just the shared minimum length and
 * empty-state wording, so first load no longer ships this half.
 * The ranking rule is the same one search.js documents (FIN-5):
 * exact label (3) > starts-with (2) > contains (1) > content-only
 * (0), mirrored by the backend label_match_score.
 */

const DOCUMENT_EXTENSIONS = [
  'pdf', 'docx', 'doc', 'txt', 'md', 'csv', 'xlsx', 'pptx', 'odt', 'ods',
  'odp', 'json', 'html',
  'xml', 'py', 'java', 'js', 'c', 'cpp', 'cs', 'go', 'rs', 'php', 'sql', 'r',
  'png', 'jpg', 'jpeg', 'gif', 'webp',
];

/**
 * Normalised key for matching the "same document" across palette sources.
 * An artifact carries the document title ("Meeting notes"); the same file
 * in Knowledge search carries its filename ("Meeting notes.md"). The key
 * strips a trailing document extension and folds case/whitespace so the
 * two spellings match. Deliberate trade-off (recorded in RESUME.md): two
 * genuinely different files that share a stem and differ only by
 * extension ("Report.pdf" vs "Report.md") also collapse to one row; the
 * surviving row opens the editable artifact, and the file itself stays
 * reachable from Files / Knowledge search.
 */
export function searchDocumentKey(label) {
  let key = (label || '').trim().toLowerCase().replace(/\s+/g, ' ');
  const extension = new RegExp(`\\.(${DOCUMENT_EXTENSIONS.join('|')})$`);
  return key.replace(extension, '');
}

/**
 * Dedupe one palette content-search list (M-P21). The palette merges
 * three sources — chats, artifacts, Knowledge (memory/document/chat) —
 * and the same item can arrive twice: the same chat from `/chats` and
 * from Knowledge search, and the same document as an artifact and as a
 * Knowledge file. Keep the first occurrence, so the artifact row (which
 * opens the editable document workspace) wins over the Knowledge file
 * row (which opens a read-only preview) and the `/chats` row wins over
 * the Knowledge chat row. One label, one click behaviour, one row.
 */
export function dedupeContentSearchActions(actions) {
  const seen = new Set();
  const deduped = [];
  for (const action of actions || []) {
    const id = action?.id || '';
    let key;
    if (id.startsWith('knowledge:chat:')) key = `chat:${id.slice('knowledge:chat:'.length)}`;
    else if (id.startsWith('knowledge:document:')) key = `document:${searchDocumentKey(action.label)}`;
    else if (id.startsWith('document:')) key = `document:${searchDocumentKey(action.label)}`;
    else key = id;
    if (seen.has(key)) continue;
    seen.add(key);
    deduped.push(action);
  }
  return deduped;
}

/**
 * FIN-5 (M-P19): the one search ranking — match quality on the displayed
 * label. Exact label match (3) > label starts with the query (2) > label
 * contains the query (1) > match only in content, label does not contain
 * the query (0). Same rule, same fixture, as the backend
 * `label_match_score` in `api_routes/knowledge_routes.py`, so the merged
 * palette list and `/knowledge/search` rank by one rule. Case-insensitive;
 * an empty query scores 0.
 */
export function searchMatchScore(label, query) {
  const text = (label || '').trim().toLowerCase();
  const needle = (query || '').trim().toLowerCase();
  if (!needle) return 0;
  if (text === needle) return 3;
  if (text.startsWith(needle)) return 2;
  if (text.includes(needle)) return 1;
  return 0;
}

/**
 * Rank one deduped palette content-search list by the one ranking above.
 * The three sources arrive concatenated (chats, then artifacts, then
 * Knowledge) — each with its own backend order — so without this the
 * merged list is three rankings pasted together: a chat whose title
 * merely contains the query would sit above a document whose title is
 * the query. The sort is stable, so ties keep the source order (and the
 * scope hint on each row still says which source it came from). Pure:
 * returns a new array, the input order is untouched.
 */
export function rankContentSearchActions(actions, query) {
  return [...(actions || [])].sort((a, b) =>
    searchMatchScore(b?.label, query) - searchMatchScore(a?.label, query));
}
