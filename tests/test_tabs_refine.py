"""Static pins for the refine-other-tabs batch (D-TAB-1..D-TAB-17).

Every pin reads the shipped source (no browser, no server) and must fail on
the pristine base worktree (9c775090) — see the non-vacuity check in
RESUME.md / CODEX_PROGRESS.md. Behaviour (moved destinations reachable,
toggle in the Graph panel, active tab scrolled into view) is proven by the
Playwright probe (screenshots/verify-tabs.py), not here.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "mainfiles" / "frontend" / "js"
sys.path.insert(0, str(ROOT / "scripts"))


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def _section_ids(text, marker):
    """Ids of the ``{ id: '...' }`` entries in the array starting at marker."""
    start = text.index(marker)
    end = text.index("];", start)
    return re.findall(r"\{\s*id: '([^']+)'", text[start:end])


def test_overview_needs_attention_not_suggested_next_steps():
    # D-TAB-1: the heading matches its own empty state ("Nothing needs
    # attention"); the old name collided with "Suggested starts".
    home = _read("features/home/home.js")
    assert "Needs attention" in home
    assert "Suggested next steps" not in home


def test_knowledge_sections_content_first_utilities_last():
    # D-TAB-2/3/4: content tabs first, utilities last; 'Tools' is
    # 'Memory tools'; the Reference catalogue left Knowledge entirely.
    knowledge = _read("features/knowledge/knowledge.js")
    ids = _section_ids(knowledge, "const SECTIONS = [")
    # P3-15 (2026-12-10): "learnings" joins the content sections after
    # "memories" (11 sections; content-first order kept).
    # P3-38 (2026-12-10): "sync" (Watched folders) joins last, after
    # "crawl" (12 sections; utilities-last order kept).
    assert ids == ["graph", "memories", "learnings", "files", "research",
                   "projects", "notebooks", "learn", "tools", "pack",
                   "crawl", "sync"], ids
    assert "{ id: 'catalogue'" not in knowledge
    assert "label: 'Memory tools'" in knowledge
    assert "label: 'Tools'" not in knowledge


def test_knowledge_code_toggle_mounts_in_graph_panel():
    # D-TAB-5: the toggle is staged in the header template, then moved
    # into the Graph panel — it only affects the graph, so it must not
    # stay in the page header. The polish round (B3, 3ff7855d) removed
    # the separate graphHint element and made the mount a multi-line
    # append of the toggle, the graph row, the graph text and the empty
    # state.
    knowledge = _read("features/knowledge/knowledge.js")
    assert "const codeToggle = bodyEl.querySelector('#knIncludeCode')?.closest('.kn-toggle')" in knowledge
    assert "graphPanel.append(...(codeToggle ? [codeToggle] : [])," in knowledge
    assert "bodyEl.querySelector('.kn-graph-row')" in knowledge
    assert "loadCatalogue" not in knowledge
    assert "mrCatBtn" not in knowledge


def test_reference_catalogue_lives_in_library():
    # D-TAB-4: Library gains a Reference tab rendering the catalogue;
    # the registry gains library.reference (palette "Open Reference" is
    # auto-generated from it).
    library = _read("features/library/library.js")
    assert "{ id: 'reference', label: 'Reference', icon: 'fa-book-open' }" in library
    assert "function renderReference(wrap, state)" in library
    assert "/knowledge/catalogue?q=" in library
    assert "renderReference(wrap, state)" in library
    features = _read("features/tabs/features.js")
    assert "{ id: 'library.reference'" in features
    assert "Open Reference" not in features  # generated, never hand-listed
    tabs = _read("features/tabs/tabs.js")
    assert "extensions and prompts." in tabs  # P8-UI-1 plain desc
    # D-TAB-4 follow-up: the desc has one source (TOOL_DEFS); P8-UI-2
    # removed the visible destination subtitle as a duplicate title
    # (audit F5) — the desc still serves picker/palette, never a
    # second hardcoded copy in renderToolPanes.
    assert tabs.count("Reusable tools — skills, tool servers, extensions and prompts.") == 1
    # P23-UI-COMPACT removed the subtitle element with the duplicate
    # title bar; P24 milestone re-base: no subtitle at all.
    assert "subtitle" not in tabs


def test_library_extensions_desc_is_not_a_toggle():
    # D-TAB-12: REF-4 made capability rows read-only status; the registry
    # desc must not promise a toggle that does not exist.
    features = _read("features/tabs/features_catalogue.js")  # FIX43-D lazy desc
    assert "Toggle registered capabilities" not in features
    assert "status only, managed in Settings" in features


def test_devqa_no_security_pointer_no_duplicate_prompt_list():
    # D-TAB-6/7/8/9/10: the pure-pointer Security section is gone; the
    # starters gain a Copy button; Notifications is the webhook inbox;
    # prompt templates are a link to Library, not a second list.
    devqa = _read("features/work/devqa.js")
    assert "Security scope check" not in devqa
    assert "dqGoSecurity" not in devqa
    assert "guarded security helpers" not in devqa
    assert "Copy definition" in devqa
    assert "data-copy-starter" in devqa
    assert "Webhook notifications" in devqa
    assert "See prompts in Library" in devqa
    assert "showToolSection('library', 'templates')" in devqa
    assert "/devqa/chat/prompt-templates" not in devqa
    assert "shareable model presets" not in devqa
    features = _read("features/tabs/features.js")
    assert "guarded security helpers" not in features
    work = _read("features/work/work.js")
    assert "guarded security helpers" not in work


def test_tab_strip_scrolls_active_tab_into_view():
    # D-TAB-14: a palette/keyboard switch must not leave the active tab
    # scrolled out of the horizontally scrolling strip.
    tabs = _read("features/tabs/tabs.js")
    assert "scrollIntoView({ block: 'nearest', inline: 'nearest' })" in tabs


def test_ia_counts_after_the_move():
    # D-TAB-4: feature tabs 24 -> 25, Knowledge sections 11 -> 10,
    # Library tabs 4 -> 5 (new library_tabs key).
    # P3-6: Create sub-views 8 -> 9 (Writing Studio added).
    # P3-15 (2026-12-10): Knowledge sections 10 -> 11 (Learnings added).
    # P3-41 (2026-12-10): Create sub-views 9 -> 10 (Motion studio added).
    # P7-8: feature tabs 25 -> 26, Work sections 8 -> 9 (Calendar).
    # P7-9: feature tabs 26 -> 27, Work sections 9 -> 10 (Email).
    # P9-EXIST: feature tabs 27 -> 28, Work sections 10 -> 11 (Automations).
    # P10-DESIGN: feature tabs 28 -> 29, Create sub-views 9 -> 10 (Poster).
    # P49-NIGHT: feature tabs 29 -> 30, Work sections 11 -> 12 (Night work).
    import count_docs_numbers
    numbers = count_docs_numbers.count()
    assert numbers["feature_tabs"] == 30, numbers["feature_tabs"]
    assert numbers["knowledge_sections"] == 12, numbers["knowledge_sections"]
    assert numbers["library_tabs"] == 5, numbers["library_tabs"]
    assert numbers["top_level_destinations"] == 5
    assert numbers["work_sections"] == 12
    # P7-UI-2: Media jobs + Pipeline merged into one Media lane.
    assert numbers["create_subviews"] == 10
