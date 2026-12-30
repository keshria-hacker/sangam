"""P1 security theme: secret + PII redaction (SG-0543/SG-0582/SG-0365/SG-0148/SG-0110).

Fake credentials only — every "secret" below is synthetic and unusable.
Non-vacuous: the pattern tests fail if a pattern is removed from either
redaction module, and the log-filter tests fail if the filter is not
installed on the logger under test.
"""
from __future__ import annotations

import io
import logging
import os
from pathlib import Path

os.environ["TEST_MODE"] = "1"

import sys

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.contracts import redact_error_message  # noqa: E402
from backend.log_redaction import RedactingFilter, install_redacting_filter  # noqa: E402
from backend.response_events import redact_pii, redact_secrets  # noqa: E402

FAKE_SECRETS = {
    "openai": "sk-" + "x" * 32,
    "anthropic": "sk-ant-" + "y" * 32,
    "google": "AIza" + "z" * 35,
    "nvidia": "nvapi-" + "a" * 24,
    "together": "tgp_v1_" + "b" * 24,
    "groq": "gsk_" + "c" * 24,
    "openrouter": "sk-or-v1-" + "d" * 24,
    "bearer": "Bearer " + "e" * 32,
    "github": "ghp_" + "A" * 36,
    "github_fine": "github_pat_" + "B" * 40,
    "aws": "AKIA" + "C" * 16,
    "slack": "xoxb-1234" + "56789012-" + "D" * 12,
    "huggingface": "hf_" + "E" * 34,
    "gitlab": "glpat-" + "F" * 20,
    "api_key_assign": "api_key=abcdefghijklmnop",
    "password_assign": "password: hunter2hunter2",
    "private_key": "-----BEGIN " "RSA PRIVATE KEY-----",
    "jwt": "eyJ" + "a" * 20 + ".eyJ" + "b" * 20 + "." + "c" * 20,
}

FAKE_PII = {
    "email": "jane.doe@example.com",
    "phone": "+1 415-555-0132",
    "ssn": "123-45-6789",
    "card": "4111 1111 1111 1111",
    "ipv4": "203.0.113.7",
}


def test_redact_secrets_covers_expanded_patterns():
    """SG-0543: every fake secret shape is redacted by redact_secrets."""
    for name, secret in FAKE_SECRETS.items():
        text = f"call failed: {secret} (retry later)"
        out = redact_secrets(text)
        assert secret not in out, f"{name} leaked: {out}"
        assert "REDACTED" in out, f"{name} has no marker: {out}"


def test_redaction_parity_between_modules():
    """D-S1: contracts + response_events redact the same corpus (no drift)."""
    for name, secret in FAKE_SECRETS.items():
        text = f"boom: {secret}"
        a = redact_secrets(text)
        b = redact_error_message(text)
        assert secret not in a, f"{name} leaked via response_events"
        assert secret not in b, f"{name} leaked via contracts"
        assert "REDACTED" in a and "REDACTED" in b, f"{name} missing marker"


def test_redaction_parity_all_three_paths():
    """D-STAB3-1: every canonical secret shape is masked by ALL THREE paths.

    ``redact_secrets`` (response_events), ``sanitize_error`` (llm) and
    ``redact_sensitive_hook`` (hooks) must agree: before this batch
    ``sanitize_error`` missed the vendor/JWT/private-key shapes and the
    hook missed Bearer/AWS/HF/GitLab/JWT/github_pat_/private-key shapes.
    Non-vacuous: each of the shapes below leaks through at least one of
    the old paths (proven on the stashed baseline, see CODEX_PROGRESS).
    """
    from backend.hooks import HookedResult, redact_sensitive_hook
    from backend.llm import sanitize_error

    for name, secret in FAKE_SECRETS.items():
        text = f"boom: {secret}"
        a = sanitize_error(text)
        assert secret not in a, f"{name} leaked via sanitize_error: {a}"
        assert "REDACTED" in a, f"{name} missing marker via sanitize_error"
        hook_out = redact_sensitive_hook(
            "read_file", {}, HookedResult(content=text, data={}))
        assert secret not in hook_out.content, (
            f"{name} leaked via redact_sensitive_hook: {hook_out.content}")
        assert "REDACTED" in hook_out.content, (
            f"{name} missing marker via redact_sensitive_hook")


