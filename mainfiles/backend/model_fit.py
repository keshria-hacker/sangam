"""
backend/model_fit.py — model fit advisor (hardware-aware model scoring).

Answers "which model will actually run well on this machine?" with
honest, documented estimates — never fake measurements.

Memory maths (all sizes in GB, 1 GB = 1e9 bytes):
  weights_gb = params_billions * bytes_per_param(quant)
  kv_gb      = 2 * layers * hidden * context_tokens * kv_bytes / 1e9
               (factor 2 = keys + values; kv_bytes defaults to 2 = FP16,
               the usual KV-cache dtype regardless of weight quant)
  total_gb   = weights_gb + kv_gb + OVERHEAD_GB
  OVERHEAD_GB = 1.0 (runtime, tokenizer, fragmentation allowance)

Bytes per parameter (GGUF/AWQ/GPTQ/EXL2 estimates, not measurements):
  FP32 4.0, FP16/BF16 2.0, Q8_0 1.05, Q6_K 0.81, Q5_K 0.68,
  Q4_K 0.59, Q3_K 0.44, AWQ/GPTQ 4-bit 0.55, EXL2 4bpw 0.55,
  EXL2 3bpw 0.42, EXL2 2bpw 0.31. Values include per-block scales, so
  they are slightly above the raw bit-width (e.g. Q4_K is 0.5 raw).

VRAM honesty: VRAM is reported only when a GPU tool answers. Otherwise
vram is "unknown" — NEVER guessed. AMD GPUs report via rocm-smi;
Apple-Silicon unified memory reports as "unified" with vram equal to
RAM (shared memory, labelled as such): the RAM figure is the only
honest budget there, and fit is judged against RAM.

Catalogue: built-in estimates from public model-card sizes (parameter
counts, context lengths, quant availability). They are NOT live
measurements. Embeddings models are marked runnable=False: they are not
runnable as chat/generation models and are never recommended for a
generation use case.

Benchmarks: stored in a small SQL table (model_benchmarks, Batch 2
precedent). Token counts use the provider's usage field when present;
otherwise words are counted and the result is labelled
"estimated-words" — never presented as exact tokens.
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from typing import Any, AsyncGenerator

from .python_child import no_window_kwargs

# P39-PERF: tables live in the light model_fit_models module (startup
# registration must not compile this module); re-exported
# identical so existing importers are unchanged.
from .model_fit_models import (  # noqa: F401,E402
    ModelBenchmark,
)

OVERHEAD_GB = 1.0
KV_BYTES = 2.0  # FP16 KV cache

BYTES_PER_PARAM: dict[str, float] = {
    "FP32": 4.0,
    "FP16": 2.0,
    "BF16": 2.0,
    "Q8_0": 1.05,
    "Q6_K": 0.81,
    "Q5_K": 0.68,
    "Q4_K": 0.59,
    "Q3_K": 0.44,
    "AWQ-4bit": 0.55,
    "GPTQ-4bit": 0.55,
    "EXL2-4bpw": 0.55,
    "EXL2-3bpw": 0.42,
    "EXL2-2bpw": 0.31,
}

QUANT_PREFERENCE = ["Q4_K", "Q5_K", "Q6_K", "Q8_0", "FP16"]


def weights_gb(params_b: float, quant: str) -> float:
    bpp = BYTES_PER_PARAM.get(quant)
    if bpp is None:
        raise ValueError(f"Unknown quantization: {quant}")
    return params_b * bpp


def kv_cache_gb(layers: int, hidden: int, context: int, kv_bytes: float = KV_BYTES) -> float:
    return 2 * layers * hidden * context * kv_bytes / 1e9


def estimate_memory_gb(
    params_b: float, quant: str, layers: int, hidden: int, context: int,
    overhead_gb: float = OVERHEAD_GB,
) -> float:
    return weights_gb(params_b, quant) + kv_cache_gb(layers, hidden, context) + overhead_gb


# ---------------------------------------------------------------- hardware

def _cpu_model() -> str:
    model = platform.processor() or ""
    if not model and os.path.exists("/proc/cpuinfo"):
        try:
            for line in open("/proc/cpuinfo", encoding="utf-8", errors="ignore"):
                if line.startswith("model name"):
                    model = line.split(":", 1)[1].strip()
                    break
        except OSError:
            pass
    return model or "unknown"


def _ram_gb() -> float | None:
    try:
        import psutil  # type: ignore[import-not-found]

        return round(psutil.virtual_memory().total / 1e9, 2)
    except Exception:
        pass
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("MemTotal:"):
                    kb = int(line.split()[1])
                    return round(kb * 1024 / 1e9, 2)
    except (OSError, ValueError, IndexError):
        pass
    return None


def _nvidia_gpus(runner=subprocess.run) -> list[dict]:
    """GPUs reported by nvidia-smi (CUDA), with per-GPU name + VRAM.

    Parses ``name, memory.total`` lines; a bare number line (the old
    memory-only query shape) is kept as an unnamed GPU so callers that
    only asked for VRAM still get a number. Never guesses: no
    nvidia-smi, no GPUs.
    """
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    try:
        out = runner(
            [exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10,
            **no_window_kwargs(),
        )
    except Exception:
        return []
    gpus: list[dict] = []
    for raw in (out.stdout or "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if "," in line:
            name, _, mem = line.rpartition(",")
            name = name.strip()
        else:
            name, mem = "NVIDIA GPU", line
        try:
            vram = round(float(mem.strip()) / 1024, 2)
        except ValueError:
            continue
        gpus.append({"name": name, "vram_gb": vram, "backend": "cuda"})
    return gpus


def _rocm_gpus(runner=subprocess.run) -> list[dict]:
    """GPUs reported by rocm-smi (ROCm/AMD), with VRAM when parseable.

    Parses ``VRAM Total Memory (B)`` figures from ``--showmeminfo
    vram``; names come from ``--showproductname`` (``Card model:``)
    when available, else the honest fallback "AMD GPU". A rocm-smi
    that answers but reports no usable VRAM figure yields no GPUs —
    never a guessed number.
    """
    exe = shutil.which("rocm-smi")
    if not exe:
        return []
    try:
        out = runner([exe, "--showmeminfo", "vram"],
                     capture_output=True, text=True, timeout=10, **no_window_kwargs())
    except Exception:
        return []
    mem_bytes = [int(v) for v in re.findall(
        r"VRAM Total Memory \(B\):\s*(\d+)", out.stdout or "")]
    if not mem_bytes:
        return []
    names: list[str] = []
    try:
        prod = runner([exe, "--showproductname"],
                      capture_output=True, text=True, timeout=10, **no_window_kwargs())
        names = [m.strip() for m in re.findall(
            r"Card model:\s*(.+)", prod.stdout or "")]
    except Exception:
        names = []
    return [
        {"name": names[i] if i < len(names) and names[i] else "AMD GPU",
         "vram_gb": round(n / 1e9, 2), "backend": "rocm"}
        for i, n in enumerate(mem_bytes)
    ]


def _lspci_gpu_names(runner=subprocess.run) -> list[str]:
    """GPU names from lspci (names only — lspci reports no VRAM)."""
    exe = shutil.which("lspci")
    if not exe:
        return []
    try:
        out = runner([exe], capture_output=True, text=True, timeout=10, **no_window_kwargs())
    except Exception:
        return []
    names: list[str] = []
    for line in (out.stdout or "").splitlines():
        if re.search(r"(VGA|3D|Display) compatible controller", line):
            name = line.split(":", 2)[-1].strip()
            if name:
                names.append(name)
    return names


def _detect_gpus(runner=subprocess.run) -> list[dict]:
    """Full GPU inventory: discrete GPUs first, lspci names as a
    names-only fallback when no tool reported VRAM."""
    gpus = _nvidia_gpus(runner) + _rocm_gpus(runner)
    if gpus:
        return gpus
    return [{"name": n, "vram_gb": None, "backend": "unknown"}
            for n in _lspci_gpu_names(runner)]


def _vram_gb(runner=subprocess.run) -> tuple[str, float | None]:
    """Return (status, gb). status: 'nvidia' | 'rocm' | 'unified' | 'unknown'.

    Never guesses: without a GPU tool answering there is no VRAM number.
    Kept for the Batch 7 callers/tests; detect_hardware() is the
    richer inventory entry point.
    """
    gpus = _detect_gpus(runner)
    known = [g for g in gpus if g.get("vram_gb")]
    if known:
        backend = known[0]["backend"]
        return ("nvidia" if backend == "cuda" else backend,
                round(max(g["vram_gb"] for g in known), 2))
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        return "unified", None
    return "unknown", None


def detect_hardware(runner=subprocess.run) -> dict:
    """Detect host hardware with stdlib + platform tools only.

    Adds (P3-19) a ``gpus`` inventory and a ``backends`` list on top of
    the Batch 7 keys. Apple Silicon reports unified memory: ``vram_gb``
    equals RAM and ``vram_status`` is ``"unified"`` — shared memory,
    never presented as discrete VRAM.
    """
    ram = _ram_gb()
    gpus = _detect_gpus(runner)
    known = [g for g in gpus if g.get("vram_gb")]
    if known:
        vram_status = "nvidia" if known[0]["backend"] == "cuda" else known[0]["backend"]
        vram = round(max(g["vram_gb"] for g in known), 2)
    elif platform.system() == "Darwin" and platform.machine() == "arm64":
        vram_status, vram = "unified", ram
        if ram is not None:
            gpus = [{"name": "Apple Silicon (unified memory — shared with system RAM)",
                     "vram_gb": ram, "backend": "unified"}]
    else:
        vram_status, vram = "unknown", None
    backends = sorted({g["backend"] for g in gpus if g.get("backend")})
    # P8-MISC-1 multi-GPU: vram_gb stays the largest single GPU (the
    # no-split budget); total is the split-across-GPUs budget, only
    # meaningful with 2+ GPUs of one backend.
    total_vram = round(sum(g["vram_gb"] for g in known), 2) if known else None
    return {
        "cpu_count": os.cpu_count(),
        "cpu_model": _cpu_model(),
        "ram_gb": ram,
        "vram_status": vram_status,
        "vram_gb": vram,
        "total_vram_gb": total_vram,
        "gpu_count": len(gpus),
        "gpus": gpus,
        "backends": backends,
        "platform": platform.system(),
        "machine": platform.machine(),
    }


def available_memory_gb(hardware: dict) -> float | None:
    """Budget for fit checks: VRAM when known, else RAM."""
    if hardware.get("vram_gb"):
        return float(hardware["vram_gb"])
    if hardware.get("ram_gb"):
        return float(hardware["ram_gb"])
    return None


# ---------------------------------------------------------------- catalogue

# Each entry: public model-card sizes (estimates). layers/hidden are the
# published architecture figures used only for the KV-cache estimate.
CATALOGUE: list[dict] = [
    {"id": "llama-3.2-1b", "license": "Llama Community License", "name": "Llama 3.2 1B", "params_b": 1.24, "layers": 16, "hidden": 2048,
     "quants": ["Q4_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "llama-3.2-3b", "license": "Llama Community License", "name": "Llama 3.2 3B", "params_b": 3.21, "layers": 28, "hidden": 3072,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "llama-3.1-8b", "license": "Llama Community License", "name": "Llama 3.1 8B", "params_b": 8.03, "layers": 32, "hidden": 4096,
     "quants": ["Q4_K", "Q5_K", "Q6_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat", "code"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "mistral-7b", "license": "Apache-2.0", "name": "Mistral 7B", "params_b": 7.25, "layers": 32, "hidden": 4096,
     "quants": ["Q4_K", "Q5_K", "Q6_K", "Q8_0", "FP16"], "context": 32768, "use_cases": ["chat"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "qwen2.5-7b", "license": "Apache-2.0", "name": "Qwen 2.5 7B", "params_b": 7.62, "layers": 28, "hidden": 3584,
     "quants": ["Q4_K", "Q5_K", "Q6_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat", "code"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "qwen2.5-coder-7b", "license": "Apache-2.0", "name": "Qwen 2.5 Coder 7B", "params_b": 7.62, "layers": 28, "hidden": 3584,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 32768, "use_cases": ["code"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "starcoder2-7b", "license": "BigCode Open RAIL-M v1", "name": "StarCoder2 7B", "params_b": 7.0, "layers": 30, "hidden": 3840,
     "quants": ["Q4_K", "Q5_K", "Q8_0"], "context": 16384, "use_cases": ["code"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "gemma-2-9b", "license": "Gemma Terms of Use", "name": "Gemma 2 9B", "params_b": 9.24, "layers": 42, "hidden": 3584,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 8192, "use_cases": ["chat"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "mistral-nemo-12b", "license": "Apache-2.0", "name": "Mistral Nemo 12B", "params_b": 12.2, "layers": 40, "hidden": 5120,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "phi-4-14b", "license": "MIT", "name": "Phi-4 14B", "params_b": 14.66, "layers": 40, "hidden": 5120,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 16384, "use_cases": ["chat", "reasoning"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "qwen2.5-14b", "license": "Apache-2.0", "name": "Qwen 2.5 14B", "params_b": 14.77, "layers": 48, "hidden": 5120,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat", "code"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "gemma-2-27b", "license": "Gemma Terms of Use", "name": "Gemma 2 27B", "params_b": 27.23, "layers": 46, "hidden": 4608,
     "quants": ["Q4_K", "Q5_K", "Q8_0"], "context": 8192, "use_cases": ["chat", "reasoning"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "qwen2.5-32b", "license": "Apache-2.0", "name": "Qwen 2.5 32B", "params_b": 32.5, "layers": 64, "hidden": 5120,
     "quants": ["Q4_K", "Q5_K", "Q8_0"], "context": 131072, "use_cases": ["chat", "code", "reasoning"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "mixtral-8x7b", "license": "Apache-2.0", "name": "Mixtral 8x7B (MoE)", "params_b": 46.7, "active_params_b": 12.9, "layers": 32, "hidden": 4096,
     "quants": ["Q4_K", "Q5_K", "Q8_0"], "context": 32768, "use_cases": ["chat", "code"],
     "runnable": True, "source_note": "public model card sizes; MoE total params, active params per token are lower"},
    {"id": "llama-3.1-70b", "license": "Llama Community License", "name": "Llama 3.1 70B", "params_b": 70.6, "layers": 80, "hidden": 8192,
     "quants": ["Q4_K", "Q5_K", "Q8_0", "FP16"], "context": 131072, "use_cases": ["chat", "reasoning"],
     "runnable": True, "source_note": "public model card sizes"},
    {"id": "deepseek-r1-distill-qwen-7b", "license": "MIT (base model terms also apply)", "name": "DeepSeek R1 Distill Qwen 7B", "params_b": 7.62,
     "layers": 28, "hidden": 3584, "quants": ["Q4_K", "Q5_K", "Q8_0"],
     "context": 131072, "use_cases": ["reasoning"], "runnable": True,
     "source_note": "public model card sizes"},
    {"id": "nomic-embed-text", "license": "Apache-2.0", "name": "Nomic Embed Text", "params_b": 0.137, "layers": 12, "hidden": 768,
     "quants": ["FP16"], "context": 8192, "use_cases": ["embeddings"],
     "runnable": False, "source_note": "public model card sizes; embeddings-only, NOT runnable as a chat model"},
    {"id": "bge-large-en", "license": "MIT", "name": "BGE Large EN", "params_b": 0.335, "layers": 24, "hidden": 1024,
     "quants": ["FP16"], "context": 512, "use_cases": ["embeddings"],
     "runnable": False, "source_note": "public model card sizes; embeddings-only, NOT runnable as a chat model"},
]

_CATALOGUE_BY_ID = {e["id"]: e for e in CATALOGUE}


# P3-35 (cookbook): catalogue id -> Ollama library name, so a
# recommended row can be downloaded with one click. Catalogue ids
# (``llama-3.1-8b``) are NOT Ollama names (``llama3.1:8b``) — the
# mapping is explicit, from the public Ollama library; an entry
# with no known Ollama name maps to None and the cookbook shows no
# Download button for it rather than guessing a name. Embeddings
# entries map too (nomic-embed-text ships in the Ollama library);
# bge-large-en has no Ollama library entry under that name, so it
# maps to None honestly.
OLLAMA_NAMES: dict[str, str] = {
    "llama-3.2-1b": "llama3.2:1b",
    "llama-3.2-3b": "llama3.2:3b",
    "llama-3.1-8b": "llama3.1:8b",
    "mistral-7b": "mistral:7b",
    "qwen2.5-7b": "qwen2.5:7b",
    "qwen2.5-coder-7b": "qwen2.5-coder:7b",
    "starcoder2-7b": "starcoder2:7b",
    "gemma-2-9b": "gemma2:9b",
    "mistral-nemo-12b": "mistral-nemo:12b",
    "phi-4-14b": "phi4:14b",
    "qwen2.5-14b": "qwen2.5:14b",
    "gemma-2-27b": "gemma2:27b",
    "qwen2.5-32b": "qwen2.5:32b",
    "mixtral-8x7b": "mixtral:8x7b",
    "llama-3.1-70b": "llama3.1:70b",
    "deepseek-r1-distill-qwen-7b": "deepseek-r1:7b",
    "nomic-embed-text": "nomic-embed-text",
}


def ollama_name_for_catalogue_id(entry_id: str) -> str | None:
    """Ollama library name for a catalogue entry, or None when the
    entry has no known Ollama name (never guessed)."""
    return OLLAMA_NAMES.get(entry_id)


def _speed_class(params_b: float) -> str:
    if params_b <= 3:
        return "fast"
    if params_b <= 9:
        return "balanced"
    if params_b <= 15:
        return "moderate"
    if params_b <= 33:
        return "slow"
    return "very-slow"


def _quality_class(params_b: float) -> str:
    if params_b >= 32:
        return "high"
    if params_b >= 8:
        return "good"
    if params_b >= 3:
        return "decent"
    return "basic"


def fit_score(
    params_b: float, quant: str, layers: int, hidden: int, context: int,
    budget_gb: float | None,
) -> dict:
    """Score one model+quant against a memory budget (RAM or VRAM)."""
    est = estimate_memory_gb(params_b, quant, layers, hidden, context)
    fits = budget_gb is not None and est <= budget_gb
    if budget_gb is None:
        bottleneck = "unknown budget — hardware memory could not be detected"
    elif fits:
        bottleneck = "none"
    elif weights_gb(params_b, quant) > budget_gb:
        bottleneck = "weights"
    else:
        bottleneck = "kv-cache"
    return {
        "est_memory_gb": round(est, 2),
        "fits": bool(fits),
        "bottleneck": bottleneck,
        "speed_class": _speed_class(params_b),
        "quality_class": _quality_class(params_b),
    }


# ------------------------------------------------------- Batch 13: weights
# per-use-case scoring weights (quality / speed / fit / context).
# Weights are SHOWN in every recommend() row, so a ranking can be
# audited — a different use case must be able to change the winner,
# and the caller can see why.
USE_CASE_WEIGHTS: dict[str, dict[str, float]] = {
    "chat": {"quality": 0.45, "speed": 0.30, "fit": 0.15, "context": 0.10},
    "general": {"quality": 0.45, "speed": 0.30, "fit": 0.15, "context": 0.10},
    "code": {"quality": 0.50, "speed": 0.20, "fit": 0.15, "context": 0.15},
    "reasoning": {"quality": 0.55, "speed": 0.15, "fit": 0.15, "context": 0.15},
}

ESTIMATION_CTX_CAP = 8192  # estimation-context cap (see below)
_SPEED_CLASS_SCORE = {"fast": 1.0, "balanced": 0.7, "moderate": 0.45,
                      "slow": 0.25, "very-slow": 0.1}
_QUALITY_CLASS_SCORE = {"basic": 0.25, "decent": 0.5, "good": 0.75, "high": 1.0}
MEASURED_TOK_S_CAP = 10000.0  # plausibility cap; above it, ignore


def estimate_speed_tok_s(params_b: float, quant: str,
                         bandwidth_gb_s: float | None = None) -> dict:
    """Bandwidth roofline speed ESTIMATE (labelled estimated, never
    measured): tok/s ~= bandwidth * 0.55 efficiency / bytes-per-token,
    where bytes-per-token is the weight bytes (params x bytes/param).
    Default bandwidth is a conservative 50 GB/s DDR figure when no
    GPU bandwidth is known — the estimate then describes CPU-class
    speeds, and the row says so. MoE models use total params here
    (active params per token are lower); the row carries a moe_note
    instead of a silently smaller number."""
    bpp = BYTES_PER_PARAM.get(quant, 0.59)
    bandwidth = bandwidth_gb_s if bandwidth_gb_s else 50.0
    tok_s = (bandwidth * 1e9 * 0.55) / max(params_b * bpp * 1e9, 1.0)
    return {"tok_per_s": round(tok_s, 2),
            "bandwidth_gb_s": bandwidth,
            "bandwidth_source": ("caller-supplied" if bandwidth_gb_s
                                 else "conservative DDR default (50 GB/s) — CPU-class estimate"),
            "source": "estimated"}


def weighted_score(entry: dict, fit: dict, weights: dict,
                   requested_context: int,
                   measured_tok_s: float | None = None) -> dict:
    """Weighted quality/speed/fit/context score (0..1 per dimension).

    - quality: from the param-count quality class (a class, not a
      measured quality — the row says so).
    - speed: measured tok/s when a plausible local benchmark exists
      (scaled against 100 tok/s as 'fast'), else the bandwidth
      estimate's speed class.
    - fit: 1.0 when it fits, 0.0 when it does not, 0.5 when the budget
      itself is unknown (no honest fits/does-not-fit verdict).
    - context: catalogue context vs requested context, capped at 1.
    A measured benchmark REPLACES the estimate and is marked
    measured; an implausible measurement (>10000 tok/s) is ignored
    and the estimate is used, with a note."""
    quality = _QUALITY_CLASS_SCORE[fit["quality_class"]]
    speed_source = "estimated"
    speed_note = ""
    if measured_tok_s is not None and 0 < measured_tok_s <= MEASURED_TOK_S_CAP:
        speed = min(1.0, measured_tok_s / 100.0)
        speed_source = "measured"
    elif measured_tok_s is not None:
        speed = _SPEED_CLASS_SCORE[fit["speed_class"]]
        if measured_tok_s > MEASURED_TOK_S_CAP:
            speed_note = (f"Measured {measured_tok_s} tok/s exceeds the "
                          f"{MEASURED_TOK_S_CAP:.0f} tok/s plausibility cap — ignored, estimate used.")
        else:
            # 0 / negative / NaN (e.g. a benchmark whose provider
            # returned no tokens): not over the cap, just unusable.
            speed_note = (f"Measured {measured_tok_s} tok/s is not a usable "
                          "measurement — ignored, estimate used.")
    else:
        speed = _SPEED_CLASS_SCORE[fit["speed_class"]]
    # Fit dimension: 1.0 when it fits, 0.0 when it does not, 0.5 when
    # the budget itself is unknown (neither fits nor fails honestly).
    fit_s = 1.0 if fit["fits"] else 0.0
    if fit["bottleneck"].startswith("unknown"):
        fit_s = 0.5
    context_s = min(1.0, entry["context"] / max(requested_context, 1))
    dims = {"quality": quality, "speed": round(speed, 3),
            "fit": fit_s, "context": round(context_s, 3)}
    total = sum(weights[d] * dims[d] for d in ("quality", "speed", "fit", "context"))
    return {"dimensions": dims, "weights": weights,
            "weighted_score": round(total, 4),
            "speed_source": speed_source, "speed_note": speed_note}


# ------------------------------------------------- P8-MISC-1 fit depth
# Backend compatibility per quant family. AWQ/GPTQ/EXL2 kernels are
# CUDA-shaped; MLX quants run only on Apple Silicon; GGUF runs
# anywhere llama.cpp/Ollama runs. An incompatible quant is shown
# non-runnable with the reason — never silently recommended.
QUANT_BACKENDS: dict[str, tuple[str, ...] | None] = {
    "AWQ-4bit": ("cuda",), "GPTQ-4bit": ("cuda",),
    "EXL2-4bpw": ("cuda",), "EXL2-3bpw": ("cuda",), "EXL2-2bpw": ("cuda",),
    "MLX-4bit": ("unified",), "MLX-8bit": ("unified",),
}
ALL_QUANTS = ["Q3_K", "Q4_K", "Q5_K", "Q6_K", "Q8_0", "FP16",
              "AWQ-4bit", "GPTQ-4bit", "EXL2-4bpw", "EXL2-3bpw"]


def quant_backend_ok(quant: str, hardware: dict) -> tuple[bool, str]:
    """(runnable on this hardware's backends, reason when not).
    Unknown backends (no GPU tool answered) never block GGUF and
    never claim CUDA: CUDA-only quants are non-runnable until a
    CUDA GPU is actually detected."""
    required = QUANT_BACKENDS.get(quant)
    if required is None:
        return True, ""
    backends = set(hardware.get("backends") or [])
    if hardware.get("vram_status") == "unified":
        backends.add("unified")
    if backends & set(required):
        return True, ""
    need = "an NVIDIA (CUDA) GPU" if required == ("cuda",) else "Apple Silicon"
    return False, (f"{quant} needs {need}; this machine reports "
                   f"{', '.join(sorted(backends)) or 'no GPU backend'} — "
                   "shown non-runnable, not recommended.")


def quant_options(entry: dict, hardware: dict, context: int) -> list[dict]:
    """Dynamic quant pick surface: every quant format for one model
    with memory estimate, fit, and backend compatibility. Catalogue
    quants are the published ones; AWQ/GPTQ/EXL2 rows are format
    estimates (a repo must actually publish that quant)."""
    budget = available_memory_gb(hardware)
    total = hardware.get("total_vram_gb")
    options = []
    for quant in ALL_QUANTS:
        est = estimate_memory_gb(entry["params_b"], quant,
                                 entry["layers"], entry["hidden"], context)
        ok, reason = quant_backend_ok(quant, hardware)
        options.append({
            "quant": quant,
            "est_memory_gb": round(est, 2),
            "fits": bool(ok and budget is not None and est <= budget),
            "fits_multi_gpu": bool(
                ok and total and hardware.get("gpu_count", 0) > 1
                and est <= total),
            "backend_ok": ok,
            "backend_note": reason,
            "published": quant in entry.get("quants", []),
        })
    return options


def offload_plan(entry: dict, quant: str, hardware: dict,
                 context: int = 8192) -> dict:
    """VRAM/RAM offload estimate: how many layers to put on GPU so
    weights+KV fit VRAM, the rest on CPU. Pure maths over the same
    documented estimates; KV-quant options show the saving. This is
    a plan, not a measurement — engines decide the real split."""
    weights = weights_gb(entry["params_b"], quant)
    kv = kv_cache_gb(entry["layers"], entry["hidden"], context)
    vram = hardware.get("vram_gb")
    total_vram = hardware.get("total_vram_gb")
    plan: dict = {
        "quant": quant, "weights_gb": round(weights, 2),
        "kv_cache_gb": round(kv, 2), "context": context,
        "kv_quant_options": [
            {"kv_dtype": name, "kv_cache_gb": round(
                kv_cache_gb(entry["layers"], entry["hidden"], context,
                            kv_bytes=b), 2)}
            for name, b in (("FP16", 2.0), ("Q8", 1.0), ("Q4", 0.5))],
        "gpu_layers": None, "total_layers": entry["layers"],
        "cpu_offload_percent": None, "note": "",
    }
    budget = total_vram if (total_vram and hardware.get("gpu_count", 0) > 1) else vram
    if not budget:
        plan["note"] = ("VRAM unknown on this machine — offload split "
                        "cannot be planned; the model would run on CPU/RAM.")
        return plan
    usable = max(0.0, budget - kv - OVERHEAD_GB)
    frac = min(1.0, usable / weights) if weights else 1.0
    plan["gpu_layers"] = int(entry["layers"] * frac)
    plan["cpu_offload_percent"] = round(100 * (1 - frac))
    plan["note"] = (
        f"Estimate: ~{plan['gpu_layers']}/{entry['layers']} layers on GPU "
        f"({budget} GB VRAM budget incl. KV+overhead), "
        f"~{plan['cpu_offload_percent']}% of weights on CPU. "
        "Pass gpu_layers to the engine; real split is the engine's call.")
    return plan


def simulated_hardware(ram_gb=None, vram_gb=None, gpus=None,
                       unified=False) -> dict:
    """What-if hardware in detect_hardware's shape, labelled
    simulated. gpus: [{name, vram_gb, backend}]."""
    gpu_rows = []
    for g in gpus or []:
        if isinstance(g, dict) and g.get("vram_gb"):
            gpu_rows.append({"name": str(g.get("name") or "Simulated GPU"),
                             "vram_gb": float(g["vram_gb"]),
                             "backend": str(g.get("backend") or "cuda")})
    if unified:
        return {"cpu_count": None, "cpu_model": "simulated",
                "ram_gb": ram_gb, "vram_status": "unified",
                "vram_gb": ram_gb, "total_vram_gb": ram_gb,
                "gpu_count": 1,
                "gpus": [{"name": "Simulated unified memory",
                          "vram_gb": ram_gb, "backend": "unified"}],
                "backends": ["unified"], "platform": "simulated",
                "machine": "simulated", "simulated": True}
    known = [g["vram_gb"] for g in gpu_rows]
    vram = max(known) if known else vram_gb
    if vram and not gpu_rows:
        gpu_rows = [{"name": "Simulated GPU", "vram_gb": float(vram),
                     "backend": "cuda"}]
        known = [float(vram)]
    return {"cpu_count": None, "cpu_model": "simulated",
            "ram_gb": ram_gb,
            "vram_status": "cuda" if vram else "unknown",
            "vram_gb": vram,
            "total_vram_gb": round(sum(known), 2) if known else None,
            "gpu_count": len(gpu_rows), "gpus": gpu_rows,
            "backends": sorted({g["backend"] for g in gpu_rows}),
            "platform": "simulated", "machine": "simulated",
            "simulated": True}


def cluster_fit(entry: dict, quant: str, machines: list[dict],
                context: int = 8192) -> dict:
    """Cluster fit across machines (estimate only): can the model
    split across these machines, what is each shard, what bottlenecks.
    No Ray/vLLM control — Sangam does not run other machines."""
    est = estimate_memory_gb(entry["params_b"], quant, entry["layers"],
                             entry["hidden"], context)
    rows = []
    for m in machines or []:
        if not isinstance(m, dict):
            continue
        vram = m.get("vram_gb") or 0
        ram = m.get("ram_gb") or 0
        rows.append({"name": str(m.get("name") or f"machine-{len(rows)+1}"),
                     "vram_gb": float(vram) if vram else None,
                     "ram_gb": float(ram) if ram else None,
                     "budget_gb": float(vram or ram or 0)})
    total = sum(r["budget_gb"] for r in rows)
    n = len(rows)
    shard = est / n if n else est
    warnings = []
    if n == 0:
        warnings.append("No machines given.")
    if n > 1 and entry["layers"] % n:
        warnings.append(
            f"{entry['layers']} layers do not divide evenly across {n} "
            "machines — pipeline split would be uneven (slowest stage "
            "sets the speed).")
    if n > 1:
        warnings.append(
            "Tensor-parallel split also needs the attention-head count "
            "to divide by the machine count; Sangam does not know it "
            "for this model, so validity is pipeline-split only.")
        warnings.append(
            "Interconnect speed (NVLink vs Ethernet) dominates real "
            "cluster speed and is not estimated here.")
    bottleneck = min(rows, key=lambda r: r["budget_gb"]) if rows else None
    fits = bool(rows) and total >= est and all(
        shard <= r["budget_gb"] for r in rows)
    return {
        "model": entry["id"], "quant": quant,
        "est_memory_gb": round(est, 2), "machines": rows,
        "total_budget_gb": round(total, 2),
        "shard_gb_each": round(shard, 2) if n else None,
        "fits": fits,
        "bottleneck_machine": bottleneck["name"] if bottleneck else None,
        "warnings": warnings,
        "note": ("Estimate only — Sangam does not start Ray/vLLM or "
                 "control other machines; this checks whether a split "
                 "could fit before you set one up."),
    }


def recommend(
    hardware: dict, use_case: str | None = None, max_context: int | None = None,
    benchmarks: dict[str, float] | None = None,
) -> list[dict]:
    """Rank the catalogue for this machine.

    For each model, the smallest quant that fits is chosen (Q4_K first);
    a model with no fitting quant is still listed, labelled fits=False,
    ranked below every fitting model. Non-runnable embeddings models are
    only returned for use_case='embeddings', never for generation.

    Batch 13: rows carry the weighted fit score (quality/speed/
    fit/context x per-use-case weights, weights shown) and a
    bandwidth speed estimate; a caller-supplied ``benchmarks``
    mapping (model_id -> measured tok/s) replaces the estimate and
    is marked measured. Sorting is fitting-first, then weighted
    score descending — a different use case can now change the
    winner, which fits-first-then-largest could not.
    Estimation-context honesty: the KV figure uses the requested
    context; when it exceeds the 8192-token estimation cap the
    row says the figure is an upper bound, not a capped estimate.
    """
    budget = available_memory_gb(hardware)
    context = max_context or 8192
    weights = USE_CASE_WEIGHTS.get(use_case or "general", USE_CASE_WEIGHTS["general"])
    benchmarks = benchmarks or {}
    rows: list[dict] = []
    for entry in CATALOGUE:
        if use_case:
            if use_case not in entry["use_cases"]:
                continue
        else:
            if not entry["runnable"]:
                continue
        if max_context and entry["context"] < max_context:
            continue
        chosen = None
        chosen_score = None
        for quant in QUANT_PREFERENCE:
            if quant not in entry["quants"]:
                continue
            score = fit_score(entry["params_b"], quant, entry["layers"],
                              entry["hidden"], context, budget)
            if score["fits"]:
                chosen, chosen_score = quant, score
                break
        if chosen is None:
            quant = "Q4_K" if "Q4_K" in entry["quants"] else entry["quants"][0]
            chosen, chosen_score = quant, fit_score(
                entry["params_b"], quant, entry["layers"], entry["hidden"], context, budget)
        measured = benchmarks.get(entry["id"])
        wscore = weighted_score(entry, chosen_score, weights, context,
                                measured_tok_s=measured)
        # P8-MISC-1 MoE: speed uses active params when known (memory
        # above stays total params — all experts must be resident).
        speed_est = estimate_speed_tok_s(
            entry.get("active_params_b") or entry["params_b"], chosen)
        is_moe = "MoE" in entry["name"]
        options = quant_options(entry, hardware, context)
        fitting = [o for o in options if o["fits"]]
        rows.append({
            "id": entry["id"],
            "name": entry["name"],
            # P3-35 (cookbook): the Ollama library name for one-click
            # download, or None when the entry has no known Ollama
            # name — the UI hides the Download button then.
            "ollama_model": ollama_name_for_catalogue_id(entry["id"]),
            "params_b": entry["params_b"],
            "quant": chosen,
            "context": entry["context"],
            "use_cases": entry["use_cases"],
            "runnable": entry["runnable"],
            "fits": chosen_score["fits"],
            "est_memory_gb": chosen_score["est_memory_gb"],
            "bottleneck": chosen_score["bottleneck"],
            "speed_class": chosen_score["speed_class"],
            "quality_class": chosen_score["quality_class"],
            "fits_label": "fits on this machine" if chosen_score["fits"]
                          else "does not fit on this machine",
            "source_note": entry["source_note"],
            "weights": weights,
            "dimensions": wscore["dimensions"],
            "weighted_score": wscore["weighted_score"],
            "speed_estimate_tok_s": speed_est["tok_per_s"],
            "speed_estimate_source": speed_est["source"],
            "speed_source": wscore["speed_source"],
            "speed_note": wscore["speed_note"] or speed_est["bandwidth_source"],
            "measured_tok_s": measured if wscore["speed_source"] == "measured" else None,
            "estimation_note": (
                "KV estimated at the full requested context; the estimator caps "
                "estimation at 8192 tokens, so this figure is an upper bound."
                if context > ESTIMATION_CTX_CAP else
                "KV estimated at the requested context (within the 8192-token estimation cap)."),
            "moe_note": ("MoE: total params shown; active params per token "
                         "are lower, so speed/quality figures are total-param "
                         "approximations.") if is_moe else "",
            "kernel_note": ("AWQ/GPTQ quant: some backends need a dequantising "
                            "fallback kernel — the scorer penalises this; Sangam "
                            "flags it instead of inventing a penalty.")
            if chosen in ("AWQ-4bit", "GPTQ-4bit") else "",
            # P8-MISC-1: licence (public model card — verify before
            # commercial use), dynamic quant options across formats,
            # largest-fitting (quality) and smallest-fitting (fastest)
            # picks, multi-GPU fit, and the offload plan for `chosen`.
            "license": entry.get("license", "See model card"),
            "license_note": "Public model-card licence; verify before commercial use.",
            "active_params_b": entry.get("active_params_b"),
            "quant_options": options,
            "recommended_quant": (max(fitting, key=lambda o: o["est_memory_gb"])["quant"]
                                  if fitting else None),
            "fastest_quant": (min(fitting, key=lambda o: o["est_memory_gb"])["quant"]
                              if fitting else None),
            "fits_multi_gpu": any(o["fits_multi_gpu"] for o in options),
            "offload_plan": offload_plan(entry, chosen, hardware, context),
        })
    rows.sort(key=lambda r: (not r["fits"], -r["weighted_score"], -r["params_b"]))
    return rows


# ------------------------------------------------- P3-19: provider models
# Score the models of Sangam's *configured* providers against this
# machine (llmfit idea: compatibility engine over the models you can
# actually use, not just a built-in catalogue). Local (Ollama) models
# are matched to catalogue entries; cloud models run on provider
# hardware, so local fit does not apply to them and their quality is
# NOT scored from a context window (weighted_score stays null).

# G6 honest labels: "mock" is the built-in test provider running
# on this computer (frontend provider info already says local) —
# it was labelled cloud here. "gateway" is a server on this
# computer that may itself route to a cloud model, so it is
# neither honestly local nor honestly cloud (see below).
LOCAL_PROVIDERS = {"ollama", "mock"}


def _normalize_model_name(name: str) -> str:
    """Strip provider prefixes/tags and punctuation for matching.

    ``ollama::ollama/llama3.1:8b`` -> ``llama318b``, which is also what
    catalogue id ``llama-3.1-8b`` normalises to.
    """
    base = name.rsplit("::", 1)[-1].rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9]", "", base.lower())


def _params_from_name(name: str) -> float | None:
    """Parameter count embedded in a model name (``:8b``, ``-7b``)."""
    m = re.search(r"(\d+(?:\.\d+)?)\s*b\b", name.lower())
    if not m:
        return None
    try:
        return float(m.group(1))
    except ValueError:
        return None


def match_catalogue_entry(model_name: str) -> tuple[dict | None, str]:
    """Match a provider model name to a catalogue entry.

    Returns (entry, match_type): ``"exact"`` when the normalised names
    agree, ``"size"`` when only the parameter count matches (nearest
    runnable entry within 1 B or 5%), else (None, ``"none"``).
    """
    norm = _normalize_model_name(model_name)
    for entry in CATALOGUE:
        if entry["runnable"] and _normalize_model_name(entry["id"]) == norm:
            return entry, "exact"
    size = _params_from_name(model_name)
    if size is not None:
        best, best_diff = None, None
        for entry in CATALOGUE:
            if not entry["runnable"]:
                continue
            diff = abs(entry["params_b"] - size)
            if diff <= max(1.0, size * 0.05) and (best_diff is None or diff < best_diff):
                best, best_diff = entry, diff
        if best is not None:
            return best, "size"
    return None, "none"


def score_provider_models(
    hardware: dict, models: list[dict],
    benchmarks: dict[str, float] | None = None,
    context: int = 8192,
) -> list[dict]:
    """Score configured-provider models against this machine.

    ``models`` are plain dicts (id, name, provider, provider_label,
    context_window, input/output price) — the route converts ModelInfo
    objects. Rows sort fitting local models first (weighted score
    desc), then non-fitting local, then unknown-size local, then
    remote (cloud) models. Cloud rows carry no weighted score and no
    fit verdict: they do not consume local memory.
    """
    budget = available_memory_gb(hardware)
    benchmarks = benchmarks or {}
    weights = USE_CASE_WEIGHTS["general"]
    rows: list[dict] = []
    for model in models:
        provider = str(model.get("provider") or "")
        # None = locality unknown (gateway): the UI must not
        # collapse it to "cloud" or "local".
        local = None if provider == "gateway" \
            else provider in LOCAL_PROVIDERS
        label = model.get("provider_label") or provider
        base: dict = {
            "id": model.get("id"),
            "name": model.get("name") or model.get("id"),
            "provider": provider,
            "provider_label": label,
            "local": local,
            "context_window": model.get("context_window"),
            "input_price_per_token_usd": model.get("input_price_per_token_usd"),
            "output_price_per_token_usd": model.get("output_price_per_token_usd"),
            "catalogue_id": None,
            "match_type": "none",
            "fits": None,
            "fits_label": "",
            "est_memory_gb": None,
            "quant": None,
            "dimensions": None,
            "weighted_score": None,
            "speed_source": None,
            "measured_tok_s": None,
            "speed_estimate_tok_s": None,
            "note": "",
        }
        if provider == "mock":
            base["fits"] = True
            base["fits_label"] = ("Built-in test model on this computer — "
                                  "no download or memory fit needed")
            base["note"] = ("Test model: replies are canned, not a real "
                            "AI model. Pick a local or cloud model for "
                            "real answers.")
            rows.append((2, 0.0, base))
            continue
        if not local:
            base["fits"] = "remote"
            if provider == "gateway":
                base["fits_label"] = ("Runs through your gateway — Sangam "
                                      "cannot see if it runs on this "
                                      "computer or online")
                base["note"] = ("Gateway model: no local fit verdict, "
                                "because the gateway decides where the "
                                "model actually runs.")
            else:
                base["fits_label"] = f"Runs on {label} hardware — no local memory needed"
                base["note"] = ("Cloud model: fit is judged on the provider's hardware, "
                                "not this machine. Quality is not scored from a context window.")
            rows.append((3, 0.0, base))
            continue
        entry, match_type = match_catalogue_entry(str(model.get("name") or model.get("id") or ""))
        base["match_type"] = match_type
        if entry is None:
            base["fits_label"] = "Size unknown — fit cannot be estimated"
            base["note"] = ("No catalogue entry matches this model name, so its memory "
                            "footprint is unknown. Run a benchmark to measure its real speed.")
            rows.append((2, 0.0, base))
            continue
        base["catalogue_id"] = entry["id"]
        chosen, chosen_score = None, None
        for quant in QUANT_PREFERENCE:
            if quant not in entry["quants"]:
                continue
            score = fit_score(entry["params_b"], quant, entry["layers"],
                              entry["hidden"], context, budget)
            if score["fits"]:
                chosen, chosen_score = quant, score
                break
        if chosen is None:
            quant = "Q4_K" if "Q4_K" in entry["quants"] else entry["quants"][0]
            chosen, chosen_score = quant, fit_score(
                entry["params_b"], quant, entry["layers"], entry["hidden"], context, budget)
        measured = benchmarks.get(entry["id"])
        wscore = weighted_score(entry, chosen_score, weights, context,
                                measured_tok_s=measured)
        speed_est = estimate_speed_tok_s(entry["params_b"], chosen)
        base.update({
            "fits": chosen_score["fits"],
            "fits_label": ("fits on this machine" if chosen_score["fits"]
                           else "does not fit on this machine"),
            "est_memory_gb": chosen_score["est_memory_gb"],
            "quant": chosen,
            "dimensions": wscore["dimensions"],
            "weighted_score": wscore["weighted_score"],
            "speed_source": wscore["speed_source"],
            "measured_tok_s": measured if wscore["speed_source"] == "measured" else None,
            "speed_estimate_tok_s": speed_est["tok_per_s"],
            "note": (f"Matched catalogue entry {entry['id']} ({match_type} match); "
                     f"quality/speed/fit/context scored as in the catalogue advisor."
                     if match_type == "size" else
                     f"Matched catalogue entry {entry['id']}; "
                     "quality/speed/fit/context scored as in the catalogue advisor."),
        })
        rows.append((0 if chosen_score["fits"] else 1,
                     wscore["weighted_score"], base))
    rows.sort(key=lambda r: (r[0], -r[1]))
    return [row for _, _, row in rows]


# ---------------------------------------------------------------- benchmarks

def _chunk_text(chunk: Any) -> str:
    if chunk is None:
        return ""
    if isinstance(chunk, str):
        return chunk
    if isinstance(chunk, dict):
        return str(chunk.get("text") or "")
    return str(getattr(chunk, "text", "") or "")


def _chunk_output_tokens(chunk: Any) -> int | None:
    usage = None
    if isinstance(chunk, dict):
        usage = chunk.get("usage")
    else:
        usage = getattr(chunk, "usage", None)
    if usage is None:
        return None
    if isinstance(usage, dict):
        val = usage.get("output_tokens")
    else:
        val = getattr(usage, "output_tokens", None)
    return val if isinstance(val, int) else None


async def run_benchmark(
    stream: AsyncGenerator[Any, None],
) -> dict:
    """Consume a provider stream, measuring TTFT + tok/s honestly.

    TTFT = time from stream start to the first non-empty text chunk.
    Tokens = provider usage output_tokens when any chunk carries it
    (last value wins); otherwise word count of the collected text,
    labelled token_source='estimated-words'.
    """
    started = time.monotonic()
    ttft: float | None = None
    text_parts: list[str] = []
    usage_tokens: int | None = None
    async for chunk in stream:
        text = _chunk_text(chunk)
        if text and ttft is None:
            ttft = time.monotonic() - started
        text_parts.append(text)
        tok = _chunk_output_tokens(chunk)
        if tok is not None:
            usage_tokens = tok
    duration = time.monotonic() - started
    full_text = "".join(text_parts)
    if usage_tokens is not None:
        tokens, source = usage_tokens, "provider-usage"
    else:
        tokens, source = len(full_text.split()), "estimated-words"
    gen_time = max(duration - (ttft or 0.0), 1e-9)
    return {
        "ttft_s": round(ttft, 3) if ttft is not None else None,
        "tokens": tokens,
        "duration_s": round(duration, 3),
        "tok_per_s": round(tokens / gen_time, 2) if tokens else 0.0,
        "token_source": source,
        "token_source_note": (
            "provider usage" if source == "provider-usage"
            else "estimated from text, provider gave no usage"
        ),
    }
