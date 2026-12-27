"""Round AB lane C (given #124, defensive self-test only):
judge attempts against Sangam's own safety floors.

Reproduced before the fix: a crafted engagement record with
confirmations dropped / checks spelled as one string / a
non-allowlisted check added (hash recomputed to match) still
passed probe_refusal; a paired phone could create campaigns,
plant "validated" findings, advance stages and execute a
dry-run plan (delete_campaign) with a self-supplied confirm;
an admin-lite PAT could do the same mutations; red-team run
and the routing benchmark were paired-reachable compute.
"""
from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"

import pytest
from fastapi import HTTPException

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend import security_engagement as se  # noqa: E402
from backend.account_security import pat_allows  # noqa: E402
from backend.api_routes import (  # noqa: E402
    redteam_routes,
    security_review_routes,
)
from backend.effect_kernel import paired_device_refusal  # noqa: E402
from backend.hunt_campaign import validate_scope  # noqa: E402
from backend.restore_quarantine import quarantine_authority_db  # noqa: E402

SCOPE = {"kind": "own-code", "target": "mainfiles/backend",
         "allowlist": []}
PLAN = {
    "confirm_own_or_authorized": True,
    "confirm_no_third_party": True,
    "confirm_defensive_only": True,
    "checks": ["static-scan", "poc-validate"],
    "stop_conditions": "Stop at the first confirmed problem.",
}


def _approved():
    engagement = se.new_engagement(SCOPE, PLAN)
    return se.approve_engagement(
        SCOPE, engagement, True, engagement["plan_hash"])


# ------------------------------------------------------- plan shape

def test_crafted_plan_shapes_refuse_even_with_matching_hash():
    approved = _approved()
    assert se.probe_refusal(
        {**SCOPE, "engagement": approved}, "surface") is None
    crafts = []
    dropped = dict(approved, confirmations={})
    crafts.append(dropped)
    partial = dict(approved, confirmations={
        "confirm_own_or_authorized": True})
    crafts.append(partial)
    stringy = dict(approved, checks="static-scan poc-validate")
    crafts.append(stringy)
    extra = dict(approved, checks=["static-scan", "port-scan"])
    crafts.append(extra)
    no_stop = dict(approved, stop_conditions="")
    crafts.append(no_stop)
    for crafted in crafts:
        crafted["plan_hash"] = se.plan_hash(SCOPE, crafted)
        scope = {**SCOPE, "engagement": crafted}
        assert se.probe_refusal(scope, "surface"), crafted
        assert se.probe_refusal(scope, "validate"), crafted
        with pytest.raises(ValueError):
            se.approve_engagement(
                SCOPE, crafted, True, crafted["plan_hash"])


def test_campaign_scope_cannot_smuggle_an_approved_plan():
    scope = validate_scope({
        "kind": "own-code", "target": "mainfiles/backend",
        "engagement": {"status": "approved"}})
    assert scope == {"kind": "own-code",
                     "target": "mainfiles/backend", "allowlist": []}
    assert se.probe_refusal(scope, "surface")


def test_validate_plan_rejects_wrong_shape_values():
    for bad in ({**PLAN, "checks": [["static-scan"]]},
                {**PLAN, "checks": [True]},
                {**PLAN, "stop_conditions": {"stop": True}},
                {**PLAN, "stop_conditions": None},
                {**PLAN, "notes": ["x"]}):
        with pytest.raises(ValueError):
            se.validate_plan(bad)


def test_replacing_plan_drops_approval_keeps_audit_record():
    approved = _approved()
    approved = se.record_fix_verification(
        approved, se.fix_verification_record(
            before_validated=1, after_validated=0,
            after_unvalidated=0))
    replaced = se.new_engagement(
        SCOPE, {**PLAN, "notes": "changed"}, previous=approved)
    assert replaced["status"] == "planned"  # born off again
    assert replaced["approved_at"] == ""
    assert se.probe_refusal(
        {**SCOPE, "engagement": replaced}, "surface")
    events = [h["event"] for h in replaced["history"]]
    assert events == ["plan-shown", "plan-approved",
                      "fix-verified", "plan-shown"]
    assert len(replaced["fix_verifications"]) == 1


# ------------------------------------------- paired / PAT floors