def test_unified_redaction_preserves_hashes_and_long_words():
    """D-STAB3-1: git SHAs / content hashes / long words survive all paths.

    The old ``sanitize_error`` generic 40+-char catch-alls redacted these,
    destroying the diagnostic value of the error text. A bare long
    base64/hex run is not attributable to a credential: every real
    provider token has a distinctive prefix/shape in the canonical set.
    """
    from backend.contracts import redact_error_message
    from backend.hooks import HookedResult, redact_sensitive_hook
    from backend.llm import sanitize_error

    preserved = {
        "git_sha": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b",
        "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "base64_content_hash": "YWJjZGVmZ2hpamtsbW5vcHFyc3R1dnd4eXpBQkNERUZH",
        "long_word": "pneumonoultramicroscopicsilicovolcanoconiosisxx",
        "model_id": "openai::gpt-5",
    }
    for name, value in preserved.items():
        text = f"failed at {value} while retrying"
        for label, fn in (
            ("redact_secrets", redact_secrets),
            ("redact_error_message", redact_error_message),
            ("sanitize_error", sanitize_error),
        ):
            assert fn(text) == text, f"{name} altered by {label}: {fn(text)}"
        hook_out = redact_sensitive_hook(
            "read_file", {}, HookedResult(content=text, data={}))
        assert hook_out.content == text, (
            f"{name} altered by redact_sensitive_hook: {hook_out.content}")


def test_memory_defense_blocks_new_canonical_shapes():
    """D-STAB3-1/D-STAB3-2: memory defense blocks the canonical shapes.

    ``scan_text`` must refuse the write (block) for every fake-secret
    shape except ``password_assign`` — and its findings must never echo
    the secret value back. Known gap (pre-existing, not widened here):
    ``password_assign`` is ``password: hunter2hunter2``, a 14-char
    value below defense's 16-char assignment minimum; lowering the
    minimum would start blocking ordinary short passwords in notes.
    """
    from backend.memory.defense import scan_text

    for name, secret in FAKE_SECRETS.items():
        if name == "password_assign":
            continue
        scan = scan_text(f"note: {secret}")
        assert scan["action"] == "block", f"{name} not blocked: {scan}"
        assert scan["findings"], f"{name} has no findings: {scan}"
        assert secret not in str(scan), f"{name} value echoed: {scan}"


def test_memory_defense_password_assignment_minimum_is_pinned():
    """D-OPT9-10: the 16-char assignment minimum is a DECISION, not an
    oversight — pin both sides of the boundary so it cannot drift
    silently. A 14-char ``password:`` value is ALLOWED (short human
    passwords in notes are a deliberate storage choice and Sangam
    has no in-app password-manager alternative; lowering the floor
    would block ordinary notes and false-positive on prose
    fragments), while a 16-char value is BLOCKED (machine-credential
    pastes, which is what the guard exists for, are >= 16 chars in
    every pattern in the list). Revisit only if Sangam gains a
    password-manager surface."""
    from backend.memory.defense import scan_text

    short = scan_text("note: password: hunter2hunter2")  # 14-char value
    assert short["action"] == "allow", short
    assert short["findings"] == [], short
    assert short["redacted_text"] == "note: password: hunter2hunter2"

    boundary = scan_text("note: password: hunter2hunter2hunt")  # 16-char value
    assert boundary["action"] == "block", boundary
    assert [f["pattern"] for f in boundary["findings"]] == ["api_key_assignment"]
    assert "hunter2hunter2hunt" not in str(boundary)

    # The same boundary holds for the other assignment keywords.
    assert scan_text("my token: abcdefghijklmnop")["action"] == "block"
    assert scan_text("my token: abcdefghijklmn")["action"] == "allow"


def test_redact_pii_covers_machine_pattern_pii():
    """SG-0148: e-mail, phone, SSN-like, card-like and IPv4 are redacted."""
    for name, value in FAKE_PII.items():
        text = f"contact the user at {value} please"
        out = redact_pii(text)
        assert value not in out, f"{name} leaked: {out}"
        assert "[REDACTED]" in out


def test_redact_pii_leaves_ordinary_text_alone():
    """D-S3: dates, times, short numbers and model ids pass through."""
    text = "Meeting at 10:30 on 2026-12-05, room 4, order 12345, model openai::gpt-5"
    assert redact_pii(text) == text
    assert redact_secrets(text) == text


