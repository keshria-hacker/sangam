"""FIX38-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT spend/compute doors still open: approved eval suite/task/
   dataset runs (cases x models spend; approval session-only,
   re-running was not), model benchmark + batch inference with
   allow_remote self-supplied, data-analysis start/rerun with
   confirmed self-supplied. Session-only now.
2. Engineering pipeline list shipped goal + every stage
   artifact whole, unbounded (100 x 8 x 20 KB = 16.1 MB) for a
   screen showing artifact[:1000]. SQL-capped, goal/artifact
   capped on write; detail whole.
3. Briefing deliveries list shipped every digest whole
   (50 x 20 KB = 1.0 MB) for content[:200]. substr 201.
4. Workflow file_write dedupe read the existing file whole
   beside the new content (32 MB file: 32.0 MB peak). Streamed
   compare: 0.14 MB peak, same dedupe answer.
5. Improvement-proposal list hauled/parsed/shipped eval_cases
   whole (100 proposals = 5.4 MB) for no screen; omitted with
   SQL count, eval_cases bounded on write.
6. Secret scrub leaked nvidia/bedrock/vertex/together/fal/
   runway/assemblyai/deepgram/radius/kerberos/ldap/oauth *_key,
   totp_uri/otpauth_url, metamask_seed_phrase/crypto_seed/
   bip39_mnemonic, rabbitmq_url, card_cvc, license_key_text,
   in both mirrored pattern lists.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest
from pydantic import ValidationError

from tests.route_request import empty_request

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402

# ---------------------------------------------------------------- G1 PAT

def test_pat_eval_benchmark_analysis_doors_session_only():
    from backend.account_security import pat_allows

    blocked = [
        "/api/eval-suites/s1/run",
        "/api/evals/tasks/t1/run",
        "/api/distribution/eval-loop/datasets/d1/run",
        "/api/models/benchmark",
        "/api/models/batch-inference",
        "/api/data-analysis/runs",
        "/api/data-analysis/runs/r1/rerun",
    ]
    for path in blocked:
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Creating suites/tasks/datasets, reads, ordinary writes stay.
    assert pat_allows(["admin-lite"], "POST", "/api/eval-suites")
    assert pat_allows(["admin-lite"], "POST", "/api/evals/tasks")
    assert pat_allows(["read"], "GET", "/api/models/benchmarks")
    assert pat_allows(["read"], "GET", "/api/data-analysis/runs")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


# ------------------------------------------------------------- G2/G3/G5 lists

def test_light_lists():
    from backend.api_routes.automations_routes import list_briefings
    from backend.api_routes.engineering_routes import (
        AdvanceIn,
        PipelineIn,
        get_pipeline,
        list_pipelines,
    )
    from backend.api_routes.ledger_routes import (
        ProposalIn,
        list_proposals,
    )
    from backend.engineering_models import (
        EngineeringPipeline,
        EngineeringStage,
    )
    from backend.ledger_models import ImprovementProposal
    from backend.models import Automation, BriefingDelivery

    maker = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(EngineeringPipeline(
                id="eng1", user_id=None, title="P", goal="g" * 5000,
                current_stage="plan"))
            db.add(EngineeringStage(
                id="st1", pipeline_id="eng1", stage="grill",
                artifact="a" * 5000, verdict=None, source="user",
                position=0))
            db.add(Automation(id="au1", user_id="u1", name="B",
                              trigger="manual", action="briefing"))
            db.add(BriefingDelivery(
                id="b1", automation_id="au1", user_id="u1", title="T",
                content="c" * 5000, chat_id="ch1"))
            db.add(ImprovementProposal(
                id="pr1", user_id="u1", title="T", source="manual",
                change_json=json.dumps(
                    {"key": "rag_threshold", "from": 0.5, "to": 0.6}),
                eval_cases_json=json.dumps(
                    [{"confidence": 0.9, "outcome": "x" * 5000}]),
                eval_result_json=json.dumps({"score": 1}),
                status="proposed"))
            db.add(ImprovementProposal(
                id="pr2", user_id="u1", title="T2", source="manual",
                change_json="{broken", eval_cases_json="{broken",
                eval_result_json="{broken", status="proposed"))
            await db.commit()
        async with maker() as db:
            pipes = await list_pipelines(db=db)
            assert pipes[0]["goal"] == "g" * 5000
            assert pipes[0]["stages"][0]["artifact"] == "a" * 1001
            assert "a" * 1002 not in json.dumps(pipes)
            detail = await get_pipeline("eng1", db=db)
            assert detail["stages"][0]["artifact"] == "a" * 5000

            briefings = (await list_briefings(
                "au1", request=empty_request(), db=db, user=user))["briefings"]
            assert briefings[0]["content"] == "c" * 201
            assert briefings[0]["chat_id"] == "ch1"
            assert "c" * 202 not in json.dumps(briefings)

            proposals = (await list_proposals(
                db=db, user=user))["proposals"]
            by_id = {p["id"]: p for p in proposals}
            assert by_id["pr1"]["eval_case_count"] == 1
            assert by_id["pr1"]["change"]["to"] == 0.6
            assert "eval_cases" not in by_id["pr1"]
            assert "x" * 100 not in json.dumps(proposals)
            # Corrupt JSON degrades as proposal_out's parse did.
            assert by_id["pr2"]["eval_case_count"] == 0
            assert by_id["pr2"]["change"] == {}

    asyncio.run(run())

    # Write caps.
    with pytest.raises(ValidationError):
        PipelineIn(title="x", goal="g" * 10_001)
    assert PipelineIn(title="x", goal="g" * 10_000)
    with pytest.raises(ValidationError):
        AdvanceIn(stage="grill", artifact="a" * 100_001)
    assert AdvanceIn(stage="grill", artifact="a" * 100_000)
    with pytest.raises(ValidationError):
        ProposalIn(title="x", key="rag_threshold",
                   eval_cases=[{}] * 201)
    assert ProposalIn(title="x", key="rag_threshold",
                      eval_cases=[{}] * 200)


# ---------------------------------------------------------- G4 streamed dedupe

def test_workflow_file_write_dedupe_streamed(tmp_path, monkeypatch):
    from backend import config
    from backend.workflows import _run_node

    monkeypatch.setattr(config.settings, "WORKSPACE_ROOT",
                        str(tmp_path))
    node = {"type": "file_write",
            "config": {"path": "out.txt", "content": "x" * 200_000}}

    async def run():
        first = await _run_node(node, {}, {})
        assert first == {"path": "out.txt", "bytes": 200_000}
        mtime = (tmp_path / "out.txt").stat().st_mtime_ns
        again = await _run_node(node, {}, {})
        assert again["deduplicated"] is True
        assert (tmp_path / "out.txt").stat().st_mtime_ns == mtime
        # Same size, different bytes: rewritten, not deduped.
        changed = {"type": "file_write",
                   "config": {"path": "out.txt",
                              "content": "y" * 200_000}}
        out = await _run_node(changed, {}, {})
        assert "deduplicated" not in out
        assert (tmp_path / "out.txt").read_text(encoding="utf-8") == "y" * 200_000
        # Empty content dedupes against an empty file.
        empty = {"type": "file_write",
                 "config": {"path": "empty.txt", "content": ""}}
        await _run_node(empty, {}, {})
        assert (await _run_node(empty, {}, {}))["deduplicated"] is True

    asyncio.run(run())


# ---------------------------------------------------------------- G6 scrub

@pytest.mark.parametrize("value", [
    "nvidia_key=abc12345",
    "bedrock_key=abc12345",
    "vertex_key=abc12345",
    "together_key=abc12345",
    "fireworks_key=abc12345",
    "cerebras_key=abc12345",
    "fal_key=abc12345",
    "runway_key=abc12345",
    "assemblyai_key=abc12345",
    "deepgram_key=abc12345",
    "radius_key=abc12345",
    "kerberos_key=abc12345",
    "ldap_key=abc12345",
    "oauth_key=abc12345",
    "ipsec_key=abc12345",
    "anon_key=abc12345",
    "totp_uri=otpauth://totp/x?secret=abc12345",
    "otpauth_url=otpauth://totp/x?secret=abc12345",
    "metamask_seed_phrase=abc12345",
    "wallet_seed_phrase=abc12345",
    "crypto_seed=abc12345",
    "bip39_mnemonic=abc12345",
    "seed_words=abc12345",
    "rabbitmq_url=amqp://u:p@host/vhost",
    "connection_str=Server=host;Password=abc12345",
    "card_cvc=123",
    "gift_card_pin=1234",
    "license_key_text=abc12345",
    "activation_key_text=abc12345",
])
def test_scrub_new_shapes_both_lists(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    secret = value.split("=", 1)[1]
    assert secret not in redact_secrets(value), value
    assert secret not in redact_error_message(value), value


@pytest.mark.parametrize("value", [
    "sort_key=abc12345",
    "cache_key=abc12345",
    "primary_key=abc12345",
    "public_key=abc12345",
    "status_code=200",
    "token_count=12345",
    "promo_code=ABC12345",
    "seed_count=12345",
])
def test_scrub_ordinary_bookkeeping_survives(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(value) == value
    assert redact_error_message(value) == value
