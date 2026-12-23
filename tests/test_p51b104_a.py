"""P51B104-A: REQ-C agent-surfaces recheck + manifest secondary actions.

Defect: create_artifact/update_artifact are filed under Documents in
TOOL_SURFACE, so surface_actions() returned [] for Diagrams, Design,
Poster and Engineering, and list_agents_skills left Skills empty.
list_surface_actions("poster") therefore told a weak model the Poster
surface had no operate tool, and a compound "open poster tab and
create…" prompt was offered open_surface with no create tool — the
mode/surface loss REQ-C §2.2 calls a defect. Surfaces with genuinely
no operate tool must stay [] honestly.
"""
import asyncio
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]


def test_secondary_surface_actions_cover_artifact_surfaces():
    from backend.capability_manifest import (
        SECONDARY_SURFACE_ACTIONS,
        SURFACES,
        TOOL_SURFACE,
        surface_actions,
    )
    for sid in ("create.diagrams", "create.design", "create.poster",
                "work.engineering"):
        assert surface_actions(sid) == ["create_artifact",
                                        "update_artifact"], sid
    assert surface_actions("library.skills") == ["list_agents_skills"]
    # Primary filing unchanged; secondary rows name real tools/surfaces.
    assert TOOL_SURFACE["create_artifact"] == "create.documents"
    assert set(SECONDARY_SURFACE_ACTIONS) <= set(SURFACES)
    for names in SECONDARY_SURFACE_ACTIONS.values():
        assert set(names) <= set(TOOL_SURFACE)
    # Honestly tool-less surfaces stay empty — nothing invented.
    for sid in ("create.studio", "work.security",
                "library.templates", "library.reference"):
        assert surface_actions(sid) == [], sid
    # No duplicates anywhere in the manifest.
    for sid in SURFACES:
        actions = surface_actions(sid)
        assert len(actions) == len(set(actions)), sid


def test_list_surface_actions_poster_names_create_tool():
    from backend.tools import surface_tools as st

    one = asyncio.run(st.list_surface_actions_handler("poster"))
    assert one["surface_id"] == "create.poster"
    assert one["actions"] == ["create_artifact", "update_artifact"]
    whole = asyncio.run(st.list_surface_actions_handler())
    by_id = {s["id"]: s["actions"] for s in whole["surfaces"]}
    assert by_id["create.design"] == ["create_artifact",
                                      "update_artifact"]
    assert by_id["create.studio"] == []


def test_compound_open_poster_offers_create_tool():
    from backend.capability_orchestration import capability_decide
    from backend.tools import builtin  # noqa: F401
    from backend.tools.registry import registry

    enabled = registry.get_enabled()
    guidance = SimpleNamespace(mode="conversational", intent=None)
    for msg in ("open poster tab and create a sale poster",
                "open design tab and create a landing page"):
        decision = capability_decide(msg, enabled, guidance)
        offered = {t.name for t in decision.filtered_tools}
        assert {"open_surface", "create_artifact"} <= offered, msg


def test_req_c_b104_recheck_recorded():
    # Suite Y1 re-pin: per-batch doc literals expired at the
    # development-one freeze (deleted batch records are history,
    # never re-added). Durable current-truth invariants only.
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    def read(rel):
        return (root / rel).read_text(encoding="utf-8")
    state = read("docs/planning/CURRENT_STATE.md")
    assert "development-one" in state
    assert "729 Implemented / 4 Partially / 0 Not implemented of 733" in state
    assert "454,508 / 455,000" in state
    assert "No push" in state and "no ZIP" in state
    index = read("docs/README.md")
    assert "729 Implemented / 4 Partially" in index
    assert "planning/CURRENT_STATE.md" in index
    assert "Where things live" in index
    links = read("docs/planning/ALL_GIVEN_LINKS.md")
    nums = [int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", links, re.M)]
    assert nums == list(range(1, 123))
    for rel in ("README.md", "ARCHITECTURE.md",
                "docs/planning/HANDOVER.md"):
        assert "Sangam" in read(rel), rel
