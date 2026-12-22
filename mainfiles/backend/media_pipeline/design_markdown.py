"""Design-guide (DESIGN.md) import, lint and token export.

A user can bring their own design guide — one Markdown file naming the
visual theme, colour roles, typography, layout, components, responsive
behaviour and do/do-not rules — and Sangam turns it into a checked
design-system contract (the same shape ``design.py`` already critiques
and transforms), instead of the guide being prose an agent may or may
not follow. Tokens are extracted from frontmatter, token tables,
``name: value`` bullets and CSS custom properties, each carrying the
line it came from as evidence. Nothing is rendered, fetched or run:
script/HTML/event-handler content is reported as an error and never
stored, external references are named (the guide must work offline),
and conflicts keep the first definition with the clash reported —
never a silent merge. A saved contract exports back to CSS custom
properties, token JSON, or a design guide that round-trips through
this importer. Pure text work: no AI, no network, weak-laptop fine.
"""
from __future__ import annotations

import colorsys
import json
import re

from .design import contrast_ratio

MAX_TOKENS = 500
MAX_FINDINGS = 100

_GROUP_ALIASES = {
    "colors": "color", "colours": "color", "colour": "color",
    "color": "color", "typography": "typography", "type": "typography",
    "font": "typography", "fonts": "typography",
    "spacing": "spacing", "space": "spacing",
    "rounded": "radius", "radius": "radius", "radii": "radius",
    "motion": "motion", "animation": "motion",
    "shadow": "elevation", "shadows": "elevation",
    "elevation": "elevation",
}

_SECTION_PATTERNS = (
    ("theme", ("theme", "atmosphere", "visual identity", "overview")),
    ("color", ("colour", "color", "palette")),
    ("typography", ("typography", "type scale", "fonts")),
    ("layout", ("layout", "spacing", "grid")),
    ("components", ("component", "buttons", "inputs", "cards")),
    ("elevation", ("elevation", "shadow", "depth")),
    ("motion", ("motion", "animation", "loading")),
    ("responsive", ("responsive", "breakpoint", "mobile")),
    ("accessibility", ("accessibility", "contrast", "focus")),
    ("do-not", ("do and do not", "do's and don'ts", "dos and donts",
                "do / do not", "guidelines", "rules")),
)
_RECOMMENDED_SECTIONS = ("color", "typography", "layout", "components",
                         "responsive", "do-not")

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_CSS_VAR_RE = re.compile(r"--([a-zA-Z0-9-]+)\s*:\s*([^;{}]+);")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_BULLET_RE = re.compile(
    r"^\s*[-*]\s+(?:`([^`]+)`|\*\*([^*]+)\*\*|([A-Za-z][\w-]*))"
    r"\s*[:—-]\s*(.+?)\s*$")
_UNSAFE_RES = (
    re.compile(r"<\s*(script|iframe|object|embed|form)\b", re.I),
    re.compile(r"\bon\w+\s*=", re.I),
    re.compile(r"javascript\s*:", re.I),
    re.compile(r"data\s*:\s*text/html", re.I),
    re.compile(r"expression\s*\(", re.I),
)
_NAMED_COLORS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "green": "#008000", "blue": "#0000ff", "grey": "#808080",
    "gray": "#808080", "orange": "#ffa500", "purple": "#800080",
    "pink": "#ffc0cb", "brown": "#a52a2a", "gold": "#ffd700",
    "transparent": None,
}
_FOREGROUND_NAMES = ("text", "foreground", "ink", "body-text",
                     "primary-text", "text-primary", "on-background")
_BACKGROUND_NAMES = ("background", "bg", "paper", "base", "surface",
                     "background-color", "bg-base", "page")


def _kebab(name: str) -> str:
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", str(name).strip())
    name = re.sub(r"[^a-zA-Z0-9]+", "-", name).strip("-").lower()
    return name[:64]


def _group_for(name: str, value: str, hint: str | None) -> str:
    if _HEX_RE.match(value.strip()):
        return "color"
    if hint == "color" and _normalise_color(value) is None:
        hint = None  # a size mentioned under Colour is still a size
    if hint:
        return hint
    for group, prefixes in (
            ("color", ("color", "colour", "bg", "accent", "ink", "paper")),
            ("typography", ("font", "type", "size", "leading", "weight")),
            ("spacing", ("space", "spacing", "gap", "pad", "margin")),
            ("radius", ("radius", "rounded", "corner")),
            ("motion", ("motion", "duration", "ease", "transition"))):
        if any(name == p or name.startswith(p + "-") or f"-{p}-" in f"-{name}-"
               for p in prefixes):
            return group
    return "other"


