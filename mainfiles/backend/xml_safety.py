"""xml_safety.py — refuse XML entity declarations before parsing.

FIX10-SEC: several parsers guarded entity expansion (billion
laughs) with a raw ``b"<!ENTITY" in body.upper()`` byte check.
That misses UTF-16/UTF-32 encoded documents entirely — the
parser honours the encoding declaration/BOM and expands the
entities the byte check never saw (verified: a UTF-16 feed
expanded 10x per nesting level straight past the guard).
Office-package XML parts (docx/odt/xlsx members read directly)
had no check at all.

One helper now: :func:`has_entity_declaration` recognises the
declaration in UTF-8/ASCII, UTF-16LE/BE and UTF-32LE/BE byte
forms (and in already-decoded text), and
:func:`parse_xml_no_entities` is the drop-in replacement for
``ElementTree.fromstring`` at untrusted-input sites. A plain
DOCTYPE without ENTITY declarations (real ODF files carry
one) still parses — only entity declarations are refused,
matching the earlier per-site rules.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET

# "<!ENTITY" in every byte form ElementTree/expat will decode.
_ENTITY_BYTE_FORMS = tuple(
    form
    for encoding in ("utf-8", "utf-16-le", "utf-16-be",
                     "utf-32-le", "utf-32-be")
    for form in ("<!ENTITY".encode(encoding),
                 "<!entity".encode(encoding))
)


class XmlEntityError(ValueError):
    """The XML declares entities; Sangam will not expand them."""


def has_entity_declaration(data: bytes | str) -> bool:
    if isinstance(data, str):
        return "<!entity" in data.lower()
    if not data:
        return False
    upper = data.upper()
    return any(form in upper or form in data
               for form in _ENTITY_BYTE_FORMS)


def parse_xml_no_entities(data: bytes | str):
    """ElementTree.fromstring that refuses entity declarations."""
    if has_entity_declaration(data):
        raise XmlEntityError(
            "XML with <!ENTITY declarations is refused "
            "(entity expansion).")
    return ET.fromstring(data)
