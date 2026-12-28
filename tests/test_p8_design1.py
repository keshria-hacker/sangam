"""P8-DESIGN-1 canvas-first + design/docs depth pins.

Static pins plus the notebook studio-transform catalogue; behaviour is
proven by the Chromium probe in the batch evidence.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles" / "frontend"
JS = FE / "js"
CSS = ((FE / "css" / "style.css").read_text(encoding="utf-8")
       + (FE / "css" / "surfaces.css").read_text(encoding="utf-8"))  # RAL-F: canvas CSS deferred


def _read(rel):
    return (JS / rel).read_text(encoding="utf-8")


def test_diagrams_canvas_first_grouped_one_primary():
    src = _read("features/create/diagrams.js")
    assert 'class="diag-canvas"' in src and 'class="diag-stage"' in src
    # Preview stage comes after controls in DOM (right pane desktop,
    # order:-1 first on mobile via CSS) and Save is the one primary
    # (P9-EXIST made saving the diagram the primary action; export
    # stays one click beside it).
    assert src.index("diag-controls") < src.index("diag-stage")
    assert src.count("btn-primary") == 1
    assert "data-diag-save" in src.split("btn-primary")[1][:120]
    for label in ("Import a diagram", "Brand style", "More export options",
                  "Check diagram", "Export SVG", "Export PNG",
                  "Download source", "Import file"):
        assert label in src, label
    # Every pre-existing control id survives the recomposition.
    for hook in ("data-diag-picker", "data-diag-type-chooser", "data-diag-editor",
                 "data-diag-brand", "data-diag-apply-brand", "data-diag-lint",
                 "data-diag-export-source", "data-diag-export-svg2",
                 "data-diag-export-png2", "data-diag-import-format",
                 "data-diag-import-paste", "data-diag-open-import",
                 "data-diag-preview", "data-diag-tweaks", "data-diag-text"):
        assert hook in src, hook
    block = CSS.split("P8-DESIGN-1 canvas-first")[1]
    assert ".diag-stage{order:-1" in block  # preview first on mobile
    assert "position:sticky" in block


def test_design_preview_dominant_and_workflows_canvas_first():
    block = CSS.split("P8-DESIGN-1 canvas-first")[1]
    assert ".design-studio{grid-template-columns:minmax(0,1fr) minmax(0,1.6fr)" in CSS
    wf = _read("features/workflows/workflows.js")
    # List + canvas before templates, JSON create behind disclosure.
    assert wf.index("Your workflows") < wf.index("wfCanvasTitle") \
        < wf.index("Start from a template") < wf.index("Create from JSON (advanced)")
    assert "workflows-canvas-first" in wf
    for hook in ("wfName", "wfDefinition", "wfCreateBtn", "wfPreviewBtn",
                 "wfTemplates", "wfList", "wfCanvas", "wfExternal", "wfRuns"):
        assert hook in wf, hook


def test_code_explorer_diff_side_by_side_run_options_disclosed():
    src = _read("features/code-agent/code-agent.js")
    assert src.count("ca-explorer-grid") == 2
    assert "Run options" in src
    # Run stays visible before the disclosure; advanced selects inside it.
    assert src.index('id="caRun"') < src.index("Run options") < src.index('id="caMode"')
    for hook in ("caTask", "caIters", "caTdd", "caEstimate", "caStop",
                 "caWsTree", "caWsPreview", "caWsDiff", "caFileTree",
                 "caFilePreview", "caTerminal"):
        assert hook in src, hook


def test_z_index_scale_tokens_exact_no_literals():
    assert not re.search(r"z-index:\s*\d", CSS), "raw z-index literal remains"
    for token, value in (("--z-base", 0), ("--z-dropdown", 50),
                         ("--z-modal", 400), ("--z-toast", 600),
                         ("--z-banner", 1000), ("--z-skip", 10000),
                         ("--z-top", 20000)):
        assert f"{token}:{value};" in CSS, token
    assert CSS.count("z-index:var(--z-") >= 33  # 39 literals, duplicate rules removed


def test_preset_gallery_preview_descriptions_and_dtcg_export():
    src = _read("features/settings/theme_tokens.js")
    # Gallery still first, token editor still behind disclosure.
    assert src.index("data-preset-gallery") < src.index("data-token-editor")
    assert "sg-preset-preview" in src and "sg-preset-desc" in src
    assert src.count("description: '") >= 6
    assert "Download colours for design tools" in src and "data-export-dtcg" in src
    assert "$value" in src and "$type" in src and "'color'" in src \
        and "'dimension'" in src and "sangam-design-tokens.json" in src


def test_writing_word_count_target_live():
    src = _read("features/create/writing_studio.js")
    assert "data-ws-word-count" in src and "data-ws-word-target" in src
    assert "updateWordCount" in src and "target reached" in src
    assert "min to read" in src


def test_notebook_studio_transforms_catalogue():
    from backend.api_routes.notebooks_routes import BUILTIN_TRANSFORMS

    keys = [t["key"] for t in BUILTIN_TRANSFORMS]
    assert keys == ["summarise", "timeline", "faq", "key-claims",
                    "study-guide", "flashcards", "quiz", "briefing",
                    "mind-map", "data-table"]
    for item in BUILTIN_TRANSFORMS:
        # Grounded prompts: no invented facts, honest empty cells.
        assert item["prompt"].strip()
    joined = " ".join(t["prompt"] for t in BUILTIN_TRANSFORMS).lower()
    assert "do not invent" in joined and "rather than guessing" in joined
    nb = _read("features/knowledge/notebooks.js")
    assert "flashcards, quiz, briefing, mind map, data table" in nb
