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
 * here. FIX28-E: the palette-only dedupe/ranking half lives in
 * ./search_rank.js (the palette is lazy; first load only needs
 * the minimum length + empty-state wording below).
 */

export const SEARCH_MIN_LENGTH = 2;
export const SEARCH_MIN_LENGTH_PROMPT = 'Type at least 2 characters to search.';

/** The one empty-state wording, shared by all four overlapping searches. */
export function searchNoResults(query) {
  return `No results for "${query}".`;
}
