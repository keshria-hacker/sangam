"""Phase 3 P3-14: PoC-validated security review (reference #61).

Non-vacuity throughout:
* a planted SQL injection VALIDATES (PoC demonstrates it) and carries
  CVSS 9.8 + OWASP A03 + a fix patch;
* a planted hardcoded secret does NOT validate (a PoC would need to
  use the secret) and stays listed as unvalidated with its reason;
* a planted JS innerHTML candidate does NOT validate (no JS runtime
  in the PoC sandbox);
* a PoC that prints no marker / exits non-zero is NOT validation;
* the user's own code is never executed — a planted side effect
  (writing a file) must not happen;
* safe parameterized SQL produces no candidate at all;
* the CI gate script fails on a planted-vuln file and passes on a
  clean file.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.security_poc import (  # noqa: E402
    MAX_POCS_PER_RUN,
    _run_poc_script,
    classify_finding,
    fix_patch_for,
    get_taxonomy,
    run_poc_review,
    validate_finding,
)

SQLI_CODE = (
    "def get_user(name):\n"
    "    q = f\"SELECT * FROM users WHERE name = '{name}'\"\n"
    "    return cursor.execute(q).fetchall()\n"
)
EVAL_CODE = "result = eval(user_input)\n"
SECRET_CODE = 'api_key = "AKIAIOSFOD' + 'NN7EXAMPLE"\n'
JS_XSS_CODE = "el.innerHTML = `Hello ${name}`;\n"
CLEAN_SQL_CODE = (
    "def get_user(name):\n"
    "    return cursor.execute(\n"
    "        \"SELECT * FROM users WHERE name = ?\", (name,)).fetchall()\n"
)


def _validated(result, rule=None):
    findings = result["validated"]
    if rule is not None:
        findings = [f for f in findings if f["rule"] == rule]
    return findings


def _unvalidated(result, rule=None):
    findings = result["unvalidated"]
    if rule is not None:
        findings = [f for f in findings if f["rule"] == rule]
    return findings


# ---------------------------------------------------------- PoC validation

def test_planted_sql_injection_validates_with_cvss_owasp_patch():
    result = run_poc_review(SQLI_CODE, language="python")
    hits = _validated(result, "injection-sql")
    assert hits, result
    hit = hits[0]
    assert hit["status"] == "validated"
    assert hit["cvss"]["score"] == 9.8
    assert hit["cvss"]["severity"] == "critical"
    assert hit["owasp"] == {"id": "A03:2021", "title": "Injection"}
    assert hit["poc"]["template"] == "sql"
    assert hit["poc"]["returncode"] == 0
    assert "POC_VALIDATED" in hit["poc"]["output"]
    assert "rows returned: 2 of 2" in hit["poc"]["output"]
    assert "cursor.execute" in hit["fix_patch"]
    assert "?" in hit["fix_patch"]
    assert "Pattern-level demonstration" in hit["validation_scope"]
    assert result["summary"]["validated"] >= 1
    assert result["summary"]["max_cvss"] == 9.8
    assert [s["name"] for s in result["stages"]] == [
        "recon", "exploit", "validate", "report"]


def test_planted_eval_pickle_yaml_shell_traversal_validate():
    cases = [
        ("result = eval(user_input)\n", "injection-eval", "eval"),
        ("exec(user_code)\n", "injection-eval", "exec"),
        ("import pickle\nobj = pickle.loads(data)\n",
         "unsafe-deserialization", "pickle"),
        ("import yaml\nobj = yaml.load(data)\n",
         "unsafe-deserialization", "yaml"),
        ("import subprocess\nsubprocess.run(cmd, shell=True)\n",
         "injection-shell", "shell"),
        ("user_path = input('path: ')\nf = open(user_path)\n",
         "path-traversal", "traversal"),
        ("from flask import render_template_string\n"
         "render_template_string(f'Hello {name}')\n",
         "injection-template", "ssti"),
    ]
    for code, rule, template in cases:
        result = run_poc_review(code, language="python")
        hits = _validated(result, rule)
        assert hits, (rule, result)
        assert hits[0]["poc"]["template"] == template, rule
        assert "POC_VALIDATED" in hits[0]["poc"]["output"], rule


def test_planted_secret_stays_unvalidated_with_reason():
    result = run_poc_review(SECRET_CODE, language="python")
    assert not result["validated"], result
    hits = _unvalidated(result, "secret-api_key_assignment")
    assert hits, result
    hit = hits[0]
    assert hit["status"] == "unvalidated"
    assert hit["poc"] is None
    assert "secret" in hit["unvalidated_reason"]
    assert hit["cvss"]["score"] == 7.5
    assert hit["owasp"]["id"] == "A02:2021"
    # The secret itself never appears in any PoC output.
    assert "AKIAIOSFOD" + "NN7EXAMPLE" not in str(result["unvalidated"])


def test_planted_false_positive_js_xss_does_not_validate():
    result = run_poc_review(JS_XSS_CODE, language="javascript")
    assert not result["validated"], result
    hits = _unvalidated(result, "injection-template")
    assert hits, result
    assert "JavaScript runtime" in hits[0]["unvalidated_reason"]


def test_marshal_candidate_does_not_validate():
    result = run_poc_review("import marshal\nobj = marshal.loads(data)\n",
                            language="python")
    assert not result["validated"], result
    hits = _unvalidated(result, "unsafe-deserialization")
    assert hits, result
    assert "No safe PoC" in hits[0]["unvalidated_reason"]


def test_poc_without_marker_or_bad_exit_is_not_validation():
    silent = _run_poc_script("print('nothing here')")
    assert silent["validated"] is False
    assert silent["returncode"] == 0
    lying = _run_poc_script("import sys; print('POC_VALIDATED'); "
                            "sys.exit(1)")
    assert lying["validated"] is False
    assert lying["returncode"] == 1
    crashing = _run_poc_script("raise RuntimeError('boom')")
    assert crashing["validated"] is False
    assert crashing["returncode"] != 0


def test_parameterized_sql_produces_no_candidate():
    result = run_poc_review(CLEAN_SQL_CODE, language="python")
    assert result["summary"]["candidates"] == 0
    assert result["validated"] == [] and result["unvalidated"] == []
    assert result["summary"]["max_cvss"] == 0.0


def test_user_code_is_never_executed(tmp_path):
    marker = tmp_path / "p314_never_written.txt"
    code = (
        "result = eval(user_input)\n"
        f"open({str(marker)!r}, 'w').write('pwned')\n"
    )
    result = run_poc_review(code, language="python")
    assert _validated(result, "injection-eval")
    assert not marker.exists(), (
        "the scanned code was executed — the PoC sandbox ran user code")


def test_poc_budget_exhaustion_is_reported_not_silent():
    code = "".join(f"r{i} = eval(x{i})\n" for i in range(MAX_POCS_PER_RUN + 2))
    result = run_poc_review(code, language="python")
    assert result["summary"]["candidates"] == MAX_POCS_PER_RUN + 2
    assert result["summary"]["validated"] == MAX_POCS_PER_RUN
    budget = [f for f in result["unvalidated"]
              if "budget exhausted" in (f["unvalidated_reason"] or "")]
    assert len(budget) == 2


# ---------------------------------------------------------- classification

def test_classify_finding_table_and_unknown_rule():
    assert classify_finding(
        {"rule": "path-traversal", "severity": "high"})["score"] == 7.5
    assert classify_finding(
        {"rule": "path-traversal", "severity": "high"})["owasp"]["id"] == "A01:2021"
    unknown = classify_finding({"rule": "nope", "severity": "high"})
    assert unknown["score"] == 0.0
    assert unknown["owasp"]["id"] == "unclassified"
    assert "parameter placeholders" in fix_patch_for(
        {"rule": "injection-sql"})


def test_taxonomy_marks_automated_vs_checklist_only():
    taxonomy = get_taxonomy()
    by_id = {c["id"]: c for c in taxonomy["categories"]}
    assert by_id["A03:2021"]["automated"] is True
    assert by_id["A08:2021"]["automated"] is True
    assert by_id["A04:2021"]["automated"] is False  # business logic
    assert by_id["A07:2021"]["automated"] is False  # JWT / sessions
    assert by_id["A10:2021"]["automated"] is False  # SSRF
    assert len(taxonomy["categories"]) == 9


def test_validate_finding_does_not_mutate_input():
    finding = {"severity": "high", "rule": "injection-sql", "file": "a.py",
               "line": 1, "evidence": "execute(f\"SELECT ...\")",
               "recommendation": "use placeholders"}
    enriched = validate_finding(finding)
    assert "status" not in finding
    assert enriched["status"] == "validated"
    assert enriched["file"] == "a.py"


# ---------------------------------------------------------- API endpoints

def _api_client(tmp_path, monkeypatch):
    from backend.config import settings
    from backend.database import Base, get_engine, reset_engine_for_testing
    from backend.main import create_app
    from fastapi.testclient import TestClient

    monkeypatch.setattr(settings, "DATABASE_URL",
                        f"sqlite+aiosqlite:///{tmp_path}/api.db")
    reset_engine_for_testing()

    async def _create_all():
        engine = get_engine()
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_create_all())
    return TestClient(create_app())


def _auth(client):
    creds = {"username": "p314_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_poc_run_endpoint_validates_and_lists_unvalidated(tmp_path,
                                                         monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    code = SQLI_CODE + SECRET_CODE + EVAL_CODE
    r = client.post("/api/security-review/poc-run",
                    json={"code": code, "language": "python"},
                    headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    rules = {f["rule"] for f in body["validated"]}
    assert "injection-sql" in rules
    assert "injection-eval" in rules
    # The AKIA example key matches three secret shapes on the same line
    # (api-key assignment, AWS key, later labelled-secret shape);
    # all stay unvalidated.
    assert {f["rule"] for f in body["unvalidated"]} == {
        "secret-api_key_assignment", "secret-aws_key",
        "secret-labelled_secret"}
    assert "AKIAIOSFOD" + "NN7EXAMPLE" not in r.text
    assert body["summary"]["validated"] == 2
    assert body["summary"]["candidates"] == 5


def test_poc_run_endpoint_validation_and_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    assert client.post("/api/security-review/poc-run",
                       json={"code": ""}, headers=headers).status_code == 422
    assert client.post("/api/security-review/poc-run",
                       json={"code": "x=1", "language": "ruby"},
                       headers=headers).status_code == 422
    # Unauthenticated on a FRESH client (no CSRF cookie from the login
    # above, which would turn this into a 403): 401.
    fresh = _api_client(tmp_path, monkeypatch)
    assert fresh.post("/api/security-review/poc-run",
                      json={"code": "x = 1"}).status_code == 401
    assert fresh.get("/api/security-review/taxonomy").status_code == 401


def test_taxonomy_endpoint(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.get("/api/security-review/taxonomy", headers=headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["categories"]) == 9


def test_security_review_team_template_endpoint(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.get("/api/team-templates/security-review", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [m["slug"] for m in body["members"]] == [
        "security-reviewer", "threat-modeller", "secrets-auditor",
        "test-engineer", "code-reviewer"]
    r = client.get("/api/team-templates", headers=headers)
    # P3-67 (2026-12-10): +1 template — hunt-campaign — pin moves 5 -> 6.
    assert len(r.json()) == 6


# ---------------------------------------------------------- CI gate script

def test_gate_script_fails_on_planted_vuln_passes_on_clean(tmp_path):
    gate = _ROOT / "scripts" / "security_poc_gate.py"
    vuln = tmp_path / "vuln.py"
    vuln.write_text(SQLI_CODE, encoding="utf-8")
    clean = tmp_path / "clean.py"
    clean.write_text(CLEAN_SQL_CODE, encoding="utf-8")
    out = tmp_path / "report.json"
    bad = subprocess.run(
        [sys.executable, str(gate), "--out", str(out), str(vuln)],
        capture_output=True, text=True, timeout=120, check=False)
    assert bad.returncode == 1, bad.stdout + bad.stderr
    report = out.read_text(encoding="utf-8")
    assert "injection-sql" in report
    good = subprocess.run(
        [sys.executable, str(gate), str(clean)],
        capture_output=True, text=True, timeout=120, check=False)
    assert good.returncode == 0, good.stdout + good.stderr
    assert "PASS" in good.stdout
    empty = subprocess.run(
        [sys.executable, str(gate)],
        capture_output=True, text=True, timeout=120, check=False)
    assert empty.returncode == 0
