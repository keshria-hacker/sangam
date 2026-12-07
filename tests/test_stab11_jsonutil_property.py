"""Stabilisation batch 11 (D-STAB11-5, R7): property-based test for
``jsonutil.loads_or`` — goldbergyoni/javascript-testing-best-practices
practice 1.7, adapted to the Python backend (no new dependency: stdlib
``random`` only, seeded so the run is deterministic).

Invariants, over seeded-random generated values and garbage:
  * round-trip: a JSON value dumped and re-parsed through ``loads_or``
    with a default of the same shape comes back equal;
  * never raises: any generated garbage string returns the default;
  * type-mismatch: a parsed value whose type differs from the default's
    returns the default;
  * empty/None: returns the default without parsing.

Non-vacuity: this file tests behaviour that already existed (loads_or
is unchanged in batch 11), so it passes on the stashed baseline too.
Its non-vacuity is proven instead by mutation: a loads_or that drops
the type check (or the try/except) fails these tests — see the batch
record in docs/planning/RESUME.md for the mutant run.
"""
from __future__ import annotations

import json
import os
import random
import string

os.environ["TEST_MODE"] = "1"

from backend.jsonutil import loads_or  # noqa: E402

SEED = 20261207
N_ROUNDTRIP = 500
N_GARBAGE = 300

_SCALARS = ("none", "bool", "int", "float", "str")


def _gen_value(rng: random.Random, depth: int):
    if depth <= 0 or rng.random() < 0.4:
        kind = rng.choice(_SCALARS)
        if kind == "none":
            value = None
        elif kind == "bool":
            value = rng.random() < 0.5
        elif kind == "int":
            value = rng.randint(-10**9, 10**9)
        elif kind == "float":
            value = rng.uniform(-1e6, 1e6)
        else:
            value = "".join(rng.choice(string.printable[:95])
                            for _ in range(rng.randint(0, 12)))
        return value
    if rng.random() < 0.5:
        return [_gen_value(rng, depth - 1) for _ in range(rng.randint(0, 4))]
    return {f"k{i}": _gen_value(rng, depth - 1)
            for i in range(rng.randint(0, 4))}


# bool before int: bool is a subclass of int, so order matters.
_DEFAULTS = ((dict, {}), (list, []), (str, ""), (bool, False), (int, 0),
             (float, 0.0))


def _matching_default(value):
    for typ, default in _DEFAULTS:
        if isinstance(value, typ):
            return default
    return None


def _mismatched_default(value):
    # A default whose type differs from the value's (bool is a subclass
    # of int, so bool values get a str default, not an int one).
    if isinstance(value, dict):
        return []
    if isinstance(value, list):
        return {}
    if isinstance(value, str):
        return {}
    if isinstance(value, bool):
        return ""
    return "x"


def test_loads_or_roundtrip_over_generated_values():
    rng = random.Random(SEED)
    for _ in range(N_ROUNDTRIP):
        value = _gen_value(rng, depth=3)
        assert loads_or(json.dumps(value), _matching_default(value)) == value


def test_loads_or_never_raises_on_generated_garbage():
    rng = random.Random(SEED + 1)
    alphabet = string.printable + "{}[]\",:0123456789truefalsn"
    for _ in range(N_GARBAGE):
        garbage = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        assert loads_or(garbage, {}) == {}
        assert loads_or(garbage, []) == []


def test_loads_or_type_mismatch_returns_default():
    rng = random.Random(SEED + 2)
    for _ in range(N_ROUNDTRIP):
        value = _gen_value(rng, depth=2)
        if value is None:
            continue  # default None skips the type check by design
        assert loads_or(json.dumps(value), _mismatched_default(value)) == (
            _mismatched_default(value))


def test_loads_or_empty_and_none_return_default():
    assert loads_or(None, {"a": 1}) == {"a": 1}
    assert loads_or("", []) == []
    assert loads_or(None, None) is None
