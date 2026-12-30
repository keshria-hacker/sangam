"""
config.py — centralized, typed application settings.

Everything environment-specific (API keys, database URL, upload limits)
lives here and is loaded from a `.env` file via pydantic-settings. No other
module should read `os.environ` directly — import `settings` from here instead.
"""
import os
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote as _url_quote

if TYPE_CHECKING:  # lazy at runtime (see http_fetch_timeout)
    import httpx

from pydantic import AliasChoices, Field, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def clean_base_url(value: object) -> str:
    """One normalisation for every configured base URL (P51B92-A).

    A copy-pasted ``OLLAMA_BASE_URL= http://localhost:11434/ ``
    used to pass config untouched: B91's health probe stripped
    it and said connected, while the fit/local-engine/model
    probes (rstrip("/") only, defeated by the trailing space)
    said unreachable or raised httpx.InvalidURL. Strip the
    spaces, then trailing slashes; blank stays blank so
    not-configured checks stay honest.
    """
    if not isinstance(value, str):
        return ""
    return value.strip().rstrip("/")


BASE_DIR = Path(__file__).resolve().parent.parent          # <root>/mainfiles
PROJECT_ROOT = BASE_DIR.parent                              # repository root
APP_VERSION = "1.0.0"

# SAFE-0 Batch 1 (data-home): the launcher names the ONE data home
# via SANGAM_DATA_HOME (source/LAN: <root>/mainfiles, frozen
# desktop: <root>/SangamData). Defaults below derive from it, so
# database and uploads can never drift to different homes. An
# explicit DATABASE_URL/UPLOAD_DIR (env or .env) still wins.
_env_data_home = os.environ.get("SANGAM_DATA_HOME", "").strip()
DATA_HOME = (Path(_env_data_home).expanduser() if _env_data_home
             else BASE_DIR)
if not DATA_HOME.is_absolute():  # never resolve against a stray CWD
    DATA_HOME = PROJECT_ROOT / DATA_HOME

