"""P29-REF: design-guide (DESIGN.md) import / lint / token export.

The user's own design guide becomes a checked design-system contract:
tokens are extracted with line evidence, unsafe or unreadable parts are
named plainly (never rendered or silently kept), and a saved contract
exports back to CSS variables, token JSON, or a design guide that
round-trips through the importer. No AI, no network.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

GUIDE = """---
name: Bakery Paper
colors:
  primary: "#8a5a12"
  background: "#fffaf0"
  text: "#2b2118"
typography:
  body-size: 16px
spacing:
  gap-md: 16px
rounded:
  card: 12px
---

# Bakery Paper

## Visual theme and atmosphere
Warm paper, calm shelves, one marigold accent.

## Colour roles
| Token | Value | Role |
| --- | --- | --- |
| accent | #b7791f | Primary action |
| surface | #ffffff | Cards |

- `muted`: #6b5d4f — supporting text

```css
:root { --focus-ring: #8a5a12; --space-lg: 24px; }
```

## Typography
Body text is 16px. Headings are plain and warm.

## Layout and spacing
Generous whitespace, one column on phones.

## Components and states
Buttons have a visible focus ring.

## Do and do not
Do keep one primary action. Do not add gradients.

## Responsive behaviour
Stack below 720px.
"""


def _codes(result):
    return {f["code"] for f in result["findings"]}


def test_import_extracts_frontmatter_table_bullets_and_css_vars():
    from backend.media_pipeline.design_markdown import parse_design_markdown

    result = parse_design_markdown(GUIDE)
    contract = result["contract"]
    assert contract["name"] == "Bakery Paper"
    colors = contract["tokens"]["color"]
    assert colors["primary"] == "#8a5a12"
    assert colors["background"] == "#fffaf0"
    assert colors["accent"] == "#b7791f"
    assert colors["muted"] == "#6b5d4f"
    assert colors["focus-ring"] == "#8a5a12"
    assert contract["tokens"]["spacing"]["gap-md"] == "16px"
    assert contract["tokens"]["spacing"]["space-lg"] == "24px"
    assert contract["tokens"]["radius"]["card"] == "12px"
    # Every token carries where it came from (line evidence).
    assert contract["evidence"]
    assert all("line" in e and e["line"] >= 1 for e in contract["evidence"])
    assert result["stats"]["token_count"] >= 9
    assert "colour" in result["sections"] or "color" in result["sections"]
    assert "responsive" in result["sections"]
    # A complete, readable guide has no error-severity findings.
    assert not [f for f in result["findings"] if f["severity"] == "error"]


def test_import_lint_names_gaps_conflicts_and_low_contrast():
    from backend.media_pipeline.design_markdown import parse_design_markdown

    bad = """# Thin Guide

## Colour
- `text`: #aaaaaa
- `background`: #ffffff
- `text`: #bbbbbb
- `tiny-size`: 9px
"""
    result = parse_design_markdown(bad)
    codes = _codes(result)
    assert "duplicate-token" in codes       # text defined twice, differently
    assert "low-contrast" in codes          # #aaaaaa on #ffffff fails AA
    assert "missing-section" in codes       # no typography / responsive / do-not
    # First definition wins; the conflict is reported, not silently merged.
    assert result["contract"]["tokens"]["color"]["text"] == "#aaaaaa"


def test_import_refuses_unsafe_content_but_still_reports_it():
    from backend.media_pipeline.design_markdown import parse_design_markdown

    evil = """# Evil

## Colour
- `accent`: #112233
<script>alert(1)</script>
[click](javascript:alert(1))
--evil: expression(alert(1));
"""
    result = parse_design_markdown(evil)
    unsafe = [f for f in result["findings"] if f["code"] == "unsafe-content"]
    assert unsafe and all(f["severity"] == "error" for f in unsafe)
    flat = str(result["contract"]["tokens"])
    assert "expression" not in flat and "javascript" not in flat


def test_export_css_json_and_markdown_round_trip():
    from backend.media_pipeline.design_markdown import (
        export_contract,
        parse_design_markdown,
    )

    contract = parse_design_markdown(GUIDE)["contract"]
    css = export_contract(contract, "css")
    assert "--color-accent: #b7791f;" in css
    assert "--spacing-gap-md: 16px;" in css

    import json

    tokens = json.loads(export_contract(contract, "json"))
    assert tokens["color"]["accent"]["$value"] == "#b7791f"
    assert tokens["color"]["accent"]["$type"] == "color"

    md = export_contract(contract, "markdown")
    assert md.startswith("# Bakery Paper")
    again = parse_design_markdown(md)["contract"]
    assert again["tokens"]["color"]["accent"] == "#b7791f"
    assert again["tokens"]["spacing"]["gap-md"] == "16px"


def test_export_drops_dangerous_values_instead_of_emitting_them():
    from backend.media_pipeline.design_markdown import export_contract

    contract = {"name": "X", "version": 1, "tokens": {
        "color": {"accent": "#112233", "evil": "red; } body{display:none}"},
        "other": {"font": "url(javascript:alert(1))"},
    }, "evidence": []}
    css = export_contract(contract, "css")
    assert "#112233" in css
    assert "display:none" not in css and "javascript" not in css


def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/p29ref.db")
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path / "uploads")
    reset_engine_for_testing()
    import asyncio

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p29ref_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_import_preview_save_and_export_endpoints(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)

    # Preview only: nothing saved yet.
    r = client.post("/api/design-systems/import-markdown",
                    json={"markdown": GUIDE}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] is False and "id" not in body["contract"]
    assert body["contract"]["tokens"]["color"]["accent"] == "#b7791f"
    r = client.get("/api/design-systems", headers=h)
    assert r.json()["systems"] == []

    # Save: becomes a normal design-system contract.
    r = client.post("/api/design-systems/import-markdown",
                    json={"markdown": GUIDE, "save": True}, headers=h)
    assert r.status_code == 200, r.text
    sid = r.json()["contract"]["id"]
    assert r.json()["saved"] is True

    for fmt, needle in (("css", "--color-accent: #b7791f;"),
                        ("json", '"$value": "#b7791f"'),
                        ("markdown", "# Bakery Paper")):
        r = client.get(f"/api/design-systems/{sid}/export",
                       params={"format": fmt}, headers=h)
        assert r.status_code == 200, (fmt, r.text)
        assert needle in r.text
        assert "attachment" in r.headers.get("content-disposition", "")

    r = client.get(f"/api/design-systems/{sid}/export",
                   params={"format": "exe"}, headers=h)
    assert r.status_code == 422


def test_import_save_refuses_unsafe_guide(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    h = _auth(client)
    evil = "# Evil\n\n## Colour\n- `accent`: #112233\n<script>alert(1)</script>\n"
    r = client.post("/api/design-systems/import-markdown",
                    json={"markdown": evil, "save": True}, headers=h)
    assert r.status_code == 422, r.text
    assert "unsafe" in r.text.lower()
    r = client.get("/api/design-systems", headers=h)
    assert r.json()["systems"] == []


def test_design_tab_offers_guide_import_without_brand_names():
    js = (_ROOT / "mainfiles/frontend/js/features/design/design-studio.js"
          ).read_text(encoding="utf-8")
    assert "import-markdown" in js
    assert "Design guide" in js
    for brand in ("awesome-design", "VoltAgent", "getdesign", "OpenUI",
                  "thesys", "Strata", "Magnitude", "Orca"):
        assert brand not in js
