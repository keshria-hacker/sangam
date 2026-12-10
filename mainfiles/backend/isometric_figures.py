"""isometric_figures.py — SVG isometric explainer figures (Phase 3 P3-23,
reference #89 wheresryan22/anatomy, ADAPT, SVG-only).

The anatomy mechanism, rebuilt natively in Sangam: "explain an idea by
building it as a real, working object". A figure is a small JSON model —
state variables, axis-aligned isometric box parts, readouts computed
from the same model — and the frontend renderer projects it to SVG.
One model drives both the numbers and the motion; the validator below
is the self-audit the skill requires (D-P323-6).

What the audit is, honestly:
- GEOMETRIC for part intersections: exact 3D AABB overlap (strict
  overlap; face-touching is allowed) evaluated at every sampled state.
  2D projected overlap is NOT the test — in isometric projection
  stacked parts legitimately overlap on screen, so a 2D test would
  false-positive on every real figure.
- STRUCTURAL for the rest: label-fit is a character-width estimate
  (not font metrics); readouts are evaluated at every sampled state
  and must reference only declared identifiers, stay finite, and —
  when the model carries ``expected`` sample values — reproduce them.
- The shear-line / plug-turn condition of the lock example is a MODEL
  rule, not a geometric one: the cutaway layout means pins never
  geometrically block the plug. The audit does not pretend otherwise.

SVG-only (D-P323-2): any WebGL / shader / canvas / script /
foreignObject / external-reference payload is rejected. No anatomy
code, assets, or branding — mechanism only, rebuilt natively.

The projection math here is the contract the frontend renderer
(``mainfiles/frontend/js/shared/figure_artifact.js``) implements in JS:
2:1 dimetric, ``sx = (x - y) * COS30 * SCALE``,
``sy = (x + y) * 0.5 * SCALE - z * SCALE``. Paint order is
back-to-front by the depth key ``x0 + y0`` of a part's min corner
(ascending), ties by ``z0`` then id; within a box the faces draw left,
right, top.
"""
from __future__ import annotations

import json
import math
import re

from .document_capability import DocumentCapabilityError

# 2:1 dimetric projection — the one camera every figure shares.
ISO_COS = 0.8660254037844386  # cos(30 deg)
FIGURE_SCALE = 16  # px per grid unit, mirrored in figure_artifact.js

MAX_STATE_VARS = 8
MAX_PARTS = 64
MAX_READOUTS = 12
MAX_SAMPLES = 512
MAX_CARD_PX = 1200  # projected figure must fit the card at FIGURE_SCALE
MAX_CARD_PY = 900

TONES = ("brass", "steel", "pin", "spring", "key")
_STATE_COORD = ("state", "scale", "offset")

# Anything that would smuggle a shader, a script, a canvas, or an
# external resource into a figure. Checked against the raw JSON string
# (so a payload hidden in any field fails) as well as by the strict
# schema below, which rejects unknown keys outright.
_FORBIDDEN_TOKENS = (
    "webgl", "shader", "canvas", "<script", "foreignobject",
    "javascript:", "http://", "https://", "url(", "<image", "<iframe",
    "<embed", "<object", "onclick", "onload", "onerror", "eval(",
    "function(", "import ", "fetch(", "xmlhttprequest", "websocket",
    "<svg", "<html", "<style", "document.", "window.",
)

_TOP_KEYS = {
    "kind", "version", "title", "hint", "concept", "state", "constants",
    "parts", "readouts", "controls", "named_states", "expected",
    "interaction",
}
_PART_KEYS = {"id", "shape", "at", "size", "tone", "label", "turns_when"}
_READOUT_KEYS = {"id", "label", "expr", "format", "map"}
_CONTROL_KEYS = {"state", "parts", "label"}
_STATE_KEYS = {"min", "max", "default", "step"}

_EXPR_FUNCS = ("min", "max", "abs")
_TOKEN_RE = re.compile(
    r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(==|!=|<=|>=|[+\-*/%(),<>]))"
)


class _ExprError(ValueError):
    pass