def _normalise_color(value: str) -> str | None:
    """Hex for hex/rgb()/hsl()/common named colours, else None."""
    v = value.strip().lower()
    if _HEX_RE.match(v):
        if len(v) == 4:
            v = "#" + "".join(c * 2 for c in v[1:])
        return v
    m = re.match(r"rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)", v)
    if m:
        return "#%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups())
    m = re.match(r"hsla?\(\s*([\d.]+)(?:deg)?[,\s]+([\d.]+)%[,\s]+([\d.]+)%", v)
    if m:
        h, s, lightness = (float(m.group(1)) / 360, float(m.group(2)) / 100,
                           float(m.group(3)) / 100)
        r, g, b = colorsys.hls_to_rgb(h, lightness, s)
        return "#%02x%02x%02x" % (round(r * 255), round(g * 255),
                                  round(b * 255))
    return _NAMED_COLORS.get(v)


def _value_is_unsafe(value: str) -> bool:
    v = value.lower()
    return any(x in v for x in (";", "{", "}", "<", ">", "url(",
                                "expression(", "javascript:"))


def _clean_value(raw: str) -> str:
    """First token-like value from a bullet/table cell.

    ``#b7791f — primary action`` keeps the hex; ``16px (body)`` keeps
    the dimension; a font stack keeps its commas but drops a trailing
    em-dash explanation.
    """
    v = raw.strip().strip("`").strip()
    v = re.split(r"\s+[—–]\s+", v)[0].strip()
    m = re.match(r"(#[0-9a-fA-F]{3,6})\b", v)
    if m:
        return m.group(1)
    m = re.match(r"(-?[\d.]+(?:px|rem|em|%|ms|s|vh|vw|ch)?)\b", v)
    if m and re.match(r"-?[\d.]", v):
        return m.group(1)
    return v.strip().strip(",").strip()


class _Collector:
    def __init__(self) -> None:
        self.tokens: dict[str, dict[str, str]] = {}
        self.evidence: list[dict] = []
        self.findings: list[dict] = []

    def finding(self, code: str, severity: str, message: str,
                line: int | None = None, fix: str = "") -> None:
        if len(self.findings) >= MAX_FINDINGS:
            return
        item = {"code": code, "severity": severity, "message": message}
        if line:
            item["line"] = line
        if fix:
            item["fix"] = fix
        self.findings.append(item)

    def add(self, raw_name: str, raw_value: str, line: int,
            hint: str | None = None, excerpt: str = "") -> None:
        name = _kebab(raw_name)
        value = _clean_value(str(raw_value))
        if not name or not value:
            return
        if _value_is_unsafe(value):
            self.finding("unsafe-content", "error",
                         f"Token {name!r} has an unsafe value and was "
                         "not stored.", line,
                         "Use a plain colour, size or font value.")
            return
        group = _group_for(name, value, hint)
        if group == "color":
            normalised = _normalise_color(value)
            if normalised is None:
                self.finding(
                    "unsupported-color", "warning",
                    f"Colour {name!r} value {value!r} is not a colour "
                    "Sangam can measure; kept as a plain token.", line,
                    "Use #rrggbb so contrast can be checked.")
                group = "other"
            else:
                value = normalised
        existing = self.tokens.setdefault(group, {})
        if name in existing:
            if existing[name] != value:
                self.finding(
                    "duplicate-token", "warning",
                    f"Token {name!r} is defined as both "
                    f"{existing[name]!r} and {value!r}; the first "
                    "definition is kept.", line,
                    "Keep one definition so every screen agrees.")
            return
        if sum(len(g) for g in self.tokens.values()) >= MAX_TOKENS:
            self.finding("too-many-tokens", "error",
                         f"More than {MAX_TOKENS} tokens; the rest were "
                         "not imported.", line,
                         "Trim the guide to the tokens you really use.")
            return
        existing[name] = value
        self.evidence.append({
            "token": name, "group": group, "source": "design guide",
            "line": line, "excerpt": excerpt.strip()[:120]})


def _parse_frontmatter(lines: list[str], collector: _Collector) -> str | None:
    """Simple YAML-subset frontmatter: name + nested token groups.

    Deliberately not a general YAML loader — a guide's frontmatter is
    name/groups/tokens, and a small parser cannot be talked into
    constructing arbitrary objects.
    """
    if not lines or lines[0].strip() != "---":
        return None
    end = next((i for i in range(1, len(lines))
                if lines[i].strip() in ("---", "...")), None)
    if end is None:
        return None
    name = None
    stack: list[tuple[int, str]] = []  # (indent, key)
    for idx in range(1, end):
        raw = lines[idx]
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        m = re.match(r"^(\s*)([A-Za-z][\w-]*)\s*:\s*(.*?)\s*$", raw)
        if not m:
            continue
        indent, key, value = len(m.group(1)), m.group(2), m.group(3)
        value = value.strip("\"'")
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if not value:  # a group heading
            stack.append((indent, key))
            continue
        if not stack and key.lower() == "name":
            name = value
            continue
        path = [k for _, k in stack] + [key]
        group_hint = _GROUP_ALIASES.get(path[0].lower())
        token_name = "-".join(path[1:]) if len(path) > 1 else key
        collector.add(token_name, value, idx + 1, hint=group_hint,
                      excerpt=raw)
    # Blank the frontmatter so the body scan does not re-read it.
    for idx in range(end + 1):
        lines[idx] = ""
    return name


