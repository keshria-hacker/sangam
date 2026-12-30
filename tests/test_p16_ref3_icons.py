"""Phase 16 P16-REF3: icon family contract, audited and pinned.

Reference: Jaksenc/icon-design (MIT) — an agent skill, not an icon
set. Its transferable mechanism is host-first discipline: inspect
the set the app already uses, record the family rules, and audit
every glyph against them (weight beside siblings, size at use
size, decorative glyphs hidden, icon-only controls named) instead
of eyeballing one screen. Sangam's host set stays the vendored
Font Awesome subset; scripts/audit_icons.py is the native audit
and root DESIGN.md ("Icons") is the contract.

Baseline on 52b43d73: 222 findings — 217 decorative glyphs without
aria-hidden, 3 old alias names (fa-times, fa-history x2) splitting
one concept across two names, 1 inline icon size, 1 inline icon
colour. The subset manifest was also stale at base (fa-spinner
glyph kept with no UI use), so the P14 icon pin was red before
this batch; regeneration drops it.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def test_icon_family_contract_holds_across_frontend():
    import audit_icons

    findings = audit_icons.audit(FRONTEND)
    assert findings == [], "\n".join(
        f"{f.path}:{f.line} [{f.rule}] {f.detail}" for f in findings)


def _fixture(tmp_path: Path, js: str) -> Path:
    frontend = tmp_path / "frontend"
    (frontend / "js").mkdir(parents=True)
    (frontend / "js" / "x.js").write_text(js, encoding="utf-8")
    (frontend / "index.html").write_text("", encoding="utf-8")
    return frontend


def test_audit_catches_each_defect_class(tmp_path):
    import audit_icons

    frontend = _fixture(tmp_path, """
      const a = '<i class="fa-solid fa-trash"></i>';
      const b = '<i class="fa-solid fa-times" aria-hidden="true"></i>';
      const c = '<i class="fa-solid fa-plus fa-2x" aria-hidden="true"></i>';
      const d = '<i class="fa-solid fa-check" style="font-size:9px" aria-hidden="true"></i>';
      const e = '<i class="fa-solid fa-circle" style="color:red" aria-hidden="true"></i>';
      const f = '<button type="button"><i class="fa-solid fa-pen" aria-hidden="true"></i></button>';
      const g = '<i class="fa-regular fa-bell" aria-hidden="true"></i>'
              + '<i class="fa-solid fa-bell" aria-hidden="true"></i>';
    """)
    rules = {f.rule for f in audit_icons.audit(frontend)}
    assert rules == {
        "decorative-aria-hidden", "alias-name", "size-utility",
        "inline-icon-size", "inline-icon-color", "icon-only-unnamed",
        "mixed-weight",
    }


def test_audit_accepts_contract_clean_icons(tmp_path):
    import audit_icons

    frontend = _fixture(tmp_path, """
      const a = '<button aria-label="Delete"><i class="fa-solid fa-trash" aria-hidden="true"></i></button>';
      const b = '<i class="fa-regular fa-copy" aria-hidden="true"></i> Copy';
      const c = `<i class="fa-solid ${icon}" aria-hidden="true"></i> Label`;
    """)
    assert audit_icons.audit(frontend) == []


def test_mixed_weight_exceptions_carry_reasons():
    import audit_icons

    for glyph, reason in audit_icons.MIXED_WEIGHT_EXCEPTIONS.items():
        assert glyph and len(reason) > 30, glyph


def test_icon_contract_recorded_in_design_language():
    design = (ROOT / "DESIGN.md").read_text(encoding="utf-8")
    assert "## Icons" in design
    for phrase in ("aria-hidden", "audit_icons.py", "one weight"):
        assert phrase in design, phrase
    notices = (ROOT / "THIRD_PARTY_NOTICES.md").read_text(
        encoding="utf-8")
    assert "Jaksenc/icon-design" in notices
    # No reference branding inside the product UI.
    for path in (FRONTEND / "js").rglob("*.js"):
        if "vendor" in path.parts:
            continue
        assert "icon-design" not in path.read_text(
            encoding="utf-8", errors="ignore"), path
