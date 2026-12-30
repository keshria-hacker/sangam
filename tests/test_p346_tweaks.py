"""Phase 3 P3-46 — manifest-driven tweaks panel (open-design #5, TOOLKIT).

Covers the batch's testable surface without a browser:
- the two manifests in ``mainfiles/frontend/js/shared/tweaks.js`` are
  strict JSON, schema-valid, and every ``applies_to`` resolves to a real
  CSS custom property / data attribute (consumed by ``style.css``) or a
  real render parameter (consumed by ``renderDiagram`` /
  ``renderMermaidSvg``);
- the backend ``surfaceTweaks`` validator accepts valid blobs and
  rejects unknown surfaces / tweaks / out-of-range values (422 path);
- the Python bounds mirror in ``schema_migration.py`` matches the JS
  manifests key-for-key (drift);
- the new setting is registered in the frontend schema and hidden from
  the Settings page's raw rows (the Tweaks panels are its editor).

Live behaviour (live-apply, Reset, Save + reload, data untouched) is
covered by the browser probe tests/e2e/probe_p3_46_tweaks_panel.py and
by the Node unit test tests/e2e/tweaks_unit.mjs.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TWEAKS_JS = ROOT / "mainfiles/frontend/js/shared/tweaks.js"
STYLE_CSS = ROOT / "mainfiles/frontend/css/style.css"
ARTIFACT_PREVIEW_JS = ROOT / "mainfiles/frontend/js/shared/artifact_preview.js"
MARKDOWN_JS = ROOT / "mainfiles/frontend/js/shared/markdown.js"
SCHEMA_JS = ROOT / "mainfiles/frontend/js/shared/settings_schema.js"


def _extract_json_literal(src: str, marker: str) -> dict:
    """Balanced-brace extraction of the object literal after ``marker``."""
    start = src.index(marker)
    brace = src.index("{", start)
    depth = 0
    for i in range(brace, len(src)):
        if src[i] == "{":
            depth += 1
        elif src[i] == "}":
            depth -= 1
            if depth == 0:
                return json.loads(src[brace : i + 1])
    raise ValueError(f"unbalanced braces after {marker!r}")


@pytest.fixture(scope="module")
def manifests():
    src = TWEAKS_JS.read_text(encoding="utf-8")
    return {
        "diagram": _extract_json_literal(src, "export const DIAGRAM_TWEAKS_MANIFEST = "),
        "artifact": _extract_json_literal(src, "export const ARTIFACT_TWEAKS_MANIFEST = "),
    }


@pytest.fixture(scope="module")
def known_applies_to():
    src = TWEAKS_JS.read_text(encoding="utf-8")
    block = re.search(r"export const KNOWN_APPLIES_TO = new Set\(\[(.*?)\]\);", src, re.S).group(1)
    return set(re.findall(r"'([^']+)'", block))


def test_manifests_are_strict_json_with_expected_surfaces(manifests):
    assert set(manifests) == {"diagram", "artifact"}
    assert manifests["diagram"]["surface"] == "diagram"
    assert manifests["artifact"]["surface"] == "artifact"
    assert [t["id"] for t in manifests["diagram"]["tweaks"]] == [
        "nodeSpacing",
        "edgeCurvature",
        "labelSize",
        "themeAccent",
    ]
    assert [t["id"] for t in manifests["artifact"]["tweaks"]] == [
        "fontScale",
        "lineWidth",
        "contrast",
    ]


def test_manifest_schema_valid(manifests, known_applies_to):
    """Mirror of shared/tweaks.js::validateTweakManifest (structure only)."""
    for surface, manifest in manifests.items():
        assert manifest["surface"] == surface
        ids = [t["id"] for t in manifest["tweaks"]]
        assert len(ids) == len(set(ids)), f"{surface}: duplicate tweak id"
        for tweak in manifest["tweaks"]:
            assert re.fullmatch(r"[a-zA-Z][a-zA-Z0-9]*", tweak["id"]), tweak
            assert isinstance(tweak["label"], str) and tweak["label"]
            assert tweak["applies_to"] in known_applies_to, (
                f"{surface}.{tweak['id']}: {tweak['applies_to']} is not a known target"
            )
            if tweak["type"] == "range":
                assert tweak["min"] < tweak["max"] and tweak["step"] > 0
                assert tweak["min"] <= tweak["default"] <= tweak["max"]
            elif tweak["type"] == "select":
                options = [o["v"] for o in tweak["options"]]
                assert len(options) == len(set(options)) and options
                assert tweak["default"] in options
            elif tweak["type"] == "toggle":
                assert isinstance(tweak["default"], bool)
            else:  # pragma: no cover - schema guard
                raise AssertionError(f"unknown tweak type: {tweak['type']}")


def test_manifest_applies_to_resolves(manifests):
    """Every applies_to resolves to a real property/parameter.

    css: vars are consumed by a style.css rule; attr: attributes are
    selected by a style.css rule; param: names are consumed by the
    renderers (native renderDiagram + Mermaid flowchart config).
    """
    css = STYLE_CSS.read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/css/surfaces.css").read_text(encoding="utf-8")  # Suite Y1: rules moved to deferred sheet
    artifact_js = ARTIFACT_PREVIEW_JS.read_text(encoding="utf-8")
    markdown_js = MARKDOWN_JS.read_text(encoding="utf-8")
    tweaks_js = TWEAKS_JS.read_text(encoding="utf-8")
    for manifest in manifests.values():
        for tweak in manifest["tweaks"]:
            target = tweak["applies_to"]
            if target.startswith("css:"):
                name = target[4:]
                assert f"var({name})" in css or f"var({name}," in css, f"{target} is not consumed by style.css"
            elif target.startswith("attr:"):
                name = target[5:]
                assert f"[{name}]" in css, f"{target} is not selected by style.css"
            elif target.startswith("param:"):
                name = target[6:]
                assert name in artifact_js, f"{target} is not consumed by renderDiagram"
                # ... and mapped to a Mermaid flowchart key by the
                # overrides builder (renderMermaidSvg spreads the
                # overrides object into mermaid.initialize).
                assert name in tweaks_js, f"{target} is not mapped in tweaks.js"
                if name == "nodeSpacing":
                    assert "rankSpacing" in tweaks_js
                    assert "flowchart" in markdown_js
                if name == "edgeCurvature":
                    assert "out.curve" in tweaks_js
                    assert "flowchart" in markdown_js
            else:  # pragma: no cover - schema guard
                raise AssertionError(f"unknown applies_to kind: {target}")


def test_surface_tweak_bounds_match_js_manifest(manifests):
    """Drift: backend SURFACE_TWEAK_BOUNDS mirrors the JS manifests."""
    from backend.schema_migration import SURFACE_TWEAK_BOUNDS

    assert set(SURFACE_TWEAK_BOUNDS) == set(manifests)
    for surface, manifest in manifests.items():
        bounds = SURFACE_TWEAK_BOUNDS[surface]
        assert set(bounds) == {t["id"] for t in manifest["tweaks"]}, surface
        for tweak in manifest["tweaks"]:
            spec = bounds[tweak["id"]]
            assert spec["type"] == tweak["type"], f"{surface}.{tweak['id']}"
            assert spec["default"] == tweak["default"], f"{surface}.{tweak['id']}"
            if tweak["type"] == "range":
                assert spec["min"] == tweak["min"] and spec["max"] == tweak["max"]
            if tweak["type"] == "select":
                assert spec["options"] == [o["v"] for o in tweak["options"]]


def test_settings_schema_registers_surface_tweaks():
    """The setting exists in the frontend schema and stays out of the
    Settings page's raw rows — the Tweaks panels are its editor."""
    src = SCHEMA_JS.read_text(encoding="utf-8")
    entry = re.search(r"\{ key: 'surfaceTweaks'.*?type: '(string)'.*?default: '(\{\})'", src, re.S)
    assert entry is not None, "surfaceTweaks entry missing from settings_schema.js"
    friendly = re.search(
        r"export const FRIENDLY_EDITOR_ONLY_KEYS = new Set\(\[(.*?)\]\);", src, re.S
    ).group(1)
    assert "'surfaceTweaks'" in friendly


