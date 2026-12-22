"""FIX31-B hunt — backend reliability/security/Jarvis.

Defect groups fixed:

1. Approval exactly-once / eviction fairness: two concurrent
   skill-run resumes on one approval both awaited the script-hash
   re-check and both ran the script; one account flooding the
   pending-approval stores evicted another account's oldest
   pending approval (denying it unseen).
2. PAT session-only boundaries: an admin-lite PAT could run the
   staged team pipeline (execution start, self-supplied lookout
   confirmation) and start a knowledge crawl with self-supplied
   approved=true + allow_local=true (SSRF check bypassed).
3. Secret scrub: camelCase compound labels (refreshToken=,
   dbPassword=, apiSecret=) and PKCE/OAuth/device-code labels
   (code_verifier=, client_assertion=, deviceCode=) rode through
   both canonical scrub lists and the dict-key scrubbers.
4. Destructive bash: dot-segment rm spellings resolving onto
   protected roots (/tmp/../etc), rsync --delete onto a protected
   root, mv of a protected root, persistence writes (autostart /
   user systemd / cron spool / /proc/sys), shred of credential
   files, init 0/6, and ask-tier cloud/storage/admin destroy
   verbs were allow/ask instead of block/ask.
5. Voice tap-only: external void/wire/donate/recharge/shred/
   empty/deprovision/expunge tools were voice-approvable.
6. Agent-runtime validation/huge inputs: plan/contract/compact/
   flow/hive list inputs unbounded; compact() stringified every
   message whole; eval-proposer junk/inf scores 500'd or made a
   nan delta.
7. Night detail scrub parity: the stored night detail was
   scrubbed but the run-due response returned the automation's
   raw detail/error verbatim.
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException


# --------------------------------------------------------------- group 1

def test_skill_approval_resume_runs_exactly_once(monkeypatch, tmp_path):
    from backend.api_routes import skills_v2_routes as routes

    script = tmp_path / "run.py"
    script.write_text("print('hi')\n", encoding="utf-8")
    runs = []

    def fake_run(cmd, **kwargs):
        runs.append(cmd)
        return SimpleNamespace(stdout="ok", stderr="", returncode=0)

    def slow_hash(path):
        time.sleep(0.05)
        return "hash-1"

    monkeypatch.setattr(routes, "_skill_dir_or_404", lambda name: tmp_path)
    monkeypatch.setattr(routes, "assert_hash_ok", lambda name: (True, ""))
    monkeypatch.setattr(routes, "_resolve_script",
                        lambda skill_dir, name: script)
    monkeypatch.setattr(routes, "_reviewed_script_hash", slow_hash)
    monkeypatch.setattr(routes.subprocess, "run", fake_run)
    routes._pending_skill_runs["appr-1"] = {
        "name": "demo", "script": "run.py", "script_hash": "hash-1",
        "args": [], "gate": {"owner_id": "u1", "decision": True},
        "created_at": time.monotonic(),
    }
    user = SimpleNamespace(id="u1")

    async def both():
        return await asyncio.gather(
            routes.run_skill_script(
                "demo", routes.RunIn(approval_id="appr-1"),
                db=None, user=user),
            routes.run_skill_script(
                "demo", routes.RunIn(approval_id="appr-1"),
                db=None, user=user),
            return_exceptions=True)

    results = asyncio.run(both())
    oks = [r for r in results if isinstance(r, dict)]
    denied = [r for r in results if isinstance(r, HTTPException)]
    assert len(oks) == 1 and oks[0]["status"] == "ok"
    assert len(denied) == 1 and denied[0].status_code == 404
    assert len(runs) == 1


def test_pending_eviction_hits_flooding_owner_first():
    from backend.api_routes.skills_v2_routes import (
        _PENDING_MAX, _remember_pending)

    store = {}
    _remember_pending(store, "victim", {"gate": {"owner_id": "victim"}})
    for i in range(_PENDING_MAX - 1):
        _remember_pending(store, f"flood-{i}",
                          {"gate": {"owner_id": "flooder"}})
    _remember_pending(store, "flood-new",
                      {"gate": {"owner_id": "flooder"}})
    assert "victim" in store
    assert "flood-0" not in store
    assert len(store) == _PENDING_MAX


def test_approval_tray_eviction_hits_flooding_owner_first():
    from backend.agent_runtime.approval import AsyncApprovalChannel

    channel = AsyncApprovalChannel()
    channel.MAX_ITEMS = 4
    victim = channel.defer("r0", "delete_file", {}, owner_id="victim")
    own = [channel.defer(f"r{i}", "delete_file", {},
                         owner_id="flooder") for i in range(3)]
    channel.defer("r-new", "delete_file", {}, owner_id="flooder")
    ids = {item.id for item in channel.pending()}
    assert victim.id in ids
    assert own[0].id not in ids


# --------------------------------------------------------------- group 2

def test_pat_cannot_run_pipeline_or_crawl():
    from backend.account_security import pat_allows

    assert not pat_allows(["admin-lite"], "POST", "/api/teams/pipeline")
    assert not pat_allows(["admin-lite"], "POST", "/api/knowledge/crawl")
    # Ordinary admin-lite writes and reads are unchanged.
    assert pat_allows(["admin-lite"], "POST", "/api/notes")
    assert pat_allows(["admin-lite"], "GET", "/api/knowledge/crawl")
    assert pat_allows(["read"], "GET", "/api/teams/pipeline")


# --------------------------------------------------------------- group 3

def test_camelcase_and_pkce_labels_are_scrubbed():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    leaks = [
        "refreshToken=abc123def456",
        '"refreshToken": "abc123def456"',
        "dbPassword=hunter2pass1",
        "apiSecret=abc123def456",
        "otpSecret=JBSWY3DPEHPK3PXP",
        "awsSessionToken=abc123def456",
        "code_verifier=abc123def456ghi789",
        "client_assertion=abc123def456ghi789",
        "deviceCode=abc123def456",
        "userCode=ABCD1234",
        "activationCode=abc123def456",
        "privateKeyHex=0xabc123def4567890",
        "walletSeed=abc123def456",
    ]
    for text in leaks:
        value = text.split("=", 1)[-1].split(":", 1)[-1].strip(' "')
        assert value not in redact_secrets(text), text
        assert value not in redact_error_message(text), text
    # Suffix must end the label: ordinary counters/labels survive.
    for text in ("tokenCount=12345", "secretary=alice123",
                 "passwordless=true", "tokens=1234"):
        assert redact_secrets(text) == text
        assert redact_error_message(text) == text


def test_dict_key_scrubbers_know_pkce_names():
    from backend.agent_runtime.approval import _is_secret_key
    from backend.run_history import scrub_replay_value
    from backend.undo_journal import scrub_payload

    for key in ("code_verifier", "codeVerifier", "client_assertion",
                "deviceCode", "refreshToken", "dbPassword"):
        assert _is_secret_key(key), key
    replay = scrub_replay_value(
        {"code_verifier": "abc123def456", "note": "keep me"})
    assert "abc123def456" not in str(replay)
    assert replay["note"] == "keep me"
    undo = scrub_payload(
        {"client_assertion": "abc123def456", "note": "keep me"})
    assert "abc123def456" not in str(undo)
    assert undo["note"] == "keep me"


# --------------------------------------------------------------- group 4

def test_destructive_bash_dot_segment_and_mirror_forms_block():
    from backend.run_guardrails import classify_shell_command

    blocked = [
        "rm -rf /tmp/../etc",
        "rm -rf /./etc",
        "rm -rf /etc/./",
        "rm -rf /home/user/../other",
        "rsync -a --delete empty/ /etc/",
        "rsync -a --delete empty/ ~/",
        "mv /etc /tmp/etc",
        "mv ~ /tmp/home",
        "echo x > ~/.config/autostart/evil.desktop",
        "echo x > ~/.config/systemd/user/evil.service",
        "echo x > /var/spool/cron/root",
        "echo c > /proc/sysrq-trigger",
        "shred -u ~/.ssh/id_rsa",
        "init 0",
        "telinit 6",
    ]
    for command in blocked:
        assert classify_shell_command(command).tier == "block", command


def test_destructive_bash_ask_tier_and_scoped_allowed():
    from backend.run_guardrails import classify_shell_command

    # FIX34-BACKEND: namespace/terraform/recursive-bucket/
    # resource-group teardown moved ask -> block in FIX33/34
    # (shared DESTRUCTIVE_BASH_PATTERNS); this list still
    # expected ask, so it failed at HEAD.
    for command in ("kubectl delete namespace prod",
                    "terraform destroy -auto-approve",
                    "aws s3 rm s3://bucket --recursive",
                    "az group delete --name prod --yes"):
        assert classify_shell_command(command).tier == "block", command
    ask = [
        "gsutil rm -r gs://bucket",
        "lvremove -y vg/lv",
        "zpool destroy tank",
        "btrfs subvolume delete /snap",
        "shred notes.txt",
        "crontab -r",
        "crontab evil.cron",
        "systemctl --user enable evil",
        "userdel -r someone",
        "iptables -F",
        "ufw disable",
        "umount -a",
        "docker compose down -v",
        "rm -rf ./build",  # scoped recursive delete: ask, not block
    ]
    for command in ask:
        assert classify_shell_command(command).tier == "ask", command
    allowed = [
        "rsync -a --delete empty/ ./build/",
        "rsync -a --delete /etc/ ./backup/",
        "mv ./build /tmp/build",
        "mv notes.txt ~/notes.txt",
        "echo x > ~/.config/app/config.toml",
        "cat /etc/passwd",
        "crontab -l",
        "mount",
        "kubectl get pods",
        "terraform plan",
    ]
    for command in allowed:
        assert classify_shell_command(command).tier == "allow", command


# --------------------------------------------------------------- group 5

def test_voice_tap_only_money_and_destroy_verbs():
    from backend.voice.session import is_sensitive_tool

    for tool in ("void_payment", "wire_money", "donate_funds",
                 "recharge_wallet", "shred_document",
                 "deprovision_user", "empty_account",
                 "expunge_mailbox"):
        assert is_sensitive_tool(tool), tool
    for tool in ("create_note", "write_file", "web_search",
                 "read_file", "pin_note"):
        assert not is_sensitive_tool(tool), tool


# --------------------------------------------------------------- group 6

def test_agent_runtime_list_inputs_bounded():
    from pydantic import ValidationError

    from backend.api_routes.agent_runtime_routes import (
        CompactIn, ContractIn, FlowIn, HiveIn, PlanIn)

    with pytest.raises(ValidationError):
        PlanIn(tool_calls=[{}] * 501)
    with pytest.raises(ValidationError):
        ContractIn(required=["x"] * 501)
    with pytest.raises(ValidationError):
        CompactIn(messages=[{}] * 2001)
    with pytest.raises(ValidationError):
        FlowIn(tasks=[{}] * 2001)
    with pytest.raises(ValidationError):
        HiveIn(inbox=[{}] * 1001)
    # Ordinary payloads still validate.
    assert PlanIn(tool_calls=[{"id": "a"}]).tool_calls
    assert CompactIn(messages=[{"role": "user", "content": "hi"}])


def test_compact_counts_and_non_text_content():
    from backend.agent_runtime.loop import compact

    summary = compact([
        {"role": "user", "content": "build it"},
        {"role": "assistant", "content": ""},
        {"role": "assistant", "content": {"nested": "x" * 5000}},
        {"role": "tool", "content": "ran"},
        "junk",
    ], max_chars="junk")
    assert "build it" in summary.summary
    assert "(non-text content)" in summary.summary
    assert "x" * 100 not in summary.summary
    assert summary.message_count == 4
    assert "(1 user, 1 assistant, 1 tool)" in summary.summary


def test_eval_proposer_junk_scores_do_not_crash():
    from backend.agent_runtime.orchestration import propose_from_eval

    out = propose_from_eval(
        {"passed": 1, "cases": "many"},
        {"score": float("inf")},
        {"model": "x"})
    assert out["delta"] == 0.0
    out = propose_from_eval({"score": "0.5"}, {"score": 0.75}, {})
    assert out["delta"] == pytest.approx(0.25)


# --------------------------------------------------------------- group 7

def test_night_detail_scrubbed_on_return_and_store(monkeypatch):
    import backend.automations as automations
    import backend.night as night
    from backend.database import Base
    from sqlalchemy.ext.asyncio import (
        async_sessionmaker, create_async_engine)

    secret = "sk-live-abc123def456ghi789"

    async def fake_execute(auto, db):
        return {"ok": False, "status": "failed",
                "error": f"provider rejected api_key={secret}"}

    monkeypatch.setattr(automations, "execute_automation", fake_execute)

    import backend.models  # noqa: F401 — register tables
    import backend.telling  # noqa: F401 — register telling tables

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        maker = async_sessionmaker(engine, expire_on_commit=False)
        from datetime import datetime, timedelta

        evening = datetime(2026, 12, 17, 23, 0)
        async with maker() as db:
            item, _created = await night.queue_item(
                db, user_id="u1", kind="chat", title="t",
                task="say hi", now=evening - timedelta(hours=3))
            await db.commit()
            results = await night.run_due(
                db, now=evening, user_id="u1", force=True)
            assert results["ran"], "queued item did not run"
            assert secret not in str(results)
            stored = await night.list_items(db, user_id="u1")
            assert secret not in str(
                [night.item_out(i) for i in stored])
            assert item is not None
        await engine.dispose()

    asyncio.run(run())
