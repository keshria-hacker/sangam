"""RZ-G: final judge fixes.

Blocker 1: a secret-file write's content rode in the step
``content`` text (``write_file({json args})``), so the stored
record and replay handed it back even though ``tool_args`` was
redacted. Capital ``Arguments`` wrappers also hid the target.
The frontend secret-name list was narrower than the backend's.

Blocker 2: the folder UI claimed deleting/publishing/sending
"still ask every time" — false for unrecognised program forms
under automatic + allow_always. Common forms now hit the floor,
and the words say honestly what is recognised and what a
program under "Always" can still do.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

os.environ["TEST_MODE"] = "1"
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

SECRET = "TOPSECRETVALUE=42"


# ---------------------------------------------------------------- 1
def test_secret_write_content_field_never_stored_or_replayed():
    from backend.run_history import (
        append_step, scrub_replay_value, step_to_dict)

    args = {"path": ".env", "content": SECRET + "\n"}
    embedded = f"write_file({json.dumps(args)[:200]})"

    # Live SSE dict (step_to_dict): content and tool_args clean.
    data = step_to_dict(SimpleNamespace(
        kind="tool_call", content=embedded, tool_name="write_file",
        tool_args=dict(args), approval_id="", stage="",
        stage_status="", file_change=None))
    assert SECRET not in json.dumps(data)
    assert ".env" in data["content"]  # target still named

    # Approval step keeps its prefix; content still clean.
    data = step_to_dict(SimpleNamespace(
        kind="approval_needed",
        content=f"Approval needed: {embedded}",
        tool_name="write_file", tool_args=dict(args),
        approval_id="a1", stage="", stage_status="",
        file_change=None))
    assert SECRET not in json.dumps(data)
    assert data["content"].startswith("Approval needed: write_file(")

    # Stored record (append_step).
    steps = []
    append_step(steps, {"kind": "tool_call", "content": embedded,
                        "tool": "write_file", "tool_args": dict(args)})
    assert SECRET not in json.dumps(steps)

    # Legacy stored step replayed (scrub_replay_value), with and
    # without tool_args still present.
    legacy = {"kind": "tool_call", "content": embedded,
              "tool": "write_file", "tool_args": dict(args)}
    assert SECRET not in json.dumps(scrub_replay_value(legacy))
    legacy_no_args = {"kind": "approval_needed",
                      "content": f"Approval needed: {embedded}",
                      "tool": "write_file"}
    assert SECRET not in json.dumps(
        scrub_replay_value(legacy_no_args))

    # Capital Arguments wrapper hides neither target nor content.
    wrapped = {"Arguments": {"path": "config/secrets.yaml",
                             "content": SECRET}}
    steps = []
    append_step(steps, {
        "kind": "tool_call",
        "content": f"write_file({json.dumps(wrapped)[:200]})",
        "tool": "write_file", "tool_args": wrapped})
    assert SECRET not in json.dumps(steps)
    legacy = {"kind": "tool_call", "tool": "write_file",
              "content": f"write_file({json.dumps(wrapped)[:200]})",
              "tool_args": wrapped}
    assert SECRET not in json.dumps(scrub_replay_value(legacy))

    # Ordinary write content is still recorded and shown.
    steps = []
    append_step(steps, {
        "kind": "tool_call",
        "content": 'write_file({"path": "note.txt", '
                   '"content": "hello"})',
        "tool": "write_file",
        "tool_args": {"path": "note.txt", "content": "hello"}})
    assert "hello" in steps[0]["content"]
    assert steps[0]["tool_args"]["content"] == "hello"


def test_frontend_secret_names_match_backend_and_words_honest():
    script = """
globalThis.document = { addEventListener() {}, cookie: '',
  activeElement: null, querySelector: () => null };
globalThis.window = globalThis;
globalThis.localStorage = { getItem: () => null, setItem() {} };
globalThis.location = { hostname: '127.0.0.1', port: '8001',
  href: 'http://127.0.0.1:8001/' };
