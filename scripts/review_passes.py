#!/usr/bin/env python3
"""Named review passes (Phase 3 batch P3-44, D-P344-5).

Impeccable's Finish commands `harden` / `clarify` / `onboard` as named,
repeatable passes over Sangam's rendered surfaces — their substance was
covered ad hoc in the polish-round self-review, but never as named
passes a later batch can re-run. Ideas only (Apache-2.0); no upstream
code or text is copied.

The passes are pure functions over a rendered-surface snapshot dict
(no Playwright import here, so unit tests run without a browser). The
snapshot is produced by tests/e2e/probe_p3_44_review_passes.py, which
renders real surfaces in Chromium and collects the fields below:

  surface         str — surface id, e.g. "library.templates"
  theme           str — "dark" | "light"
  width           int — viewport width the snapshot was taken at
  empty           bool — the surface renders an empty state
  console_errors  list[str] — page errors / console errors seen
  overflow        list[{el, detail}] — horizontal-overflow entries
  clipped         list[{el, detail}] — elements whose text is clipped
                      (scrollWidth exceeds clientWidth)
  long_tokens     list[{el, token, length}] — unbroken tokens that
                      overflow their box at 390px (i18n sweep)
  text            str — visible body text (clarify copy scan)
  controls        list[{tag, name, disabled, title, describedby}]
  headings        list[{level, text}]
  empty_text      str — visible prose of the empty state (onboard only)
  empty_actions   list[{name, disabled, title, describedby}] — actions
                      on the surface (onboard only; P-11's primary action
                      is per-surface, so it may sit outside the marker's
                      own container)
  empty_state_actions
                  list[...] — actions inside the empty-state container
                      (onboard only; the dead-control check is scoped
                      here — a disabled working control elsewhere on the
                      surface, e.g. an image-op button gated on picking
                      a source file, is explained by the surface's own
                      visible hint text, not a dead control)

Each pass returns a list of findings ({pass, code, message}); an empty
list is a pass. Exit codes follow the slop checker's shape: 0 clean,
2 findings.

Usage: scripts/review_passes.py [--pass harden|clarify|onboard|all]
           <snapshot.json>
  The JSON file holds one snapshot dict or a list of them.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

PASSES = ("harden", "clarify", "onboard")

# clarify: placeholder / invented copy that must never ship in a render.
# TODO/TBD match only in all-caps (a "To-do" feature label is fine;
# a bare TODO in rendered copy is a defect). "dummy" matches the word
# only ("dummy text" / "dummy data"), not substrings.
PLACEHOLDER_RES = (
    re.compile(r"lorem ipsum", re.I),
    re.compile(r"\blorem\b", re.I),
    re.compile(r"\bplaceholder\b", re.I),
    re.compile(r"coming soon", re.I),
    re.compile(r"\bdummy\b", re.I),
    re.compile(r"\bTBD\b"),
    re.compile(r"\bTODO\b"),
)


def _finding(pass_name: str, code: str, message: str) -> dict:
    return {"pass": pass_name, "code": code, "message": message}


def check_harden(snapshot: dict) -> list[dict]:
    """harden: error / overflow / i18n sweep."""
    out = []
    for err in snapshot.get("console_errors") or []:
        out.append(_finding("harden", "console-error",
                            f"console/page error: {str(err)[:200]}"))
    for entry in snapshot.get("overflow") or []:
        out.append(_finding("harden", "overflow",
                            f"{entry.get('el', '?')} — {entry.get('detail', '')}"[:200]))
    for entry in snapshot.get("clipped") or []:
        out.append(_finding("harden", "text-clipped",
                            f"{entry.get('el', '?')} — {entry.get('detail', '')}"[:200]))
    for entry in snapshot.get("long_tokens") or []:
        out.append(_finding("harden", "long-token",
                            f"{entry.get('el', '?')}: unbroken token "
                            f"{str(entry.get('token', ''))[:40]!r} "
                            f"({entry.get('length')} chars) overflows at 390px"))
    return out


def check_clarify(snapshot: dict) -> list[dict]:
    """clarify: copy rewrite pass — no placeholder copy, every control
    named, every heading carrying text."""
    out = []
    text = snapshot.get("text") or ""
    for rx in PLACEHOLDER_RES:
        m = rx.search(text)
        if m:
            out.append(_finding("clarify", "placeholder-copy",
                                f"placeholder copy in visible text: {m.group(0)!r}"))
    for c in snapshot.get("controls") or []:
        if not (c.get("name") or "").strip():
            out.append(_finding("clarify", "unnamed-control",
                                f"{c.get('tag', '?')} with no accessible name"))
    for h in snapshot.get("headings") or []:
        if not (h.get("text") or "").strip():
            out.append(_finding("clarify", "empty-heading",
                                f"h{h.get('level', '?')} with no text"))
    return out


def check_onboard(snapshot: dict) -> list[dict]:
    """onboard: empty-state design pass. Applies only to empty surfaces;
    a non-empty surface passes vacuously (the runner reports it as
    skipped, not passed)."""
    if not snapshot.get("empty"):
        return []
    out = []
    prose = (snapshot.get("empty_text") or "").strip()
    if len(prose) < 20:
        out.append(_finding("onboard", "no-empty-explanation",
                            "empty state has no explanatory sentence "
                            f"({len(prose)} chars of prose)"))
    actions = snapshot.get("empty_actions") or []
    enabled = [a for a in actions if not a.get("disabled")
               and (a.get("name") or "").strip()]
    if not enabled:
        out.append(_finding("onboard", "no-primary-action",
                            "empty state has no enabled primary action"))
    # Dead controls are scoped to the empty-state container itself: a
    # disabled working control elsewhere on the surface (an image-op
    # button gated on picking a source file, a Generate button waiting
    # on the engine check) is explained by the surface's own visible
    # hint text, not a dead control. Snapshots that predate the split
    # fall back to empty_actions.
    state_actions = snapshot.get("empty_state_actions")
    if state_actions is None:
        state_actions = actions
    for a in state_actions:
        if a.get("disabled") and not (a.get("title") or "").strip() \
                and not a.get("describedby"):
            out.append(_finding("onboard", "dead-control",
                                f"disabled control {a.get('name') or '?'} with no "
                                "explanation (title / aria-describedby)"))
    return out


CHECKS = {"harden": check_harden, "clarify": check_clarify,
          "onboard": check_onboard}


def run_passes(snapshot: dict, passes: tuple[str, ...] = PASSES) -> dict:
    """Returns {pass_name: [findings]} for the requested passes."""
    return {name: CHECKS[name](snapshot) for name in passes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Named review passes "
                                 "(harden / clarify / onboard).")
    ap.add_argument("--pass", dest="passes", action="append",
                    choices=PASSES, default=[],
                    help="pass to run (repeatable; default: all)")
    ap.add_argument("snapshot", help="snapshot JSON file (one snapshot "
                    "dict, or a list of them)")
    args = ap.parse_args(argv)
    wanted = tuple(args.passes) if args.passes else PASSES
    try:
        data = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        print(f"review-passes: cannot read snapshot: {exc}", file=sys.stderr)
        return 1
    snapshots = data if isinstance(data, list) else [data]
    total = 0
    for snap in snapshots:
        surface = snap.get("surface", "?")
        results = run_passes(snap, wanted)
        for name in wanted:
            findings = results[name]
            if name == "onboard" and not snap.get("empty"):
                print(f"SKIP onboard {surface}: surface is not empty")
                continue
            if findings:
                total += len(findings)
                for f in findings:
                    print(f"FAIL {name} {surface}: [{f['code']}] {f['message']}")
            else:
                print(f"PASS {name} {surface}")
    if total:
        print(f"review-passes: {total} finding(s)")
        return 2
    print("review-passes: 0 findings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
