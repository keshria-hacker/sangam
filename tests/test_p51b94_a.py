"""P51B94-A: config copy-paste normalisation, last remainder.

B92 cleaned ``*_BASE_URL`` fields, B93 the missed URLs, keys
and engine selectors. The plain string fields left over kept
the same copy-paste spaces: ``ENV=" Production "`` never
equalled ``"production"`` (cookies lost their Secure flag),
``API_PREFIX=" /api/ "`` mounted every route under a prefix
the frontend never calls, a spaced ``DATABASE_URL`` was not
recognised as sqlite, a spaced ``DEPLOYMENT_UPDATE_VERSION``
failed its pattern and stopped startup, spaces-only
``LLAMA_CPP_BINARY`` / ``IMAGE_COMFYUI_CHECKPOINT`` counted
as configured and blocked their fallbacks, and spaced model
ids / sizes were sent to providers verbatim.
"""


def _settings(**kw):
    from backend.config import Settings

    return Settings(_env_file=None, **kw)


def test_env_and_api_prefix_normalised():
    s = _settings(ENV=" Production ", API_PREFIX=" /api/ ")
    assert s.ENV == "production"
    assert s.API_PREFIX == "/api"
    # Missing leading slash and blank both land somewhere usable.
    assert _settings(API_PREFIX="api").API_PREFIX == "/api"
    assert _settings(API_PREFIX="  ").API_PREFIX == "/api"
    assert _settings(ENV="  ").ENV == "development"
    # A deliberate custom prefix survives, cleaned.
    assert _settings(API_PREFIX=" /sangam/v2/ ").API_PREFIX == "/sangam/v2"


def test_database_url_and_deployment_version():
    s = _settings(
        DATABASE_URL=" sqlite+aiosqlite:///tmp/x.db ",
        DEPLOYMENT_UPDATE_VERSION=" 1.2.3 ",
    )
    assert s.DATABASE_URL == "sqlite+aiosqlite:///tmp/x.db"
    assert s.DATABASE_URL.startswith("sqlite")
    assert s.DEPLOYMENT_UPDATE_VERSION == "1.2.3"
    assert _settings(DEPLOYMENT_UPDATE_VERSION="  ").DEPLOYMENT_UPDATE_VERSION is None


def test_optional_plain_fields_blank_is_not_configured():
    s = _settings(
        LLAMA_CPP_BINARY="   ",
        IMAGE_COMFYUI_CHECKPOINT="  ",
        MCP_SERVERS_JSON="   ",
    )
    assert s.LLAMA_CPP_BINARY is None
    assert s.IMAGE_COMFYUI_CHECKPOINT is None
    assert s.MCP_SERVERS_JSON is None
    assert s.mcp_server_configs() == []
    spaced = _settings(
        LLAMA_CPP_BINARY=" /opt/llama-server ",
        IMAGE_COMFYUI_CHECKPOINT=" model.safetensors ",
    )
    assert spaced.LLAMA_CPP_BINARY == "/opt/llama-server"
    assert spaced.IMAGE_COMFYUI_CHECKPOINT == "model.safetensors"


def test_model_ids_and_size_cleaned_blank_is_default():
    s = _settings(
        VOICE_OPENAI_TTS_MODEL=" tts-1 ",
        VOICE_OPENAI_STT_MODEL=" whisper-1 ",
        VOICE_KOKORO_VOICE=" af_heart ",
        VOICE_WHISPER_MODEL=" tiny ",
        IMAGE_OPENAI_MODEL=" dall-e-3 ",
        VIDEO_GEN_MODEL=" sora-2 ",
        MUSIC_GEN_MODEL="  ",
        DEFAULT_MODEL=" gpt-x ",
        AZURE_OPENAI_API_VERSION=" 2024-10-21 ",
        IMAGE_DEFAULT_SIZE=" 1024 X 1024 ",
        APP_NAME=" Sangam ",
        API_VERSION=" v1 ",
    )
    assert s.VOICE_OPENAI_TTS_MODEL == "tts-1"
    assert s.VOICE_OPENAI_STT_MODEL == "whisper-1"
    assert s.VOICE_KOKORO_VOICE == "af_heart"
    assert s.VOICE_WHISPER_MODEL == "tiny"
    assert s.IMAGE_OPENAI_MODEL == "dall-e-3"
    assert s.VIDEO_GEN_MODEL == "sora-2"
    assert s.MUSIC_GEN_MODEL == ""
    assert s.DEFAULT_MODEL == "gpt-x"
    assert s.AZURE_OPENAI_API_VERSION == "2024-10-21"
    assert s.IMAGE_DEFAULT_SIZE == "1024x1024"
    assert s.APP_NAME == "Sangam"
    assert s.API_VERSION == "v1"

    blank = _settings(VOICE_OPENAI_TTS_MODEL=" ", IMAGE_DEFAULT_SIZE=" ",
                      AZURE_OPENAI_API_VERSION="  ", APP_NAME=" ")
    assert blank.VOICE_OPENAI_TTS_MODEL == "tts-1"
    assert blank.IMAGE_DEFAULT_SIZE == "1024x1024"
    assert blank.AZURE_OPENAI_API_VERSION == "2024-10-21"
    assert blank.APP_NAME == "Sangam"


def test_upload_extensions_normalised():
    s = _settings(ALLOWED_UPLOAD_EXTENSIONS={".PDF", " txt ", "", "  ", "Docx"})
    assert {"pdf", "txt", "docx"} == s.ALLOWED_UPLOAD_EXTENSIONS


def test_runtime_mutated_checkpoint_and_binary_cleaned_at_use(monkeypatch):
    # Settings mutated after load (tests / runtime) get the same
    # cleaning at the use site, like B92/B93's probes.
    from backend import local_engines
    from backend.config import settings
    from backend.image_gen.engines import ComfyUIEngine

    monkeypatch.setattr(settings, "IMAGE_COMFYUI_CHECKPOINT", "   ")
    monkeypatch.setattr(settings, "IMAGE_COMFYUI_URL", "http://127.0.0.1:8188")

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {"CheckpointLoaderSimple": {"input": {"required": {
                "ckpt_name": [["first.safetensors"]]}}}}

    class _Client:
        def get(self, _url, timeout=None):
            assert timeout is not None
            return _Resp()

    engine = ComfyUIEngine()
    assert engine._checkpoint(_Client(), "http://127.0.0.1:8188") == "first.safetensors"

    monkeypatch.setattr(settings, "LLAMA_CPP_BINARY", "   ")
    monkeypatch.setattr(local_engines.shutil, "which", lambda _name: None)
    path, reason = local_engines.find_llama_binary()
    assert path is None
    assert "not an executable file" not in reason
