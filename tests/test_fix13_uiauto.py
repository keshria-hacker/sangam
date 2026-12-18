"""FIX13-UIAUTO pins: automation/workflow placement + premium pass.

Evidence: tests/e2e/probe_fix13_uiauto.py (real backend + Chromium,
1280/768/390/320, seeded workflows/automations/triggers/integrations)
and docs/planning/fix13/FIX13-UIAUTO.md.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
# FIX13 seam: surface styles ship in css/surfaces.css (async);
# read shipped CSS in cascade order.
CSS = ((FE / "css/style.css").read_text(encoding="utf-8")
       + (FE / "css/surfaces.css").read_text(encoding="utf-8"))
WF = (FE / "js/features/workflows/workflows.js").read_text(encoding="utf-8")
AUTO = (FE / "js/features/automations/ui.js").read_text(encoding="utf-8")


def test_canvas_deliberate_grid_palette_rail_toolbar_above_canvas():
    # Before: palette 1040-1670px tall, canvas 1200px+ below it,
    # Save buried mid-stack. Now: rail left (desktop), toolbar
    # directly above canvas, Run/Save anchored right, work column
    # first in DOM so phones open on the canvas, not the step list.
    assert 'class="wf-canvas-layout"' in WF
    assert 'class="wf-canvas-toolbar" role="toolbar"' in WF
    assert WF.index('id="wfCanvasSaveBtn"') < WF.index('id="wfCanvasArea"')
    assert WF.index('class="wf-canvas-main"') < WF.index("${paletteHtml()}")
    block = CSS.split("FIX13-UIAUTO", 1)[1]
    assert 'grid-template-columns:300px minmax(0,1fr)' in block
    assert 'grid-template-areas:"palette main"' in block
    assert ".wf-toolbar-spacer{flex:1" in block
    assert "position:sticky" in block  # palette rail
    # Zoom is a segmented group with a visible level + end states.
    assert 'class="wf-zoom-level"' in WF
    assert "zoom <= 0.4 ? ' disabled'" in WF
    assert "zoom >= 2 ? ' disabled'" in WF


def test_canvas_rerender_keeps_words_and_focus():
    # Before: zoom/select/connect wiped AI-ask, subgraph name and
    # playground input, and dropped focus to <body>.
    assert "keptWords" in WF and "keptFocus" in WF
    for field in ("wfAiAsk", "wfGroupName", "wfPlayInput"):
        assert field in WF.split("keptWords", 1)[1][:300]
    assert "document.activeElement === document.body" in WF


def test_node_keyboard_journey_and_port_state():
    # Arrows move, Escape cancels connecting, port exposes pressed
    # state, node name carries status + wires, focus ring visible,
    # port hit area grows past the 14px dot (44px on coarse).
    assert "'ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'" in WF
    assert "event.shiftKey ? 40 : 10" in WF
    assert "Connecting cancelled." in WF
    assert 'aria-pressed="${connectFrom === n.id}"' in WF
    assert "connects to ${outs.join(', ')}" in WF
    assert 'role="region" aria-label="Workflow canvas' in WF
    assert 'aria-hidden="true" focusable="false"' in WF  # edges svg
    block = CSS.split("FIX13-UIAUTO", 1)[1]
    assert ".wf-node:focus-visible{outline:2px solid var(--focus-ring)" in block
    assert ".wf-port-out::after" in block and "inset:-15px" in block


def test_workflow_rows_named_and_grouped():
    # Before: 9 identical names per row set (Run x3, Canvas x3...),
    # 9 controls wrapping ragged. Now title / run / actions lines,
    # every control named for its workflow, delete separated right.
    for label in ("Run input JSON for", "Open canvas for",
                  "Activity for", "Delete workflow ${"):
        assert label in WF, label
    assert 'class="wf-row-run"' in WF and 'class="wf-row-actions"' in WF
    block = CSS.split("FIX13-UIAUTO", 1)[1]
    assert ".wf-row-actions .wf-del-btn{margin-left:auto" in block
    # Wire delete + edge selects name their exact wire/ends.
    assert "Delete wire ${escapeHtml(e.from)} to ${escapeHtml(e.to)}" in WF
    assert 'aria-label="Edge from step"' in WF
    assert 'aria-label="Edge to step"' in WF
    # Delete step asks first (was one-click, no canvas undo).
    assert "Delete step “${node.id}”?" in WF


def test_describe_and_secondary_rows_enter_keys():
    assert "bodyEl.querySelector('#wfDescribe')" in WF
    assert "aiAsk('explain')" in WF  # Enter = safe explain, not edit
    assert "groupSelected();" in WF


def test_automation_cards_contain_actions():
    # Before: actions overflowed cards by 92-144px at 1280/768 and
    # a card measured 439px wide on a 390px phone.
    block = CSS.split("FIX13-UIAUTO", 1)[1]
    assert "minmax(min(100%,260px),1fr)" in block
    assert ".automations .hub-actions{flex-wrap:wrap" in block
    assert ".automations .hub-actions .hub-danger{margin-left:auto;}" in block
    assert ".automations .hub-card{min-width:0" in block
    assert 'grid-template-areas:"title action" "hint action"' in block


def test_forms_show_only_relevant_fields_and_focus():
    # Check form showed URL + file + count together; trigger form
    # showed cron + automation + agent task together and never
    # focused its first field.
    assert 'data-check-for="url"' in AUTO
    assert 'data-check-for="file"' in AUTO
    assert 'data-check-for="internal"' in AUTO
    assert "syncCheckFields" in AUTO
    assert 'data-trg-kind="cron"' in AUTO
    assert 'data-trg-target="automation"' in AUTO
    assert 'data-trg-target="agent_task"' in AUTO
    assert "syncTriggerFields" in AUTO
    assert "form.elements.name.focus" in AUTO
    # .hub-form label{display:block} must not defeat [hidden].
    block = CSS.split("FIX13-UIAUTO", 1)[1]
    assert ".automations .hub-form label[hidden]{display:none;}" in block


def test_card_reload_restores_focus_and_delete_titles():
    assert "captureCardFocus" in AUTO and "restoreCardFocus" in AUTO
    assert AUTO.count("restoreCardFocus(wrap, keptFocus)") == 3
    for title in ('title="Delete trigger"', 'title="Delete automation"',
                  'title="Delete integration"'):
        assert title in AUTO, title


def test_ai_draft_still_never_auto_activates():
    # Guard rail: the placement pass must not change activation.
    assert "enabled: false" in WF  # AI draft opens paused
    assert "Nothing was switched on" in WF
    assert "paused until you switch it on" in WF  # templates