def _section_for(heading: str) -> str | None:
    h = heading.lower()
    for section, needles in _SECTION_PATTERNS:
        if any(n in h for n in needles):
            return section
    return None


def parse_design_markdown(text: str, name_override: str | None = None) -> dict:
    """Parse + lint a design guide into a design-system contract."""
    lines = (text or "").splitlines()
    collector = _Collector()
    fm_name = _parse_frontmatter(lines, collector)
    title = None
    sections: list[str] = []
    hint: str | None = None
    in_fence = False

    for idx, raw in enumerate(lines):
        line_no = idx + 1
        stripped = raw.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        for pattern in _UNSAFE_RES:
            if pattern.search(raw):
                collector.finding(
                    "unsafe-content", "error",
                    "Unsafe content (script, handler or javascript: "
                    "link) is never imported or rendered.", line_no,
                    "Remove scripts and handlers; a design guide is "
                    "words and tokens only.")
                break
        if re.search(r"https?://", raw) and not in_fence:
            collector.finding(
                "external-reference", "warning",
                "This line points at the web; the guide will not work "
                "fully offline.", line_no,
                "Name a local font/asset, or accept the online need.")
        heading = _HEADING_RE.match(raw)
        if heading:
            level, words = len(heading.group(1)), heading.group(2)
            if level == 1 and title is None:
                title = re.sub(r"^design\.md\s*[-—:]\s*", "", words,
                               flags=re.I).strip() or None
            section = _section_for(words)
            if section and section not in sections:
                sections.append(section)
            hint = _GROUP_ALIASES.get(section or "", section) \
                if section in ("color", "typography", "spacing",
                               "radius", "motion", "elevation") else None
            if hint is None and any(w in words.lower() for w in
                                    ("radius", "rounded", "spacing")):
                hint = "radius" if "spacing" not in words.lower() \
                    else "spacing"
            continue
        # CSS custom properties, in or out of a fence.
        css_vars = _CSS_VAR_RE.findall(raw)
        for var_name, var_value in css_vars:
            collector.add(var_name, var_value, line_no, hint=hint,
                          excerpt=raw)
        if css_vars:
            continue
        if in_fence:
            continue
        # Token table row: | name | value | role |
        if stripped.startswith("|") and stripped.endswith("|"):
            cells = [c.strip() for c in stripped.strip("|").split("|")]
            if len(cells) >= 2 and not re.fullmatch(r"[-: ]+", cells[0]) \
                    and cells[0].lower() not in ("token", "name", "role"):
                value = _clean_value(cells[1])
                if _HEX_RE.match(value) or re.match(
                        r"-?[\d.]+(px|rem|em|%|ms|s)?$", value):
                    collector.add(cells[0].strip("`"), cells[1], line_no,
                                  hint=hint, excerpt=raw)
            continue
        bullet = _BULLET_RE.match(raw)
        if bullet:
            token_name = next(g for g in bullet.groups()[:3] if g)
            value = _clean_value(bullet.group(4))
            # Only token-shaped bullets: a colour, a size, or a quoted
            # value. Ordinary prose bullets stay prose.
            if _HEX_RE.match(value) or re.match(
                    r"-?[\d.]+(px|rem|em|%|ms|s)$", value) \
                    or bullet.group(4).strip().startswith("`"):
                collector.add(token_name, bullet.group(4), line_no,
                              hint=hint, excerpt=raw)

    tokens = collector.tokens
    token_count = sum(len(g) for g in tokens.values())
    if token_count == 0:
        collector.finding(
            "no-tokens", "error",
            "No design tokens were found in this guide.",
            fix="Add frontmatter tokens, a token table, "
                "`name: #rrggbb` bullets, or CSS variables.")
    for section in _RECOMMENDED_SECTIONS:
        if section not in sections:
            collector.finding(
                "missing-section", "warning",
                f"The guide has no {section.replace('-', ' ')} section, "
                "so an agent would guess that part.",
                fix=f"Add a short {section.replace('-', ' ')} section.")
    colors = tokens.get("color", {})
    if len(colors) > 32:
        collector.finding(
            "too-many-colors", "warning",
            f"{len(colors)} colours is a lot to keep consistent.",
            fix="Keep a small palette with named roles.")
    for fg_name in _FOREGROUND_NAMES:
        for bg_name in _BACKGROUND_NAMES:
            fg, bg = colors.get(fg_name), colors.get(bg_name)
            if fg and bg and fg_name != bg_name:
                ratio = contrast_ratio(fg, bg)
                if ratio < 4.5:
                    collector.finding(
                        "low-contrast", "warning",
                        f"Text colour {fg_name} ({fg}) on {bg_name} "
                        f"({bg}) is {ratio:.2f}:1 — below the 4.5:1 "
                        "readable-text line.",
                        fix="Darken the text or lighten the background.")
                break
        else:
            continue
        break
    for group_tokens in tokens.values():
        for token_name, value in group_tokens.items():
            m = re.match(r"([\d.]+)px$", value)
            if m and float(m.group(1)) < 12 and any(
                    w in token_name for w in ("size", "body", "text")):
                collector.finding(
                    "tiny-type", "warning",
                    f"{token_name} is {value} — smaller than readable "
                    "body text (12px).",
                    fix="Raise body text to at least 12px, ideally 16px.")

    name = (name_override or fm_name or title
            or "Imported design guide").strip()[:128]
    contract = {"name": name, "version": 1, "tokens": tokens,
                "evidence": collector.evidence,
                "guide_sections": sections}
    return {
        "contract": contract,
        "sections": sections,
        "findings": collector.findings,
        "stats": {
            "token_count": token_count,
            "color_count": len(colors),
            "section_count": len(sections),
            "error_count": sum(1 for f in collector.findings
                               if f["severity"] == "error"),
            "warning_count": sum(1 for f in collector.findings
                                 if f["severity"] == "warning"),
        },
    }


