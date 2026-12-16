"""
Provider registry - central configuration and discovery.
"""
from .base import BaseProvider, ProviderConfig


class ProviderRegistry:
    """Singleton registry of all known providers and their configurations."""

    _instance: "ProviderRegistry | None" = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._providers: dict[str, ProviderConfig] = {}
        self._provider_classes: dict[str, type[BaseProvider]] = {}
        self._initialized = True

    def register(self, config: ProviderConfig, provider_class: type[BaseProvider] | None = None) -> None:
        """Register a provider configuration and optional custom class."""
        self._providers[config.provider_id] = config
        if provider_class:
            self._provider_classes[config.provider_id] = provider_class

    def unregister(self, provider_id: str) -> None:
        """Remove a provider configuration and class, if present.

        P4-B1 (P1-1): the registry had ``register`` but no removal path,
        so the test-only mock provider — registered once at init — could
        never leave the process even after its env flags were unset
        (P3-16 leak). Env-driven registrations must be reversible.
        """
        self._providers.pop(provider_id, None)
        self._provider_classes.pop(provider_id, None)

    def reset(self) -> None:
        """Clear every registration (test re-init; statics re-register
        on the next ``init_provider_registry()`` call)."""
        self._providers.clear()
        self._provider_classes.clear()

    def get_config(self, provider_id: str) -> ProviderConfig | None:
        """Get provider configuration by ID."""
        cfg = self._providers.get(provider_id)
        if cfg is None:
            return None
        # Smart gateway uses a user-configured endpoint (local gateway or cloud),
        # not the hardcoded default. Return a copy with the live endpoint.
        if provider_id == "azure":
            # P8-EXT-1: endpoint/api-version are operator settings;
            # deployments are discovered from the resource itself.
            try:
                from ..config import settings
                import dataclasses
                endpoint = (settings.AZURE_OPENAI_ENDPOINT or "").rstrip("/")
                if endpoint:
                    version = settings.AZURE_OPENAI_API_VERSION
                    cfg = dataclasses.replace(
                        cfg, api_base=endpoint,
                        model_endpoint=(f"{endpoint}/openai/deployments"
                                        f"?api-version={version}"))
            except Exception:
                pass
            return cfg
        if provider_id == "ollama":
            # P40-LOCAL-MODEL: the static config hardcodes
            # localhost:11434; honour the configured OLLAMA_BASE_URL
            # (a user who moved Ollama's port otherwise gets agent
            # calls to a dead address while chat works).
            try:
                from ..config import settings
                import dataclasses
                base = (settings.OLLAMA_BASE_URL or "").rstrip("/")
                if base:
                    cfg = dataclasses.replace(
                        cfg, api_base=base,
                        model_endpoint=f"{base}/api/tags")
            except Exception:
                pass
            return cfg
        if provider_id == "gateway":
            try:
                from ..gateway_config import get_endpoint
                import dataclasses
                ep = get_endpoint()
                cfg = dataclasses.replace(cfg, api_base=ep, model_endpoint=f"{ep}/models")
            except Exception:
                pass
        return cfg

    def get_all_configs(self) -> dict[str, ProviderConfig]:
        """Get all provider configurations."""
        return self._providers.copy()

    def get_provider_class(self, provider_id: str) -> type[BaseProvider] | None:
        """Get custom provider class if registered."""
        return self._provider_classes.get(provider_id)

    def all_provider_ids(self) -> list[str]:
        """Get list of all registered provider IDs."""
        return list(self._providers.keys())

    def all_non_local_ids(self) -> list[str]:
        """Get list of all cloud (non-local) provider IDs."""
        return [pid for pid, cfg in self._providers.items() if not cfg.local]


# Global registry instance
registry = ProviderRegistry()


# ---------- Static provider configurations ----------
# These are registered on module import