# Default workspace root is the project root (parent of backend)
DEFAULT_WORKSPACE_ROOT = BASE_DIR


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env"),  # the launcher (start.py) writes .env at the repo root
        # utf-8-sig: a .env saved by Windows Notepad can carry a BOM,
        # which otherwise glues itself to the first variable name
        # (MASTER_KEY silently ignored — WB-STARTUP).
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    # --- App ---
    APP_NAME: str = "Sangam"
    DEPLOYMENT_UPDATE_VERSION: str | None = Field(default=None, pattern=r"^\d+(?:\.\d+){2}$", max_length=24)
    ENV: str = "development"          # development | production
    DEBUG: bool = Field(default=False, validation_alias="APP_DEBUG")
    API_PREFIX: str = "/api"

    # --- Security ---
    MASTER_KEY: str | None = None  # Required for API key encryption at rest (Fernet key)

    # --- CORS ---
    ALLOWED_ORIGINS: list[str] = ["http://localhost:5500", "http://127.0.0.1:5500", "http://localhost:3000"]

    # --- Database ---
    DATABASE_URL: str = Field(
        # Quote the path: a folder name containing ? or # (legal on
        # Windows) would otherwise truncate/fragment the SQLite URL
        # and Sangam would open the wrong database or fail to start
        # (WB-STARTUP). Slashes and the drive colon stay literal.
        default=("sqlite+aiosqlite:///"
                 + _url_quote(f"{DATA_HOME.as_posix()}/history/sangam.db",
                              safe="/:")),
        description="Database URL — override with env var (e.g. sqlite+aiosqlite:// for in-memory testing)",
    )

    # --- Storage ---
    UPLOAD_DIR: Path = DATA_HOME / "uploads"
    MAX_UPLOAD_SIZE_MB: int = 25
    ALLOWED_UPLOAD_EXTENSIONS: set[str] = {
        "pdf", "docx", "txt", "csv", "xlsx", "pptx", "json", "html", "xml",
        # P20-OFFICE: OpenDocument files (LibreOffice et al.) extract
        # with the stdlib zip/XML reader in document.py.
        "odt", "ods", "odp",
        "py", "java", "js", "c", "cpp", "cs", "go", "rs", "php", "sql", "r", "md",
        # OPT-7 (D-OPT7-1): common images are Files too, with a rendered
        # viewer (GET /files/{id}/view). /api/media/upload stays the
        # chat-attachment surface; it is not a file store.
        "png", "jpg", "jpeg", "gif", "webp",
    }

    # --- Workspace ---
    # Workspace root for file system operations (list_files, read_file, execute_code)
    # Defaults to project root. Can be overridden via WORKSPACE_ROOT env var.
    WORKSPACE_ROOT: Path = DEFAULT_WORKSPACE_ROOT

    # --- Default generation parameters ---
    # DEFAULT_MODEL is intentionally unused — see llm.default_model_id() which
    # picks the first *actually-available* model (Ollama preferred, then cloud)
    # so the app never defaults to a model whose API key isn't linked.
    DEFAULT_MODEL: str = ""
    DEFAULT_TEMPERATURE: float = 0.7
    DEFAULT_MAX_TOKENS: int = 1024

    # --- Provider API keys (only the ones you actually use need to be set) ---
    OPENAI_API_KEY: str | None = None
    ANTHROPIC_API_KEY: str | None = None
    NVIDIA_NIM_API_KEY: str | None = None
    NVIDIA_API_KEY: str | None = None
    NVIDIA_NIM_BASE_URL: str = "https://integrate.api.nvidia.com/v1"
    TOGETHER_API_KEY: str | None = None
    GROQ_API_KEY: str | None = None
    OPENROUTER_API_KEY: str | None = None
    DEEPSEEK_API_KEY: str | None = None
    MISTRAL_API_KEY: str | None = None
    GEMINI_API_KEY: str | None = None

    # --- Local runtimes (no key needed, just a reachable base URL) ---
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_AUTO_START: bool = True
    LM_STUDIO_BASE_URL: str = "http://localhost:1234/v1"
    # P3-76 (D-P3-76-2): Cookbook serve actions probe this vLLM
    # OpenAI-compatible server; honest unavailable when silent.
    VLLM_BASE_URL: str = "http://localhost:8001/v1"
    # P7-16: expanded local-engine detection. Defaults are each
    # engine's documented local port; llama.cpp/LocalAI/MLX share
    # 8080 and are told apart by fingerprint endpoints, not by port.
    # MLX is None unless explicitly configured (Apple Silicon only;
    # the detector probes its default there). No engine is bundled
    # or installed by Sangam — these only point at user-run servers.
    LLAMA_CPP_BASE_URL: str = "http://localhost:8080/v1"
    JAN_BASE_URL: str = "http://localhost:1337/v1"
    GPT4ALL_BASE_URL: str = "http://localhost:4891/v1"
    KOBOLDCPP_BASE_URL: str = "http://localhost:5001/v1"
    TEXT_GEN_WEBUI_BASE_URL: str = "http://localhost:5000/v1"
    LOCALAI_BASE_URL: str = "http://localhost:8080/v1"
    MLX_BASE_URL: str | None = None
    # P8-MISC-1: Docker Model Runner (OpenAI-compatible, host port
    # 12434 under /engines/v1). Detection only; Sangam never starts
    # Docker or pulls a model through it silently.
    DOCKER_MODEL_RUNNER_BASE_URL: str = "http://localhost:12434/engines/v1"
    # P7-16: llama.cpp serve lifecycle + fit-checked HF GGUF downloads.
    LLAMA_CPP_BINARY: str | None = None  # else llama-server on PATH
    LOCAL_MODELS_DIR: Path = BASE_DIR / "models"
    HF_BASE_URL: str = "https://huggingface.co"
    HF_TOKEN: str | None = None  # optional, for gated repos; never returned

    # --- OpenAI-compatible custom providers ---
    GATEWAY_API_KEY: str | None = None
    GATEWAY_BASE_URL: str = "http://localhost:20128/v1"
    # P8-EXT-1 Azure OpenAI: the resource endpoint is operator-level
    # (like the gateway base URL); the key can be env or per-account
    # in Settings. Models are the resource's deployments, discovered
    # live — a deployment name is the model name.
    AZURE_OPENAI_ENDPOINT: str | None = None
    AZURE_OPENAI_API_KEY: str | None = None
    AZURE_OPENAI_API_VERSION: str = "2024-10-21"

    # --- Redis (optional — used for distributed rate limiting) ---
    REDIS_URL: str | None = Field(
        default=None,
        description="redis[s]://... URL for distributed rate limiting. Falls back to in-memory when unset.",
    )

    # --- Web search (optional) ---
    # Free, key-less search via DuckDuckGo works out of the box. Set a provider
    # key to upgrade quality: WEB_SEARCH_PROVIDER =
    # "tavily"|"brave"|"exa"|"serper"|"searxng" and the
    # matching WEB_SEARCH_API_KEY. Leave blank to use the built-in fallback.
    WEB_SEARCH_PROVIDER: str | None = None
    WEB_SEARCH_API_KEY: str | None = None
    WEB_SEARCH_MAX_RESULTS: int = 5
    # P3-76 (#82): self-hosted SearxNG instance for web/image/video
    # search when WEB_SEARCH_PROVIDER=searxng; unset = honest error.
    SEARXNG_BASE_URL: str | None = None

    # --- Feature flags (foundation for upcoming integrations) ---
    # Each flag gates a capability end-to-end (backend + UI). Override via env,
    # e.g. FEATURE_VOICE=true. The GET /api/features endpoint exposes them.
    FEATURE_VOICE: bool = True           # local-first TTS/STT
    FEATURE_IMAGE_GEN: bool = True       # local image generation
    FEATURE_MCP: bool = True             # MCP client: consume external MCP servers
    FEATURE_MULTI_AGENT: bool = True     # multi-agent teams
    FEATURE_ANALYTICS: bool = False      # analytics (opt-in: privacy)
    FEATURE_SPEC_CHAIN: bool = False      # spec-driven workflows (spec -> plan -> tasks chain)
    FEATURE_LEARNING: bool = True        # interactive classroom
    QUALITY_NO_SLOP: bool = False        # response cleanup
    QUALITY_ADHD_FRIENDLY: bool = False  # scannable formatting

    # --- MCP servers (JSON list; born off — "enabled": true is the
    # explicit switch-on, e.g.
    # '[{"name":"example","command":["example-mcp-server"],"enabled":true}]') ---
    MCP_SERVERS_JSON: str | None = Field(
        default=None,
        description="JSON list of MCP server configs: {name, command|url, args, env, enabled}",
    )

    # --- Voice (TTS/STT) ---
    # Engines: "auto" picks the first available; "kokoro" / "faster-whisper" /
    # "openai" force one; "none" disables that direction explicitly.
    VOICE_TTS_ENGINE: str = "auto"
    VOICE_STT_ENGINE: str = "auto"
    # OpenAI-compatible audio server (OpenAI, a local the voice studio backend via
    # its /v1/audio/* endpoints, speaches, ...). Used when engine == "openai".
    VOICE_OPENAI_BASE_URL: str | None = None
    VOICE_OPENAI_API_KEY: str | None = None
    VOICE_OPENAI_TTS_MODEL: str = "tts-1"
    VOICE_OPENAI_STT_MODEL: str = "whisper-1"
    # Local speech engine (P3-9, VoiceStudio local-API shape): base URL
    # of a separately-run local engine (e.g. VoiceStudio's local API).
    # Operator-set; the per-account `voiceEngineBaseUrl` setting wins
    # when set. Empty means no local engine is configured.
    VOICE_LOCAL_ENGINE_URL: str | None = None
    VOICE_KOKORO_VOICE: str = "af_heart"   # default kokoro voice id
    VOICE_WHISPER_MODEL: str = "tiny"       # faster-whisper model size
    VOICE_MAX_TTS_CHARS: int = 2000         # per-request TTS cap

    # --- Image generation ---
    # Engines: "auto" picks the first available; "openai" forces the
    # OpenAI-compatible API; "local-diffusion" drives a local Gradio diffusion web UI
    # (experimental); "none" disables.
    IMAGE_GEN_ENGINE: str = "auto"
    IMAGE_OPENAI_BASE_URL: str = "https://api.openai.com"
    IMAGE_OPENAI_API_KEY: str | None = None
    IMAGE_OPENAI_MODEL: str = "dall-e-3"
    # Back-compat: the old DIFFUSION_URL spelling still reads correctly.
    DIFFUSION_URL: str = Field(
        default="http://127.0.0.1:7865",
        validation_alias=AliasChoices("DIFFUSION_URL", "the local diffusion driver_URL"),
    )
    IMAGE_MAX_IMAGES: int = 2                   # per-request cap
    IMAGE_DEFAULT_SIZE: str = "1024x1024"
    # P8-MISC-1: local image servers the user already runs. Empty =
    # not configured (honest unavailable, never probed-and-claimed).
    # IMAGE_GEN_ENGINE may also be "comfyui" or "a1111".
    IMAGE_COMFYUI_URL: str | None = None        # e.g. http://127.0.0.1:8188
    IMAGE_COMFYUI_CHECKPOINT: str | None = None  # else first listed checkpoint
    IMAGE_A1111_URL: str | None = None          # e.g. http://127.0.0.1:7860
    IMAGE_DEFAULT_STEPS: int = 20
    IMAGE_EDIT_ENGINE: str | None = None        # defaults to IMAGE_GEN_ENGINE
    # P8-MISC-1 code-execution admin (C28): Run button enable +
    # timeout + engine. "sandbox" is Sangam's own Python sandbox;
    # "jupyter" only drives a Jupyter server the user configured
    # (URL + token); unset Jupyter = honest unavailable.
    CODE_EXECUTION_ENABLED: bool = True
    CODE_EXECUTION_ENGINE: str = "sandbox"      # sandbox | jupyter
    CODE_EXECUTION_TIMEOUT_S: int = 10
    JUPYTER_BASE_URL: str | None = None
    JUPYTER_TOKEN: str | None = None            # never returned

    # --- Video / music generation (P8-MEDIA-1 provider adapters) ---
    # Sangam bundles no video/music model. Video speaks the
    # OpenAI-compatible Videos shape; music speaks the adapter
    # contract in backend/media_gen.py (no default provider invented,
    # so MUSIC_GEN_BASE_URL starts empty = honestly unavailable).
    # Users may instead enter their own key per job in the Studio;
    # per-job keys are never stored.
    VIDEO_GEN_BASE_URL: str = "https://api.openai.com"
    VIDEO_GEN_API_KEY: str | None = None
    VIDEO_GEN_MODEL: str = "sora-2"
    MUSIC_GEN_BASE_URL: str | None = None
    MUSIC_GEN_API_KEY: str | None = None
    MUSIC_GEN_MODEL: str = ""

    # --- API ---
    API_VERSION: str = "v1"

    # --- Shared HTTP timeouts (SG-0591, D-CQ-5) ---
    # Single source of truth for the timeout values that were previously
    # copy-pasted as literals across route modules, providers, and the
    # health check. Defaults equal the old literals, so adding the fields
    # changes no behaviour; override via env, e.g.
    # HTTP_FETCH_TIMEOUT_SECONDS=30.
    HTTP_FETCH_TIMEOUT_SECONDS: float = 15.0
    HTTP_CONNECT_TIMEOUT_SECONDS: float = 8.0
    HTTP_PROBE_TIMEOUT_SECONDS: float = 2.0

    @field_validator(
        "NVIDIA_NIM_BASE_URL", "OLLAMA_BASE_URL", "LM_STUDIO_BASE_URL",
        "VLLM_BASE_URL", "LLAMA_CPP_BASE_URL", "JAN_BASE_URL",
        "GPT4ALL_BASE_URL", "KOBOLDCPP_BASE_URL",
        "TEXT_GEN_WEBUI_BASE_URL", "LOCALAI_BASE_URL", "MLX_BASE_URL",
        "DOCKER_MODEL_RUNNER_BASE_URL", "HF_BASE_URL",
        "GATEWAY_BASE_URL", "AZURE_OPENAI_ENDPOINT",
        "SEARXNG_BASE_URL", "VOICE_OPENAI_BASE_URL",
        "IMAGE_OPENAI_BASE_URL", "JUPYTER_BASE_URL",
        "VIDEO_GEN_BASE_URL", "MUSIC_GEN_BASE_URL",
        # P51B93-A: URL fields the B92 list missed — a spaces-only
        # ComfyUI/A1111/Redis value counted as configured.
        "DIFFUSION_URL", "IMAGE_COMFYUI_URL", "IMAGE_A1111_URL",
        "VOICE_LOCAL_ENGINE_URL", "REDIS_URL",
        mode="before",
    )
    @classmethod
    def _clean_base_urls(cls, value: object) -> object:
        # None (unset optional) stays None; strings are cleaned.
        return value if value is None else clean_base_url(value)

    @field_validator(
        "MASTER_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
        "NVIDIA_NIM_API_KEY", "NVIDIA_API_KEY", "TOGETHER_API_KEY",
        "GROQ_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY",
        "MISTRAL_API_KEY", "GEMINI_API_KEY", "HF_TOKEN",
        "GATEWAY_API_KEY", "AZURE_OPENAI_API_KEY",
        "WEB_SEARCH_API_KEY", "VOICE_OPENAI_API_KEY",
        "IMAGE_OPENAI_API_KEY", "JUPYTER_TOKEN",
        "VIDEO_GEN_API_KEY", "MUSIC_GEN_API_KEY",
        mode="before",
    )
    @classmethod
    def _clean_secrets(cls, value: object) -> object:
        # P51B93-A: a copy-pasted key keeps no surrounding spaces
        # (auth would fail; a spaced MASTER_KEY is not a valid
        # Fernet key at all). Blank means not configured: None,
        # never a truthy string of spaces.
        if not isinstance(value, str):
            return value
        return value.strip() or None

    @field_validator("ENV", mode="before")
    @classmethod
    def _clean_env(cls, value: object) -> object:
        # P51B94-A: " Production " never equalled "production",
        # so cookies lost their Secure flag in production.
        if not isinstance(value, str):
            return value
        return value.strip().lower() or "development"

    @field_validator("API_PREFIX", mode="before")
    @classmethod
    def _clean_api_prefix(cls, value: object) -> object:
        # P51B94-A: " /api/ " mounted every route under a
        # prefix the frontend never calls; "api" (no slash)
        # is not a valid router prefix. Blank = the default.
        if not isinstance(value, str):
            return value
        cleaned = "/" + value.strip().strip("/")
        return "/api" if cleaned == "/" else cleaned

    @field_validator("DATABASE_URL", mode="before")
    @classmethod
    def _clean_database_url(cls, value: object) -> object:
        # P51B94-A: a spaced URL is not recognised as sqlite
        # and make_url rejects it — startup fails on a paste.
        return value.strip() if isinstance(value, str) else value

    @field_validator(
        "DEPLOYMENT_UPDATE_VERSION", "LLAMA_CPP_BINARY",
        "IMAGE_COMFYUI_CHECKPOINT", "MCP_SERVERS_JSON",
        mode="before",
    )
    @classmethod
    def _clean_optional_plain(cls, value: object) -> object:
        # P51B94-A: a spaced version failed its pattern and
        # stopped startup; spaces-only binary/checkpoint
        # counted as configured and blocked their fallbacks
        # (PATH lookup / first listed checkpoint). Blank
        # means not configured, like B93's secrets.
        if not isinstance(value, str):
            return value
        return value.strip() or None

    @field_validator(
        "APP_NAME", "API_VERSION", "DEFAULT_MODEL",
        "AZURE_OPENAI_API_VERSION", "VOICE_OPENAI_TTS_MODEL",
        "VOICE_OPENAI_STT_MODEL", "VOICE_KOKORO_VOICE",
        "VOICE_WHISPER_MODEL", "IMAGE_OPENAI_MODEL",
        "VIDEO_GEN_MODEL", "MUSIC_GEN_MODEL",
        mode="before",
    )
    @classmethod
    def _clean_model_ids(cls, value: object,
                         info: ValidationInfo) -> object:
        # P51B94-A: spaced model ids were sent to providers
        # verbatim and rejected; blank falls back to the
        # field default ("" for the optional ones).
        if not isinstance(value, str):
            return value
        cleaned = value.strip()
        if cleaned:
            return cleaned
        return {
            "APP_NAME": "Sangam",
            "API_VERSION": "v1",
            "AZURE_OPENAI_API_VERSION": "2024-10-21",
            "VOICE_OPENAI_TTS_MODEL": "tts-1",
            "VOICE_OPENAI_STT_MODEL": "whisper-1",
            "VOICE_KOKORO_VOICE": "af_heart",
            "VOICE_WHISPER_MODEL": "tiny",
            "IMAGE_OPENAI_MODEL": "dall-e-3",
            "VIDEO_GEN_MODEL": "sora-2",
        }.get(info.field_name, "")

    @field_validator("IMAGE_DEFAULT_SIZE", mode="before")
    @classmethod
    def _clean_image_size(cls, value: object) -> object:
        # P51B94-A: " 1024 X 1024 " was sent verbatim as the
        # provider size; the canonical form is "1024x1024".
        if not isinstance(value, str):
            return value
        cleaned = "".join(value.split()).lower()
        return cleaned or "1024x1024"

    @field_validator("ALLOWED_UPLOAD_EXTENSIONS", mode="before")
    @classmethod
    def _clean_upload_extensions(cls, value: object) -> object:
        # P51B94-A: ".PDF" / " txt " never match the bare
        # lower-case extension the upload check compares.
        if isinstance(value, (set, list, tuple)):
            return {
                ext.strip().lower().lstrip(".")
                for ext in value
                if isinstance(ext, str) and ext.strip().strip(".")
            }
        return value

    @field_validator(
        "VOICE_TTS_ENGINE", "VOICE_STT_ENGINE", "IMAGE_GEN_ENGINE",
        "IMAGE_EDIT_ENGINE", "CODE_EXECUTION_ENGINE",
        "WEB_SEARCH_PROVIDER",
        mode="before",
    )
    @classmethod
    def _clean_engine_selectors(cls, value: object,
                                info: ValidationInfo) -> object:
        # P51B93-A: " Auto " / "NONE" matched no engine, so the
        # feature silently reported unavailable. Selectors are
        # lower-case ids; blank falls back to the field default
        # (None for the optional ones).
        if not isinstance(value, str):
            return value
        cleaned = value.strip().lower()
        if cleaned:
            return cleaned
        return {
            "VOICE_TTS_ENGINE": "auto",
            "VOICE_STT_ENGINE": "auto",
            "IMAGE_GEN_ENGINE": "auto",
            "CODE_EXECUTION_ENGINE": "sandbox",
        }.get(info.field_name)

    def feature_flags(self) -> dict[str, bool]:
        return {
            "voice": self.FEATURE_VOICE,
            "image_gen": self.FEATURE_IMAGE_GEN,
            "mcp": self.FEATURE_MCP,
            "multi_agent": self.FEATURE_MULTI_AGENT,
            "analytics": self.FEATURE_ANALYTICS,
            "spec_chain": self.FEATURE_SPEC_CHAIN,
            "learning": self.FEATURE_LEARNING,
        }

    def mcp_server_configs(self) -> list[dict]:
        """Parse MCP_SERVERS_JSON into a list of server config dicts."""
        if not self.MCP_SERVERS_JSON:
            return []
        import json

        try:
            parsed = json.loads(self.MCP_SERVERS_JSON)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []


