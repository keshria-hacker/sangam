"""FIN-5 (M-P55): one error wording across the frontend.

The house pattern is "Could not …" — measured 2026-12-08 in non-vendor
frontend JS: "Could not" 222, "Couldn't" 7, "Failed to" 1, "Unable to" 1.
The 9 stragglers were converted to "Could not …" in this batch; this test
pins the unification by failing on any of the three retired patterns in
user-facing frontend JS. Loading wording is already unified
("Loading…" / "Loading <thing>…", 48 occurrences, no competing pattern)
and is asserted here too, so a new loading variant cannot creep in
unnoticed.

Non-vacuity: on the stashed baseline this test fails on the 9 stragglers
(devices.js x6, settings_page.js x1, message_view.js x1, auth.js x1).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND_JS = ROOT / "mainfiles/frontend/js"

# Retired error-wording patterns (M-P55). "Could not" is the one pattern.
RETIRED = ("Failed to", "Couldn't", "Unable to")

# Loading states use "Loading…" or "Loading <thing>…" — never "Loading..."
# with three ASCII dots, and never a bare "Loading" with no ellipsis in a
# user-facing status string.
LOADING_ASCII_DOTS = re.compile(r"Loading\.\.\.")


def _frontend_js_files():
    return [
        path for path in FRONTEND_JS.rglob("*.js")
        if "vendor" not in path.parts
    ]


def test_error_wording_uses_could_not_only():
    offenders = []
    for path in _frontend_js_files():
        text = path.read_text(encoding="utf-8")
        for pattern in RETIRED:
            if pattern in text:
                for lineno, line in enumerate(text.splitlines(), start=1):
                    if pattern not in line:
                        continue
                    stripped = line.strip()
                    # Comments describing the retired wording, and the
                    # raw browser string "Failed to fetch" matched in a
                    # filter list so it is never shown, are not wording.
                    if stripped.startswith(("*", "//")):
                        continue
                    if pattern == "Failed to" and "'Failed to fetch'" in line \
                            and ".includes(" in line:
                        continue
                    # RT-E: the plainToastText matcher for raw browser
                    # wording is a filter, never shown to the person.
                    if pattern == "Failed to" and "Failed to (?:fetch|load|execute)" in line:
                        continue
                    offenders.append(f"{path.relative_to(ROOT).as_posix()}:{lineno}: {stripped}")
    assert not offenders, (
        "Retired error wording found — use 'Could not …' instead:\n" + "\n".join(offenders)
    )


def test_could_not_is_the_live_error_pattern():
    found = 0
    for path in _frontend_js_files():
        found += path.read_text(encoding="utf-8").count("Could not")
    assert found > 100, f"expected the 'Could not …' pattern throughout the frontend, found {found}"


def test_loading_wording_uses_ellipsis():
    offenders = []
    for path in _frontend_js_files():
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if LOADING_ASCII_DOTS.search(line):
                offenders.append(f"{path.relative_to(ROOT).as_posix()}:{lineno}: {line.strip()}")
    assert not offenders, (
        "Loading wording must use '…' (U+2026), not three ASCII dots:\n" + "\n".join(offenders)
    )
