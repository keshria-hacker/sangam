"""yaml_safety.py — yaml.safe_load with an alias-expansion budget.

FIX14-BACKEND: ``yaml.safe_load`` stops arbitrary-object
construction, but anchors/aliases still expand without bound —
a ~15 KB OpenAPI spec (or skill manifest / frontmatter) with
nested aliases expanded to a 100 MB+ structure in memory
(probe-verified), because every alias re-materialises its
anchored subtree. Input size caps bound the text, not the
expansion.

One helper now: :func:`safe_load_bounded` composes the node
tree first and counts nodes/scalar characters *as expanded*
(an aliased subtree counts once per alias, a self-referential
anchor counts until the budget refuses it), then safe-loads.
Legitimate anchors in real specs/manifests stay far under the
budget; a bomb is refused with a plain ValueError subclass so
existing ``except (yaml.YAMLError, ValueError)`` handlers keep
their shape.
"""
from __future__ import annotations

from pathlib import Path

import yaml
from yaml.nodes import MappingNode, ScalarNode, SequenceNode

MAX_YAML_BYTES = 2_000_000
MAX_EXPANDED_NODES = 100_000
MAX_EXPANDED_SCALAR_CHARS = 8_000_000


class YamlSafetyError(ValueError):
    """The YAML expands past the safety budget; refused plainly."""


def _check_expansion(root) -> None:
    if root is None:
        return
    nodes = 0
    scalar_chars = 0
    stack = [root]
    while stack:
        node = stack.pop()
        nodes += 1
        if nodes > MAX_EXPANDED_NODES:
            raise YamlSafetyError(
                "YAML expands to too many values "
                f"(over {MAX_EXPANDED_NODES:,}); refused.")
        if isinstance(node, ScalarNode):
            scalar_chars += len(node.value or "")
            if scalar_chars > MAX_EXPANDED_SCALAR_CHARS:
                raise YamlSafetyError(
                    "YAML expands to too much text "
                    f"(over {MAX_EXPANDED_SCALAR_CHARS:,} characters); "
                    "refused.")
        elif isinstance(node, SequenceNode):
            stack.extend(node.value)
        elif isinstance(node, MappingNode):
            for key, value in node.value:
                stack.append(key)
                stack.append(value)


def safe_load_bounded(text, *, max_bytes: int = MAX_YAML_BYTES):
    """``yaml.safe_load`` that refuses alias-expansion bombs.

    Raises YamlSafetyError (a ValueError) past the budget and
    yaml.YAMLError for malformed YAML, exactly like safe_load.
    """
    if isinstance(text, (bytes, bytearray)):
        if len(text) > max_bytes:
            raise YamlSafetyError(
                f"YAML is too large (over {max_bytes:,} bytes); refused.")
        text = bytes(text).decode("utf-8")
    elif len(str(text).encode("utf-8", "ignore")) > max_bytes:
        raise YamlSafetyError(
            f"YAML is too large (over {max_bytes:,} bytes); refused.")
    _check_expansion(yaml.compose(text))
    return yaml.safe_load(text)


def read_text_capped(path: Path, *, max_bytes: int = MAX_YAML_BYTES) -> str:
    """Read a small text file with a hard byte cap.

    Raises ValueError past the cap, UnicodeDecodeError on
    non-UTF-8, OSError on IO failure — callers map all three to
    their existing corrupt-file handling.
    """
    with Path(path).open("rb") as handle:
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise YamlSafetyError(
            f"{Path(path).name} is too large "
            f"(over {max_bytes:,} bytes); refused.")
    return data.decode("utf-8")
