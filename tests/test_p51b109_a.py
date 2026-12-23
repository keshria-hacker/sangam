"""P51B109-A — artifact not-found in plain words.

At base every artifact 404 outside the export route (fixed in
P51B106-F) answered a bare ``"Artifact not found"`` (one site with
a trailing period, the revision sites ``"Artifact or revision not
found"``, the goal sites ``"Goal artifact not found"``) and the
agent tools returned the same bare error. The web UI shows the
raw ``detail``, so the user got jargon with no next step, and the
envelope repeated it as ``error.message``. The detail itself is
now the export route's plain wording (minus "Nothing was
downloaded"), so UI, envelope and tool readers all get it; the
404 status and the owner-or-missing sameness are unchanged.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

_FILES = [
    "mainfiles/backend/api_routes/artifacts_routes.py",
    "mainfiles/backend/api_routes/artifact_kv_routes.py",
    "mainfiles/backend/api_routes/conn2_routes.py",
    "mainfiles/backend/api_routes/distribution_routes.py",
    "mainfiles/backend/api_routes/team_pipeline_routes.py",
    "mainfiles/backend/tools/feature_tools.py",
]

_BARE = [
    '"Artifact not found"',
    '"Artifact not found."',
    '"Artifact or revision not found"',
    '"Goal artifact not found"',
    '"No goal artifact for this run"',
    '"Artifact has no saved version"',
    'detail="Version not found"',
]


def _sources() -> dict[str, str]:
    return {rel: (_ROOT / rel).read_text(encoding="utf-8")
            for rel in _FILES}


def test_no_bare_artifact_not_found_remains():
    for rel, source in _sources().items():
        for bare in _BARE:
            assert bare not in source, (rel, bare)


def test_plain_wording_at_every_site():
    joined = "\n".join(_sources().values())
    # 10 artifact routes + KV + connector + distribution +
    # 5 agent tools share the document sentence, plus the export
    # route's earlier P51B106-F site (split literals still carry
    # both halves).
    assert joined.count("That document could not be found. ") == 19
    assert joined.count("That document or saved version could not be ") == 2
    # 1 here + the export route's 2 tracked-version sites.
    assert joined.count("That saved version could not be found. ") == 3
    assert joined.count("That document has no saved version yet. ") == 2
    assert joined.count("That goal artifact could not be found. ") == 3
    assert "This run has no goal artifact yet." in joined
    # Agent tools point the model at the recovery tool.
    assert joined.count("list_artifacts shows the saved documents") == 5


def test_envelope_carries_the_plain_sentence():
    from backend.contracts import http_error_body

    detail = ("That document could not be found. "
              "It may have been deleted.")
    body = http_error_body(404, detail, correlation_id="c")
    assert body["detail"] == detail
    assert body["error"]["code"] == "not_found"
    assert body["error"]["message"] == detail


def test_record_pin():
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