def test_log_filter_redacts_arbitrary_logger_calls():
    """SG-0543/SG-0582 (D-S2): a secret in ANY logger call never reaches output."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("sangam.p1_security_test")
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addFilter(RedactingFilter())
    try:
        secret = FAKE_SECRETS["openai"]
        pii = FAKE_PII["email"]
        logger.warning("skill failed for %s: %s", pii, secret)
        logger.error("plain text with key %s", FAKE_SECRETS["github"])
        out = stream.getvalue()
        assert secret not in out and FAKE_SECRETS["github"] not in out
        assert pii not in out
        assert "REDACTED" in out
        assert "skill failed for" in out  # the message itself survives
    finally:
        logger.handlers = []
        logger.filters = []


def test_log_filter_redacts_secret_in_message_string():
    """P3-47 (mutation-driven): the pre-existing filter test only ever
    put secrets in ``record.args`` (``%s`` form), so a mutant that
    stopped redacting ``record.msg`` itself survived (log-redaction-m1).
    A secret interpolated straight into the message string must be
    redacted too — that is the msg branch's whole job."""
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger = logging.getLogger("sangam.p1_security_test_msg")
    logger.handlers = [handler]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    logger.addFilter(RedactingFilter())
    try:
        secret = FAKE_SECRETS["github"]
        logger.warning(f"call failed, key was {secret}")
        logger.error("plain message, no args, token " + FAKE_SECRETS["openai"])
        out = stream.getvalue()
        assert secret not in out and FAKE_SECRETS["openai"] not in out
        assert "REDACTED" in out
        assert "call failed, key was" in out  # the message itself survives
    finally:
        logger.handlers = []
        logger.filters = []


def test_log_filter_install_is_idempotent_and_global():
    """D-S2: installing twice adds one filter; main.py installs it at import."""
    install_redacting_filter()
    install_redacting_filter()
    import backend.main  # noqa: F401  (installs the filter + loguru patcher)

    root_filters = [f for f in logging.getLogger().filters if isinstance(f, RedactingFilter)]
    assert len(root_filters) == 1


def test_skill_executor_redacts_result_and_error(monkeypatch):
    """SG-0110: the executor redacts secrets/PII from returned results/errors."""
    import asyncio
    from unittest.mock import AsyncMock, patch

    from backend.skills.executor import SkillExecutor
    from backend.skills.registry import (
        InvocationType,
        SkillCategory,
        SkillDefinition,
        SkillParameter,
        get_registry,
    )

    registry = get_registry()
    # P26-HARNESS: monkeypatch restores the process-global registry
    # after the test; clearing it bare leaked into later files.
    monkeypatch.setattr(registry, "skills", {})
    monkeypatch.setattr(registry, "_dependencies", {}, raising=False)
    skill = SkillDefinition(
        id="redact_skill", name="Redact Skill", category=SkillCategory.MISC,
        invocation=InvocationType.BOTH, description="Test skill",
        parameters=[SkillParameter(name="prompt", type="string", required=True,
                                   default=None, description="Prompt")],
        prompt_template="Execute: {prompt}",
    )
    registry.skills[skill.id] = skill
    executor = SkillExecutor()
    secret = FAKE_SECRETS["openai"]
    email = FAKE_PII["email"]

    async def _run_result():
        with patch.object(SkillExecutor, "_build_prompt_with_deps",
                          new=AsyncMock(return_value="prompt")), patch.object(
                              SkillExecutor, "_execute_with_retry",
                              new=AsyncMock(return_value=(
                                  f"done, key was {secret} contact {email}",
                                  "openai::gpt-5"))):
            return await executor.execute("redact_skill", {"prompt": "x"})

    result = asyncio.run(_run_result())
    assert result.result is not None
    assert secret not in result.result and email not in result.result
    assert "REDACTED" in result.result
    assert result.model_used == "openai::gpt-5"  # recipient still recorded

    async def _run_error():
        with patch.object(SkillExecutor, "_build_prompt_with_deps",
                          new=AsyncMock(return_value="prompt")), patch.object(
                              SkillExecutor, "_execute_with_retry",
                              side_effect=ValueError(f"bad key {secret}")):
            return await executor.execute("redact_skill", {"prompt": "x"})

    err_result = asyncio.run(_run_error())
    assert err_result.error is not None
    assert secret not in err_result.error
    assert "REDACTED" in err_result.error


def test_error_envelope_redacts_new_patterns():
    """SG-0543: the public error envelope never carries a new-pattern secret."""
    from backend.contracts import error_envelope

    env = error_envelope("upstream_error",
                         f"provider said no: {FAKE_SECRETS['github']} and {FAKE_SECRETS['aws']}")
    message = env["error"]["message"]
    assert FAKE_SECRETS["github"] not in message
    assert FAKE_SECRETS["aws"] not in message
    assert "[REDACTED]" in message
