"""Round Z Lane D — fresh deep journeys (diagrams / prompt studio /
night limits / compare), reproduced in a real browser desktop+390px.

Defects fixed:
1. Diagram "Add box" with quotes/angle brackets (Pay "now" <urgent>)
   broke the whole preview and leaked Mermaid's raw parse error
   (token names like 'SQE'); Mermaid also painted its giant
   "Syntax error in text" bomb into <body>, stuck across every tab.
   Two names folding to one node id silently merged.
2. Prompt studio Save created a duplicate Library prompt on every
   press; run-saved words leaked a raw run id + "compare seam".
3. Night limit errors leaked raw field names
   (max_items_per_night / max_budget_usd_* / budget_usd_cap ...).
4. Compare cost line always said "4 models, about 4 replies",
   even with 2 models picked.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

import pytest  # noqa: E402

FE = _ROOT / "mainfiles" / "frontend" / "js"


def _read(rel: str) -> str:
    return (FE / rel).read_text(encoding="utf-8")


def test_diagram_builder_quotes_labels_and_uniques_ids():
    src = _read("features/create/diagrams.js")
    assert "quotedLabel" in src and "#quot;" in src
    assert "uniqueNodeRef" in src
    # The old unquoted interpolation is gone from both builders.
    assert "const line = `${nodeId(label)}[${label}]`" not in src
    assert "const line = `${nodeId(from)}[${from}]" not in src


def test_diagram_preview_error_is_plain():
    src = _read("features/create/diagrams.js")
    assert "could not be drawn yet (Mermaid)" not in src
    assert "missing bracket or arrow is the usual cause" in src


def test_mermaid_error_bomb_never_reaches_body():
    src = _read("shared/markdown.js")
    assert "suppressErrorRendering: true" in src
    assert "document.getElementById(renderId)?.remove()" in src


def test_prompt_studio_save_updates_in_place():
    src = _read("features/work/prompt-ide.js")
    assert "apiPut(`/prompts/${currentPromptId}`" in src
    # Category/tags survive the in-place save.
    assert "category: currentCategory, tags: currentTags" in src
    # No raw run id / internal jargon in customer words.
    assert "Run saved as ${escapeHtml(run.id)}" not in src
    assert "compare seam reports" not in src
    assert "Run saved (${data.id})" not in src


def test_compare_cost_line_names_real_count():
    src = _read("features/compare/compare.js")
    assert "(4 models, about 4 replies)" not in src
    assert "data-cmp-cost" in src and "selected.length" in src


def test_night_limit_errors_are_plain():
    from backend.night import validate_prefs

    with pytest.raises(ValueError, match="Most tasks in one night"):
        validate_prefs({"max_items_per_night": 0})
    with pytest.raises(ValueError, match="Most one task may spend"):
        validate_prefs({"max_budget_usd_per_item": -1})
    with pytest.raises(ValueError, match="Most one night may spend"):
        validate_prefs({"max_budget_usd_per_night": 99999})
    with pytest.raises(ValueError, match="not recognised"):
        validate_prefs({"bogus_key": 1})
    # Safety floors unchanged: inverted caps still refuse.
    with pytest.raises(ValueError, match="cannot be above the per-night cap"):
        validate_prefs({"max_budget_usd_per_item": 50,
                        "max_budget_usd_per_night": 1})


def test_night_source_has_no_raw_field_errors():
    src = (_ROOT / "mainfiles" / "backend" / "night.py").read_text(
        encoding="utf-8")
    for leak in ("max_items_per_night must", "budget_usd_cap must",
                 "run_after must", "night_date must", "task must be text",
                 "model must be text"):
        assert leak not in src, leak
