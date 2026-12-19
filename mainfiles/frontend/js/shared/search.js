/**
 * REF-8 (D-REF-18) + FIN-5 (M-P19): the one search rule for the
 * overlapping searches (sidebar chats, palette global, Knowledge,
 * Files): one minimum length, one too-short prompt, one
 * empty-state wording. FIX28-E: palette dedupe/ranking lives in
 * ./search_rank.js (lazy); first load needs only this.
 */

export const SEARCH_MIN_LENGTH = 2;
export const SEARCH_MIN_LENGTH_PROMPT = 'Type at least 2 characters to search.';

/** The one empty-state wording, shared by all four overlapping searches. */
export function searchNoResults(query) {
  return `No results for "${query}".`;
}
