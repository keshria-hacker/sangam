/**
 * REF-8 (D-REF-18) + FIN-5 (M-P19): the one search rule for the four
 * overlapping searches (sidebar chats, palette global, Knowledge, Files).
 *
 * The four boxes search overlapping corpora with different backends. What
 * this module unifies is what the user can see: one minimum length, one
 * too-short prompt, one empty-state wording, one dedupe rule for the
 * palette's three sources — and, since FIN-5, one ranking for the
 * palette's merged list (match quality on the displayed label, below).
 * The backend half of that ranking lives in
 * ``mainfiles/backend/api_routes/knowledge_routes.py``
 * (``label_match_score``): same rule, same fixture, one ranking across
 * both layers. Settings search, the model-selector search and the Library
 * filters keep their own scopes and are intentionally NOT routed through
 * here.
 */

export const SEARCH_MIN_LENGTH = 2;
export const SEARCH_MIN_LENGTH_PROMPT = 'Type at least 2 characters to search.';

/** The one empty-state wording, shared by all four overlapping searches. */
export function searchNoResults(query) {
  return `No results for "${query}".`;
}

/** True when a query is long enough to send to a search backend. */
export function isSearchableQuery(query) {
  return (query || '').trim().length >= SEARCH_MIN_LENGTH;
}

const DOCUMENT_EXTENSIONS = [
  'pdf', 'docx', 'doc', 'txt', 'md', 'csv', 'xlsx', 'pptx', 'json', 'html',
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
