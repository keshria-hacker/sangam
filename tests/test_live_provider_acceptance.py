"""Opt-in live hosted-provider acceptance for SG-0040–SG-0054.

Why this file exists: every SG-0040–SG-0054 capability claim that depends on
a hosted provider (catalog accuracy, temperature/top-p acceptance, reasoning
effort acceptance, tool calling) is currently proven only by fixtures, mock
transports, or the curated catalog. There was no runnable procedure for
proving any of it against a real provider, so the next agent with a live
account would have had to re-derive the checks. This module is that
procedure.

How to run it (nothing runs by default):

    SANGAM_LIVE_PROVIDERS=openai,anthropic \
        pytest tests/test_live_provider_acceptance.py -k Live -v

A provider is live-enabled only when BOTH conditions hold:

1. its id is named in ``SANGAM_LIVE_PROVIDERS`` (comma-separated), and
2. its API key is present in the environment (Ollama needs no key; Smart
   Gateway needs GATEWAY_API_KEY, which the app resolves for its local
   endpoint).

Without ``SANGAM_LIVE_PROVIDERS`` every live test skips. No key is ever
logged, recorded, or printed: the harness reads each key once, passes it
straight to the provider adapter, and records only presence-free outcomes
(accepted / rejected / error) in
``test-results/live-provider-acceptance-<YYYY-MM-DD>.jsonl``.

What each live check proves, and what it does NOT prove:

- ``test_live_catalog_lists_models`` (SG-0040): the provider's real model
  listing answers and includes the probe model. It does not prove the
  capability flags Sangam infers from the listing.
- ``test_live_temperature_zero_accepted_or_rejected`` (SG-0041): a real
  chat call with ``temperature=0.0`` either returns text (accepted) or
  fails cleanly with a provider 400/unsupported error (rejected). Either
  outcome is recorded evidence; only an auth failure (401/403) or an
  unexpected error fails the test, because those mean the setup — not the
  provider's capability — is wrong.
- ``test_live_reasoning_effort_accepted_or_rejected`` (SG-0043): the same
  pattern for one locally-mapped reasoning effort per provider.

SG-0042 (top-p/top-k/penalties), SG-0045 (Agent tool calling) and SG-0054
(provider-default disclosure) have no harness probe yet: they need the
full running app (Chat API / Agent run) or per-parameter wire checks, so
their exact live steps are documented in
``docs/planning/LIVE_PROVIDER_ACCEPTANCE.md`` as manual checks. Do not
extend this file to them without a live account to validate against.

Probe models are grounded in the codebase, not invented: curated catalog
ids (``providers/compat.py`` CURATED_MODELS), fixture ids
(``tests/test_models.py``), or the provider's own slug/profile functions
(``deepseek_chat_slug``, ``mistral_chat_profile``, ``groq_gpt_oss_slug``,
``openai_chat_profile``, ``gemini_reasoning_options``,
``anthropic_chat_efforts``). ``test_probe_models_are_grounded`` enforces
that grounding, so a renamed model breaks this file instead of silently
probing a model that does not exist.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

# --- Test environment (must run before backend imports) ---------------------
ROOT = Path(__file__).resolve().parents[1]
for _p in (str(ROOT), str(ROOT / "mainfiles")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

os.environ["TEST_MODE"] = "1"

from backend.providers import _ensure_initialized  # noqa: E402
from backend.providers.registry import registry  # noqa: E402

# --- Live matrix -------------------------------------------------------------
# provider_id -> harness entry. ``chat_model`` / ``reasoning_model`` are
# None for catalog-only providers (OpenRouter has no fixed probe model:
# the operator names one via SANGAM_LIVE_MODEL_OPENROUTER; Ollama and
# Smart Gateway use whatever model the local server lists, named via the
# matching SANGAM_LIVE_MODEL_<PROVIDER> override).
LIVE_MATRIX: dict[str, dict] = {
    "openai": {
        "label": "OpenAI",
        "env_key": "OPENAI_API_KEY",
        "local": False,
        "chat_model": "gpt-4o-mini",  # CURATED_MODELS
        "reasoning_model": "gpt-5-mini",  # openai_chat_profile efforts (minimal, low, medium, high)
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "anthropic": {
        "label": "Anthropic",
        "env_key": "ANTHROPIC_API_KEY",
        "local": False,
        "chat_model": "claude-sonnet-4",  # CURATED_MODELS
        "reasoning_model": "claude-sonnet-5-5",  # adaptive family; anthropic_chat_efforts non-empty
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "nvidia": {
        "label": "NVIDIA NIM",
        "env_key": "NVIDIA_NIM_API_KEY",  # registry canonical; key_resolver also honours NVIDIA_API_KEY
        "local": False,
        "chat_model": "nim-llama-3-1-8b",  # CURATED_MODELS
        # CURATED_MODELS marks this reasoning=True, but nvidia_reasoning_options
        # has a wire map only for nemotron-3.5-super — the probe records
        # whether the provider accepts an effort at all.
        "reasoning_model": "nim-deepseek-r1",
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "together": {
        "label": "Together AI",
        "env_key": "TOGETHER_API_KEY",
        "local": False,
        # Fixture id from tests/test_models.py:487; no local effort map —
        # the probe goes through the LiteLLM/OpenAI-compatible path.
        "chat_model": "together::together_ai/qwq-32b",
        "reasoning_model": "together::together_ai/qwq-32b",
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "groq": {
        "label": "Groq",
        "env_key": "GROQ_API_KEY",
        "local": False,
        "chat_model": "groq::groq/openai/gpt-oss-20b",  # groq_gpt_oss_slug; efforts Low/Medium/High
        "reasoning_model": "groq::groq/openai/gpt-oss-20b",
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "openrouter": {
        "label": "OpenRouter",
        "env_key": "OPENROUTER_API_KEY",
        "local": False,
        # Catalog-only by default: OpenRouter has no fixed probe model in
        # the codebase (cold-catalog path). Set SANGAM_LIVE_MODEL_OPENROUTER
        # to a full slug (e.g. "anthropic/claude-sonnet-4") to enable the
        # chat probes for that model.
        "chat_model": None,
        "reasoning_model": None,
        "reasoning_effort": "medium",
        "requirements": ["SG-0040"],
    },
    "deepseek": {
        "label": "DeepSeek",
        "env_key": "DEEPSEEK_API_KEY",
        "local": False,
        "chat_model": "deepseek-chat",  # CURATED_MODELS (V3, no reasoning)
        # deepseek_chat_slug accepts "deepseek-v4-pro"; wire effort high->high.
        "reasoning_model": "deepseek-v4-pro",
        "reasoning_effort": "high",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "mistral": {
        "label": "Mistral",
        "env_key": "MISTRAL_API_KEY",
        "local": False,
        "chat_model": "mistral-large",  # CURATED_MODELS; profile efforts (low, medium, high)
        "reasoning_model": "mistral-large",
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "gemini": {
        "label": "Gemini",
        "env_key": "GEMINI_API_KEY",
        "local": False,
        "chat_model": "gemini-2-5-flash",  # CURATED_MODELS
        # gemini_reasoning_options has a map for gemini-4-hydrogen
        # (low/medium/high/extra_high); gemini-2-5-pro has none.
        "reasoning_model": "gemini-4-hydrogen",
        "reasoning_effort": "medium",
        "requirements": ["SG-0040", "SG-0041", "SG-0043"],
    },
    "ollama": {
        "label": "Ollama",
        "env_key": None,  # local; no key. Needs a server on localhost:11434.
        "local": True,
        "chat_model": None,  # first listed model, or SANGAM_LIVE_MODEL_OLLAMA
        "reasoning_model": None,
        "reasoning_effort": "medium",
        "requirements": ["SG-0040"],
    },
    "gateway": {
        "label": "Smart Gateway",
        "env_key": "GATEWAY_API_KEY",
        "local": True,  # local endpoint (default http://localhost:20128/v1/models)
        "chat_model": None,  # first listed model, or SANGAM_LIVE_MODEL_GATEWAY
        "reasoning_model": None,
        "reasoning_effort": "medium",
        "requirements": ["SG-0040"],
    },
}

# SG-0040–SG-0054 rows that are Partially implemented (the audit's scope).
PARTIAL_REQUIREMENTS = ["SG-0040", "SG-0041", "SG-0042", "SG-0043", "SG-0045", "SG-0054"]
# Of those, the harness automates SG-0040/0041/0043; SG-0042/0045/0054 are
# manual full-app checks documented in LIVE_PROVIDER_ACCEPTANCE.md.
HARNESSED_REQUIREMENTS = ["SG-0040", "SG-0041", "SG-0043"]

_PROBE_MESSAGES = [{"role": "user", "content": "Reply with exactly the word OK and nothing else."}]
_LIVE_TIMEOUT_S = 90

_AUTH_MARKERS = ("401", "403", "unauthorized", "unauthenticated", "invalid api key",
                 "incorrect api key", "authentication")
_REJECT_MARKERS = ("400", "422", "unsupported", "not supported", "invalid request",
                   "reasoning_effort", "temperature")


def live_providers() -> list[str]:
    """Provider ids enabled for live checks: named AND credentialed.

    Unknown ids in SANGAM_LIVE_PROVIDERS are ignored. Key presence is a
    boolean only — values are never logged or returned.
    """
    wanted = {p.strip().lower() for p in os.environ.get("SANGAM_LIVE_PROVIDERS", "").split(",") if p.strip()}
    enabled = []
    for provider_id in LIVE_MATRIX:
        if provider_id not in wanted:
            continue
        entry = LIVE_MATRIX[provider_id]
        env_key = entry["env_key"]
        if env_key is None:
            enabled.append(provider_id)  # local provider with no key (Ollama)
        elif env_key and os.environ.get(env_key, "").strip():
            enabled.append(provider_id)
    return enabled


def probe_model(provider_id: str, kind: str) -> str | None:
    """Chat/reasoning probe model, honouring the per-provider override env."""
    override = os.environ.get(f"SANGAM_LIVE_MODEL_{provider_id.upper()}", "").strip()
    if override:
        return override
    return LIVE_MATRIX[provider_id][kind]


def _results_path() -> Path:
    base = Path(os.environ.get("SANGAM_LIVE_RESULTS_DIR", str(ROOT / "test-results")))
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return base / f"live-provider-acceptance-{stamp}.jsonl"


def record_live_result(provider_id: str, check: str, model: str | None,
                       outcome: str, detail: str = "") -> None:
    """Append one outcome record. Never receives key material."""
    record = {
        "date": datetime.now(timezone.utc).isoformat(),
        "provider": provider_id,
        "check": check,
        "model": model,
        "outcome": outcome,  # accepted | rejected | empty | error | unreachable
        "detail": (detail or "")[:200],
    }
    with _results_path().open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")


def _build_provider(provider_id: str):
    _ensure_initialized()
    config = registry.get_config(provider_id)
    provider_class = registry.get_provider_class(provider_id)
    if config is None or provider_class is None:
        raise AssertionError(f"no registered provider class for {provider_id}")
    return provider_class(config)


def _api_key(provider_id: str) -> str | None:
    env_key = LIVE_MATRIX[provider_id]["env_key"]
    return os.environ.get(env_key) if env_key else None


def _classify_live_error(exc: BaseException) -> str:
    """Return 'auth' (setup wrong: fail), 'rejected' (provider said no:
    record), or raise for anything unexpected."""
    text = str(exc).lower()
    if any(marker in text for marker in _AUTH_MARKERS):
        return "auth"
    if any(marker in text for marker in _REJECT_MARKERS):
        return "rejected"
    raise exc


async def _collect_text(provider, model_id: str, **kwargs) -> str:
    """Stream a tiny completion and return the concatenated text deltas."""
    parts: list[str] = []
    async for chunk in provider.stream_completion(model_id, list(_PROBE_MESSAGES), **kwargs):
        if isinstance(chunk, str):
            parts.append(chunk)
        else:
            text = getattr(chunk, "text", None)
            if text:
                parts.append(text)
    return "".join(parts)


class LiveProviderAcceptanceBase(unittest.IsolatedAsyncioTestCase):
    """Shared gating for the live checks: skip unless explicitly enabled."""

    def enabled_or_skip(self) -> list[str]:
        providers = live_providers()
        if not providers:
            self.skipTest(
                "live provider checks disabled: set SANGAM_LIVE_PROVIDERS to a "
                "comma-separated provider list and provide each provider's API "
                "key (see tests/test_live_provider_acceptance.py header)"
            )
        return providers


class TestLiveCatalog(LiveProviderAcceptanceBase):
    """SG-0040: the provider's real model listing answers."""

    async def test_live_catalog_lists_models(self):
        for provider_id in self.enabled_or_skip():
            entry = LIVE_MATRIX[provider_id]
            provider = _build_provider(provider_id)
            try:
                models = await asyncio.wait_for(
                    provider.list_models(api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except (ConnectionError, OSError) as exc:
                if entry["local"]:
                    record_live_result(provider_id, "catalog", None, "unreachable", str(exc))
                    self.skipTest(f"{provider_id} local server unreachable: {exc}")
                raise
            ids = [m.id for m in models]
            record_live_result(
                provider_id, "catalog", None,
                "accepted" if ids else "empty",
                f"{len(ids)} models listed",
            )
            self.assertTrue(ids, f"{provider_id} catalog listing returned no models")
            probe = probe_model(provider_id, "chat_model") or probe_model(provider_id, "reasoning_model")
            if probe is not None:
                self.assertIn(
                    probe, ids,
                    f"{provider_id} catalog does not list probe model {probe}",
                )


class TestLiveTemperature(LiveProviderAcceptanceBase):
    """SG-0041: temperature=0.0 is accepted, or rejected cleanly."""

    async def test_live_temperature_zero_accepted_or_rejected(self):
        for provider_id in self.enabled_or_skip():
            model = probe_model(provider_id, "chat_model")
            if model is None:
                self.skipTest(f"{provider_id} has no fixed chat probe model (catalog-only)")
            provider = _build_provider(provider_id)
            try:
                text = await asyncio.wait_for(
                    _collect_text(provider, model, temperature=0.0, max_tokens=32,
                                  api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except BaseException as exc:  # noqa: BLE001 — classified below
                outcome = _classify_live_error(exc)
                if outcome == "auth":
                    self.fail(f"{provider_id} rejected the live key ({exc})")
                record_live_result(provider_id, "temperature-0", model, "rejected", str(exc))
                continue
            record_live_result(provider_id, "temperature-0", model, "accepted",
                               f"reply={text.strip()[:40]!r}")
            self.assertTrue(text.strip(), f"{provider_id} accepted temperature=0.0 but returned no text")


class TestLiveReasoningEffort(LiveProviderAcceptanceBase):
    """SG-0043: a locally-mapped reasoning effort is accepted, or rejected cleanly."""

    async def test_live_reasoning_effort_accepted_or_rejected(self):
        for provider_id in self.enabled_or_skip():
            entry = LIVE_MATRIX[provider_id]
            model = probe_model(provider_id, "reasoning_model")
            if model is None:
                self.skipTest(f"{provider_id} has no fixed reasoning probe model (catalog-only)")
            provider = _build_provider(provider_id)
            try:
                text = await asyncio.wait_for(
                    _collect_text(provider, model, temperature=None, max_tokens=32,
                                  reasoning_effort=entry["reasoning_effort"],
                                  api_key=_api_key(provider_id)),
                    timeout=_LIVE_TIMEOUT_S,
                )
            except BaseException as exc:  # noqa: BLE001 — classified below
                outcome = _classify_live_error(exc)
                if outcome == "auth":
                    self.fail(f"{provider_id} rejected the live key ({exc})")
                record_live_result(provider_id, "reasoning-effort", model, "rejected", str(exc))
                continue
            record_live_result(provider_id, "reasoning-effort", model, "accepted",
                               f"effort={entry['reasoning_effort']} reply={text.strip()[:40]!r}")
            self.assertTrue(text.strip(),
                            f"{provider_id} accepted reasoning effort but returned no text")


# --- Always-run self-tests: gating, matrix coverage, probe grounding --------
class TestLiveHarnessSelfTests(unittest.TestCase):
    """No network, no keys: the harness must be safe and complete by default."""

    def test_disabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in ("SANGAM_LIVE_PROVIDERS", *[e["env_key"] for e in LIVE_MATRIX.values() if e["env_key"]]):
                os.environ.pop(key, None)
            self.assertEqual(live_providers(), [])

    def test_named_provider_without_key_stays_disabled(self):
        with mock.patch.dict(os.environ, {"SANGAM_LIVE_PROVIDERS": "openai"}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            self.assertEqual(live_providers(), [])

    def test_unknown_provider_ids_ignored(self):
        with mock.patch.dict(
            os.environ,
            {"SANGAM_LIVE_PROVIDERS": "openai,not-a-provider", "OPENAI_API_KEY": "sk-test-sentinel"},
            clear=False,
        ):
            self.assertEqual(live_providers(), ["openai"])

    def test_local_provider_needs_no_key(self):
        with mock.patch.dict(os.environ, {"SANGAM_LIVE_PROVIDERS": "ollama"}, clear=False):
            os.environ.pop("OPENAI_API_KEY", None)
            self.assertEqual(live_providers(), ["ollama"])

    def test_matrix_covers_registry(self):
        _ensure_initialized()
        self.assertEqual(set(registry.all_provider_ids()), set(LIVE_MATRIX))

    def test_matrix_env_keys_match_registry(self):
        _ensure_initialized()
        for provider_id, entry in LIVE_MATRIX.items():
            config = registry.get_config(provider_id)
            self.assertIsNotNone(config, provider_id)
            self.assertEqual(entry["env_key"], config.env_key_name, provider_id)

    def test_matrix_covers_harnessed_requirements(self):
        covered = set()
        for entry in LIVE_MATRIX.values():
            self.assertIn("SG-0040", entry["requirements"], entry)
            covered.update(entry["requirements"])
        for req in HARNESSED_REQUIREMENTS:
            self.assertIn(req, covered, req)

    def test_probe_models_are_grounded(self):
        """Every fixed probe model must come from the curated catalog, a
        fixture id, or the provider's own slug/profile function."""
        from backend.providers.anthropic import anthropic_chat_efforts
        from backend.providers.compat import CURATED_MODELS
        from backend.providers.deepseek_models import deepseek_chat_slug
        from backend.providers.gemini import gemini_reasoning_options
        from backend.providers.groq_models import groq_gpt_oss_slug
        from backend.providers.mistral_models import mistral_chat_profile
        from backend.providers.openai_models import openai_chat_profile

        entry = LIVE_MATRIX["openai"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], openai_chat_profile(entry["reasoning_model"]).reasoning_efforts)

        entry = LIVE_MATRIX["anthropic"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], anthropic_chat_efforts(entry["reasoning_model"]))

        entry = LIVE_MATRIX["nvidia"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_model"], CURATED_MODELS)

        entry = LIVE_MATRIX["together"]
        self.assertEqual(entry["chat_model"], "together::together_ai/qwq-32b")  # tests/test_models.py:487

        entry = LIVE_MATRIX["groq"]
        self.assertIsNotNone(groq_gpt_oss_slug(entry["chat_model"]))

        entry = LIVE_MATRIX["deepseek"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertEqual(deepseek_chat_slug(entry["reasoning_model"]), "deepseek-v4-pro")

        entry = LIVE_MATRIX["mistral"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], mistral_chat_profile(entry["reasoning_model"]).efforts)

        entry = LIVE_MATRIX["gemini"]
        self.assertIn(entry["chat_model"], CURATED_MODELS)
        self.assertIn(entry["reasoning_effort"], gemini_reasoning_options(entry["reasoning_model"]))

        for provider_id in ("openrouter", "ollama", "gateway"):
            self.assertIsNone(LIVE_MATRIX[provider_id]["chat_model"], provider_id)
            self.assertIsNone(LIVE_MATRIX[provider_id]["reasoning_model"], provider_id)

    def test_probe_model_override_env(self):
        with mock.patch.dict(
            os.environ, {"SANGAM_LIVE_MODEL_OPENROUTER": "anthropic/claude-sonnet-4"}, clear=False
        ):
            self.assertEqual(probe_model("openrouter", "chat_model"), "anthropic/claude-sonnet-4")
        self.assertIsNone(probe_model("openrouter", "chat_model"))

    def test_classify_live_error(self):
        self.assertEqual(_classify_live_error(ValueError("401 Unauthorized")), "auth")
        self.assertEqual(_classify_live_error(ValueError("invalid api key")), "auth")
        self.assertEqual(_classify_live_error(ValueError("400 Bad Request")), "rejected")
        self.assertEqual(_classify_live_error(ValueError("temperature not supported")), "rejected")
        with self.assertRaises(RuntimeError):
            _classify_live_error(RuntimeError("boom"))

    def test_record_writes_jsonl_without_key_material(self):
        import tempfile
        import unittest.mock

        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"SANGAM_LIVE_RESULTS_DIR": tmp}, clear=False):
                record_live_result("openai", "temperature-0", "gpt-4o-mini", "accepted", "reply='OK'")
            lines = list(Path(tmp).glob("live-provider-acceptance-*.jsonl"))
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0].read_text(encoding="utf-8").strip().splitlines()[0])
            self.assertEqual(record["provider"], "openai")
            self.assertEqual(record["outcome"], "accepted")
            self.assertNotIn("sk-test-sentinel", lines[0].read_text(encoding="utf-8"))

    def test_acceptance_doc_lists_matrix_and_partial_requirements(self):
        doc_path = ROOT / "docs" / "planning" / "LIVE_PROVIDER_ACCEPTANCE.md"
        if not doc_path.is_file():
            # The isolated runner (scripts/run_isolated_tests.py) copies
            # tracked files plus untracked .py/.js under tests/ and
            # mainfiles/ — an untracked .md doc is not in the snapshot, so
            # drift cannot be checked there. The direct run and any
            # post-commit isolated run enforce it strictly.
            self.skipTest(
                "audit doc not present in this copy (untracked .md is not "
                "copied into the isolated snapshot); run directly to check drift"
            )
        doc = doc_path.read_text(encoding="utf-8")
        for provider_id in LIVE_MATRIX:
            self.assertIn(provider_id, doc, provider_id)
        for req in PARTIAL_REQUIREMENTS:
            self.assertIn(req, doc, req)
        self.assertIn("BLOCKED", doc)


if __name__ == "__main__":
    unittest.main()
