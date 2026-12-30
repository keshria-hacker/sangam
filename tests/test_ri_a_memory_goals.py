"""Round I lane A: memory/personalisation labels + goals/habits.

Reproduced in a real browser (desktop + 390px, IST) before fixing:
- Settings memory browser chips/counts said episodic/semantic/
  procedural while Knowledge and its own Edit form said Fact/Event/
  How-to; counts read "2memories" with no singular.
- Forgetting a memory (Settings, Knowledge list, pinned facts)
  claimed "permanent / cannot be undone" and offered no Undo,
  although the delete is journaled and returns undo_entry_id.
- Knowledge memory rows showed a bare importance score ("0.90").
- On a 390px phone the memory filter/search rows ran off-screen
  (.memory-controls never wrapped).
- Personalisation {{date}} preview used the UTC date: at 00:23 IST
  it previewed yesterday. Renaming "Search" or "Home" changed
  nothing anywhere (the page is called Overview).
- A goal could be created and selected, never edited, completed or
  deleted from its screen; status codes showed raw (in_progress);
  the empty task list showed two different empty messages at once.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_memory_browser_plain_kind_labels():
    ui = _read("js/features/settings/memory-ui.js")
    assert "episodic: 'episodic'" not in ui
    assert "KIND_LABEL = { episodic: 'Event', semantic: 'Fact'" in ui
    assert "KIND_LABEL[m.kind] || 'Memory'" in ui
    assert "total === 1 ? 'memory' : 'memories'" in ui


def test_memory_forget_offers_undo_not_permanent():
    ui = _read("js/features/settings/memory-ui.js")
    assert "permanently forget" not in ui
    assert "cannot be undone" not in ui
    assert "deleted.undo_entry_id" in ui
    assert "label: 'Undo'" in ui
    knowledge = _read("js/features/knowledge/knowledge.js")
    assert "This memory will be permanently removed" not in knowledge
    assert "data.removed" not in knowledge
    assert "forgottenToast('Memory forgotten'" in knowledge
    assert "forgottenToast('Pinned fact forgotten'" in knowledge
    assert "Importance ${Number(m.importance).toFixed(2)}" in knowledge


def test_memory_controls_wrap_on_phone():
    css = _read("css/surfaces.css")
    assert ".memory-controls{display:flex; flex-wrap:wrap;" in css
    assert ".memory-controls .provider-key-input{flex:1; min-width:0;}" in css


def test_personalisation_preview_local_date_and_live_labels():
    section = _read("js/features/settings/personalization_section.js")
    assert "new Date().toISOString().slice(0, 10)" not in section
    assert "['overview', 'Overview']" in section
    assert "['search', 'Search']" not in section
    assert "['home', 'Home']" not in section
    from backend.personalization import parse_label_overrides
    assert parse_label_overrides({"overview": "Ghar"}) == {"overview": "Ghar"}


def test_memory_toggle_descriptions_say_the_effect():
    schema = _read("js/shared/settings_schema.js")
    assert "Remember from chats by itself" in schema
    assert "only remembers what you save yourself" in schema
    assert "they are used straight away" in schema


def test_goals_edit_complete_delete_and_plain_status():
    hub = _read("js/features/agents/hub.js")
    assert "GOAL_STATUS_LABELS" in hub
    assert "in_progress: 'In progress'" in hub
    assert "data-goal-edit-form" in hub
    assert "`Mark goal done: ${goal.title}`" in hub
    assert "`Delete goal ${goal.title}`" in hub
    assert "deleted.undo_journal_id" in hub
    # One empty message, not the old status+list pair.
    assert "No tasks yet. Create a goal above" not in hub
    assert "No tasks in this goal yet." in hub


def test_restored_memory_timestamps_sort_with_fresh_ones():
    # Undo-restore writes naive-UTC stamps, fresh saves aware ones;
    # the mixed sort used to crash and empty the whole list.
    from backend.memory.models import MemoryRecord
    fresh = MemoryRecord.from_chroma("a", "x", {
        "kind": "semantic", "last_accessed": "2026-12-27T01:00:00+00:00"})
    restored = MemoryRecord.from_chroma("b", "y", {
        "kind": "semantic", "last_accessed": "2026-12-27T02:00:00"})
    ordered = sorted([fresh, restored],
                     key=lambda r: (r.last_accessed, r.id), reverse=True)
    assert [r.id for r in ordered] == ["b", "a"]
