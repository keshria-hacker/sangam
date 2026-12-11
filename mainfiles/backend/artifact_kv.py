"""artifact_kv.py — validation core for artifact key-value storage (P7-11).

Stateful mini-apps: an HTML artifact (tracker, journal, leaderboard)
persists small JSON values under keys scoped to that one artifact and
its owner. This module is the pure validation layer — key shape,
value schema, and size caps — shared by the HTTP routes; the browser
bridge (``frontend/js/shared/artifact_kv_bridge.js``) enforces the
same caps before anything reaches the API, and the API re-checks
everything because the artifact is untrusted code.

Caps (deliberately small — this is app state, not a database):
* key: 1-128 chars, ``[A-Za-z0-9][A-Za-z0-9._:/-]*``
* value: JSON only (str/int/float-finite/bool/None/list/dict with
  string keys), nesting depth <= 8, <= 1000 nodes, serialized
  <= 16 KiB
* per artifact: <= 256 keys, <= 256 KiB total serialized
"""
from __future__ import annotations

import json
import math
import re

MAX_KEY_LENGTH = 128
MAX_VALUE_BYTES = 16 * 1024
MAX_KEYS_PER_ARTIFACT = 256
MAX_TOTAL_BYTES = 256 * 1024
MAX_DEPTH = 8
MAX_NODES = 1000

_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")


class KVValidationError(ValueError):
    """A key/value/cap violation, safe to show the caller verbatim."""


def validate_key(key: object) -> str:
    if not isinstance(key, str) or not _KEY.match(key):
        raise KVValidationError(
            "key must be 1-128 characters: letters, digits and . _ : / - , "
            "starting with a letter or digit")
    return key


def _check_value(value: object, depth: int, counter: list[int]) -> None:
    counter[0] += 1
    if counter[0] > MAX_NODES:
        raise KVValidationError(f"value has more than {MAX_NODES} nodes")
    if depth > MAX_DEPTH:
        raise KVValidationError(f"value nests deeper than {MAX_DEPTH} levels")
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise KVValidationError("value contains a non-finite number")
        return
    if isinstance(value, list):
        for item in value:
            _check_value(item, depth + 1, counter)
        return
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise KVValidationError("object keys in value must be strings")
            _check_value(v, depth + 1, counter)
        return
    raise KVValidationError(
        f"value must be JSON data, not {type(value).__name__}")


def encode_value(value: object) -> tuple[str, int]:
    """Validate + serialize a value; return (json_text, byte_count)."""
    _check_value(value, 0, [0])
    try:
        text = json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                          allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise KVValidationError(f"value is not valid JSON data: {exc}") from exc
    size = len(text.encode("utf-8"))
    if size > MAX_VALUE_BYTES:
        raise KVValidationError(
            f"value is {size} bytes; the per-value limit is {MAX_VALUE_BYTES}")
    return text, size


def decode_value(text: str) -> object:
    return json.loads(text)


LIMITS = {
    "max_key_length": MAX_KEY_LENGTH,
    "max_value_bytes": MAX_VALUE_BYTES,
    "max_keys": MAX_KEYS_PER_ARTIFACT,
    "max_total_bytes": MAX_TOTAL_BYTES,
}