# ------------------------------------------------------- backend validator --

VALID_BLOBS = [
    "{}",
    '{"diagram": {}}',
    '{"artifact": {}}',
    '{"diagram": {"nodeSpacing": 1.5, "edgeCurvature": 0, "labelSize": 1.2, "themeAccent": "blue"}}',
    '{"artifact": {"fontScale": 0.8, "lineWidth": 480, "contrast": 1.3}}',
    '{"diagram": {"nodeSpacing": 0.5}, "artifact": {"contrast": 1}}',
]


@pytest.mark.parametrize("blob", VALID_BLOBS)
def test_validate_surface_tweaks_accepts(blob):
    from backend.schema_migration import validate_surface_tweaks

    assert validate_surface_tweaks(blob) is True


INVALID_BLOBS = [
    "not json",
    "[1, 2]",
    '"just a string"',
    '{"unknown": {}}',  # unknown surface
    '{"diagram": {"nope": 1}}',  # unknown tweak
    '{"artifact": {"fontScale": "big"}}',  # wrong type
    '{"diagram": {"nodeSpacing": 2.5}}',  # above max
    '{"diagram": {"nodeSpacing": 0.1}}',  # below min
    '{"diagram": {"nodeSpacing": true}}',  # bool is not a number
    '{"diagram": {"edgeCurvature": -1}}',  # below min
    '{"artifact": {"lineWidth": 1210}}',  # above max
    '{"diagram": {"themeAccent": "pink"}}',  # unknown option
    '{"diagram": []}',  # surface value must be an object
    '{"diagram": {"labelSize": null}}',  # null is not a number
]


@pytest.mark.parametrize("blob", INVALID_BLOBS)
def test_validate_surface_tweaks_rejects(blob):
    from backend.schema_migration import validate_surface_tweaks

    assert validate_surface_tweaks(blob) is False


def test_validate_settings_flags_bad_surface_tweaks():
    from backend.schema_migration import migrate_settings, validate_settings

    assert validate_settings({"surfaceTweaks": '{"diagram": {"nodeSpacing": 9}}'}) == [
        "surfaceTweaks"
    ]
    assert validate_settings({"surfaceTweaks": '{"diagram": {"nodeSpacing": 1.5}}'}) == []
    # Migration resets an invalid blob to the default instead of storing it.
    migrated, report = migrate_settings({"surfaceTweaks": '{"diagram": {"nodeSpacing": 9}}'})
    assert migrated["surfaceTweaks"] == "{}"
    assert "surfaceTweaks" in report["reset_keys"]
    migrated, _ = migrate_settings({"surfaceTweaks": '{"artifact": {"contrast": 1.1}}'})
    assert migrated["surfaceTweaks"] == '{"artifact": {"contrast": 1.1}}'