def _tokenize(expr: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expr):
        match = _TOKEN_RE.match(expr, pos)
        if not match or match.end() == pos:
            raise _ExprError(f"Cannot parse expression near {expr[pos:pos + 12]!r}.")
        pos = match.end()
        number, name, op = match.groups()
        if number is not None:
            tokens.append(("num", number))
        elif name is not None:
            tokens.append(("name", name))
        else:
            tokens.append(("op", op))
    tokens.append(("end", ""))
    return tokens


class _ExprParser:
    """Tiny safe expression evaluator (D-P323-6).

    Grammar: numbers, identifiers, ``+ - * / %``, parens, unary minus,
    comparisons ``== != < <= > >=`` (yielding 0/1, so they can be summed
    — the lock counts aligned pins that way), and ``min``/``max``/``abs``.
    No attribute access, no calls other than the three builtins, no
    string literals. Booleans are 0/1 in arithmetic, mirroring the JS
    evaluator in figure_artifact.js (same grammar, same conformance
    cases — see tests/test_p3_23_isometric_figures.py).
    """

    def __init__(self, tokens: list[tuple[str, str]], env: dict[str, float | bool]):
        self.tokens = tokens
        self.pos = 0
        self.env = env

    def peek(self) -> tuple[str, str]:
        return self.tokens[self.pos]

    def take(self, kind: str | None = None, value: str | None = None) -> tuple[str, str]:
        token = self.tokens[self.pos]
        if kind is not None and token[0] != kind:
            raise _ExprError(f"Expected {kind}, found {token[1]!r}.")
        if value is not None and token[1] != value:
            raise _ExprError(f"Expected {value!r}, found {token[1]!r}.")
        self.pos += 1
        return token

    def parse(self) -> float | bool:
        value = self.parse_comparison()
        if self.peek()[0] != "end":
            raise _ExprError(f"Unexpected trailing input {self.peek()[1]!r}.")
        return value

    def parse_comparison(self) -> float | bool:
        left = self.parse_additive()
        while self.peek()[0] == "op" and self.peek()[1] in ("==", "!=", "<", "<=", ">", ">="):
            op = self.take("op")[1]
            right = self.parse_additive()
            left = {
                "==": left == right, "!=": left != right,
                "<": left < right, "<=": left <= right,
                ">": left > right, ">=": left >= right,
            }[op]
        return left

    def parse_additive(self) -> float:
        value = self.parse_multiplicative()
        while self.peek()[0] == "op" and self.peek()[1] in ("+", "-"):
            op = self.take("op")[1]
            rhs = self.parse_multiplicative()
            value = value + rhs if op == "+" else value - rhs
        return value

    def parse_multiplicative(self) -> float:
        value = self.parse_unary()
        while self.peek()[0] == "op" and self.peek()[1] in ("*", "/", "%"):
            op = self.take("op")[1]
            rhs = self.parse_unary()
            if op == "*":
                value = value * rhs
            elif op == "/":
                if rhs == 0:
                    raise _ExprError("Division by zero.")
                value = value / rhs
            else:
                if rhs == 0:
                    raise _ExprError("Modulo by zero.")
                value = value % rhs
        return value

    def parse_unary(self) -> float:
        if self.peek() == ("op", "-"):
            self.take("op", "-")
            return -self.parse_unary()
        return self.parse_primary()

    def parse_primary(self) -> float | bool:
        kind, value = self.peek()
        if kind == "num":
            self.take("num")
            return float(value)
        if kind == "name":
            self.take("name")
            if value in ("true", "false"):
                return value == "true"
            if value in _EXPR_FUNCS and self.peek() == ("op", "("):
                self.take("op", "(")
                args = [self.parse_comparison()]
                while self.peek() == ("op", ","):
                    self.take("op", ",")
                    args.append(self.parse_comparison())
                self.take("op", ")")
                if value == "abs":
                    if len(args) != 1:
                        raise _ExprError("abs() takes exactly one argument.")
                    return abs(args[0])
                if not args:
                    raise _ExprError(f"{value}() needs at least one argument.")
                return min(args) if value == "min" else max(args)
            if value not in self.env:
                raise _ExprError(f"Unknown identifier {value!r}.")
            return self.env[value]
        if self.peek() == ("op", "("):
            self.take("op", "(")
            value = self.parse_comparison()
            self.take("op", ")")
            return value
        raise _ExprError(f"Unexpected token {value!r}.")


