#!/usr/bin/env python3
"""Deterministic design-slop checker (stabilisation batch 10, D-STAB10-4).

Reimplemented natively from the *idea and rule-catalogue shape* of
pbakaus/impeccable's 62 deterministic slop rules (Apache-2.0; see
docs/planning/ADAPTED_CODE_REGISTER.md row A7): static rules, ranked
findings, machine-readable output, stale-waiver detection. No upstream
code, binary or rule text is copied.

Rules (each finding carries file:line evidence):
  SLOP-01  hardcoded colour literal outside the token definitions (CSS).
           Token-derived colours (var(--...)) are fine; overlay scrims
           rgba(0,0,0,alpha) / rgba(10,10,12,alpha) are theme-independent
           by definition (they darken whatever is behind them) and are
           allowed. Everything else literal is slop: a theme colour that
           cannot follow the Paper/Ink themes.
  SLOP-02  hardcoded px in a spacing/type property (padding, margin, gap,
           font-size, line-height) that a token covers. 0 is fine.
  SLOP-03  border-radius px outside the token set. Allowed: the token
           values (--radius-4/6/8/10/12/14/20/26/999), 0, 50%, and
           <=3px hairlines (stream cursor, chart bar, accent bar).
  SLOP-04  static inline style="..." in JS (or markup in index.html)
           carrying a hardcoded px or colour value. ${...} data values
           (provider colours, computed geometry/percentages) are stripped
           before the check, so data-driven styles pass.
  SLOP-05  `.style.display = ...` assignment in JS. Visibility toggles
           use the .hidden class (style.css), which is the convention
           tabs.js / library.js already use. The one exception is the
           show/hide helper in shared/utils.js (it must restore
           table-row/table-cell), covered by a waiver.
  SLOP-06  purple-to-blue linear/radial/conic gradient (the impeccable
           tell, checked by hue: a purple stop 260-300deg AND a blue
           stop 210-250deg). A scrim gradient (transparent -> black) is
           not one.
  SLOP-08  gradient text (D-POL-0b, playbook P-01 extension): any
           `background-clip: text` (or -webkit- prefixed) in CSS/JS —
           the gradient-text tell. Plain text colour stays a token.
  SLOP-09  diagram style (D-POL-0b, playbook P-08 extension): shadow,
           gradient or glow literals in the diagram renderer files
           (frontend diagrams.js, backend diagram_ir.py / diagrams.py).
           Diagram output is 1px hairlines, no shadows/gradients/glow.
  SLOP-07  WARN (never fails the run): the card-radius split — both
           --radius-10 and --radius-12 are in use for card surfaces.
           Recorded as a deliberate non-unification in D-STAB10-3.

Waivers live in scripts/design-slop-waivers.json (rule + file + substring
+ reason, and an optional line pin for findings whose selector sits on the
previous line). A waiver must match at least one finding or the run fails
(stale-waiver rule, impeccable's --report-unused-ignores idea). At most
MAX_WAIVERS waivers may exist; the test suite pins the exact count.

Exit codes (impeccable's shape): 0 clean (WARNs allowed), 2 FAIL
findings, 1 unscannable target / stale waiver / waiver-cap breach.
`--report-unused-ignores` lists the waivers that match nothing and
exits 1 when any exist (0 when none) — the named entry point to the
stale-waiver rule above.
Usage: scripts/design-slop-check.py [--json] [--root <repo root>]
       [--report-unused-ignores]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

MAX_WAIVERS = 15

# P51B87-C: both shipped sheets — surfaces.css lazy-loads but is
# still app chrome; scanning only style.css let the create-frame
# waivers go stale when those rules moved there (P51B86-G).
CSS_FILES = (Path("mainfiles/frontend/css/style.css"),
             Path("mainfiles/frontend/css/surfaces.css"))
JS_DIR = Path("mainfiles/frontend/js")
HTML_FILE = Path("mainfiles/frontend/index.html")
WAIVERS_FILE = Path("scripts/design-slop-waivers.json")

# Properties whose px values a design token covers (D-STAB10-1: font-size,
# padding, margin and gap are already tokenized; this rule guards the gain).
SPACING_TYPE_PROPS = ("padding", "margin", "gap", "font-size", "line-height")

HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
RGB_RE = re.compile(r"rgba?\([^)]*\)")
HSL_RE = re.compile(r"hsla?\([^)]*\)")
PX_RE = re.compile(r"(\d+(?:\.\d+)?)px")
DECL_RE = re.compile(r"([a-z-]+)\s*:\s*([^;}{]+)")
TOKEN_DEF_RE = re.compile(r"^\s*--[a-z0-9_-]+\s*:")
STYLE_ATTR_RE = re.compile(r"""style\s*=\s*("([^"]*)"|'([^']*)')""")
INTERP_RE = re.compile(r"\$\{[^{}]*\}")
DISPLAY_ASSIGN_RE = re.compile(r"\.style\.display\s*=")
GRADIENT_RE = re.compile(r"(?:linear|radial|conic)-gradient\(([^;}{]*)\)")
GRADIENT_TEXT_RE = re.compile(r"(?:-webkit-)?background-clip\s*:\s*text\b")
# D-POL-0b (SLOP-09): the diagram renderer files — style literals there
# are output style, not app chrome.
DIAGRAM_FILES = (
    Path("mainfiles/frontend/js/features/create/diagrams.js"),
    Path("mainfiles/backend/diagram_ir.py"),
    Path("mainfiles/backend/diagrams.py"),
)
DIAGRAM_STYLE_RE = re.compile(
    r"box-shadow|drop-shadow\(|(?:linear|radial|conic)-gradient\(|text-shadow|filter\s*:\s*[^;]*blur")


