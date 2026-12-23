"""FIX37-D hunt — speed/performance/memory/security.

6 defect groups fixed:

1. PAT execution/attestation doors still open: multi-persona
   debate run (personas x rounds + synthesis spend, no approval
   gate — the /teams/run twin) and embedding-reembed (records a
   re-embed pass as done, clearing the model-change block without
   re-embedding). Session-only now.
2. Prompt version list shipped every version's whole body
   (100 x 100 KB = 10.0 MB) for a picker no screen even opens.
   Body omitted, size from SQL; single version whole.
3. Data-analysis run list shipped steps (with per-step results)
   + method + full result — the same output three times
   (100 runs = 4.5 MB). Steps keep status only; method/result
   omitted; detail whole.
4. Security findings list shipped evidence + patch_diff +
   validation_notes for every finding of every run on the page
   (100 findings = 2.2 MB). Omitted; report whole.
5. Notebook saved-transform list shipped every prompt whole
   (100 x 20 KB = 2.0 MB) for a name -> id map, and the prompt
   was unbounded on write. Omitted from the list; capped 100,000.
6. Secret scrub leaked service_role/mac/registration *_key,
   multi-segment *_pat, totp/otp/wallet seed labels and dsn,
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

os.environ["TEST_MODE"] = "1"
os.environ["SANGAM_MOCK_PROVIDER"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))
if str(_ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(_ROOT / "tests"))

from test_fix36_perf import _db, _user  # noqa: E402

# ---------------------------------------------------------------- G1 PAT

def test_pat_debate_and_reembed_session_only():
    from backend.account_security import pat_allows

    for path in ("/api/teams/debate/run",
                 "/api/memory/embedding-reembed"):
        for scopes in (["admin-lite"], ["chat"], ["read"], ["notify"]):
            assert not pat_allows(scopes, "POST", path), (scopes, path)
    # Estimate/stop, consistency read, ordinary writes unchanged.
    assert pat_allows(["admin-lite"], "POST", "/api/teams/debate/estimate")
    assert pat_allows(["admin-lite"], "POST",
                      "/api/teams/debate/jobs/j1/stop")
    assert pat_allows(["read"], "GET", "/api/memory/embedding-consistency")
    assert pat_allows(["admin-lite"], "POST", "/api/chats/c1/messages")


# ------------------------------------------------------------- G2-G5 lists

def test_light_lists():
    from backend.api_routes.data_analysis_routes import (
        get_run as da_get_run,
    )
    from backend.api_routes.data_analysis_routes import (
        list_runs as da_list_runs,
    )
    from backend.api_routes.notebooks_routes import (
        SavedTransformIn,
        list_saved_transforms,
    )
    from backend.api_routes.prompt_ide_routes import (
        get_prompt_version,
        list_prompt_versions,
    )
    from backend.api_routes.security_routes import (
        build_report,
        list_findings,
    )
    from backend.models import (
        DataAnalysisRun,
        Notebook,
        NotebookSavedTransform,
        PromptVersion,
        SavedPrompt,
    )
    from backend.security_models import SecurityFinding, SecurityRun

    maker = _db()

    async def run():
        async with maker() as db:
            user = _user(db)
            db.add(SavedPrompt(id="p1", user_id="u1", title="T",
                               body="b" * 5000, category="g", tags="[]"))
            db.add(PromptVersion(prompt_id="p1", user_id="u1", version=1,
                                 title="T", body="b" * 5000,
                                 category="g", tags='["x"]'))
            steps = {"load": {"status": "done",
                              "result": {"x": "r" * 5000}},
                     "report": {"status": "running"}}
            db.add(DataAnalysisRun(
                id="da1", user_id="u1", dataset_id="d1", status="done",
                spec_json="{}", steps_json=json.dumps(steps),
                method_json=json.dumps({"m": "m" * 5000}),
                result_json=json.dumps({"report": "r" * 5000}),
                result_sha256="abc"))
            db.add(DataAnalysisRun(
                id="da2", user_id="u1", dataset_id="d1", status="failed",
                spec_json="{}", steps_json="{broken",
                method_json=None, result_json=None, error="boom"))
            db.add(SecurityRun(id="sr1", user_id="u1", target="t",
                               status="done"))
            db.add(SecurityFinding(
                id="f1", run_id="sr1", user_id="u1", title="F",
                severity="high", status="validated",
                validation_verdict="PASS",
                validation_notes="n" * 5000, evidence="e" * 5000,
                patch_diff="d" * 5000))
            db.add(Notebook(id="nb1", user_id="u1", name="N",
                            description=""))
            db.add(NotebookSavedTransform(
                id="t1", notebook_id="nb1", user_id="u1", name="Sum",
                prompt="p" * 5000, apply_default=True))
            await db.commit()
        async with maker() as db:
            versions = (await list_prompt_versions(
                "p1", db=db, current_user=user))["versions"]
            assert versions[0]["version"] == 1
            assert versions[0]["size"] == 5000
            assert versions[0]["tags"] == ["x"]
            assert "body" not in versions[0]
            assert "b" * 100 not in json.dumps(versions)
            detail = await get_prompt_version(
                "p1", 1, db=db, current_user=user)
            assert detail["body"] == "b" * 5000

            runs = (await da_list_runs(db=db, user=user))["runs"]
            by_id = {r["id"]: r for r in runs}
            assert by_id["da1"]["steps"] == {
                "load": {"status": "done"},
                "report": {"status": "running"}}
            assert by_id["da1"]["result_sha256"] == "abc"
            for heavy in ("method", "result"):
                assert heavy not in by_id["da1"]
            assert "r" * 100 not in json.dumps(runs)
            assert "m" * 100 not in json.dumps(runs)
            # Corrupt steps degrade to {} as before.
            assert by_id["da2"]["steps"] == {}
            assert by_id["da2"]["error"] == "boom"
            body = await da_get_run("da1", db=db, user=user)
            assert body["result"] == {"report": "r" * 5000}
            assert body["method"] == {"m": "m" * 5000}

            findings = (await list_findings(
                "sr1", db=db, user=user))["findings"]
            assert findings[0]["title"] == "F"
            assert findings[0]["validation_verdict"] == "PASS"
            for heavy in ("evidence", "patch_diff", "validation_notes"):
                assert heavy not in findings[0]
            assert "e" * 100 not in json.dumps(findings)
            report = await build_report("sr1", db=db, user=user)
            assert report["findings"][0]["evidence"] == "e" * 5000
            assert report["findings"][0]["patch_diff"] == "d" * 5000

            transforms = (await list_saved_transforms(
                "nb1", db=db, user=user))["saved_transforms"]
            assert transforms[0]["name"] == "Sum"
            assert transforms[0]["apply_default"] is True
            assert "prompt" not in transforms[0]
            assert "p" * 100 not in json.dumps(transforms)

    asyncio.run(run())

    # Transform prompt capped on write like a saved-prompt body.
    with pytest.raises(ValidationError):
        SavedTransformIn(name="x", prompt="p" * 100_001)
    assert SavedTransformIn(name="x", prompt="p" * 100_000)


# ---------------------------------------------------------------- G6 scrub

@pytest.mark.parametrize("value", [
    "supabase_service_role_key=abc12345",
    "service_role_key=abc12345",
    "azure_devops_pat=abc12345",
    "totp_seed=abc12345",
    "otp_seed=abc12345",
    "wallet_seed=abc12345",
    "metamask_seed=abc12345",
    "dsn=postgres://u:p@host/db",
    "dsn_url=postgres://u:p@host/db",
    "mac_key=abc12345",
    "registration_key=abc12345",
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
    # P51B101-G: mac_address left this list — FIX41 made it a
    # scrubbed device label (pinned in test_fix41_backend).
])
def test_scrub_ordinary_bookkeeping_survives(value):
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets

    assert redact_secrets(value) == value
    assert redact_error_message(value) == value