def evaluate_expr(expr: str, env: dict[str, float | bool]) -> float | bool:
    """Evaluate one readout expression against a state environment."""
    if not isinstance(expr, str) or not expr.strip():
        raise _ExprError("A readout expression must be a non-empty string.")
    if len(expr) > 400:
        raise _ExprError("A readout expression is too long (max 400 characters).")
    value = _ExprParser(_tokenize(expr), env).parse()
    if isinstance(value, float) and not math.isfinite(value):
        raise _ExprError("A readout evaluated to a non-finite number.")
    return value


# ---------------------------------------------------------------- model

def _is_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _coord_value(coord, state: dict[str, float]) -> float:
    """Resolve one part coordinate: a plain number, or a linear binding
    ``{"state": name, "scale": s, "offset": o}`` -> state*s + o."""
    if _is_number(coord):
        return float(coord)
    if isinstance(coord, dict) and set(coord) <= set(_STATE_COORD) and "state" in coord:
        scale = coord.get("scale", 1)
        offset = coord.get("offset", 0)
        if not _is_number(scale) or not _is_number(offset):
            raise _ExprError("A coordinate binding needs numeric scale/offset.")
        return float(state[coord["state"]]) * float(scale) + float(offset)
    raise _ExprError(f"Invalid coordinate {coord!r}.")


