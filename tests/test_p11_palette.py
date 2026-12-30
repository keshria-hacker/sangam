"""P11-PALETTE: grouped, searchable workflow step palette.

Pins: every catalogue step type is present in the palette data with a
plain label, description, known group and search keywords; search by
name/description/type/plain-word keyword finds the right steps; the
frontend palette keeps its group structure, collapsible heads,
keyboard path, drag-to-canvas and honest empty state. No step type
may silently drop out of the palette.
"""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from mainfiles.backend.graph_canvas import NODE_KEYWORDS, node_catalog

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "mainfiles/frontend/js/features/workflows/workflows.js").read_text(encoding="utf-8")
CSS = (ROOT / "mainfiles/frontend/css/style.css").read_text(encoding="utf-8")
# RAF-F: palette CSS deferred to surfaces.css (workflows surface only).
SURFACES = (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")

GROUPS = ["Start", "Do", "Think (AI)", "Decide", "Data", "Send"]


def _search(query: str) -> list[str]:
    """Mirror of paletteMatches() in workflows.js: every term must hit
    label + description + type + category + keywords."""
    terms = query.lower().split()
    hits = []
    for entry in node_catalog():
        haystack = " ".join(
            [entry["label"], entry["description"], entry["type"],
             entry["category"], *entry["keywords"]]
        ).lower()
        if all(term in haystack for term in terms):
            hits.append(entry["type"])
    return hits


def test_all_step_types_present_with_palette_data():
    catalog = node_catalog()
    # 46 builder steps (P13 Run another workflow, P17 Read a web
    # page) + the subgraph step = 47 catalogue entries.
    assert len(catalog) == 47
    types = [e["type"] for e in catalog]
    assert len(set(types)) == 47, "duplicate step types in catalogue"
    for entry in catalog:
        assert entry["label"].strip(), entry
        assert entry["description"].strip(), entry
        assert entry["category"] in GROUPS, entry
        assert entry["keywords"], f"no search keywords for {entry['type']}"
        assert all(k.strip() for k in entry["keywords"])
    # Keywords cover exactly the catalogue — no orphan or missing rows.
    assert set(NODE_KEYWORDS) == set(types)


def test_group_structure_and_counts():
    counts = Counter(e["category"] for e in node_catalog())
    assert counts == {"Start": 1, "Do": 12, "Think (AI)": 5,
                      "Decide": 9, "Data": 16, "Send": 4}
    assert sum(counts.values()) == 47
    # Frontend renders the same six groups, in this order.
    assert ("const PALETTE_CATEGORIES = "
            "['Start', 'Do', 'Think (AI)', 'Decide', 'Data', 'Send'];") in JS
    for group in GROUPS:
        assert f"'{group}':" in JS or f"{group}:" in JS  # group hint


def test_search_by_name_description_type_and_keywords():
    assert "email" in _search("email")            # name/type
    assert "wait" in _search("sleep")             # plain-word keyword
    assert "image_generate" in _search("picture")  # plain-word keyword
    assert "notify" in _search("tell me")         # multi-term keyword
    assert "email_draft" in _search("mail draft")  # terms combine (AND)
    assert "wait" not in _search("mail draft")     # AND really narrows
    assert _search("zzzznotastep") == []          # honest empty result
    # Every step is findable by its own label's first word.
    for entry in node_catalog():
        first = re.split(r"[\s(/]+", entry["label"])[0].lower()
        assert entry["type"] in _search(first), entry


def test_frontend_palette_behaviour_pins():
    # Collapsible groups with counts + aria wiring.
    assert "data-palette-group" in JS
    assert 'aria-expanded="${open}"' in JS
    assert "wf-palette-count" in JS
    # Search covers keywords and re-renders only the groups.
    assert "entry.keywords" in JS
    assert "refreshPalette" in JS
    # Recently used, capped, failure-tolerant.
    assert "sangam.wfPaletteRecent" in JS
    assert "Recently used" in JS
    # Keyboard: arrows/home/end/esc + Enter via native button click.
    for key in ("ArrowDown", "ArrowUp", "Home", "End", "Escape"):
        assert f"e.key === '{key}'" in JS, key
    # Drag onto canvas preserved alongside click-to-add.
    assert 'draggable="true"' in JS
    assert "application/x-sangam-step" in JS
    assert "data-add-type" in JS
    # Honest empty-search state with a way back.
    assert "No step matches" in JS
    assert "wfPaletteClear" in JS
    # Unknown future categories still reachable, never dropped.
    assert "'More'" in JS


def test_palette_css_calm_and_comfortable():
    start = SURFACES.index("P11-PALETTE")
    block = SURFACES[start:SURFACES.index("/* RAG-F:", start)]
    assert "min-height: 44px" in block          # comfortable hit areas
    assert "linear-gradient" not in block       # no gradients/glass
    assert "backdrop-filter" not in block
    assert "var(--bg-secondary)" in block       # paper theme tokens
    assert "@media (max-width: 640px)" in block  # mobile layout
    assert ".wf-palette-btn" not in CSS + SURFACES         # old pill wall is gone
