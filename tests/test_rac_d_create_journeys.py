"""Round AC lane D: create/documents/research/design/media/data.

Reproduced in real Chromium (desktop 1280 + phone 390) before
fixing: an unsaved poster (name + added layer) reopened as the
starter layout after reload, and renaming an unsaved poster was
not even dirty — no warning, name gone. The RAB-D residuals
reset beside kept words: writing tone friendly came back
concise, motion quality high came back medium and storyboard
steps were lost, data drop-duplicates came back unticked. A
research report download claimed to carry everything the page
shows but dropped the depth/scope/mode/passages/evidence/cost
lines and the screenshot-read note. Design guide/HTML download
failures never said nothing was downloaded.
"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles" / "frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_extra_drafts_share_scope_and_discard_forget():
    helper = _read("js/shared/inline_editor_back.js")
    for name in ("readExtraDraft", "saveExtraDraft", "wireExtraDraft"):
        assert f"export function {name}" in helper
    # Confirmed-discard tab close forgets extra drafts too.
    discard = helper.split("export function discardWorkspaceFormDrafts")[1]
    assert "extraDraftRoots" in discard.split("export function")[0]
    # A select's untouched default is not stored as a draft.
    assert "option[selected]" in helper


def test_poster_page_kept_across_reload():
    poster = _read("js/features/design/poster-canvas.js")
    assert "wireExtraDraft(bodyEl, 'poster'" in poster
    assert "saveExtraDraft('poster'" in poster
    # Rename-only is dirty; kept/too-large said in plain words.
    assert "title !== savedTitle" in poster
    assert "kept on this device" in poster
    assert "too large to keep on this device" in poster
    # Restore only over the pristine starter, shape validated.
    assert "isUsableDesign(parsed)" in poster
    assert "Your unsaved poster is back" in poster


def test_writing_data_motion_picks_kept():
    writing = _read("js/features/create/writing_studio.js")
    for field in ("data-ws-rewrite-tone", "data-ws-cite-type",
                  "data-ws-comments-language",
                  "data-ws-comments-persona"):
        assert field in writing.split("const draftFields =")[1] \
            .split("wireFormDraft")[0]
    # Polish still promises nothing is stored.
    assert "data-ws-polish-input" not in writing \
        .split("const draftFields =")[1].split(";")[0]

    data = _read("js/features/create/data_analysis.js")
    for name in ('name="op-trim"', 'name="op-dedup"',
                 'name="op-drop-empty"', 'name="op-normalize"',
                 'name="fill-method"', 'name="claim-op"'):
        assert name in data
    for field in ("#daOpDedup", "#daFillMethod", "#daClaimOp"):
        assert field in data.split("const draftFields =")[1] \
            .split("wireFormDraft")[0]

    motion = _read("js/features/create/motion.js")
    assert "[data-motion-quality]" in motion
    assert "wireExtraDraft(bodyEl, 'motion-steps'" in motion
    assert "saveExtraDraft('motion-steps'" in motion


def test_research_export_carries_shown_run_lines():
    research = _read("js/features/knowledge/research.js")
    export = research.split("export function researchReportMarkdown")[1] \
        .split("export const RESEARCH")[0]
    for line in ("## About this research", "Depth:", "Search limited to:",
                 "Search scope: All web.", "Mode:", "Passages read:",
                 "Evidence looks sufficient", "Cost:",
                 "Read from a screenshot of the page"):
        assert line in export


def test_design_download_failures_say_nothing_downloaded():
    design = _read("js/features/design/design-studio.js")
    assert design.count("Nothing was downloaded") >= 3
    assert "The download came back empty." in design
