"""Round T lane A: chat retry visibility + stale-contract repairs.

Reproduced before fixing:

- The focused continue-retry smoke failed at base: a failed tool
  step showed "Working out the maths / Failed" with its Retry
  button hidden inside the collapsed <details>, so nobody could
  find it, and the button's aria-label leaked the raw tool name
  ("Retry calculate_arithmetic call"). The smoke also expected
  raw kind/status codes on media cards ("image"/"failed") that
  plain labels replaced. Retry now stays visible under the plain
  summary with a plain label and a plain "did not finish" note;
  the smoke asserts the plain contract end to end in Chromium.
- test_clarification's 4 project-search failures were stale
  expectations, not product defects: project search rows carry
  an exact matched-window ``snippet`` (None for a title-only
  match) that the project UI renders, and project delete returns
  200 with an Undo journal id instead of 204. Those tests now
  assert the exact new contract (see test_clarification.py).

These pins keep the visible/plain retry from regressing back
into the collapsed details or raw-name labels.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MESSAGE_VIEW = (
    ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
).read_text(encoding="utf-8")
STYLE = (ROOT / "mainfiles/frontend/css/style.css").read_text(
    encoding="utf-8")
SMOKE = (ROOT / "tests/e2e/verify_app_smoke.py").read_text(
    encoding="utf-8")


def test_failed_tool_retry_is_visible_not_inside_collapsed_details():
    # Appended to the tool element itself, after the <details>, so
    # it is visible without expanding the developer-depth block.
    assert "toolEl.appendChild(retryBtn);" in MESSAGE_VIEW
    assert "querySelector('details').appendChild(retryBtn)" \
        not in MESSAGE_VIEW


def test_failed_tool_retry_speaks_plainly():
    assert "This step did not finish. You can try it again." \
        in MESSAGE_VIEW
    assert "'This step did not finish.'" in MESSAGE_VIEW
    # The accessible name uses the plain activity label, never the
    # raw tool name a beginner cannot read.
    assert "`Retry: ${toolActivityLabel(toolCall.name)" \
        in MESSAGE_VIEW
    assert "Retry ${toolCall.name" not in MESSAGE_VIEW
    assert "Tool call retried" not in MESSAGE_VIEW
    assert "Could not retry the tool call" not in MESSAGE_VIEW
    assert "That worked this time" in MESSAGE_VIEW


def test_failed_tool_note_and_retry_are_tappable():
    assert ".tool-call-error-note{" in STYLE
    assert ".tool-call-retry-btn{" in STYLE
    assert "min-height:44px" in STYLE.split(
        ".tool-call-retry-btn{", 1)[1].split("}", 1)[0]


def test_continue_retry_smoke_asserts_plain_contract():
    assert "has_text='Working out the maths'" in SMOKE
    assert "name='Retry: Working out the maths'" in SMOKE
    assert "has_text='calculate_arithmetic'" not in SMOKE
    assert "'Retry calculate_arithmetic call'" not in SMOKE
    # Media cards: plain kind/state words, not raw codes.
    assert "has_text='Generate image'" in SMOKE
    assert "name=re.compile('^Retry Generate image job')" in SMOKE
    assert "'.kn-mem'" not in SMOKE.split(
        "SG-0379: retry a failed media job", 1)[1].split(
        "SG-0388", 1)[0]
