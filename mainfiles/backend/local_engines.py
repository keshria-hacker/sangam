"""
backend/local_engines.py — local inference engine detection, model
linking, hardware-fit marks, fit-checked Hugging Face GGUF download,
and llama.cpp server lifecycle (Phase 7 P7-16).

Honesty rules (same as model_fit):
- Sangam bundles NO inference engine and installs none. Detection is a
  plain HTTP probe of servers the user already runs; a silent server
  is reported unreachable, never faked.
- Several engines share a default port (llama.cpp, LocalAI and MLX all
  default to 8080). Those are only claimed when an engine-specific
  fingerprint endpoint answers — something answering /v1/models on
  8080 is "unidentified", not three engines at once.
- MLX only exists on Apple Silicon: off that platform (and with no
  explicit MLX_BASE_URL configured) it is reported not_applicable
  instead of probing a port that cannot be MLX.
- Model linking groups the same model served by several engines
  (normalised name, quant/instruct suffixes stripped) so duplicates
  are visible instead of silently eating disk/VRAM twice. Linking is
  read-only: nothing is copied, moved, or deleted.
- Fit marks never invent a size: size comes from the engine's own
  report, else a catalogue/parameter estimate labelled as an
  estimate, else "unknown". A model that exceeds VRAM but fits RAM
  gets an explicit "runs partly on CPU" offload notice with the
  estimated CPU share.
- HF downloads are explicit and fit-checked: inspect first (repo
  files + sizes + fit marks + a recommended quant), download only on
  a confirmed request, refuse a too-big quant unless forced, require
  acknowledging CPU offload, check free disk, resume from a .part
  file with Range, and verify size + SHA-256 (when the repo publishes
  one) + GGUF magic before the file is promoted. No silent downloads.
- llama.cpp serve lifecycle only drives a binary that is already on
  the machine (LLAMA_CPP_BINARY or llama-server on PATH). Absent
  binary = honest "not installed" state; Sangam never downloads one.
  The server binds 127.0.0.1 only, and stop only ever terminates the
  process Sangam itself started.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import quote

import httpx

from . import model_fit
from .config import clean_base_url, settings
from .http_client import async_client  # P9-PERF: shared SSL context
from .python_child import no_window_kwargs

# ------------------------------------------------------------------- specs

# kind: "ollama" (native /api/tags) or "openai" (/v1/models shape).
# fingerprint: (path relative to server root, keys any of which must be
# present in the JSON reply) — required=True means the engine is only
# claimed when the fingerprint answers (shared default ports).
ENGINE_SPECS: list[dict] = [
    {"id": "ollama", "label": "Ollama", "setting": "OLLAMA_BASE_URL",
     "kind": "ollama",
     "hint": "Start it with `ollama serve` and download a model."},
    {"id": "lm-studio", "label": "LM Studio", "setting": "LM_STUDIO_BASE_URL",
     "kind": "openai",
     "hint": "Start LM Studio, load a model, and enable its local server."},
    {"id": "llama-cpp", "label": "llama.cpp server", "setting": "LLAMA_CPP_BASE_URL",
     "kind": "openai", "fingerprint": ("/props", ("default_generation_settings",
                                                 "total_slots", "model_path")),
     "require_fingerprint": True,
     "hint": "Run `llama-server -m <model.gguf>` (or start one below if the binary is present)."},
    {"id": "vllm", "label": "vLLM", "setting": "VLLM_BASE_URL",
     "kind": "openai",
     "hint": "Start a vLLM OpenAI-compatible server for the model first."},
    {"id": "jan", "label": "Jan", "setting": "JAN_BASE_URL",
     "kind": "openai",
     "hint": "Open Jan, start a model, and enable its local API server (port 1337)."},
    {"id": "gpt4all", "label": "GPT4All", "setting": "GPT4ALL_BASE_URL",
     "kind": "openai",
     "hint": "Open GPT4All and enable its local server (Settings, port 4891)."},
    {"id": "koboldcpp", "label": "KoboldCpp", "setting": "KOBOLDCPP_BASE_URL",
     "kind": "openai", "fingerprint": ("/api/v1/model", ("result",)),
     "require_fingerprint": False,
     "hint": "Run KoboldCpp with a model loaded (its API listens on port 5001)."},
    {"id": "text-gen-webui", "label": "text-generation-webui",
     "setting": "TEXT_GEN_WEBUI_BASE_URL", "kind": "openai",
     "hint": "Start text-generation-webui with the OpenAI extension enabled (port 5000)."},
    {"id": "localai", "label": "LocalAI", "setting": "LOCALAI_BASE_URL",
     "kind": "openai", "fingerprint": ("/readyz", ()),
     "require_fingerprint": True,
     "hint": "Start LocalAI (it shares llama.cpp's default port 8080; the /readyz fingerprint tells them apart)."},
    {"id": "mlx", "label": "MLX (mlx-lm)", "setting": "MLX_BASE_URL",
     "kind": "openai", "fingerprint": ("/health", ("status",)),
     "require_fingerprint": True,
     "hint": "On Apple Silicon, run `mlx_lm.server` (port 8080) "
     "and Sangam will find it here."},
    {"id": "docker-model-runner", "label": "Docker Model Runner",
     "setting": "DOCKER_MODEL_RUNNER_BASE_URL", "kind": "openai",
     "hint": "Enable Docker Model Runner in Docker Desktop and pull a model (`docker model pull`); it serves an OpenAI-compatible API on port 12434."},
]

SPECS_BY_ID = {s["id"]: s for s in ENGINE_SPECS}

MLX_DEFAULT_BASE = "http://localhost:8080/v1"


def engine_base(spec: dict) -> str | None:
    """Configured base URL for an engine, or None when not applicable
    (MLX off Apple Silicon with nothing explicitly configured)."""
    base = getattr(settings, spec["setting"], None)
    if spec["id"] == "mlx" and not base:
        if platform.system() == "Darwin" and platform.machine() == "arm64":
            return MLX_DEFAULT_BASE
        return None
    return clean_base_url(base) or None


def _root_url(base: str) -> str:
    return base[:-3] if base.endswith("/v1") else base


# ------------------------------------------------------- model identity/fit

_QUANT_RE = re.compile(
    r"(q[2-8](?:_[0-9a-z]+)?|iq[1-4]_[a-z]+|fp(?:16|32)|bf16|f16|f32|"
    r"awq|gptq|exl2|gguf|mlx(?:-[0-9]+bit)?|[0-9]+bit)", re.IGNORECASE)
_SUFFIX_TOKENS = {"instruct", "chat", "it", "gguf", "mlx", "awq", "gptq",
                  "exl2", "latest", "model"}


def quant_from_name(name: str) -> str | None:
    m = _QUANT_RE.search(name or "")
    return m.group(1).upper() if m else None


def normalize_model_key(name: str) -> str:
    """Identity key linking the same model across engines.

    ``llama3.1:8b`` (Ollama), ``meta-llama/Llama-3.1-8B-Instruct``
    (vLLM) and ``Llama-3.1-8B-Instruct-Q4_K_M.gguf`` (LM Studio) all
    normalise to ``llama318b``: publisher, quant, format and
    instruct/chat suffixes are stripped; family, version and size —
    the things that make it a different model — are kept.
    """
    base = (name or "").rsplit("::", 1)[-1]
    base = base.rsplit("/", 1)[-1]
    base = re.sub(r"\.(gguf|safetensors|bin|mlx)$", "", base, flags=re.IGNORECASE)
    base = base.split(":")[0] + (" " + base.split(":", 1)[1] if ":" in base else "")
    tokens = [t for t in re.split(r"[^a-z0-9.]+", base.lower()) if t]
    kept: list[str] = []
    prev_was_quant = False
    for tok in tokens:
        if tok in _SUFFIX_TOKENS:
            continue
        if _QUANT_RE.fullmatch(tok):
            prev_was_quant = True
            continue
        # "q4_k_m" arrives as q4/k/m — drop the quant's fragments too.
        if prev_was_quant and tok in {"k", "m", "s", "xs", "xl", "0", "1"}:
            continue
        prev_was_quant = False
        kept.append(tok)
    # Drop a trailing bare quant fragment sequence (q4 k m -> q4 kept
    # above only if it full-matched; q4 alone full-matches, so gone).
    return re.sub(r"[^a-z0-9]", "", "".join(kept))


def _params_from_name(name: str) -> float | None:
    m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", (name or "").lower())
    return float(m.group(1)) if m else None


_QUANT_TO_CATALOGUE = {
    "Q8": "Q8_0", "Q8_0": "Q8_0", "Q6": "Q6_K", "Q6_K": "Q6_K",
    "Q5": "Q5_K", "Q5_K": "Q5_K", "Q4": "Q4_K", "Q4_K": "Q4_K",
    "Q3": "Q3_K", "Q3_K": "Q3_K", "FP16": "FP16", "F16": "FP16",
    "BF16": "BF16", "FP32": "FP32", "F32": "FP32",
    "AWQ": "AWQ-4bit", "GPTQ": "GPTQ-4bit", "EXL2": "EXL2-4bpw",
}


def estimate_model_memory_gb(name: str, size_bytes: int | None) -> tuple[float | None, str]:
    """(estimated resident GB, source). Engine-reported size wins;
    else catalogue/parameter estimate, labelled; else (None, unknown).
    Adds the shared runtime overhead allowance from model_fit."""
    if size_bytes:
        return round(size_bytes / 1e9 + model_fit.OVERHEAD_GB, 2), "engine-reported size"
    entry, match = model_fit.match_catalogue_entry(name)
    quant = _QUANT_TO_CATALOGUE.get(quant_from_name(name) or "", "Q4_K")
    if entry is not None:
        est = model_fit.estimate_memory_gb(
            entry["params_b"], quant, entry["layers"], entry["hidden"], 8192)
        return round(est, 2), f"catalogue estimate ({match} match: {entry['id']})"
    params = _params_from_name(name)
    if params:
        bpp = model_fit.BYTES_PER_PARAM.get(quant, 0.59)
        return round(params * bpp + model_fit.OVERHEAD_GB, 2), \
            f"parameter-count estimate ({params}B at {quant})"
    return None, "unknown — engine reported no size and the name carries no size"


def fit_mark(name: str, size_bytes: int | None, hardware: dict) -> dict:
    """Hardware-fit mark for one model instance/file.

    marks: fits_gpu | fits_unified | cpu_offload | fits_ram_cpu |
    too_big | unknown. cpu_offload carries the explicit
    "runs partly on CPU" notice + estimated CPU share.
    """
    est, source = estimate_model_memory_gb(name, size_bytes)
    vram = hardware.get("vram_gb")
    ram = hardware.get("ram_gb")
    unified = hardware.get("vram_status") == "unified"
    out: dict = {"est_memory_gb": est, "size_source": source,
                 "mark": "unknown", "notice": "", "cpu_offload_percent": None}
    if est is None:
        out["notice"] = "Size unknown — fit cannot be judged for this model."
        return out
    if unified and ram:
        if est <= ram:
            out.update(mark="fits_unified",
                       notice="Fits in unified memory (shared with system RAM).")
        else:
            out.update(mark="too_big",
                       notice=f"Needs ~{est} GB but this machine has {ram} GB unified memory.")
        return out
    if vram:
        if est <= vram:
            out.update(mark="fits_gpu", notice=f"Fits in VRAM ({vram} GB).")
        elif (hardware.get("gpu_count", 0) > 1
              and hardware.get("total_vram_gb")
              and est <= hardware["total_vram_gb"]):
            out.update(
                mark="fits_multi_gpu",
                notice=(f"Needs ~{est} GB — more than one GPU's {vram} GB, "
                        f"but fits split across {hardware['gpu_count']} GPUs "
                        f"({hardware['total_vram_gb']} GB total). The engine "
                        "must support multi-GPU split (tensor/pipeline "
                        "parallel); a single-GPU engine cannot run it."))
        elif ram and est <= ram:
            pct = round(100 * (est - vram) / est)
            out.update(
                mark="cpu_offload", cpu_offload_percent=pct,
                notice=(f"Runs partly on CPU: needs ~{est} GB, VRAM is {vram} GB, "
                        f"so roughly {pct}% of the model spills to system RAM/CPU "
                        "and generation will be slower."))
        else:
            out.update(mark="too_big",
                       notice=(f"Needs ~{est} GB; VRAM is {vram} GB"
                               + (f" and RAM is {ram} GB." if ram else ".")))
        return out
    if ram:
        if est <= ram:
            out.update(mark="fits_ram_cpu",
                       notice=("VRAM unknown on this machine; fits in RAM, so it "
                               "will run partly or entirely on CPU."))
        else:
            out.update(mark="too_big",
                       notice=f"Needs ~{est} GB but this machine has {ram} GB RAM.")
        return out
    out["notice"] = "Hardware memory could not be detected — fit unknown."
    return out


def link_models(engines: dict) -> list[dict]:
    """Group model instances across engines by normalised identity.

    Only groups served by 2+ engines (or 2+ instances) are returned —
    those are the duplicates worth surfacing. ``duplicate_bytes`` is
    the disk held by copies beyond the smallest known copy, when
    sizes are known; never guessed when they are not.
    """
    groups: dict[str, list[dict]] = {}
    for engine_id, info in engines.items():
        for model in info.get("models") or []:
            if not isinstance(model, dict):
                continue
            key = model.get("link_key") or normalize_model_key(model.get("id") or "")
            if not key:
                continue
            groups.setdefault(key, []).append({
                "engine": engine_id,
                "engine_label": info.get("label", engine_id),
                "model_id": model.get("id"),
                "size_bytes": model.get("size_bytes"),
                "quant": model.get("quant"),
                "fit_mark": (model.get("fit") or {}).get("mark"),
            })
    linked = []
    for key, instances in groups.items():
        engine_ids = sorted({i["engine"] for i in instances})
        if len(instances) < 2:
            continue
        sizes = sorted(i["size_bytes"] for i in instances if i["size_bytes"])
        duplicate_bytes = (sum(sizes) - sizes[0]) if len(sizes) >= 2 else None
        display = min((str(i["model_id"]) for i in instances), key=len)
        linked.append({
            "link_key": key,
            "display_name": display,
            "engines": engine_ids,
            "instances": instances,
            "instance_count": len(instances),
            "duplicate_bytes": duplicate_bytes,
            "note": (f"Same model served by {len(engine_ids)} engines "
                     f"({', '.join(engine_ids)}) — linked, not copied; "
                     "removing a duplicate is your call in that engine."),
        })
    linked.sort(key=lambda g: (-g["instance_count"], g["link_key"]))
    return linked


# ------------------------------------------------------------------ probing

def _instance(model_id: str, size_bytes=None, quant=None,
              params_b=None, context=None) -> dict:
    return {
        "id": model_id,
        "size_bytes": int(size_bytes) if isinstance(size_bytes, (int, float)) and size_bytes else None,
        "quant": quant or quant_from_name(model_id),
        "params_b": params_b or _params_from_name(model_id),
        "context": context,
        "link_key": normalize_model_key(model_id),
    }


def _parse_models(spec: dict, payload) -> list[dict]:
    models: list[dict] = []
    if not isinstance(payload, dict):
        return models
    if spec["kind"] == "ollama":
        for m in payload.get("models") or []:
            if not isinstance(m, dict) or not m.get("name"):
                continue
            details = m.get("details") or {}
            models.append(_instance(
                str(m["name"]), size_bytes=m.get("size"),
                quant=details.get("quantization_level"),
                params_b=_params_from_name(str(details.get("parameter_size") or ""))))
        return models
    for m in payload.get("data") or []:
        if isinstance(m, str):
            models.append(_instance(m))
            continue
        if not isinstance(m, dict) or not m.get("id"):
            continue
        meta = m.get("meta") if isinstance(m.get("meta"), dict) else {}
        size = m.get("size") or m.get("size_bytes") or meta.get("size")
        context = m.get("context_length") or m.get("max_model_len") or meta.get("n_ctx")
        models.append(_instance(str(m["id"]), size_bytes=size, context=context))
    return models


def _is_local_url(url: str) -> bool:
    host = re.sub(r"^https?://", "", url).split("/")[0].split(":")[0]
    return host in ("localhost", "127.0.0.1", "::1", "[::1]")


async def _probe_one(spec: dict, hardware: dict, timeout: float = 2.5) -> dict:
    base = engine_base(spec)
    out: dict = {"id": spec["id"], "label": spec["label"], "base_url": base,
                 "reachable": False, "status": "unreachable", "models": [],
                 "model_count": 0, "error": None, "hint": spec["hint"],
                 "fingerprint": "not_checked"}
    if base is None:
        out.update(status="not_applicable",
                   # P51B15-B: plain state, no env-var name.
                   error="MLX runs on Apple Silicon only, so it is "
                         "not available on this computer.")
        return out
    models_url = (f"{base}/api/tags" if spec["kind"] == "ollama"
                  else f"{base}/models")
    try:
        async with async_client(timeout=timeout, trust_env=False) as client:
            resp = await client.get(models_url)
            resp.raise_for_status()
            models = _parse_models(spec, resp.json())
            fingerprint = spec.get("fingerprint")
            if fingerprint:
                path, keys = fingerprint
                try:
                    fp = await client.get(f"{_root_url(base)}{path}")
                    ok = fp.status_code < 400
                    if ok and keys:
                        body = fp.json()
                        ok = isinstance(body, dict) and any(k in body for k in keys)
                    out["fingerprint"] = "verified" if ok else "failed"
                except Exception:  # noqa: BLE001 — fingerprint absence is data
                    out["fingerprint"] = "failed"
            else:
                out["fingerprint"] = "not_required"
    except Exception as exc:  # noqa: BLE001 — unreachable is the honest state
        out["error"] = str(exc)[:200]
        return out
    if spec.get("require_fingerprint") and out["fingerprint"] != "verified":
        out.update(
            status="unidentified",
            error=(f"Something answers at {base} but the {spec['label']} "
                   "fingerprint did not confirm it — another engine may own "
                   "this port, so it is not claimed as "
                   f"{spec['label']}."))
        return out
    for model in models:
        model["fit"] = fit_mark(model["id"], model["size_bytes"], hardware)
    out.update(reachable=True, status="reachable", models=models,
               model_count=len(models))
    return out


async def detect_local_engines(hardware: dict) -> dict:
    """Probe every known local engine concurrently (2.5 s cap each)."""
    results = await asyncio.gather(
        *(_probe_one(spec, hardware) for spec in ENGINE_SPECS))
    engines = {r["id"]: r for r in results}
    return {
        "engines": engines,
        "linked_models": link_models(engines),
        "reachable_count": sum(1 for r in results if r["reachable"]),
        "probed_count": len(results),
        "note": ("Detection only probes servers you already run — Sangam "
                 "bundles and installs no inference engine."),
    }


# ------------------------------------------------------------- HF downloads

_REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*$")


def validate_repo(repo: str) -> str:
    repo = (repo or "").strip()
    # Accept a pasted URL, keep only owner/name.
    repo = re.sub(r"^https?://huggingface\.co/", "", repo).strip("/")
    repo = repo.split("/tree/")[0].split("/resolve/")[0]
    if not _REPO_RE.match(repo) or ".." in repo:
        raise ValueError("Enter a Hugging Face repo as owner/name (e.g. bartowski/Llama-3.1-8B-Instruct-GGUF).")
    return repo


def validate_filename(filename: str) -> str:
    raw = (filename or "").strip()
    if raw.startswith(("/", "\\")):
        raise ValueError("Filename must be a .gguf file inside the repo (no parent paths).")
    name = raw.strip("/")
    parts = name.split("/")
    if (not name.lower().endswith(".gguf") or ".." in parts
            or any(not p or p.startswith(".") for p in parts)
            or "\\" in name):
        raise ValueError("Filename must be a .gguf file inside the repo (no parent paths).")
    return name


def hf_base() -> str:
    return (settings.HF_BASE_URL or "https://huggingface.co").rstrip("/")


def _hf_headers() -> dict:
    token = getattr(settings, "HF_TOKEN", None)
    return {"Authorization": f"Bearer {token}"} if token else {}


def parse_hf_files(payload, hardware: dict) -> list[dict]:
    """GGUF files of a repo (from /api/models/{repo}?blobs=true) with
    size, quant and fit mark each. Non-GGUF files are not offered —
    the local serve path is GGUF/llama.cpp-shaped."""
    files = []
    for sib in (payload or {}).get("siblings") or []:
        if not isinstance(sib, dict):
            continue
        name = sib.get("rfilename") or ""
        if not name.lower().endswith(".gguf"):
            continue
        lfs = sib.get("lfs") if isinstance(sib.get("lfs"), dict) else {}
        size = sib.get("size") or lfs.get("size")
        sha = lfs.get("oid") or sib.get("sha256")
        files.append({
            "filename": name,
            "size_bytes": int(size) if isinstance(size, (int, float)) and size else None,
            "sha256": sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) else None,
            "quant": quant_from_name(name),
            "fit": fit_mark(name, int(size) if size else None, hardware),
        })
    files.sort(key=lambda f: f["size_bytes"] or 0)
    return files


def recommend_hf_file(files: list[dict]) -> dict | None:
    """Largest quant that fits the GPU/unified memory; else largest
    that fits RAM with CPU offload; else None (nothing fits — the
    caller must say so, not silently pick the smallest)."""
    for marks in (("fits_gpu", "fits_unified", "fits_multi_gpu"),
                  ("cpu_offload", "fits_ram_cpu")):
        fitting = [f for f in files if f["fit"]["mark"] in marks]
        if fitting:
            return max(fitting, key=lambda f: f["size_bytes"] or 0)
    return None


async def inspect_hf_repo(repo: str, hardware: dict) -> dict:
    repo = validate_repo(repo)
    url = f"{hf_base()}/api/models/{quote(repo, safe='/')}"
    async with async_client(timeout=20, follow_redirects=True,
                                 trust_env=not _is_local_url(hf_base())) as client:
        # FIX7-SEC: stream with a body cap — resp.json() buffered a
        # hostile/broken mirror's whole reply into memory first.
        async with client.stream(
                "GET", url, params={"blobs": "true"},
                headers=_hf_headers()) as resp:
            if resp.status_code == 404:
                raise LookupError(f"Repo not found (or gated without a token): {repo}")
            resp.raise_for_status()
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > 10 * 1024 * 1024:
                    raise ValueError(
                        "Hugging Face repo listing is too large to read "
                        "(over 10 MB).")
            import json as _json

            try:
                payload = _json.loads(bytes(body))
            except (ValueError, RecursionError):
                raise ValueError(
                    "Hugging Face repo listing was unreadable.") from None
            if not isinstance(payload, dict):
                raise ValueError(
                    "Hugging Face repo listing was unreadable.")
    files = parse_hf_files(payload, hardware)
    recommended = recommend_hf_file(files)
    # P8-MISC-1 per-model licence: from the repo's own cardData/tags,
    # never invented — absent licence says so plainly.
    card = payload.get("cardData") if isinstance(payload.get("cardData"), dict) else {}
    licence = card.get("license") or payload.get("license")
    if isinstance(licence, list):
        licence = ", ".join(str(x) for x in licence)
    if not licence:
        tag_lic = [t.split(":", 1)[1] for t in (payload.get("tags") or [])
                   if isinstance(t, str) and t.startswith("license:")]
        licence = ", ".join(tag_lic) or None
    return {
        "repo": repo,
        "license": licence,
        "license_note": ("Licence as published in the repo card — verify "
                         "before commercial use." if licence else
                         "No licence published in this repo card — check "
                         "the model card before using or sharing it."),
        "files": files,
        "recommended_filename": recommended["filename"] if recommended else None,
        "note": ("Fit marks use published file sizes + runtime overhead. "
                 "Nothing is downloaded by inspecting."
                 if files else
                 "No .gguf files in this repo — the local download path serves GGUF quants."),
    }


def local_models_dir() -> Path:
    path = Path(settings.LOCAL_MODELS_DIR)
    path.mkdir(parents=True, exist_ok=True)
    return path


def list_local_files(hardware: dict) -> list[dict]:
    out = []
    for path in sorted(local_models_dir().glob("*.gguf")):
        size = path.stat().st_size
        out.append({
            "filename": path.name, "path": str(path), "size_bytes": size,
            "quant": quant_from_name(path.name),
            "link_key": normalize_model_key(path.name),
            "fit": fit_mark(path.name, size, hardware),
        })
    return out


class DownloadCancelled(Exception):
    pass


def download_hf_file(repo: str, filename: str, dest_dir: Path,
                     expected_size: int | None = None,
                     expected_sha256: str | None = None,
                     progress=None, cancelled=None) -> dict:
    """Resumable, verified GGUF download (sync; run in a thread).

    Resume: an existing .part sends Range; a 200 (range ignored)
    restarts cleanly, a 206 appends, a 416 with a complete .part goes
    straight to verification. Verify: size (when known), SHA-256
    (when published), GGUF magic. Only then is .part promoted.
    """
    repo = validate_repo(repo)
    filename = validate_filename(filename)
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    final = dest_dir / Path(filename).name
    part = final.with_suffix(final.suffix + ".part")

    def _verify(path: Path) -> None:
        size = path.stat().st_size
        if expected_size and size != expected_size:
            raise ValueError(f"Downloaded size {size} does not match published size {expected_size}.")
        with path.open("rb") as fh:
            magic = fh.read(4)
        if magic != b"GGUF":
            raise ValueError("Downloaded file is not a GGUF model (bad magic bytes).")
        if expected_sha256:
            digest = hashlib.sha256()
            with path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    digest.update(chunk)
            if digest.hexdigest() != expected_sha256:
                raise ValueError("SHA-256 mismatch — the downloaded file is corrupt and was discarded.")

    if final.exists() and expected_size and final.stat().st_size == expected_size:
        _verify(final)
        return {"path": str(final), "filename": final.name,
                "size_bytes": final.stat().st_size, "already_downloaded": True,
                "resumed_from_bytes": 0}

    url = f"{hf_base()}/{quote(repo, safe='/')}/resolve/main/{quote(filename, safe='/')}"
    resumed = part.stat().st_size if part.exists() else 0
    if expected_size and resumed > expected_size:
        part.unlink()
        resumed = 0
    headers = dict(_hf_headers())
    if resumed:
        headers["Range"] = f"bytes={resumed}-"
    with httpx.stream("GET", url, headers=headers, timeout=3600,
                      follow_redirects=True,
                      trust_env=not _is_local_url(hf_base())) as resp:
        if resp.status_code == 416 and resumed:
            pass  # .part already complete; verify below
        else:
            resp.raise_for_status()
            if resumed and resp.status_code == 200:
                resumed = 0  # server ignored Range; restart cleanly
            mode = "ab" if resumed and resp.status_code == 206 else "wb"
            done = resumed if mode == "ab" else 0
            with part.open(mode) as fh:
                for chunk in resp.iter_bytes(1024 * 256):
                    if cancelled and cancelled():
                        raise DownloadCancelled("Download cancelled; the partial file is kept for resume.")
                    fh.write(chunk)
                    done += len(chunk)
                    # FIX7-SEC: stop at the published size — a server
                    # streaming past it (or forever, when no size was
                    # published the free-disk check cannot bound it)
                    # must not fill the disk before verification.
                    if expected_size and done > expected_size:
                        fh.close()
                        part.unlink(missing_ok=True)
                        raise ValueError(
                            "Downloaded more than the published size "
                            f"({expected_size} bytes); stopped and the "
                            "partial file was discarded.")
                    if progress:
                        progress(done, expected_size)
    try:
        _verify(part)
    except ValueError:
        # A complete-but-corrupt file must not poison future resumes.
        if expected_size and part.exists() and part.stat().st_size >= expected_size:
            part.unlink(missing_ok=True)
        raise
    part.replace(final)
    return {"path": str(final), "filename": final.name,
            "size_bytes": final.stat().st_size, "already_downloaded": False,
            "resumed_from_bytes": resumed}


# -------------------------------------------------------- llama.cpp serving

_BINARY_NAMES = ("llama-server", "llama.cpp-server")


def find_llama_binary() -> tuple[str | None, str]:
    """(path, reason). Configured binary wins and is never silently
    replaced; otherwise PATH lookup. Absent is an honest state."""
    # P51B94-A: runtime-mutated spaces-only binary counted
    # as configured and blocked the PATH lookup.
    configured = (getattr(settings, "LLAMA_CPP_BINARY", None) or "").strip() or None
    if configured:
        path = Path(configured)
        if path.is_file() and os.access(path, os.X_OK):
            # P51B16-B: these reasons are shown to the
            # customer; they named a raw environment
            # variable and PATH (the MLX twin was fixed in
            # batch 15). Plain words, honest next step.
            return str(path), "using the llama.cpp server you pointed Sangam to"
        return None, (f"The llama.cpp server location in your settings "
                      f"({configured}) is not an executable file. "
                      "Check that location, or clear it and Sangam "
                      "will look for the server itself.")
    for name in _BINARY_NAMES:
        found = shutil.which(name)
        if found:
            return found, f"found {name} on this computer"
    return None, ("No llama.cpp server program found on this "
                  "computer (Sangam looked for "
                  + " and ".join(_BINARY_NAMES)
                  + "). Install llama.cpp, or point Sangam to "
                  "its server in Settings. Sangam does not "
                  "bundle or download engines.")


class LlamaServerManager:
    """Owns at most one llama-server child process (the one Sangam
    started). Logs are a bounded tail; stop only touches our child."""

    def __init__(self):
        # RLock: start()/stop() return self.status() while holding it.
        self._lock = threading.RLock()
        self._proc: subprocess.Popen | None = None
        self._model_path: str | None = None
        self._port: int | None = None
        self._started_at: float | None = None
        self._logs: deque[str] = deque(maxlen=500)

    def _drain_logs(self, proc: subprocess.Popen) -> None:
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                self._logs.append(line.rstrip("\n")[:500])
        except Exception:  # noqa: BLE001 — log drain must never crash serving
            pass

    def status(self) -> dict:
        binary, reason = find_llama_binary()
        with self._lock:
            proc = self._proc
            running = proc is not None and proc.poll() is None
            return {
                "binary": binary,
                "binary_reason": reason,
                "available": binary is not None,
                "running": running,
                "pid": proc.pid if running else None,
                "model_path": self._model_path if running else None,
                "port": self._port if running else None,
                "base_url": f"http://127.0.0.1:{self._port}/v1" if running else None,
                "uptime_s": round(time.monotonic() - self._started_at, 1)
                if running and self._started_at else None,
                "exit_code": proc.poll() if proc is not None and not running else None,
            }

    def logs(self, lines: int = 100) -> list[str]:
        return list(self._logs)[-max(1, min(lines, 500)):]

    def start(self, model_path: str, port: int = 8080,
              context: int | None = None, gpu_layers: int | None = None) -> dict:
        binary, reason = find_llama_binary()
        if binary is None:
            raise FileNotFoundError(reason)
        model = Path(model_path)
        if not model.is_file() or model.suffix.lower() != ".gguf":
            raise ValueError(f"Model file not found or not a .gguf: {model_path}")
        if not (1024 <= int(port) <= 65535):
            raise ValueError("Port must be between 1024 and 65535.")
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                if self._model_path == str(model) and self._port == int(port):
                    return self.status()
                raise RuntimeError(
                    f"A llama.cpp server Sangam started is already running "
                    f"({self._model_path} on port {self._port}); stop it first.")
            with socket.socket() as sock:
                try:
                    sock.bind(("127.0.0.1", int(port)))
                except OSError as exc:
                    raise RuntimeError(
                        f"Port {port} is already in use by another process; "
                        "pick a free port (Sangam will not kill it).") from exc
            argv = [binary, "-m", str(model), "--host", "127.0.0.1",
                    "--port", str(int(port))]
            if context:
                argv += ["--ctx-size", str(int(context))]
            if gpu_layers is not None:
                argv += ["-ngl", str(int(gpu_layers))]
            self._logs.clear()
            self._logs.append(f"$ {' '.join(argv)}")
            self._proc = subprocess.Popen(
                argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1, **no_window_kwargs())
            self._model_path, self._port = str(model), int(port)
            self._started_at = time.monotonic()
            threading.Thread(target=self._drain_logs, args=(self._proc,),
                             daemon=True).start()
            return self.status()

    async def wait_healthy(self, timeout_s: float = 10.0) -> dict:
        """Poll /health until the server answers, dies, or times out.
        Timeout with a live process is 'starting', not failure."""
        deadline = time.monotonic() + max(0.0, min(timeout_s, 30.0))
        while True:
            status = self.status()
            if not status["running"]:
                status["health"] = "exited"
                return status
            try:
                async with async_client(timeout=2, trust_env=False) as client:
                    resp = await client.get(
                        f"http://127.0.0.1:{status['port']}/health")
                    if resp.status_code < 400:
                        status["health"] = "ok"
                        return status
            except Exception:  # noqa: BLE001 — not up yet
                pass
            if time.monotonic() >= deadline:
                status["health"] = "starting"
                return status
            await asyncio.sleep(0.25)

    def stop(self) -> dict:
        with self._lock:
            proc = self._proc
            if proc is None or proc.poll() is not None:
                self._proc = None
                return {**self.status(), "stopped": False,
                        "note": "No Sangam-started llama.cpp server was running."}
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
            self._proc = None
            return {**self.status(), "stopped": True}


LLAMA_SERVER = LlamaServerManager()


def storage_plan(engines: dict, local_files: list[dict],
                 free_bytes: int | None = None) -> dict:
    """Storage planner (P8-MISC-1): what local models hold on disk,
    what duplicates waste, and whether a planned download fits.

    Sizes are only counted when an engine/file reported them —
    unknown-size models are counted and named, never estimated into
    the total. Read-only: nothing is deleted or moved."""
    per_engine = []
    total_known = 0
    unknown = 0
    for engine_id, info in (engines or {}).items():
        models = info.get("models") or []
        known = sum(m["size_bytes"] for m in models if m.get("size_bytes"))
        unknown += sum(1 for m in models if not m.get("size_bytes"))
        total_known += known
        per_engine.append({
            "engine": engine_id, "label": info.get("label", engine_id),
            "reachable": bool(info.get("reachable")),
            "model_count": len(models), "known_bytes": known,
            "unknown_size_count": sum(1 for m in models
                                      if not m.get("size_bytes")),
        })
    local_bytes = sum(f.get("size_bytes") or 0 for f in local_files or [])
    linked = link_models(engines or {})
    duplicate_bytes = sum(g["duplicate_bytes"] or 0 for g in linked)
    if free_bytes is None:
        try:
            free_bytes = shutil.disk_usage(local_models_dir()).free
        except OSError:
            free_bytes = None
    return {
        "per_engine": per_engine,
        "engine_known_bytes": total_known,
        "local_files_bytes": local_bytes,
        "local_file_count": len(local_files or []),
        "total_known_bytes": total_known + local_bytes,
        "unknown_size_models": unknown,
        "duplicate_bytes": duplicate_bytes,
        "linked_models": linked,
        "free_disk_bytes": free_bytes,
        "note": ("Totals count only sizes engines/files reported; "
                 f"{unknown} model(s) reported no size and are excluded, "
                 "not estimated. Duplicate bytes are copies beyond the "
                 "smallest known copy of a linked model — removing one "
                 "is your call in that engine."),
    }