# These will be registered by the init_provider_registry() function
# called from the facade module on first use
_STATIC_PROVIDER_CONFIGS: list[ProviderConfig] = [
    ProviderConfig(
        provider_id="openai",
        label="OpenAI",
        local=False,
        env_key_name="OPENAI_API_KEY",
        api_base="https://api.openai.com/v1",
        model_endpoint="https://api.openai.com/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="openai/",
    ),
    ProviderConfig(
        provider_id="anthropic",
        label="Anthropic",
        local=False,
        env_key_name="ANTHROPIC_API_KEY",
        api_base="https://api.anthropic.com/v1",
        model_endpoint="https://api.anthropic.com/v1/models",
        auth_type="header",
        auth_header_name="x-api-key",
        extra_headers={"anthropic-version": "2023-06-01"},
        json_path="data",
        id_field="id",
        litellm_prefix="anthropic/",
    ),
    ProviderConfig(
        provider_id="nvidia",
        label="NVIDIA NIM",
        local=False,
        env_key_name="NVIDIA_NIM_API_KEY",
        api_base="https://integrate.api.nvidia.com/v1",
        model_endpoint="https://integrate.api.nvidia.com/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="nvidia_nim/",
    ),
    ProviderConfig(
        provider_id="together",
        label="Together AI",
        local=False,
        env_key_name="TOGETHER_API_KEY",
        api_base="https://api.together.xyz/v1",
        model_endpoint="https://api.together.xyz/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="together_ai/",
    ),
    ProviderConfig(
        provider_id="groq",
        label="Groq",
        local=False,
        env_key_name="GROQ_API_KEY",
        api_base="https://api.groq.com/openai/v1",
        model_endpoint="https://api.groq.com/openai/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="groq/",
    ),
    ProviderConfig(
        provider_id="openrouter",
        label="OpenRouter",
        local=False,
        env_key_name="OPENROUTER_API_KEY",
        api_base="https://openrouter.ai/api/v1",
        model_endpoint="https://openrouter.ai/api/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="openrouter/",
    ),
    ProviderConfig(
        provider_id="deepseek",
        label="DeepSeek",
        local=False,
        env_key_name="DEEPSEEK_API_KEY",
        api_base="https://api.deepseek.com/v1",
        model_endpoint="https://api.deepseek.com/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="deepseek/",
    ),
    ProviderConfig(
        provider_id="mistral",
        label="Mistral",
        local=False,
        env_key_name="MISTRAL_API_KEY",
        api_base="https://api.mistral.ai/v1",
        model_endpoint="https://api.mistral.ai/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="mistral/",
    ),
    ProviderConfig(
        provider_id="gemini",
        label="Gemini",
        local=False,
        env_key_name="GEMINI_API_KEY",
        api_base="https://generativelanguage.googleapis.com/v1beta",
        model_endpoint="https://generativelanguage.googleapis.com/v1beta/models",
        auth_type="header",
        auth_header_name="x-goog-api-key",
        json_path="models",
        id_field="name",
        name_field="displayName",
        description_field="description",
        strip_prefix="models/",
        litellm_prefix="gemini/",
    ),
    ProviderConfig(
        provider_id="ollama",
        label="Ollama",
        local=True,
        env_key_name=None,
        api_base="http://localhost:11434",
        model_endpoint="http://localhost:11434/api/tags",
        auth_type="none",
        json_path="models",
        id_field="name",
        litellm_prefix="ollama/",
    ),
    ProviderConfig(
        provider_id="azure",
        label="Azure OpenAI",
        local=False,
        env_key_name="AZURE_OPENAI_API_KEY",
        # Filled from AZURE_OPENAI_ENDPOINT in get_config; empty =
        # not configured, discovery honestly finds nothing.
        api_base="",
        model_endpoint="",
        auth_type="header",
        auth_header_name="api-key",
        json_path="data",
        id_field="id",
        litellm_prefix="azure/",
    ),
    ProviderConfig(
        provider_id="gateway",
        label="smart gateway",
        local=True,
        env_key_name="GATEWAY_API_KEY",
        api_base="http://localhost:20128/v1",
        model_endpoint="http://localhost:20128/v1/models",
        auth_type="bearer",
        json_path="data",
        id_field="id",
        litellm_prefix="openai/",
    ),
]


def init_provider_registry() -> None:
    """Initialize the registry with all static configurations."""
    for config in _STATIC_PROVIDER_CONFIGS:
        registry.register(config)