@lru_cache
def get_settings() -> Settings:
    """Cached so the .env file is only parsed once per process.

    P51B125-A (probed): one wrong setting killed startup with a
    raw traceback — file paths, library jargon, and the typed
    value echoed back (a secret pasted into the wrong setting
    printed in the console). Startup now stops with one plain
    sentence naming only the setting(s) to fix; the value and
    the paths never ride. Direct ``Settings(...)`` construction
    still raises the detailed validation error for tests/tools.
    """
    from pydantic import ValidationError

    try:
        return Settings()
    except ValidationError as exc:
        names = []
        for error in exc.errors():
            loc = error.get("loc") or ()
            name = str(loc[0]) if loc else ""
            if name and all(c.isalnum() or c == "_" for c in name) \
                    and name not in names:
                names.append(name)
        named = ", ".join(names) if names else "one of its settings"
        raise SystemExit(
            "Sangam could not start because a setting is wrong: "
            f"{named}. Check that setting in the .env file or "
            "the environment, fix it, and start Sangam again. "
            "Nothing was changed.") from None
    except (UnicodeDecodeError, OSError):
        raise SystemExit(
            "Sangam could not start because its settings file "
            "could not be read. Check the .env file is a plain "
            "text file Sangam can open, then start Sangam "
            "again. Nothing was changed.") from None


def http_fetch_timeout() -> "httpx.Timeout":
    """Shared outbound-fetch timeout: ``settings`` fetch + connect values.

    The one home for the ``httpx.Timeout(15.0, connect=8.0)`` literal that
    used to be copy-pasted across route modules, workflows, and websearch
    (SG-0591, D-CQ-5). ``httpx`` is imported lazily so importing config
    never pulls the HTTP client in.
    """
    import httpx

    return httpx.Timeout(
        settings.HTTP_FETCH_TIMEOUT_SECONDS,
        connect=settings.HTTP_CONNECT_TIMEOUT_SECONDS,
    )


def reset_settings() -> None:
    """Clear the settings cache for testing."""
    get_settings.cache_clear()


settings = get_settings()