def _resolve_part(part: dict, state: dict[str, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    at = tuple(_coord_value(c, state) for c in part["at"])
    size = tuple(_coord_value(c, state) for c in part["size"])
    return at, size


def _sample_values(spec: dict) -> list[float]:
    lo, hi, step = spec["min"], spec["max"], spec.get("step", 1)
    count = int(round((hi - lo) / step)) + 1 if step else 0
    if 0 < count <= 9:
        return [lo + i * step for i in range(count)]
    return sorted({lo, hi, lo + (hi - lo) / 2})


def _sample_states(model: dict) -> list[dict[str, float]]:
    state_specs = model.get("state", {})
    names = sorted(state_specs)
    grids = [_sample_values(state_specs[name]) for name in names]
    combos: list[dict[str, float]] = [{}]
    for name, values in zip(names, grids, strict=True):
        combos = [{**c, name: v} for c in combos for v in values]
        if len(combos) > MAX_SAMPLES:
            # Too many combinations: endpoints + midpoint per variable.
            combos = [
                dict(zip(names, pick, strict=True))
                for pick in _product([[_sample_values(state_specs[n])[0],
                                      _sample_values(state_specs[n])[-1]]
                                     for n in names])
            ]
            break
    return combos


def _product(lists: list[list]) -> list[tuple]:
    out: list[tuple] = [()]
    for values in lists:
        out = [(*prefix, v) for prefix in out for v in values]
    return out


def _project(x: float, y: float, z: float) -> tuple[float, float]:
    return ((x - y) * ISO_COS * FIGURE_SCALE, (x + y) * 0.5 * FIGURE_SCALE - z * FIGURE_SCALE)


def _check_text(value, field: str, max_len: int, issues: list[dict]) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > max_len:
        issues.append({"code": "bad-text", "message": f"{field} must be non-empty text (max {max_len} characters)."})
    elif "<" in value or ">" in value:
        issues.append({"code": "bad-text", "message": f"{field} must be plain text (no markup)."})


def validate_figure(model) -> dict:  # noqa: PLR0912, PLR0915 — one branch per schema/audit rule
    """Validate + geometrically self-audit a figure model (D-P323-6).

    Returns ``{"valid": bool, "issues": [...], "checks": {...}}`` — never
    raises for a bad model, so the ``/api/figures/validate`` endpoint
    can report the audit instead of failing. ``issues`` carry stable
    ``code`` values the tests assert on.
    """
    issues: list[dict] = []

    def fail(code: str, message: str, **extra) -> None:
        issues.append({"code": code, "message": message, **extra})

    if not isinstance(model, dict):
        return {"valid": False, "issues": [{"code": "not-an-object", "message": "A figure must be a JSON object."}], "checks": {}}
    raw = json.dumps(model, ensure_ascii=False)
    for token in _FORBIDDEN_TOKENS:
        if token in raw.lower():
            fail("forbidden-payload",
                 f"Figures are SVG-only: {token!r} is not allowed (no WebGL, shaders, scripts, or external references).")
            break
    unknown = set(model) - _TOP_KEYS
    if unknown:
        fail("unknown-key", f"Unknown figure field(s): {', '.join(sorted(unknown))}.")
    if model.get("kind") != "figure":
        fail("bad-kind", "A figure model needs \"kind\": \"figure\".")
    if model.get("version") != 1:
        fail("bad-version", "A figure model needs \"version\": 1.")
    _check_text(model.get("title"), "title", 120, issues)
    _check_text(model.get("hint"), "hint", 240, issues)
    if "concept" in model:
        _check_text(model.get("concept"), "concept", 240, issues)

    # --- state variables
    state_specs = model.get("state")
    if not isinstance(state_specs, dict) or not state_specs:
        fail("bad-state", "A figure needs at least one state variable.")
        state_specs = {}
    if len(state_specs) > MAX_STATE_VARS:
        fail("bad-state", f"A figure has at most {MAX_STATE_VARS} state variables.")
    for name, spec in state_specs.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
            fail("bad-state", f"State variable {name!r} is not a valid identifier.")
            continue
        if not isinstance(spec, dict) or set(spec) - _STATE_KEYS:
            fail("bad-state", f"State variable {name!r} needs min/max/default/step only.")
            continue
        for key in ("min", "max", "default"):
            if not _is_number(spec.get(key)):
                fail("bad-state", f"State variable {name!r} needs a numeric {key}.")
        step = spec.get("step", 1)
        if not _is_number(step) or step <= 0:
            fail("bad-state", f"State variable {name!r} needs a positive numeric step.")
        elif _is_number(spec.get("min")) and _is_number(spec.get("max")):
            if spec["min"] >= spec["max"]:
                fail("bad-state", f"State variable {name!r} needs min < max.")
            if not (spec["min"] <= spec["default"] <= spec["max"]):
                fail("bad-state", f"State variable {name!r} needs default inside [min, max].")

    # --- constants
    constants = model.get("constants", {})
    if not isinstance(constants, dict):
        fail("bad-constants", "Figure constants must be an object.")
        constants = {}
    for name, value in constants.items():
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name) or not _is_number(value):
            fail("bad-constants", f"Constant {name!r} must be a numeric identifier.")

    # --- parts
    parts = model.get("parts")
    if not isinstance(parts, list) or not parts:
        fail("bad-parts", "A figure needs at least one part.")
        parts = []
    if len(parts) > MAX_PARTS:
        fail("bad-parts", f"A figure has at most {MAX_PARTS} parts.")
    part_ids: set[str] = set()
    for part in parts:
        if not isinstance(part, dict):
            fail("bad-parts", "Every part must be an object.")
            continue
        unknown_part = set(part) - _PART_KEYS
        if unknown_part:
            fail("unknown-key", f"Part {part.get('id')!r} has unknown field(s): {', '.join(sorted(unknown_part))}.")
        pid = part.get("id")
        if not isinstance(pid, str) or not pid or pid in part_ids:
            fail("bad-parts", f"Every part needs a unique non-empty id (bad: {pid!r}).")
            continue
        part_ids.add(pid)
        if part.get("shape") != "box":
            fail("bad-parts", f"Part {pid!r} must be a box (the only part shape in v1).")
        for field in ("at", "size"):
            coords = part.get(field)
            if not isinstance(coords, list) or len(coords) != 3:
                fail("bad-parts", f"Part {pid!r} needs {field} as [x, y, z].")
                continue
            for coord in coords:
                if _is_number(coord):
                    if abs(coord) > 64:
                        fail("bad-parts", f"Part {pid!r} has a coordinate outside [-64, 64].")
                elif isinstance(coord, dict):
                    if set(coord) - set(_STATE_COORD) or coord.get("state") not in state_specs:
                        fail("bad-parts", f"Part {pid!r} binds an unknown state variable.")
                    if not _is_number(coord.get("scale", 1)) or not _is_number(coord.get("offset", 0)):
                        fail("bad-parts", f"Part {pid!r} has a non-numeric binding scale/offset.")
                else:
                    fail("bad-parts", f"Part {pid!r} has an invalid {field} coordinate.")
        if part.get("tone") not in TONES:
            fail("bad-parts", f"Part {pid!r} needs a tone in {', '.join(TONES)}.")
        if "label" in part:
            _check_text(part.get("label"), f"label of part {pid!r}", 60, issues)
        if "turns_when" in part and not isinstance(part.get("turns_when"), str):
            fail("bad-parts", f"Part {pid!r} turns_when must name a readout id.")

    # --- readouts
    readouts = model.get("readouts")
    if not isinstance(readouts, list) or not readouts:
        fail("bad-readouts", "A figure needs at least one readout.")
        readouts = []
    if len(readouts) > MAX_READOUTS:
        fail("bad-readouts", f"A figure has at most {MAX_READOUTS} readouts.")
    readout_ids: set[str] = set()
    for readout in readouts:
        if not isinstance(readout, dict):
            fail("bad-readouts", "Every readout must be an object.")
            continue
        unknown_r = set(readout) - _READOUT_KEYS
        if unknown_r:
            fail("unknown-key", f"Readout {readout.get('id')!r} has unknown field(s): {', '.join(sorted(unknown_r))}.")
        rid = readout.get("id")
        if not isinstance(rid, str) or not rid or rid in readout_ids:
            fail("bad-readouts", f"Every readout needs a unique non-empty id (bad: {rid!r}).")
            continue
        readout_ids.add(rid)
        _check_text(readout.get("label"), f"label of readout {rid!r}", 80, issues)
        if not isinstance(readout.get("expr"), str) or not readout["expr"].strip():
            fail("bad-readouts", f"Readout {rid!r} needs a non-empty expr.")
        if "format" in readout and not isinstance(readout["format"], str):
            fail("bad-readouts", f"Readout {rid!r} format must be a string.")
        if "map" in readout:
            mapping = readout["map"]
            if not isinstance(mapping, dict) or set(mapping) - {"true", "false"}:
                fail("bad-readouts", f"Readout {rid!r} map needs only 'true'/'false' keys.")
            elif any(not isinstance(v, str) or not v for v in mapping.values()):
                fail("bad-readouts", f"Readout {rid!r} map values must be non-empty strings.")

    # --- controls
    controls = model.get("controls", [])
    if not isinstance(controls, list):
        fail("bad-controls", "Figure controls must be a list.")
        controls = []
    for control in controls:
        if not isinstance(control, dict) or set(control) - _CONTROL_KEYS:
            fail("bad-controls", "Every control needs state/parts/label only.")
            continue
        if control.get("state") not in state_specs:
            fail("bad-controls", f"Control {control.get('label')!r} binds an unknown state variable.")
        if not isinstance(control.get("parts"), list) or not control["parts"] \
                or any(p not in part_ids for p in control["parts"]):
            fail("bad-controls", f"Control {control.get('label')!r} must name existing parts.")
        _check_text(control.get("label"), f"label of control {control.get('state')!r}", 60, issues)

    # --- named states + expected readouts
    named_states = model.get("named_states", {})
    if not isinstance(named_states, dict):
        fail("bad-named-states", "Figure named_states must be an object.")
        named_states = {}
    for sname, svalues in named_states.items():
        if not isinstance(svalues, dict) or set(svalues) - set(state_specs):
            fail("bad-named-states", f"Named state {sname!r} must assign known state variables only.")
            continue
        for var, value in svalues.items():
            spec = state_specs[var]
            if not _is_number(value) or not (spec["min"] <= value <= spec["max"]):
                fail("bad-named-states", f"Named state {sname!r} sets {var} outside [min, max].")
    expected = model.get("expected", {})
    if not isinstance(expected, dict):
        fail("bad-expected", "Figure expected must be an object.")
        expected = {}
    for rid, samples in expected.items():
        if rid not in readout_ids:
            fail("bad-expected", f"Expected values name unknown readout {rid!r}.")
            continue
        if not isinstance(samples, dict):
            fail("bad-expected", f"Expected values for readout {rid!r} must be an object.")
            continue
        for sname in samples:
            if sname != "default" and sname not in named_states:
                fail("bad-expected", f"Expected values for readout {rid!r} name unknown state {sname!r}.")

    checks: dict[str, int] = {"parts": len(parts), "readouts": len(readouts), "samples": 0, "pairs_checked": 0}
    # A part that turns (e.g. the lock plug) names the readout whose
    # true value frees it — checked here, once readout ids are known.
    for part in parts:
        if isinstance(part, dict) and part.get("turns_when") not in (None,) \
                and part["turns_when"] not in readout_ids:
            fail("bad-parts", f"Part {part.get('id')!r} turns_when names unknown readout {part['turns_when']!r}.")
    if issues:
        return {"valid": False, "issues": issues, "checks": checks}

    # --- geometric audit: 3D AABB overlap at every sampled state.
    samples = _sample_states(model)
    checks["samples"] = len(samples)
    resolved: dict[str, list] = {}
    for state in samples:
        for part in parts:
            try:
                at, size = _resolve_part(part, state)
            except _ExprError as exc:
                fail("bad-geometry", f"Part {part['id']!r} cannot be resolved: {exc}", state=state)
                continue
            if any(s <= 0 for s in size):
                fail("bad-geometry",
                     f"Part {part['id']!r} has a non-positive size at state {state}.",
                     part=part["id"], state=state)
            resolved.setdefault(part["id"], []).append((at, size))
    if issues:
        return {"valid": False, "issues": issues, "checks": checks}
    for index, state in enumerate(samples):
        boxes = [(part["id"], *resolved[part["id"]][index]) for part in parts]
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                checks["pairs_checked"] += 1
                id_a, (ax, ay, az), (aw, ad, ah) = boxes[i]
                id_b, (bx, by, bz), (bw, bd, bh) = boxes[j]
                overlap = (
                    ax < bx + bw and bx < ax + aw
                    and ay < by + bd and by < ay + ad
                    and az < bz + bh and bz < az + ah
                )
                if overlap:
                    fail("part-intersection",
                         f"Parts {id_a!r} and {id_b!r} intersect in 3D at state {state}.",
                         part=id_a, state=state)

    # --- projected bounds + label fit (structural, character estimate).
    min_sx = min_sy = math.inf
    max_sx = max_sy = -math.inf
    for part in parts:
        for at, size in resolved[part["id"]]:
            corners = [
                (at[0] + dx * size[0], at[1] + dy * size[1], at[2] + dz * size[2])
                for dx in (0, 1) for dy in (0, 1) for dz in (0, 1)
            ]
            for x, y, z in corners:
                sx, sy = _project(x, y, z)
                min_sx, max_sx = min(min_sx, sx), max(max_sx, sx)
                min_sy, max_sy = min(min_sy, sy), max(max_sy, sy)
    if max_sx - min_sx > MAX_CARD_PX or max_sy - min_sy > MAX_CARD_PY:
        fail("figure-too-large",
             f"Projected figure is {max_sx - min_sx:.0f}x{max_sy - min_sy:.0f}px, over the {MAX_CARD_PX}x{MAX_CARD_PY}px card.")
    default_state = {name: spec["default"] for name, spec in state_specs.items()}
    for part in parts:
        label = part.get("label")
        if not label:
            continue
        at, size = _resolve_part(part, default_state)
        cx, cy, cz = at[0] + size[0] / 2, at[1] + size[1] / 2, at[2] + size[2]
        sx, sy = _project(cx, cy, cz)
        est_width = len(label) * 0.55 * 12
        # The label is centred on its anchor: the whole estimated width
        # must fit inside the figure bounds plus the card margin (24px).
        if sx - est_width / 2 < min_sx - 24 or sx + est_width / 2 > max_sx + 24:
            fail("label-too-wide", f"Label of part {part['id']!r} is too wide for the figure.", part=part["id"])

    # --- readouts: evaluate at the default + every named state, and
    # check declared `expected` values reproduce (D-P323-6).
    base_env: dict[str, float | bool] = {**constants}
    eval_states: dict[str, dict[str, float]] = {"default": default_state}
    for sname, svalues in named_states.items():
        merged = dict(default_state)
        merged.update(svalues)
        eval_states[sname] = merged
    for sname, state in eval_states.items():
        env: dict[str, float | bool] = {**base_env, **state}
        for readout in readouts:
            try:
                value = evaluate_expr(readout["expr"], env)
            except _ExprError as exc:
                fail("bad-readout", f"Readout {readout['id']!r} fails at state {sname!r}: {exc}",
                     part=readout["id"], state=state)
                continue
            env[readout["id"]] = value
            expected_value = expected.get(readout["id"], {}).get(sname)
            if expected_value is not None and value != expected_value:
                fail("readout-mismatch",
                     f"Readout {readout['id']!r} evaluates to {value!r} at state {sname!r}, "
                     f"but the model declares {expected_value!r}.",
                     part=readout["id"], state=state)
    # Readouts must also evaluate at every sampled state (a division by
    # zero that only bites at an extreme cut must fail the audit).
    for state in samples:
        env = {**base_env, **state}
        for readout in readouts:
            try:
                env[readout["id"]] = evaluate_expr(readout["expr"], env)
            except _ExprError as exc:
                fail("bad-readout", f"Readout {readout['id']!r} fails at state {state}: {exc}",
                     part=readout["id"], state=state)
                break
        if issues:
            break

    return {"valid": not issues, "issues": issues, "checks": checks}


def validate_figure_content(content: str) -> str:
    """Parse + audit figure artifact content; return canonical JSON.

    Raises DocumentCapabilityError on any failure (the artifact create /
    regenerate path turns it into a 422)."""
    if not isinstance(content, str) or not content.strip():
        raise DocumentCapabilityError("A figure artifact needs a JSON model.")
    if len(content) > 500_000:
        raise DocumentCapabilityError("Figure content exceeds the 500,000-character limit.")
    try:
        model = json.loads(content)
    except ValueError as exc:
        raise DocumentCapabilityError(f"Figure content is not valid JSON: {exc}") from exc
    report = validate_figure(model)
    if not report["valid"]:
        first = report["issues"][0]
        raise DocumentCapabilityError(f"Figure failed its self-audit: {first['message']}")
    return json.dumps(model, ensure_ascii=False, sort_keys=True, indent=2)


def canonical_figure(model: dict) -> str:
    return json.dumps(model, ensure_ascii=False, sort_keys=True, indent=2)


# ------------------------------------------------- built-in example

def _pin_tumbler_lock() -> dict:
    """The pin-tumbler lock as a cache key (the survey's own example):
    a cache key that skips work when nothing changed becomes a lock
    that only turns when every pin matches.

    Layout (grid units, cutaway — pin stacks in front of the plug face,
    never inside it, so no two parts ever share a 3D volume):
    - back plate (body) y 0..2, z 0..9; plug slab y 2..5, z 1..4;
    - key blade y 5..6, z -2..-1; four chambers at x 1.5/3.5/5.5/7.5,
      each a stack in y 5..6: tooth (on the blade), key pin, driver
      pin, spring (up to z 9).
    The lock is pinned to code [2, 4, 1, 3]: key pin i has length
    5 - code_i, so its top lands exactly on the shear line (z 4) iff
    the user's cut_i equals code_i. The plug turns only at 4/4.
    """
    code = [2, 4, 1, 3]
    parts: list[dict] = [
        {"id": "body", "shape": "box", "at": [0, 0, 0], "size": [12, 2, 9],
         "tone": "brass", "label": "Body"},
        {"id": "plug", "shape": "box", "at": [1, 2, 1], "size": [10, 3, 3],
         "tone": "steel", "label": "Plug", "turns_when": "plug"},
        {"id": "key", "shape": "box", "at": [1, 5, -2], "size": [10, 1, 1],
         "tone": "key", "label": "Key"},
    ]
    for i, code_i in enumerate(code, start=1):
        x0 = 1.5 + 2 * (i - 1)
        pin_len = 5 - code_i
        parts.append({"id": f"tooth_{i}", "shape": "box", "at": [x0, 5, -1],
                      "size": [1, 1, {"state": f"cut_{i}", "scale": 1, "offset": 0}],
                      "tone": "key"})
        parts.append({"id": f"keypin_{i}", "shape": "box",
                      "at": [x0, 5, {"state": f"cut_{i}", "scale": 1, "offset": -1}],
                      "size": [1, 1, pin_len], "tone": "pin", "label": f"Pin {i}"})
        parts.append({"id": f"driver_{i}", "shape": "box",
                      "at": [x0, 5, {"state": f"cut_{i}", "scale": 1, "offset": -1 + pin_len}],
                      "size": [1, 1, 1], "tone": "pin"})
        parts.append({"id": f"spring_{i}", "shape": "box",
                      "at": [x0, 5, {"state": f"cut_{i}", "scale": 1, "offset": pin_len}],
                      "size": [1, 1, {"state": f"cut_{i}", "scale": -1, "offset": 9 - pin_len}],
                      "tone": "spring"})
    return {
        "kind": "figure",
        "version": 1,
        "title": "Pin-tumbler lock — a cache key",
        "hint": "Click a pin stack, then use ↑ ↓ (or drag) to change its cut. Every pin must match before the plug turns.",
        "concept": "A cache key that skips work when nothing changed",
        "state": {f"cut_{i}": {"min": 1, "max": 4, "default": 1, "step": 1} for i in range(1, 5)},
        "constants": {f"code_{i}": c for i, c in enumerate(code, start=1)},
        "parts": parts,
        "readouts": [
            {"id": "pins", "label": "Pins at shear line",
             "expr": "(cut_1==code_1)+(cut_2==code_2)+(cut_3==code_3)+(cut_4==code_4)",
             "format": "{value}/4"},
            {"id": "plug", "label": "Plug", "expr": "pins==4",
             "map": {"true": "TURNS — free to rotate", "false": "BLOCKED — held by pins"}},
            {"id": "cache", "label": "Cache", "expr": "plug",
             "map": {"true": "HIT — work skipped", "false": "MISS — work runs"}},
        ],
        "controls": [
            {"state": f"cut_{i}", "parts": [f"tooth_{i}", f"keypin_{i}", f"driver_{i}", f"spring_{i}"],
             "label": f"Pin {i}"}
            for i in range(1, 5)
        ],
        "named_states": {
            "solved": {"cut_1": 2, "cut_2": 4, "cut_3": 1, "cut_4": 3},
            "all-wrong": {"cut_1": 4, "cut_2": 1, "cut_3": 4, "cut_4": 2},
        },
        "expected": {
            "pins": {"default": 1, "solved": 4, "all-wrong": 0},
            "plug": {"default": False, "solved": True, "all-wrong": False},
            "cache": {"default": False, "solved": True, "all-wrong": False},
        },
        "interaction": {"select": "chamber", "keys": "arrows-or-drag"},
    }


FIGURE_EXAMPLES: dict[str, dict] = {"pin-tumbler-lock": _pin_tumbler_lock()}

FIGURE_EXAMPLE_INDEX = [
    {"slug": "pin-tumbler-lock", "title": "Pin-tumbler lock — a cache key",
     "concept": "A cache key that skips work when nothing changed"},
]
