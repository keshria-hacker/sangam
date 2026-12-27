"""Round W lane E — phone Back for agent/prompt editors + trim.

Reproduced in real Chromium (390px coarse touch, isolated backend,
mock provider) on base 4060b67ab:

- Work > Agents: Back from New/Edit agent and from Build in 4
  steps switched tab to Chat and left the form open unseen (clean
  and dirty alike). The builder's Cancel also discarded typed
  words with no question, reopening it reset a half-built agent
  silently, and Cancel/close dropped focus to <body>.
- Library > Prompts: Back from New/Edit prompt switched tab and
  left the form open unseen; an unchanged Edit asked "discard?"
  on Cancel because dirty meant "fields non-empty".
- Back is now each editor's Cancel: clean closes only the form
  (focus back on New agent / Build in 4 steps / New prompt),
  dirty asks the same discard question as Cancel (keep-editing
  keeps the typed words and re-arms Back; words typed while the
  question is open are never discarded under the first answer),
  a save/create in flight refuses, and a form already navigated
  away from does not swallow Back. Verified after the fix at
  390px, 320px and desktop 1280, including no dead Back
  afterwards (next Back returns to the previous tab, chat draft
  kept) and prompt save/edit-unchanged closing without a question.

Audited clean in the same runs (no change made): every
destination/section at 390px and 320px — no document horizontal
overflow and no sub-44px phone targets (closed-<details> rows and
sr-only inputs excluded; calendar day buttons are whole-cell by
design at 320px, FIX49-C); Work/Knowledge More menus Back-close;
text/status/accent contrast >= 5.57:1 in Paper/Ink/OLED/high-
contrast across off/deuteranopia/protanopia/tritanopia; reduced
motion collapses animation durations.

First load: dead eager CSS removed (.agent-result, .skill-result,
.typing-indicator/typingBounce, standalone .settings-body — the
classes are never emitted by JS/HTML/backend) plus concise trims
of the longest history comments in style.css (gist and ids kept).
Measured with the existing pin script: 454,394 -> 453,201 B gz
(1,799 B headroom, budget 455,000 unchanged). The editor modules
are lazy, so the Back fixes themselves cost no first load.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_agent_form_and_builder_back_is_cancel():
    src = _read("js/features/agents/hub.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    # One shared arming helper; both editors use it, and a form
    # navigated away from lets Back continue to the previous tab.
    assert src.count("armFormBack(wrap,") == 3  # definition + 2 editors
    assert "if (!rec.visible()) { history.back(); return; }" in src
    assert "function disarmFormBack(wrap)" in src
    # Dirty Back/Cancel share one discard question with the
    # newer-words guard; busy save/create refuses and re-arms.
    assert "async function confirmDiscardAgentForm()" in src
    assert "async function confirmDiscardBuilder()" in src
    # RZ-C: builder + agent form + shared inline-form guard.
    assert src.count("Your newer words were kept") == 3
    assert "if (saving) { if (closer) pushOverlayHistory(closer); return; }" in src
    assert "if (creating) { if (closer) pushOverlayHistory(closer); return; }" in src
    # Reopening the builder asks before resetting typed words.
    assert "builderGuards.get(wrap)" in src
    assert "!await existing.confirmDiscard()) return;" in src
    # Focus returns to the opener on close.
    assert "focusOpener(bodyEl, '#hubNew', wrap)" in src
    assert "focusOpener(bodyEl, '#hubBuild4', wrap)" in src
    # Builder Cancel no longer discards silently.
    assert "data-b-cancel]')?.addEventListener('click', () => void cancelBuilder(null))" in src


def test_prompt_form_back_is_cancel_and_dirty_is_baseline():
    src = _read("js/features/library/library.js")
    assert "import { popOverlayHistory, pushOverlayHistory }" in src
    assert "pushOverlayHistory(closePromptForBack)" in src
    assert "popOverlayHistory(closePromptForBack)" in src
    # Dirty = changed from how the form opened, so an unchanged
    # Edit closes without a discard question.
    assert "let formBaseline = formWords();" in src
    assert "const formDirty = () => !form.hidden && formWords() !== formBaseline;" in src
    assert src.count("formBaseline = formWords();") == 3
    # Save in flight refuses Back; navigated-away form lets Back
    # continue; close returns focus to New prompt.
    assert "if (submitBtn?.disabled) { pushOverlayHistory(closePromptForBack); return; }" in src
    assert "if (!form.offsetParent) { history.back(); return; }" in src
    assert "newPromptBtn?.focus();" in src
    # New/Edit/Cancel/save all go through the one open/close pair.
    assert src.count("openPromptForm();") == 2
    assert src.count("closePromptForm();") == 3


def test_dead_eager_css_gone_live_result_rules_stay():
    css = _read("css/style.css")
    for dead in (".agent-result", ".skill-result", ".typing-indicator",
                 "typingBounce"):
        assert dead not in css, dead
    assert ".settings-body{overflow-y:auto" not in css
    # Live neighbours and dynamic families stay.
    for live in (".rl-result{", ".tool-nav-item{", ".stream-cursor{"):
        assert live in css, live
    # .ca-result lives in deferred surfaces.css (moved earlier).
    assert ".ca-result{" in _read("css/surfaces.css")


def test_first_load_trim_measured_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    # The fixed editors are lazy: no first-load cost.
    names = {p.name for p in seen}
    assert not {"hub.js", "library.js"} & names
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total == 453390, total  # RAA F+G seam pin, budget 455000
    assert 455_000 - total >= 1_600  # 1,610 headroom; budget unchanged
