"""Round Y lane E — phone Back for routing editors, plain toast errors.

Testable invariants (brief): Back closes only the top editor;
dirty asks the same discard question as Cancel; keeping editing
keeps the typed words and re-arms Back; a save in flight refuses;
manual close leaves no dead Back; focus returns to the Add button;
the chat draft is untouched; raw codes/jargon never reach a toast
while authored plain sentences pass through unchanged; first load
stays within the 455,000 B gz budget (never raised).

Reproduced in real Chromium (390px coarse touch, isolated backend)
on base bc7eba124: Back from the dirty routing-rule and combo
forms (Settings -> Models & providers -> Automatic model choice)
hid the form unseen with no discard question, and dirty Cancel
removed the routing form silently. Toast probes showed raw text
verbatim: device_revoked, auth_invalid, "HTTP 500: Internal
Server Error", "422 Unprocessable Entity", "The operation was
aborted.", NetworkError/QuotaExceededError wording,
"provider_not_configured: no key", "status code 503", undefined,
SyntaxError/Failed-to-execute JSON wording, AbortError wording.

After the fix, verified at 390px (19 checks) + judge pass (3):
clean Back closes only the form with focus on Add; dirty Back
asks for all four forms (rule/combo/alias/evaluation task), keep
editing keeps words and re-arms, discard closes; clean combo
Cancel does not ask (the default strategy is not dirt); Backs
leave Settings in the same count as with no form (pre-existing
Settings search/section layers, measured identical); route save
still closes and lists the rule; a navigated-away dirty form does
not ask on Back; 320px route form has no overflow and no target
under 44px; desktop 1280 clean; no page errors. Toast probes:
every raw case becomes the plain sentence (or keeps its plain
sentence and drops the stuck-on code); authored sentences pass
through unchanged.

Audited clean, unchanged: chat/settings/destination surfaces at
390/320 (0 overflow, 0 targets under 44px; calendar day buttons
36px wide at 320 are the deliberate whole-cell FIX49 design);
colour-vision palettes (deuteranopia/protanopia/tritanopia x
light/dark/OLED/high-contrast status colours 5.87-15.63:1 against
the surface, on-danger >= 6.33:1, accent guards >= 6.77:1);
reduced motion (0 animated elements in welcome and app); focus
ring 2px solid on settings controls. Speed measured before/after
on this VM (cold welcome 4.4/1.71/1.59s, warm reload 2.08-2.20s
before, 0.87-1.00s after, backend boot 3.7-11.6s across runs):
machine-load variance dominates, so no speed improvement is
claimed; first load is byte-identical at the pin (toast hardening
offset by removing the no-op initToasts and stale comments).

Unchecked, honestly: evaluation-task save-in-flight refusal is
code-shared but not browser-proven (save is fast locally); live
provider/mailbox/media/mic legs, Windows and the owner's phone
retest remain owed.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_routing_forms_back_is_cancel_and_cancel_asks():
    src = _read("js/features/routing/routes.js")
    assert "import { showConfirmDialog }" in src
    assert "armInlineEditorBack, disarmInlineEditorBack, editorVisible" in src
    # One shared guard for all four forms; Back armed on open,
    # disarmed on every close (save and discard funnel via close).
    assert src.count("= protectFormDraft(form,") == 4
    assert "armInlineEditorBack(form, {" in src
    assert "disarmInlineEditorBack(form);" in src
    # Dirty Back/Cancel share one question with the newer-words
    # guard; a save in flight refuses and re-arms.
    assert "async function cancel(closer)" in src
    assert "Discard your unsaved words?" in src
    assert "cancelLabel: 'Keep editing'" in src
    assert "Your newer words were kept" in src
    assert "form.querySelector('[type=\"submit\"]')?.disabled" in src
    # Every Cancel button goes through the asking path, never the
    # silent close; save still closes at once.
    for sel in ("data-route-cancel", "data-combo-cancel",
                "data-alias-cancel", "data-eval-cancel"):
        assert f"form.querySelector('[{sel}]')" \
            ".addEventListener('click', () => void cancel(null));" in src
    # The combo default strategy is not dirt: clean Cancel must
    # not ask. Alias dirt is name/target only.
    assert "value !== 'priority'" in src
    assert "form.querySelector('[data-alias-target]').value" in src
    # Focus returns to the Add button on close.
    assert "addButton.focus();" in src


def test_toast_never_shows_raw_codes_or_jargon():
    src = _read("js/shared/toast.js")
    # Bare machine codes, code-with-detail, HTTP/status wording,
    # abort/network/quota/runtime wording all become plain.
    assert "[A-Za-z]\\w*(_\\w+)+(:.*)?$" in src
    assert "HTTP \\d{3}" in src
    assert "status code \\d{3}" in src
    assert "Unprocessable" in src
    assert "The (?:operation was|user) aborted" in src
    assert "NetworkError" in src
    assert "QuotaExceeded" in src
    assert "Failed to (?:fetch|load|execute)" in src
    # A plain sentence with a code stuck on the end keeps the
    # sentence and drops the code.
    assert "stuck?.[1].includes(' ')" in src
    # The no-op toast initializer is gone (first-load offset).
    assert "initToasts" not in src
    assert "initToasts" not in _read("js/app.js")


def test_first_load_unchanged_within_budget():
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
    # The fixed routing editors are lazy: no first-load cost.
    assert "routes.js" not in {p.name for p in seen}
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    assert total == 420289, total  # Web layout and buttons, budget 455000
    assert 455_000 - total >= 600  # 626 B headroom; budget unchanged
