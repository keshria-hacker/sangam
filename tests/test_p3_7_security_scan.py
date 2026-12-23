"""Phase 3 P3-7: defensive code scanner + security-review endpoints
(reference #77, defensive framing).

Each rule fires on planted bad code and stays silent on the clean
counterpart; findings carry the evidence-chain shape
{severity, rule, file, line, evidence, recommendation}; a scan report
never leaks the secret it found (evidence is redacted).
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.security_scan import scan_code  # noqa: E402


def _rules(result, rule=None):
    findings = result["findings"]
    if rule is not None:
        findings = [f for f in findings if f["rule"] == rule]
    return findings


def _has(result, rule):
    return bool(_rules(result, rule))


# ---------------------------------------------------------- secrets

SECRET_CODE = ('api_key = "' + 'sk-' + 'a' * 20 + '"\n')
AWS_CODE = 'key = "AKIA123456' + '7890ABCDEF"\n'
GITHUB_CODE = ('token = "' + 'ghp_' + 'b' * 20 + '"\n')
PRIVATE_KEY_CODE = "key = '-----BEGIN " "RSA PRIVATE KEY-----'\n"
BEARER_CODE = 'h = "Bearer abcdefghij1234567890"\n'
EMAIL_CODE = 'contact = "dev@example.com"\n'


def test_secret_api_key_assignment_fires_and_is_redacted():
    result = scan_code(SECRET_CODE, language="python")
    hits = _rules(result, "secret-api_key_assignment")
    assert hits, result["findings"]
    assert hits[0]["severity"] == "high"
    assert hits[0]["line"] == 1
    assert ('sk-' + 'a' * 20) not in hits[0]["evidence"]
    assert "[REDACTED]" in hits[0]["evidence"]
    assert ('sk-' + 'a' * 20) not in str(result)


def test_secret_provider_keys_fire():
    assert _has(scan_code(AWS_CODE), "secret-aws_key")
    assert _has(scan_code(GITHUB_CODE), "secret-github_token")
    assert _has(scan_code(PRIVATE_KEY_CODE), "secret-private_key")
    assert _has(scan_code(BEARER_CODE), "secret-bearer_token")


def test_secret_email_is_low_not_high():
    result = scan_code(EMAIL_CODE, language="python")
    hits = _rules(result, "secret-email")
    assert hits and hits[0]["severity"] == "low"


def test_clean_assignment_stays_silent():
    assert scan_code('api_key = os.environ["API_KEY"]\n')["summary"]["total"] == 0
    assert scan_code('key = "short"\n')["summary"]["total"] == 0


# ---------------------------------------------------------- injection

def test_eval_and_exec_fire_python():
    assert _has(scan_code("result = eval(user_input)\n"), "injection-eval")
    assert _has(scan_code("exec(code)\n"), "injection-eval")
    # A comment mentioning eval is not a sink.
    assert not _has(scan_code("# eval is dangerous\n"), "injection-eval")


def test_sql_fstring_concat_and_format_fire():
    assert _has(scan_code(
        'cursor.execute(f"SELECT * FROM users WHERE id = {uid}")\n'),
        "injection-sql")
    assert _has(scan_code(
        'cursor.execute("SELECT * FROM t WHERE id = " + uid)\n'),
        "injection-sql")
    assert _has(scan_code(
        'q = "SELECT * FROM t WHERE id = %s" % uid\n'), "injection-sql")
    assert _has(scan_code(
        'q = "SELECT * FROM t WHERE id = {}".format(uid)\n'), "injection-sql")


def test_sql_parameterized_query_stays_silent():
    clean = 'cursor.execute("SELECT * FROM users WHERE id = %s", (uid,))\n'
    assert scan_code(clean)["summary"]["total"] == 0
    literal_concat = 'q = "SELECT * FROM t" + " WHERE active"\n'
    assert scan_code(literal_concat)["summary"]["total"] == 0


def test_shell_true_fires():
    assert _has(scan_code(
        'subprocess.run(cmd, shell=True)\n'), "injection-shell")


def test_template_injection_fires_python():
    assert _has(scan_code(
        'render_template_string(f"<h1>{name}</h1>")\n'), "injection-template")


# ---------------------------------------------------------- deserialization

def test_pickle_and_marshal_fire():
    assert _has(scan_code("data = pickle.loads(blob)\n"),
                "unsafe-deserialization")
    assert _has(scan_code("data = pickle.load(fh)\n"),
                "unsafe-deserialization")
    assert _has(scan_code("data = marshal.loads(blob)\n"),
                "unsafe-deserialization")


def test_yaml_load_without_safeloader_fires_but_safe_load_does_not():
    assert _has(scan_code("data = yaml.load(text)\n"),
                "unsafe-deserialization")
    assert not _has(scan_code(
        "data = yaml.load(text, Loader=yaml.SafeLoader)\n"),
        "unsafe-deserialization")
    assert not _has(scan_code("data = yaml.safe_load(text)\n"),
                    "unsafe-deserialization")


# ---------------------------------------------------------- path traversal

def test_path_traversal_tainted_input_fires_high():
    code = 'user_path = input("path: ")\nf = open(user_path)\n'
    result = scan_code(code, language="python")
    hits = _rules(result, "path-traversal")
    assert hits and hits[0]["severity"] == "high" and hits[0]["line"] == 2


def test_path_traversal_request_param_fires():
    code = 'name = request.args["file"]\nwith open(name) as fh:\n    pass\n'
    assert _has(scan_code(code), "path-traversal")


def test_path_traversal_literal_and_safe_path_stay_silent():
    assert scan_code('open("data/config.json")\n')["summary"]["total"] == 0
    assert scan_code(
        'from pathlib import Path\np = Path("data") / "file.txt"\n'
    )["summary"]["total"] == 0


# ---------------------------------------------------------- JavaScript

JS_BAD = (
    '\nconst token = "' + 'ghp_' + 'b' * 20 + '";\n'
    'const out = eval(userCode);\n'
    'const fn = new Function("return " + userCode);\n'
    'document.getElementById("x").innerHTML = "<b>" + name + "</b>";\n'
    'const p = req.query.file;\n'
    'fs.readFile(p, (e, d) => {});\n'
)

JS_CLEAN = """
const data = JSON.parse(text);
const el = document.createElement("div");
el.textContent = name;
const re = /\\d+/;
re.exec("123");
"""


def test_javascript_rules_fire():
    result = scan_code(JS_BAD, language="javascript")
    assert _has(result, "secret-github_token")
    assert _has(result, "injection-eval")
    assert _has(result, "injection-template")
    assert _has(result, "path-traversal")


def test_javascript_clean_stays_silent():
    # JSON.parse / textContent / RegExp.exec are safe counterparts.
    assert scan_code(JS_CLEAN, language="javascript")["summary"]["total"] == 0


def test_javascript_shell_true_fires():
    assert _has(scan_code(
        'spawn("ls", [], { shell: true })\n', language="javascript"),
        "injection-shell")
    assert _has(scan_code(
        'child_process.exec("ls " + userInput)\n', language="javascript"),
        "injection-shell")


# ---------------------------------------------------------- shape / ordering

def test_findings_shape_and_severity_ordering():
    code = ('contact = "dev@example.com"\n'
            "result = eval(user_input)\n"
            'subprocess.run(cmd, shell=True)\n')
    result = scan_code(code, language="python")
    assert result["summary"]["total"] == len(result["findings"])
    assert result["summary"]["by_severity"] == {
        "high": 2, "medium": 0, "low": 1}
    severities = [f["severity"] for f in result["findings"]]
    assert severities == sorted(
        severities, key={"high": 0, "medium": 1, "low": 2}.get)
    for finding in result["findings"]:
        assert set(finding) == {
            "severity", "rule", "file", "line", "evidence", "recommendation"}
        assert finding["file"] == "<pasted code>"
        assert finding["recommendation"]


def test_filename_and_language_detection():
    py = scan_code("x = eval(y)\n", filename="app.py")
    assert py["language"] == "python"
    assert py["findings"][0]["file"] == "app.py"
    js = scan_code("const out = eval(userCode);\n")
    assert js["language"] == "javascript"
    assert scan_code("const out = eval(userCode);\n",
                     language="python")["language"] == "python"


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
    creds = {"username": "p37_user", "password": "StrongPass123!"}
    r = client.post("/api/auth/register", json=creds)
    data = r.json() if r.status_code == 201 else client.post(
        "/api/auth/login", json=creds).json()
    return {"Authorization": f"Bearer {data['access_token']}",
            "X-CSRF-Token": data["csrf_token"]}


def test_scan_endpoint_finds_secret_and_eval(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    code = ('api_key = "' + 'sk-' + 'a' * 20 + '"\n'
            "result = eval(user_input)\n")
    r = client.post("/api/security-review/scan",
                    json={"code": code, "language": "python"}, headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["language"] == "python"
    rules = {f["rule"] for f in body["findings"]}
    assert "secret-api_key_assignment" in rules
    assert "injection-eval" in rules
    assert body["summary"]["total"] == len(body["findings"])
    assert ('sk-' + 'a' * 20) not in r.text


def test_scan_endpoint_clean_code_and_validation(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.post("/api/security-review/scan",
                    json={"code": "import json\nx = json.load(open('a.json'))\n"},
                    headers=headers)
    assert r.status_code == 200
    assert r.json()["summary"]["total"] == 0
    assert client.post("/api/security-review/scan", json={"code": ""},
                       headers=headers).status_code == 422
    assert client.post("/api/security-review/scan",
                       json={"code": "x=1", "language": "ruby"},
                       headers=headers).status_code == 422


def test_scan_endpoint_requires_auth(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    r = client.post("/api/security-review/scan", json={"code": "x = 1"})
    assert r.status_code == 401


def test_routing_benchmark_endpoint(tmp_path, monkeypatch):
    client = _api_client(tmp_path, monkeypatch)
    headers = _auth(client)
    r = client.get("/api/security-review/routing-benchmark", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["total"] >= 30
    assert body["passed"] == body["total"]
    assert body["failed"] == 0
    assert body["failures"] == []
    # A fresh client carries no session cookie (TestClient persists
    # cookies on the authed client above, so it cannot prove the
    # endpoint rejects anonymous calls).
    anon = _api_client(tmp_path, monkeypatch)
    assert anon.get("/api/security-review/routing-benchmark").status_code == 401