HUNT_MUTATIONS = [
    ("POST", "/api/hunt-campaigns"),
    ("POST", "/api/hunt-campaigns/hc-1/advance"),
    ("POST", "/api/hunt-campaigns/hc-1/brain"),
    ("POST", "/api/hunt-campaigns/hc-1/findings"),
    ("POST", "/api/hunt-campaigns/hc-1/triage"),
    ("POST", "/api/hunt-campaigns/hc-1/chains"),
    ("POST", "/api/hunt-campaigns/hc-1/dupcheck"),
    ("POST", "/api/hunt-campaigns/hc-1/learn"),
    ("POST", "/api/hunt-campaigns/hc-1/report"),
    ("POST", "/api/hunt-campaigns/hc-1/dry-run-plans"),
    ("POST", "/api/hunt-campaigns/hc-1/dry-run-plans/p1/execute"),
    ("POST", "/api/hunt-campaigns/hc-1/engagement-plan"),
    ("POST", "/api/hunt-campaigns/hc-1/engagement-plan/approve"),
    ("POST", "/api/hunt-campaigns/hc-1/fix-verify"),
    # Canonical spellings must not slip the floors.
    ("POST", "/api/v1/hunt-campaigns/hc-1/findings"),
    ("POST", "/api/./hunt-campaigns/hc-1/advance"),
]


def test_paired_phone_cannot_mutate_security_self_test():
    for method, path in HUNT_MUTATIONS:
        assert paired_device_refusal(method, path), path
    assert paired_device_refusal("POST", "/api/redteam/run")
    assert paired_device_refusal(
        "GET", "/api/security-review/routing-benchmark")
    assert paired_device_refusal("POST", "/api/security-review/scan")
    assert paired_device_refusal(
        "POST", "/api/security-review/poc-run")
    # Canonical spellings of other refusals refuse too.
    assert paired_device_refusal("POST", "/api//devices/pairing/start")
    assert paired_device_refusal(
        "POST", "/api/public/../approvals/a1/always")
    # Reads stay ordinary paired use.
    assert paired_device_refusal("GET", "/api/hunt-campaigns") is None
    assert paired_device_refusal(
        "GET", "/api/hunt-campaigns/hc-1") is None
    assert paired_device_refusal("GET", "/api/redteam/probes") is None


def test_pat_cannot_mutate_security_self_test():
    for method, path in HUNT_MUTATIONS:
        for scopes in (["read"], ["chat"], ["admin-lite"]):
            assert not pat_allows(scopes, method, path), (scopes, path)
    assert not pat_allows(["admin-lite"], "POST", "/api/redteam/run")
    assert not pat_allows(
        ["admin-lite"], "GET", "/api/security-review/routing-benchmark")
    # Reads stay ordinary for a read token.
    assert pat_allows(["read"], "GET", "/api/hunt-campaigns/hc-1")


def test_redteam_and_benchmark_routes_require_owner_session():
    for kind in ("paired_device", "pat", None):
        request = SimpleNamespace(
            state=SimpleNamespace(auth_kind=kind))
        with pytest.raises(HTTPException) as exc:
            asyncio.run(redteam_routes.run_redteam_corpus(
                request, user=SimpleNamespace(id="u1")))
        assert exc.value.status_code == 403
        with pytest.raises(HTTPException) as exc:
            asyncio.run(security_review_routes.get_routing_benchmark(
                request, user=SimpleNamespace(id="u1")))
        assert exc.value.status_code == 403


# ------------------------------------------------ restore quarantine

def test_restore_quarantine_drops_every_approval_spelling(tmp_path):
    db_path = tmp_path / "restored.db"
    conn = sqlite3.connect(str(db_path))
    conn.execute(
        "CREATE TABLE hunt_campaigns (id TEXT, scope_json TEXT)")
    rows = [
        ("approved", {"engagement": {"status": "approved",
                                     "approved_at": "x"}}),
        ("capital", {"engagement": {"status": "Approved",
                                    "approved_at": "x"}}),
        ("missing", {"engagement": {"approved_at": "x"}}),
        ("malformed", {"engagement": "approved"}),
        ("planned", {"engagement": {"status": "planned",
                                    "approved_at": ""}}),
        ("none", {"kind": "own-code"}),
    ]
    for row_id, scope in rows:
        conn.execute("INSERT INTO hunt_campaigns VALUES (?, ?)",
                     (row_id, json.dumps(scope)))
    conn.commit()
    conn.close()

    counts = quarantine_authority_db(db_path)
    assert counts.get("engagement_approvals_dropped") == 4

    conn = sqlite3.connect(str(db_path))
    scopes = {row_id: json.loads(raw) for row_id, raw in conn.execute(
        "SELECT id, scope_json FROM hunt_campaigns")}
    conn.close()
    for row_id in ("approved", "capital", "missing"):
        assert scopes[row_id]["engagement"]["status"] == "planned"
        assert scopes[row_id]["engagement"]["approved_at"] == ""
    assert "engagement" not in scopes["malformed"]
    assert scopes["planned"]["engagement"]["status"] == "planned"