# ------------------------------------------------------------------ export

_TYPE_FOR_GROUP = {"color": "color", "spacing": "dimension",
                   "radius": "dimension", "typography": "other",
                   "motion": "duration", "elevation": "shadow",
                   "other": "other"}
_SECTION_TITLES = {"color": "Colour roles", "typography": "Typography",
                   "spacing": "Layout and spacing", "radius": "Radius",
                   "motion": "Motion", "elevation": "Elevation",
                   "other": "Other tokens"}


def _safe_export_value(value: object) -> str | None:
    v = str(value).strip()
    if not v or len(v) > 200 or _value_is_unsafe(v):
        return None
    return v


def export_contract(contract: dict, fmt: str) -> str:
    """Export a contract as CSS variables, token JSON or a guide.

    Values that could break out of a stylesheet are dropped, never
    emitted — a stored contract is data, not code.
    """
    tokens = contract.get("tokens") or {}
    name = str(contract.get("name") or "Design system")
    if fmt == "css":
        lines = [f"/* {name} — design tokens */", ":root {"]
        for group in sorted(tokens):
            for token_name in sorted(tokens[group]):
                value = _safe_export_value(tokens[group][token_name])
                if value is None:
                    continue
                var = _kebab(f"{group}-{token_name}")
                lines.append(f"  --{var}: {value};")
        lines.append("}")
        return "\n".join(lines) + "\n"
    if fmt == "json":
        out: dict = {}
        for group in sorted(tokens):
            out[group] = {}
            for token_name in sorted(tokens[group]):
                value = _safe_export_value(tokens[group][token_name])
                if value is None:
                    continue
                out[group][token_name] = {
                    "$value": value,
                    "$type": _TYPE_FOR_GROUP.get(group, "other")}
        return json.dumps(out, indent=2) + "\n"
    if fmt == "markdown":
        parts = [f"# {name}", "",
                 "## Visual theme and atmosphere", "",
                 "Imported design tokens, kept with their roles so any "
                 "agent follows one visual language.", ""]
        for group in ("color", "typography", "spacing", "radius",
                      "motion", "elevation", "other"):
            group_tokens = tokens.get(group) or {}
            rows = [(n, _safe_export_value(v))
                    for n, v in sorted(group_tokens.items())]
            rows = [(n, v) for n, v in rows if v is not None]
            if not rows:
                continue
            parts += [f"## {_SECTION_TITLES[group]}", "",
                      "| Token | Value |", "| --- | --- |"]
            parts += [f"| {n} | {v.replace('|', '/')} |" for n, v in rows]
            parts.append("")
        parts += ["## Components and states", "",
                  "Buttons and inputs use the tokens above, with a "
                  "visible focus state.", "",
                  "## Do and do not", "",
                  "Do keep one primary action. Do not invent colours "
                  "outside the token table.", "",
                  "## Responsive behaviour", "",
                  "Stack to one column on narrow screens; keep touch "
                  "targets comfortable.", ""]
        return "\n".join(parts)
    raise ValueError("format must be css, json or markdown")
