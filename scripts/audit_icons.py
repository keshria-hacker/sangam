#!/usr/bin/env python3
"""Audit Sangam's icon usage against its family contract (P16-REF3).

Sangam's host icon system is the vendored Font Awesome subset
(``assets/fontawesome/css-subset.min.css``, lazy full sheet for
message HTML). The contract lives in root ``DESIGN.md`` ("Icons"):
solid is the default weight, regular is the quiet weight for
secondary message actions, brands only for brand marks, one glyph
keeps one weight unless a recorded exception says why, sizes come
from the text tokens (never Font Awesome size utilities or inline
font-size), decorative glyphs are hidden from assistive tech, and
icon-only controls carry an accessible name.

The audit *shape* — inspect the host set first, then check every
glyph against the family rules instead of eyeballing one screen —
is adapted from the MIT-licensed icon-design skill
(https://github.com/Jaksenc/icon-design, Copyright (c) 2026
Jaksen; see THIRD_PARTY_NOTICES.md section 5). No upstream code is
copied: that tool audits standalone SVGs, while Sangam's glyphs are
font classes, so every rule below is Sangam's own.

Usage:
    python3 scripts/audit_icons.py [--root mainfiles/frontend]
                                   [--json]

Exit 0 = clean, 1 = findings. ``tests/test_p16_ref3_icons.py``
pins the clean state and seeds each defect class on a fixture.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FRONTEND = ROOT / "mainfiles" / "frontend"

# Glyphs that legitimately appear in both weights, with the reason.
# Weight follows the sibling row, not the glyph alone: a quiet
# regular row (message actions) must not borrow a solid glyph, and
# a solid identity row (tabs, New chat) must not borrow a regular
# one. Anything outside this table is a finding.
MIXED_WEIGHT_EXCEPTIONS = {
    "copy": "regular in quiet copy actions; solid beside solid "
            "siblings (poster Duplicate, auth token Copy)",
    "comment": "solid for the chat identity control; regular in "
               "quiet list actions (briefing, library)",
    "message": "solid for the Chat tab identity; regular in chat "
               "history rows and the home empty state",
    "pen-to-square": "solid for New chat and the writing status; "
                     "regular in the quiet message-action row",
}

# Font Awesome 5 alias names -> the canonical 6.x name Sangam uses.
# One concept, one name: aliases duplicate subset rules and split
# searches for "where is the close icon".
ALIAS_NAMES = {
    "fa-times": "fa-xmark",
    "fa-search": "fa-magnifying-glass",
    "fa-cog": "fa-gear",
    "fa-trash-alt": "fa-trash-can",
    "fa-edit": "fa-pen-to-square",
    "fa-share-square": "fa-share-from-square",
    "fa-external-link-alt": "fa-up-right-from-square",
    "fa-history": "fa-clock-rotate-left",
}

# Size utilities bypass the text-token scale; icon size is the
# surrounding text size unless a token rule says otherwise.
SIZE_UTILITIES = {
    "fa-2xs", "fa-xs", "fa-sm", "fa-lg", "fa-xl", "fa-2xl", "fa-fw",
    *(f"fa-{n}x" for n in range(1, 11)),
}

_STYLE = r"fa-(solid|regular|brands)"
_ICON_TAG = re.compile(r"<i\b[^>]*>", re.S)
_CLASS_ATTR = re.compile(r'class="([^"]*)"')
_GLYPH = re.compile(_STYLE + r"\s+fa-([a-z0-9-]+)")
_ICON_ONLY_BUTTON = re.compile(
    r"<button\b([^>]*)>\s*<i\b[^>]*></i>\s*</button>", re.S)


@dataclass
class Finding:
    rule: str
    path: str
    line: int
    detail: str


def _frontend_files(frontend: Path) -> list[Path]:
    files = [p for p in (frontend / "js").rglob("*.js")
             if "vendor" not in p.parts]
    files.append(frontend / "index.html")
    return sorted(p for p in files if p.is_file())


def _is_icon_tag(tag: str) -> bool:
    """An <i> that renders a glyph: a fa-* style class, or a class
    built entirely from an interpolation (``class="${p.icon}"`` /
    ``class="' + iconClass + ' chat-icon"``)."""
    match = _CLASS_ATTR.search(tag)
    if not match:
        return False
    classes = match.group(1)
    return bool(re.search(r"\b" + _STYLE + r"\b", classes)
                or "${" in classes or "' +" in classes)


def audit(frontend: Path = DEFAULT_FRONTEND) -> list[Finding]:
    findings: list[Finding] = []
    weights: dict[str, dict[str, tuple[str, int]]] = defaultdict(dict)

    def add(rule: str, path: Path, text: str, pos: int, detail: str):
        findings.append(Finding(
            rule, str(path.relative_to(frontend.parent.parent))
            if frontend.parent.parent in path.parents else str(path),
            text.count("\n", 0, pos) + 1, detail))

    for path in _frontend_files(frontend):
        text = path.read_text(encoding="utf-8", errors="ignore")
        for match in _ICON_TAG.finditer(text):
            tag = match.group(0)
            if not _is_icon_tag(tag):
                continue
            if "aria-hidden" not in tag:
                add("decorative-aria-hidden", path, text, match.start(),
                    f"decorative icon not hidden from assistive tech: "
                    f"{tag[:90]}")
            style = re.search(r'style="([^"]*)"', tag)
            if style and "font-size" in style.group(1):
                add("inline-icon-size", path, text, match.start(),
                    "icon sized inline; use a text token rule instead")
            if style and re.search(r"(^|;)\s*color\s*:", style.group(1)):
                add("inline-icon-color", path, text, match.start(),
                    "icon coloured inline; inherit the control colour")
            classes = _CLASS_ATTR.search(tag).group(1).split()
            for cls in classes:
                if cls in SIZE_UTILITIES:
                    add("size-utility", path, text, match.start(),
                        f"{cls} bypasses the text-token icon scale")
                if cls in ALIAS_NAMES:
                    add("alias-name", path, text, match.start(),
                        f"{cls} is an old alias; use "
                        f"{ALIAS_NAMES[cls]}")
        for match in _GLYPH.finditer(text):
            style_name, glyph = match.group(1), match.group(2)
            if style_name in ("solid", "regular"):
                weights[glyph].setdefault(
                    style_name,
                    (str(path), text.count("\n", 0, match.start()) + 1))
        for match in _ICON_ONLY_BUTTON.finditer(text):
            attrs = match.group(1)
            if "${" in attrs:
                continue  # name may be interpolated; cannot judge
            if not re.search(r"aria-label|aria-labelledby|title=",
                             attrs):
                add("icon-only-unnamed", path, text, match.start(),
                    "icon-only button without an accessible name")

    for glyph, seen in sorted(weights.items()):
        if len(seen) > 1 and glyph not in MIXED_WEIGHT_EXCEPTIONS:
            where = ", ".join(f"{s} at {p}:{n}"
                              for s, (p, n) in sorted(seen.items()))
            findings.append(Finding(
                "mixed-weight", "", 0,
                f"fa-{glyph} used in both weights ({where}); pick "
                f"one or record an exception with its reason"))
    return sorted(findings, key=lambda f: (f.path, f.line, f.rule))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_FRONTEND,
                        help="frontend directory to audit")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    findings = audit(args.root)
    if args.json:
        print(json.dumps([asdict(f) for f in findings], indent=1))
    elif findings:
        for f in findings:
            where = f"{f.path}:{f.line}" if f.path else "(family)"
            print(f"{where} [{f.rule}] {f.detail}")
        print(f"{len(findings)} icon finding(s)")
    else:
        print("icons clean: family contract holds")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
