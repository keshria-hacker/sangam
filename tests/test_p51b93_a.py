"""P51B93-A: config copy-paste normalisation remainder.

B92 cleaned the ``*_BASE_URL`` fields. The same copy-paste
spaces still broke the rest of config: the URL fields B92's
validator list missed (diffusion / ComfyUI / A1111 / voice
local engine / Redis) stayed truthy strings of spaces, API
keys kept their surrounding spaces (auth fails, blank key
counts as configured, a spaced MASTER_KEY is not a valid
Fernet key so secrets cannot be saved), and engine selector
values like ``" Auto "`` matched no engine, so voice/image
silently reported unavailable.
"""

import asyncio


def _settings(**kw):
    from backend.config import Settings

    return Settings(_env_file=None, **kw)


def test_missed_url_fields_cleaned_like_base_urls():
    s = _settings(
        DIFFUSION_URL=" http://127.0.0.1:7865/ ",
        IMAGE_COMFYUI_URL="\thttp://127.0.0.1:8188// ",
        IMAGE_A1111_URL=" http://127.0.0.1:7860/ ",
        VOICE_LOCAL_ENGINE_URL=" http://127.0.0.1:9000/ ",
        REDIS_URL=" redis://localhost:6379/0 ",
    )
    assert s.DIFFUSION_URL == "http://127.0.0.1:7865"
    assert s.IMAGE_COMFYUI_URL == "http://127.0.0.1:8188"
    assert s.IMAGE_A1111_URL == "http://127.0.0.1:7860"
    assert s.VOICE_LOCAL_ENGINE_URL == "http://127.0.0.1:9000"
    assert s.REDIS_URL == "redis://localhost:6379/0"

    blank = _settings(IMAGE_COMFYUI_URL="   ", IMAGE_A1111_URL=" ",
                      VOICE_LOCAL_ENGINE_URL="  ", REDIS_URL="   ")
    # Blank optional URL = not configured, never truthy spaces.
    assert not blank.IMAGE_COMFYUI_URL
    assert not blank.IMAGE_A1111_URL
    assert not blank.VOICE_LOCAL_ENGINE_URL
    assert not blank.REDIS_URL


def test_keys_stripped_and_blank_key_is_not_configured():
    from cryptography.fernet import Fernet

    master = Fernet.generate_key().decode()
    s = _settings(
        OPENAI_API_KEY="  test-key-123  ",
        NVIDIA_NIM_API_KEY="\ttest-key-456\n",
        HF_TOKEN=" test-token ",
        JUPYTER_TOKEN=" test-jupyter ",
        MASTER_KEY=f"  {master}  ",
        GROQ_API_KEY="   ",
        GEMINI_API_KEY="",
    )
    assert s.OPENAI_API_KEY == "test-key-123"
    assert s.NVIDIA_NIM_API_KEY == "test-key-456"
    assert s.HF_TOKEN == "test-token"
    assert s.JUPYTER_TOKEN == "test-jupyter"
    # A spaced MASTER_KEY used to fail Fernet construction, so
    # no secret could be saved or read.
    assert Fernet(s.MASTER_KEY.encode())
    # Blank key = no key, not a configured provider.
    assert s.GROQ_API_KEY is None
    assert s.GEMINI_API_KEY is None


def test_engine_selectors_stripped_lowered_blank_is_default():
    s = _settings(
        VOICE_TTS_ENGINE=" Auto ",
        VOICE_STT_ENGINE="NONE",
        IMAGE_GEN_ENGINE=" ComfyUI ",
        IMAGE_EDIT_ENGINE=" A1111 ",
        CODE_EXECUTION_ENGINE=" Jupyter ",
        WEB_SEARCH_PROVIDER=" Tavily ",
    )
    assert s.VOICE_TTS_ENGINE == "auto"
    assert s.VOICE_STT_ENGINE == "none"
    assert s.IMAGE_GEN_ENGINE == "comfyui"
    assert s.IMAGE_EDIT_ENGINE == "a1111"
    assert s.CODE_EXECUTION_ENGINE == "jupyter"
    assert s.WEB_SEARCH_PROVIDER == "tavily"

    blank = _settings(VOICE_TTS_ENGINE=" ", VOICE_STT_ENGINE="",
                      IMAGE_GEN_ENGINE="  ", IMAGE_EDIT_ENGINE=" ",
                      CODE_EXECUTION_ENGINE=" ", WEB_SEARCH_PROVIDER=" ")
    assert blank.VOICE_TTS_ENGINE == "auto"
    assert blank.VOICE_STT_ENGINE == "auto"
    assert blank.IMAGE_GEN_ENGINE == "auto"
    assert blank.IMAGE_EDIT_ENGINE is None
    assert blank.CODE_EXECUTION_ENGINE == "sandbox"
    assert blank.WEB_SEARCH_PROVIDER is None


def test_local_image_engine_base_normalises_runtime_url(monkeypatch):
    from backend.config import settings
    from backend.image_gen.engines import A1111Engine, ComfyUIEngine

    monkeypatch.setattr(settings, "IMAGE_A1111_URL",
                        " http://127.0.0.1:7860// ")
    monkeypatch.setattr(settings, "IMAGE_COMFYUI_URL", "   ")
    assert A1111Engine()._base() == "http://127.0.0.1:7860"
    assert A1111Engine().is_available() is True
    # Spaces-only URL is not a configured server.
    assert ComfyUIEngine()._base() is None
    assert ComfyUIEngine().is_available() is False


def test_redis_blank_url_falls_back_to_memory(monkeypatch):
    from backend import ratelimit_redis
    from backend.config import settings

    monkeypatch.setattr(settings, "REDIS_URL", "   ")
    monkeypatch.setattr(ratelimit_redis, "_store_instance", None)
    store = asyncio.run(ratelimit_redis.get_rate_limit_store())
    assert isinstance(store, ratelimit_redis.MemoryStore)

    # Explicit / runtime-mutated URL is cleaned the same way.
    monkeypatch.setattr(settings, "REDIS_URL",
                        " redis://localhost:6379/0 ")
    assert ratelimit_redis.RedisStore()._redis_url == \
        "redis://localhost:6379/0"
    assert ratelimit_redis.RedisStore(
        " redis://localhost:6380/1 ")._redis_url == \
        "redis://localhost:6380/1"