const diff = await import(process.argv[1]);
const grants = await import(process.argv[2]);
const out = { previews: {} };
for (const path of ['secrets.yaml', 'config/auth.json',
    'terraform.tfstate', 'service-account.json',
    '.docker/config.json', '.git/hooks/pre-commit',
    '.git/config', 'note.txt']) {
  out.previews[path] = diff.fileChangePreviewHtml({
    tool: 'write_file',
    tool_args: { path, content: 'TOPSECRETVALUE=42\\n' } });
}
out.words = grants.FOLDER_SAFETY_WORDS.join(' ');
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(
        ["node", "--input-type=module", "-e", script,
         (_ROOT / "mainfiles/frontend/js/shared"
          / "file_diff_preview.js").as_uri(),
         (_ROOT / "mainfiles/frontend/js/features/settings"
          / "folder_grants.js").as_uri()],
        check=False, capture_output=True, text=True,
        timeout=60, cwd=_ROOT)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    for path, html in out["previews"].items():
        if path == "note.txt":
            assert "TOPSECRETVALUE" in html  # ordinary still shown
        else:
            assert "TOPSECRETVALUE" not in html, path
            assert "secret file" in html, path
    words = out["words"]
    # No absolute claim; recognised commands vs programs, plainly.
    assert "deleting, publishing and sending still ask" not in words
    assert "recognis" in words.lower()
    assert "program" in words.lower()
    assert "can itself delete" in words
    assert "approval settings are the only control" in words


# ---------------------------------------------------------------- 2
def test_common_delete_publish_send_forms_hit_floor():
    from backend.api_routes.ambient_routes import _can_always
    from backend.effect_kernel import classify_tool_effect
    from backend.permission_policy import DEFAULT_POLICY

    floored = [
        # Interpreter one-liners deleting.
        ("python3 -c \"import os; os.remove('x.txt')\"", "delete"),
        ("python -c \"import shutil; shutil.rmtree('build')\"",
         "delete"),
        ("node -e \"require('fs').unlinkSync('x.txt')\"", "delete"),
        # Publish forms.
        ("npm publish", "publish"),
        ("pnpm publish --access public", "publish"),
        ("yarn npm publish", "publish"),
        ("docker push registry.example/app:latest", "publish"),
        ("gh release create v1.0.0", "publish"),
        ("gh release upload v1.0.0 app.zip", "publish"),
        ("cargo publish", "publish"),
        ("twine upload dist/*", "publish"),
        ("gem push app-1.0.gem", "publish"),
        # Send forms.
        ("python3 -c \"import requests; "
         "requests.post('https://example.invalid', data={})\"",
         "send"),
        ("echo hello | nc example.invalid 1234", "send"),
        ("nc example.invalid 1234 < data.txt", "send"),
        ("socat - TCP:example.invalid:1234 < data.txt", "send"),
    ]
    for cmd, kind in floored:
        assert classify_tool_effect(
            "run_bash", {"command": cmd}) == kind, cmd
        assert _can_always("run_bash", {"command": cmd}) is False, cmd
        decision = DEFAULT_POLICY.evaluate(
            "run_bash", {"command": cmd},
            approval_policy="automatic",
            stored_choice="allow_always")
        assert decision.decision == "ask", (cmd, decision)

    # Capital Arguments wrapper is judged like the lowercase one.
    assert classify_tool_effect(
        "run_bash",
        {"Arguments": {"command": "rm -rf build"}}) == "delete"

    # execute_code: recognised delete/send code asks; plain code
    # stays under its own approval setting (words say so).
    assert classify_tool_effect(
        "execute_code",
        {"code": "import os\nos.remove('x.txt')"}) == "delete"
    assert classify_tool_effect(
        "execute_code",
        {"code": "import requests\n"
                 "requests.post('https://example.invalid')"}) == "send"
    assert classify_tool_effect(
        "execute_code", {"code": "print(1 + 1)"}) is None

    # Ordinary commands stay off the floor.
    for cmd in ("ls -la", "npm test", "docker ps", "docker build .",
                "gh release list", "gh release view v1.0.0",
                "python3 -c \"print(1)\"", "python3 script.py",
                "git status", "echo hello"):
        assert classify_tool_effect(
            "run_bash", {"command": cmd}) is None, cmd
