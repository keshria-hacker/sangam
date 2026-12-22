"""FIN-5 (M-P19): one search ranking — label match quality.

The rule (same fixture on both layers): exact label match (3) > label
starts with the query (2) > label contains the query (1) > match only in
content, label does not contain the query (0). The backend half is
``label_match_score`` in ``api_routes/knowledge_routes.py``; the frontend
half is ``searchMatchScore`` in ``js/shared/search_rank.js``
(FIX28-E split it out of search.js; palette-only, lazy). The endpoint
assertions below live in ``tests/test_memory.py``
(``test_knowledge_search_and_preview_read_visible_stored_memories``),
which owns the seeded fixture; this file pins the pure rule.

Non-vacuity: on the stashed baseline the scores were hardcoded by type
(memory 1.0 / document 0.8 / chat 0.6), so an exact document match scored
below any merely-containing memory — the exact-match assertions below
fail there.
"""
from backend.api_routes.knowledge_routes import label_match_score


def test_label_match_score_bands():
    assert label_match_score("Plan", "plan") == 3
    assert label_match_score("Plan for the offsite", "plan") == 2
    assert label_match_score("Quarterly planning notes", "plan") == 1
    assert label_match_score("Something else entirely", "plan") == 0


def test_label_match_score_is_case_insensitive_and_trims():
    assert label_match_score("  Release Notes ", "release notes") == 3
    assert label_match_score("RELEASE NOTES", "release") == 2
    assert label_match_score("My Release", "RELEASE") == 1


def test_label_match_score_empty_query_scores_zero():
    assert label_match_score("Anything", "") == 0
    assert label_match_score("Anything", "   ") == 0
    assert label_match_score("", "plan") == 0
