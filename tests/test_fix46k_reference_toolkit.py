"""FIX46-K pins: Agentic Dev tools Part 13 reference toolkit.

Mechanism-only adaptations (agent-edit review, theme-token selected
state, plain approval copy) in lazy surfaces.css + lazy JS;
first-load pin untouched. Record: docs/planning/fix46/FIX46-K.md.
No upstream code, names or branding inside Sangam UI.
"""
import gzip
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"
SURF = (FE / "css/surfaces.css").read_text(encoding="utf-8")
SECTION = SURF[SURF.index("/* FIX46-K reference toolkit"):
               SURF.index("/* FIX49-C")]  # RAG-F: own block only; later sheets rules are not FIX46-K
CODE = (FE / "js/features/code-agent/code-agent.js").read_text(
    encoding="utf-8")
STRIP = (FE / "js/features/approvals/strip.js").read_text(
    encoding="utf-8")


def test_diff_review_plain_summary_and_tints():
    # Plain words first: file + added/removed counts, raw diff deeper.
    assert "Changed file: ${result.path || step.tool}" in CODE
    assert "open to review" in CODE
    assert "'ca-diff-add'" in CODE and "'ca-diff-del'" in CODE
    # Token tints only (both themes define these), +/- sign stays in
    # the text so meaning is never colour alone.
    assert ".ca-diff-add{display:block;background:var(--success-soft)" \
        in SECTION
    assert ".ca-diff-del{display:block;background:var(--danger-soft)" \
        in SECTION
    assert "#" not in SECTION.split("*/", 1)[1]  # no hardcoded colour


def test_approval_plain_consequence_copy():
    assert "Nothing runs until you allow it. Deny stops this step." \
        in STRIP
    # Deny visually separated from Allow/Always.
    assert '.approval-strip-actions [data-strip-decide="deny"]' in SECTION


def test_theme_token_selected_state_consistent():
    # Tab-bar look buttons set aria-pressed; they now show the same
    # selected ring as accent swatches (style.css swatch rule).
    assert '[data-tabbar-style][aria-pressed="true"]' in SECTION
    assert "0 0 0 4px var(--accent)" in SECTION


def test_no_tool_branding_in_frontend():
    names = ("dithercn", "ulika", "alloy", "signoff", "velork",
             "hyprmac", "tweakcn", "paradev", "miromiro")
    for path in FE.rglob("*"):
        if path.suffix in (".css", ".js", ".html") and \
                "vendor" not in path.parts:
            text = path.read_text(errors="ignore",
                                  encoding="utf-8").lower()
            for name in names:
                assert name not in text, (name, path)


def test_first_load_budget_unchanged():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
<<<<<<< HEAD
    assert source_gz == 421_455, source_gz  # RAU-B re-pin, shared Show/Hide helper eager (budget 455,000, headroom 33,545 B)
=======
    assert source_gz == 420_096, source_gz  # RAU-F re-pin, artifact/files/privacy CSS deferred (budget 455,000, headroom 34,904 B)
>>>>>>> rau/f
    # (FIX46-F pin 454,874 went stale in later merges; budget 455k)