@dataclass
class Finding:
    rule: str
    severity: str  # "FAIL" or "WARN"
    file: str
    line: int
    evidence: str

    def as_dict(self) -> dict:
        return {"rule": self.rule, "severity": self.severity, "file": self.file,
                "line": self.line, "evidence": self.evidence}


@dataclass
class Waiver:
    rule: str
    file: str
    match: str
    reason: str
    line: int | None = None  # optional: pin the waiver to one line, for
    # findings whose selector sits on the previous line (multi-line rules).


def _hue_of(color: str):
    """Hue in degrees for a hex / rgb() / named colour stop, or None."""
    color = color.strip().lower()
    named = {"purple": 270, "blue": 240, "violet": 270, "indigo": 260,
             "rebeccapurple": 270, "mediumpurple": 260, "slateblue": 250,
             "royalblue": 225, "dodgerblue": 210, "deepskyblue": 195,
             "transparent": None, "black": None, "white": None}
    if color in named:
        return named[color]
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})", color)
    if m:
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    else:
        m = re.fullmatch(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", color)
        if not m:
            return None
        r, g, b = (int(v) for v in m.groups())
    mx, mn = max(r, g, b), min(r, g, b)
    if mx == mn:
        return None
    d = mx - mn
    if mx == r:
        hue = (60 * ((g - b) / d) + 360) % 360
    elif mx == g:
        hue = 60 * ((b - r) / d) + 120
    else:
        hue = 60 * ((r - g) / d) + 240
    return hue


def _is_scrim(value: str) -> bool:
    """Overlay scrims are theme-independent black; they are not slop."""
    v = re.sub(r"\s+", "", value)
    return v.startswith("rgba(0,0,0,") or v.startswith("rgba(10,10,12,")


def check_css(path: Path, findings: list[Finding]) -> dict:
    """Scan one stylesheet. Returns {'radius_tokens': set[int], 'radius_used': set[int]}."""
    radius_tokens: set[int] = set()
    radius_used: set[int] = set()
    lines = path.read_text(encoding="utf-8").splitlines()
    for lineno, raw in enumerate(lines, 1):
        line = raw
        # Token definitions are never usages: strip `--name: value;` first.
        # (Names may contain underscores, e.g. --hljs-built_in.)
        stripped = re.sub(r"--[a-z0-9_-]+\s*:[^;}{]+;?", "", line)
        for m in re.finditer(r"--radius-[a-z0-9]+\s*:\s*(\d+)px", line):
            radius_tokens.add(int(m.group(1)))
        for m in DECL_RE.finditer(stripped):
            prop, value = m.group(1), m.group(2)
            if prop == "border-radius":
                for tok in re.split(r"[\s,]+", value.strip()):
                    if not tok or tok in {"0", "0px"}:
                        continue
                    vm = re.fullmatch(r"var\(--radius-([a-z0-9]+)\)", tok)
                    if vm:
                        # Token use: record the step it stands for (999 = pill).
                        name = vm.group(1)
                        radius_used.add(999 if name == "pill" else
                                        int(name) if name.isdigit() else name)
                        continue
                    if tok.startswith("var("):
                        continue
                    if tok.endswith("%"):
                        continue
                    pm = re.fullmatch(r"(\d+(?:\.\d+)?)px", tok)
                    if pm:
                        num = float(pm.group(1))
                        radius_used.add(int(num) if num == int(num) else num)
                        if num <= 3 or num in radius_tokens:
                            continue
                        findings.append(Finding("SLOP-03", "FAIL", path.as_posix(), lineno,
                                                f"border-radius:{tok} is not a design token ({raw.strip()[:100]})"))
                continue
            if prop in SPACING_TYPE_PROPS or any(
                    prop.startswith(p + "-") for p in SPACING_TYPE_PROPS):
                for pm in PX_RE.finditer(value):
                    if float(pm.group(1)) == 0:
                        continue
                    findings.append(Finding("SLOP-02", "FAIL", path.as_posix(), lineno,
                                            f"{prop}:{value.strip()[:80]} uses hardcoded {pm.group(0)}"))
            # SLOP-01: colour literals (token-derived var() values excluded by
            # the token-def strip above only for defs; here var() args are
            # skipped because RGB_RE/HSL_RE would match rgba(var(--...))).
            for m in HEX_RE.finditer(value):
                findings.append(Finding("SLOP-01", "FAIL", path.as_posix(), lineno,
                                        f"hardcoded colour {m.group(0)} ({raw.strip()[:100]})"))
            for rx in (RGB_RE, HSL_RE):
                for m in rx.finditer(value):
                    if "var(" in m.group(0) or _is_scrim(m.group(0)):
                        continue
                    findings.append(Finding("SLOP-01", "FAIL", path.as_posix(), lineno,
                                            f"hardcoded colour {m.group(0)} ({raw.strip()[:100]})"))
        for m in GRADIENT_RE.finditer(stripped):
            stops = [s.strip() for s in m.group(1).split(",")]
            hues = [_hue_of(s.split(" ")[0]) for s in stops]
            hues = [h for h in hues if h is not None]
            if any(260 <= h <= 300 for h in hues) and any(210 <= h <= 250 for h in hues):
                findings.append(Finding("SLOP-06", "FAIL", path.as_posix(), lineno,
                                        f"purple-to-blue gradient ({raw.strip()[:100]})"))
        # SLOP-08: gradient text. (Mask-image fades use the same
        # gradient() syntax but carry no colour stops and no
        # background-clip:text, so they never match here.)
        if GRADIENT_TEXT_RE.search(stripped):
            findings.append(Finding("SLOP-08", "FAIL", path.as_posix(), lineno,
                                    f"gradient text via background-clip:text ({raw.strip()[:100]})"))
    return {"radius_tokens": radius_tokens, "radius_used": radius_used}


def _check_inline_style(text: str, path: Path, lineno: int, findings: list[Finding]) -> None:
    """SLOP-04 on one style="..." value with ${...} data stripped."""
    static = INTERP_RE.sub("", text)
    static = re.sub(r"\$\{[^}]*\}", "", static)
    for m in PX_RE.finditer(static):
        if float(m.group(1)) == 0:
            continue
        findings.append(Finding("SLOP-04", "FAIL", path.as_posix(), lineno,
                                f'static inline style "{text[:100]}" uses hardcoded {m.group(0)}'))
        return
    for m in HEX_RE.finditer(static):
        findings.append(Finding("SLOP-04", "FAIL", path.as_posix(), lineno,
                                f'static inline style "{text[:100]}" uses hardcoded colour {m.group(0)}'))
        return


def check_js_file(path: Path, findings: list[Finding]) -> None:
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        for m in STYLE_ATTR_RE.finditer(raw):
            _check_inline_style(m.group(2) or m.group(3) or "", path, lineno, findings)
        if DISPLAY_ASSIGN_RE.search(raw):
            findings.append(Finding("SLOP-05", "FAIL", path.as_posix(), lineno,
                                    f".style.display assignment — use the .hidden class ({raw.strip()[:100]})"))
        # .style.<prop> = '...px' / '#hex' literals (computed values carry
        # no digits, so they pass: e.g. left + 'px', width = pct + '%').
        for m in re.finditer(r"\.style\.[a-zA-Z]+\s*=\s*(['\"])(.*?)\1", raw):
            if ".style.display" in raw[:m.start() + 20]:
                continue
            lit = m.group(2)
            if PX_RE.search(lit) or HEX_RE.search(lit):
                findings.append(Finding("SLOP-04", "FAIL", path.as_posix(), lineno,
                                        f"static .style assignment {m.group(0)[:100]}"))
        for m in GRADIENT_RE.finditer(raw):
            stops = [s.strip() for s in m.group(1).split(",")]
            hues = [_hue_of(s.split(" ")[0]) for s in stops]
            hues = [h for h in hues if h is not None]
            if any(260 <= h <= 300 for h in hues) and any(210 <= h <= 250 for h in hues):
                findings.append(Finding("SLOP-06", "FAIL", path.as_posix(), lineno,
                                        f"purple-to-blue gradient ({raw.strip()[:100]})"))
        if GRADIENT_TEXT_RE.search(raw):
            findings.append(Finding("SLOP-08", "FAIL", path.as_posix(), lineno,
                                    f"gradient text via background-clip:text ({raw.strip()[:100]})"))


def check_html(path: Path, findings: list[Finding]) -> None:
    text = path.read_text(encoding="utf-8")
    # The file:// fallback lives inside <script> (no stylesheet there by
    # design); only markup style="..." attributes are app design.
    text = re.sub(r"<script[\s\S]*?</script>", "", text)
    for lineno, raw in enumerate(text.splitlines(), 1):
        for m in STYLE_ATTR_RE.finditer(raw):
            _check_inline_style(m.group(2) or m.group(3) or "", path, lineno, findings)


def check_diagram_style(root: Path, findings: list[Finding]) -> None:
    """SLOP-09: no shadow/gradient/glow literals in diagram renderers."""
    for rel in DIAGRAM_FILES:
        path = root / rel
        if not path.is_file():
            continue
        for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            m = DIAGRAM_STYLE_RE.search(raw)
            if m:
                findings.append(Finding("SLOP-09", "FAIL", rel.as_posix(), lineno,
                                        f"diagram style literal {m.group(0)!r} "
                                        f"({raw.strip()[:100]})"))


def load_waivers(root: Path) -> list[Waiver]:
    wf = root / WAIVERS_FILE
    if not wf.is_file():
        return []
    try:
        data = json.loads(wf.read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise SystemExit(f"design-slop-check: cannot read waivers: {exc}") from exc
    out = []
    for w in data.get("waivers", []):
        out.append(Waiver(w["rule"], w["file"], w["match"], w.get("reason", ""),
                          w.get("line")))
    return out


def apply_waivers(findings: list[Finding], waivers: list[Waiver]) -> tuple[list[Finding], list[Waiver]]:
    """Returns (unwaived findings, stale waivers)."""
    used = [False] * len(waivers)
    kept = []
    for f in findings:
        waived = False
        for i, w in enumerate(waivers):
            # QA-07: normalise separators on both sides — waiver files
            # are forward-slash, Windows paths are not.
            if (f.rule == w.rule
                    and f.file.replace("\\", "/").endswith(
                        w.file.replace("\\", "/"))
                    and w.match in f.evidence
                    and (w.line is None or w.line == f.line)):
                used[i] = True
                waived = True
        if not waived:
            kept.append(f)
    return kept, [w for w, u in zip(waivers, used) if not u]


def run(root: Path) -> tuple[list[Finding], list[Finding], list[Waiver], str | None]:
    """Returns (fails, warns, stale waivers, error or None)."""
    css_files = [root / f for f in CSS_FILES]
    js_dir = root / JS_DIR
    html = root / HTML_FILE
    for p in (*css_files, js_dir, html):
        if not p.exists():
            return [], [], [], f"unscannable target: {p} does not exist"
    findings: list[Finding] = []
    info = {"radius_tokens": set(), "radius_used": set()}
    for css in css_files:
        sheet = check_css(css, findings)
        info["radius_tokens"] |= sheet["radius_tokens"]
        info["radius_used"] |= sheet["radius_used"]
    for js in sorted(js_dir.rglob("*.js")):
        if "vendor" in js.parts:
            continue
        check_js_file(js, findings)
    check_html(html, findings)
    check_diagram_style(root, findings)
    # SLOP-07 (WARN): the card-radius split, recorded in D-STAB10-3.
    used = info["radius_used"]
    if 10 in used and 12 in used:
        findings.append(Finding("SLOP-07", "WARN", css_files[0].as_posix(), 1,
                                "card surfaces use both --radius-10 and --radius-12 "
                                "(deliberate non-unification, D-STAB10-3)"))
    waivers = load_waivers(root)
    if len(waivers) > MAX_WAIVERS:
        return [], [], [], (f"waiver cap breached: {len(waivers)} waivers "
                           f"(max {MAX_WAIVERS})")
    kept, stale = apply_waivers(findings, waivers)
    fails = [f for f in kept if f.severity == "FAIL"]
    warns = [f for f in kept if f.severity == "WARN"]
    return fails, warns, stale, None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Deterministic design-slop checker.")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--root", default=".", help="repo root (default: cwd)")
    # D-P344-4: impeccable's --report-unused-ignores, the named entry
    # point to the existing stale-waiver rule — lists the waivers that
    # match nothing and exits 1 when any exist (0 when none), the same
    # semantics as the default stale-waiver failure.
    ap.add_argument("--report-unused-ignores", action="store_true",
                    help="list waivers that match no finding and exit 1 if any exist")
    args = ap.parse_args(argv)
    root = Path(args.root)
    fails, warns, stale, error = run(root)
    if error:
        print(f"design-slop-check: ERROR: {error}", file=sys.stderr)
        return 1
    if args.report_unused_ignores:
        if args.json:
            print(json.dumps({"unused_waivers": [
                {"rule": w.rule, "file": w.file, "match": w.match,
                 "reason": w.reason} for w in stale]}, indent=1))
        elif stale:
            for w in stale:
                print(f"design-slop-check: unused ignore: "
                      f"{w.rule} {w.file} match={w.match!r} ({w.reason})")
        else:
            print("design-slop-check: 0 unused ignores")
        return 1 if stale else 0
    if stale:
        for w in stale:
            print(f"design-slop-check: ERROR: stale waiver (matches nothing): "
                  f"{w.rule} {w.file} match={w.match!r}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"findings": [f.as_dict() for f in fails + warns]}, indent=1))
    else:
        for f in fails + warns:
            print(f"{f.severity} {f.rule} {f.file}:{f.line}: {f.evidence}")
        print(f"design-slop-check: {len(fails)} FAIL, {len(warns)} WARN")
    return 2 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
