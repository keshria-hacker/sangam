"""FIX22-SEC (fix-and-perfect round 22): regression pins.

Defects found by the sweep and fixed here:
1. CLI restore extracted every zip member into the data
   directory with extractall and no bounds: a crafted "backup"
   could drop config/key files beside the database (only
   sangam.db/uploads had .bak copies) or fill the disk (zip
   bomb), and the old database was already moved aside before
   extraction, so a bad zip left a half-restored directory.
   Restore now accepts only sangam.db + uploads/**, refuses
   absolute/parent/backslash/symlink/duplicate members, caps
   members and actual extracted bytes, and stages before swap.
2. Slide deck fill/color were escapeHtml'd into style="...":
   escaping stops attribute breakout, not CSS injection, so a
   model-made/imported deck could set position:fixed/inset:0
   (full-screen overlay) and background:url(https://…) (tracker
   fetch) despite the editor's "nothing is fetched" promise.
   Only plain hex colours pass now, theme fallback otherwise.
3. Voice approval: external destructive/spend verbs
   (cancel_subscription, close_account, archive/move/rename/
   replace/modify, withdraw/refund/checkout/subscribe/renew/
   upgrade/sell/trade/mint, approve/authorise/sign/submit,
   ban/suspend/block) and switch_model were voice-approvable;
   a misheard yes must not decide them. Sangam's own
   cancel_delegation/cancel_night_item stay voice-approvable.

Unauth sweep (recorded in the worker report): 2,716 method+path
routes, 2,670 answered 401 unauthenticated, 18 intended public
200s, rest 404/422, 0 5xx.

SAFETY: synthetic files only; no network.
"""
from __future__ import annotations

import os
import sys
import zipfile
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


def _read(rel: str) -> str:
    return (_ROOT / rel).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. CLI restore allowlist + staging
# ---------------------------------------------------------------------------

def _make_zip(path: Path, members: dict) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path


def test_restore_refuses_unexpected_members_and_changes_nothing(tmp_path):
    import cli

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "sangam.db").write_bytes(b"old-db")
    (data_dir / "keep.txt").write_text("keep", encoding="utf-8")
    for bad in ("config.json", ".env", "../evil.txt", "/abs.txt",
                "uploads/../../evil.txt", "uploads\\evil.txt",
                "sangam.db.bak", "history/sangam.db"):
        backup = _make_zip(tmp_path / "b.zip",
                           {"sangam.db": b"new-db", bad: b"x"})
        with pytest.raises(SystemExit):
            cli.restore_zip(backup, data_dir)
        # Nothing moved, nothing written.
        assert (data_dir / "sangam.db").read_bytes() == b"old-db"
        assert (data_dir / "keep.txt").read_text(encoding="utf-8") == "keep"
        assert not (data_dir / "sangam.db.bak").exists()
        assert not (tmp_path / "evil.txt").exists()


def test_restore_refuses_symlink_and_duplicate_members(tmp_path):
    import cli

    data_dir = tmp_path / "data"
    backup = tmp_path / "b.zip"
    with zipfile.ZipFile(backup, "w") as zf:
        zf.writestr("sangam.db", b"new-db")
        info = zipfile.ZipInfo("uploads/link")
        info.external_attr = 0o120777 << 16
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(SystemExit):
        cli.restore_zip(backup, data_dir)

    dup = tmp_path / "dup.zip"
    with zipfile.ZipFile(dup, "w") as zf:
        zf.writestr("sangam.db", b"one")
        zf.writestr("sangam.db", b"two")
    with pytest.raises(SystemExit):
        cli.restore_zip(dup, data_dir)


def test_restore_round_trip_still_works(tmp_path):
    import cli

    data_dir = tmp_path / "data"
    (data_dir / "uploads").mkdir(parents=True)
    (data_dir / "sangam.db").write_bytes(b"old-db")
    (data_dir / "uploads" / "old.txt").write_text("old", encoding="utf-8")
    backup = _make_zip(tmp_path / "b.zip", {
        "sangam.db": b"new-db",
        "uploads/": "",
        "uploads/pic.txt": "pic",
        "uploads/sub/deep.txt": "deep",
    })
    cli.restore_zip(backup, data_dir)
    assert (data_dir / "sangam.db").read_bytes() == b"new-db"
    assert (data_dir / "sangam.db.bak").read_bytes() == b"old-db"
    assert (data_dir / "uploads" / "pic.txt").read_text(encoding="utf-8") == "pic"
    assert (data_dir / "uploads" / "sub" / "deep.txt").read_text(encoding="utf-8") == "deep"
    assert (data_dir / "uploads.bak" / "old.txt").read_text(encoding="utf-8") == "old"
    assert not list(data_dir.glob(".restore-staging-*"))


def test_restore_member_shape():
    import cli

    assert cli._restore_member_ok("sangam.db")
    assert cli._restore_member_ok("uploads/a/b.png")
    assert cli._restore_member_ok("uploads/")
    for bad in ("", "uploads", "uploads/../x", "x/uploads/a",
                "uploads//a", "./sangam.db", "sangam.db/x"):
        assert not cli._restore_member_ok(bad), bad
    src = _read("mainfiles/cli.py")
    assert ".extractall(" not in src


# ---------------------------------------------------------------------------
# 2. Slide colour CSS injection
# ---------------------------------------------------------------------------

def test_slide_colours_are_hex_allowlisted():
    src = _read("mainfiles/frontend/js/features/create/slide_editor.js")
    assert "safeColour(block.fill, theme.accent)" in src
    assert "safeColour(block.color, theme.ink)" in src
    assert "escapeHtml(block.fill" not in src
    assert "escapeHtml(block.color" not in src
    assert r"/^#[0-9a-fA-F]{3,8}$/" in src


# ---------------------------------------------------------------------------
# 3. Voice approval sensitive verbs
# ---------------------------------------------------------------------------

def test_voice_sensitive_destructive_and_spend_verbs():
    from backend.voice.session import is_sensitive_tool

    for name in ("cancel_subscription", "close_account",
                 "archive_project", "move_file", "rename_note",
                 "replace_document", "modify_settings",
                 "withdraw_funds", "refund_payment", "checkout_cart",
                 "subscribe_plan", "unsubscribe_list", "renew_domain",
                 "upgrade_plan", "sell_stock", "trade_crypto",
                 "mint_token", "approve_payment", "authorize_charge",
                 "authorise_transfer", "sign_document",
                 "submit_order", "ban_user", "suspend_account",
                 "block_user", "switch_model", "mcp.cancel_booking",
                 "cancelSubscription"):
        assert is_sensitive_tool(name) is True, name
    # Ordinary reads/creates and Sangam's own stop-work tools
    # stay voice-approvable.
    for name in ("web_search", "create_note", "read_file",
                 "list_notes", "cancel_delegation",
                 "cancel_night_item", "runtime_status"):
        assert is_sensitive_tool(name) is False, name
