"""embeddings.py — tuned local embedding function (OPT-4, D-OPT4-1/2).

Why this module exists
----------------------
ChromaDB's stock ``ONNXMiniLM_L6_V2`` embedding function costs ~400 ms
per query on this machine, and the cost is NOT the ONNX run:

* the collection's ``DefaultEmbeddingFunction`` builds a **fresh
  ``ONNXMiniLM_L6_V2`` instance on every call**, so every
  ``col.query(query_texts=...)`` pays a fresh ``InferenceSession``
  creation (~290 ms, measured by cProfile: ``_bind_session`` 1.35 s /
  5 calls);
* the stock tokenizer pads every input to a fixed 256 tokens
  (``enable_padding(..., length=256)``), so a 3-word query runs a
  256-token forward pass at the default 4 threads (~90 ms — the worst
  setting on this 1.5-shared-CPU VM; threads=4 measured 94.6 ms vs
  37.8 ms @2 for the same padded input).

The tuned function below is the same model (all-MiniLM-L6-v2, same
weights, same tokenizer file, same mean-pool + L2-normalise math) with
three changes, each measured in ``~/workspace/sangam-optimise/opt4/``:

1. the ONNX session is created ONCE per process (single shared
   instance, cached ``model`` property);
2. dynamic batch-max padding instead of fixed 256 — a short query runs
   on its true ~8 tokens (single-query no-cache: 3.5 ms @2 threads vs
   ~98 ms stock through its own instance, ~400 ms through a
   collection). Numerically identical to stock: max |stock - tuned| =
   6.3e-09;
3. ``intra_op_num_threads=2`` / ``inter_op_num_threads=1`` (measured
   best here; env ``SANGAM_EMBED_THREADS`` overrides).

Plus a per-text LRU cache (default 1024 entries, env
``SANGAM_EMBED_CACHE_SIZE``, 0 disables): repeated queries cost
~0.0 ms, and one turn's recall embedding is reused by the same turn's
RAG call because both collections share this one instance.

Wiring (D-OPT4-1): product code NEVER passes this function to a
collection. ChromaDB 1.5.9 refuses a non-default EF on
``get_collection`` for any collection created with the default EF
(``ValueError: embedding function conflict``), so call sites pass
precomputed vectors instead — ``query_embeddings=`` /
``add(..., embeddings=...)`` — via the ``query_embedded`` /
``add_embedded`` helpers below, which fall back to the stock
``query_texts`` / plain ``add`` path when the tuned embedding fails
or the collection rejects precomputed vectors. No migration, no
reindex: the vectors are the same model.

Lazy imports (OPT-3): ``chromadb`` and ``numpy`` are imported on
first embedding use, never at module import — this module is safe to
import at startup.
"""

from __future__ import annotations

import logging
import os
import threading
from collections import OrderedDict
from typing import Any

logger = logging.getLogger(__name__)

# OPT-4 (D-OPT4-2): ONNX thread count for the single shared session.
# Measured on this VM (1.5 shared CPUs, 4 visible): single-query
# no-cache 3.8 ms @1 thread vs 3.5 ms @2; batch-100 348 ms @1 vs
# 297 ms @2; the stock default (4 threads) is worst (~95 ms for the
# padded-256 forward). Override with SANGAM_EMBED_THREADS.
def _env_int(name: str, default: int, lo: int, hi: int) -> int:
    """FIX25-BE: a typo'd env knob (``SANGAM_EMBED_THREADS=two``)
    crashed this module at import, taking every embedding caller
    down with it; an absurd cache size was an unbounded-memory
    knob. Bad values fall back to the default, range is clamped."""
    try:
        value = int(os.environ.get(name, "") or default)
    except (TypeError, ValueError):
        return default
    return max(lo, min(value, hi))


EMBED_THREADS = _env_int("SANGAM_EMBED_THREADS", 2, 1, 64)
# Per-text LRU cache size (entries). 1024 x 384 float32 ~= 1.6 MB of
# vectors. 0 disables the cache (honest cold-query measurement).
EMBED_CACHE_SIZE = _env_int("SANGAM_EMBED_CACHE_SIZE", 1024, 0, 65536)
# FIX25-BE: cache keys are the full texts. A 100k-char query/chunk
# retained as a key per entry made the "1.6 MB" cache unbounded in
# practice. Texts past this length embed normally, just uncached
# (the model truncates at 256 tokens anyway, so repeats of very
# long texts are rare and cheap to redo relative to retention).
EMBED_CACHE_MAX_TEXT_CHARS = 4096

# Phase 3 P3-64: the embedding identity the embedding-consistency
# guard (embedding_guard.py) compares against its recorded baseline.
# Changing either value is a model change: stored vectors must be
# re-embedded first (see the guard's migration note), never silently.
EMBEDDING_MODEL_NAME = "all-MiniLM-L6-v2"
EMBEDDING_MODEL_VERSION = "1"

_np: Any = None
_EF_CLASS: Any = None
_ef_instance: Any = None
# FIX25-BE: singleton construction race — two threads embedding
# first at once each built an EF (and later an ONNX session); one
# instance was silently overwritten/leaked.
_ef_lock = threading.Lock()


def _numpy() -> Any:
    """numpy, imported on first embedding use (not at startup)."""
    global _np  # noqa: PLW0603 — process-wide lazy singleton (cf. rag._client)
    if _np is None:
        import numpy as _np_mod  # noqa: PLC0415 — lazy, see module docstring

        _np = _np_mod
    return _np


def _ef_class() -> Any:
    """The tuned EF subclass, built on first use (chromadb is lazy)."""
    global _EF_CLASS  # noqa: PLW0603 — process-wide lazy singleton (cf. rag._client)
    if _EF_CLASS is not None:
        return _EF_CLASS
    from chromadb.utils.embedding_functions import (  # noqa: PLC0415 — lazy, see module docstring
        ONNXMiniLM_L6_V2,
    )

    np = _numpy()

    class TunedMiniLM(ONNXMiniLM_L6_V2):
        """Stock MiniLM, one cached session, tuned threads, dynamic
        padding, per-text LRU cache. Same model files, same math —
        only the session lifetime, the padding, and the thread count
        differ from stock (see module docstring for measurements)."""

        def __init__(self, intra_op_threads: int = EMBED_THREADS,
                     cache_size: int = EMBED_CACHE_SIZE) -> None:
            super().__init__(preferred_providers=["CPUExecutionProvider"])
            self._threads = max(1, int(intra_op_threads))
            self._cache: OrderedDict[str, Any] = OrderedDict()
            self._cache_size = max(0, int(cache_size))
            self._lock = threading.Lock()
            self.cache_hits = 0
            self.cache_misses = 0

        @property
        def tokenizer(self):  # type: ignore[override]
            # Stock forces padding to 256 (and the tokenizer.json
            # itself pads to 128). Dynamic padding needs NO padding
            # here — _forward pads each batch to its own max length.
            if not hasattr(self, "_tok"):
                tok = self.Tokenizer.from_file(str(
                    self.DOWNLOAD_PATH / self.EXTRACTED_FOLDER_NAME
                    / "tokenizer.json"))
                tok.enable_truncation(max_length=256)
                tok.no_padding()
                self._tok = tok
            return self._tok

        @property
        def model(self):  # type: ignore[override]
            # Stock is a cached_property on a per-call fresh instance
            # (a new InferenceSession per query). This instance lives
            # for the process, so the session is created once.
            if not hasattr(self, "_sess"):
                so = self.ort.SessionOptions()
                so.log_severity_level = 3
                so.graph_optimization_level = (
                    self.ort.GraphOptimizationLevel.ORT_ENABLE_ALL)
                so.intra_op_num_threads = self._threads
                so.inter_op_num_threads = 1
                self._sess = self.ort.InferenceSession(
                    str(self.DOWNLOAD_PATH / self.EXTRACTED_FOLDER_NAME
                        / "model.onnx"),
                    providers=["CPUExecutionProvider"], sess_options=so)
            return self._sess

        def _forward(self, documents, batch_size: int = 32):
            # Same math as stock (mean-pool with attention mask +
            # L2-normalise), but each batch is padded to ITS max
            # length, not 256. Padding tokens are mask-0, so the
            # outputs are identical to stock (max diff 6.3e-09).
            if not documents:
                return np.zeros((0, 384), dtype=np.float32)
            all_embeddings = []
            for i in range(0, len(documents), batch_size):
                batch = documents[i:i + batch_size]
                encoded = [self.tokenizer.encode(d) for d in batch]
                n = max(len(e.ids) for e in encoded)
                input_ids = np.array(
                    [e.ids + [0] * (n - len(e.ids)) for e in encoded],
                    dtype=np.int64)
                attention_mask = np.array(
                    [e.attention_mask + [0] * (n - len(e.attention_mask))
                     for e in encoded],
                    dtype=np.int64)
                onnx_input = {
                    "input_ids": input_ids,
                    "attention_mask": attention_mask,
                    "token_type_ids": np.zeros_like(input_ids),
                }
                out = self.model.run(None, onnx_input)[0]
                mask_exp = np.broadcast_to(
                    np.expand_dims(attention_mask, -1), out.shape)
                emb = np.sum(out * mask_exp, 1) / np.clip(
                    mask_exp.sum(1), a_min=1e-9, a_max=None)
                norm = np.linalg.norm(emb, axis=1)
                norm[norm == 0] = 1e-12
                all_embeddings.append(
                    (emb / norm[:, np.newaxis]).astype(np.float32))
            return np.concatenate(all_embeddings)

        def __call__(self, input):
            texts = list(input or [])
            if not texts:
                return []
            self._download_model_if_not_exists()
            if self._cache_size <= 0:
                # Cache disabled: every call is a miss by definition.
                self.cache_misses += len(texts)
                return [np.array(e, dtype=np.float32)
                        for e in self._forward(texts)]
            with self._lock:
                # FIX25-BE: results are assembled from a local map,
                # never re-read from the cache. A batch with more
                # distinct texts than the cache holds (indexing a
                # book: >1024 chunks) evicted its own early texts
                # during insertion, then KeyError'd on the return
                # lookup — the whole document failed to index.
                # Duplicates also embed once now, and over-long
                # texts are not retained as cache keys.
                results: dict[str, Any] = {}
                missing: list[str] = []
                queued: set[str] = set()
                for t in texts:
                    if t in results or t in queued:
                        self.cache_hits += 1
                    elif len(t) <= EMBED_CACHE_MAX_TEXT_CHARS \
                            and t in self._cache:
                        self.cache_hits += 1
                        self._cache.move_to_end(t)
                        results[t] = self._cache[t]
                    else:
                        self.cache_misses += 1
                        queued.add(t)
                        missing.append(t)
                if missing:
                    embs = self._forward(missing)
                    for t, e in zip(missing, embs, strict=True):
                        results[t] = e
                        if len(t) <= EMBED_CACHE_MAX_TEXT_CHARS:
                            self._cache[t] = e
                            self._cache.move_to_end(t)
                            while len(self._cache) > self._cache_size:
                                self._cache.popitem(last=False)
                return [np.array(results[t], dtype=np.float32)
                        for t in texts]

    _EF_CLASS = TunedMiniLM
    return _EF_CLASS


def get_embedding_function() -> Any:
    """The one process-wide tuned EF instance (shared by the memory
    and document collections, so a turn's recall embedding is reused
    by the same turn's RAG call)."""
    global _ef_instance  # noqa: PLW0603 — process-wide lazy singleton (cf. rag._client)
    if _ef_instance is None:
        with _ef_lock:
            if _ef_instance is None:
                _ef_instance = _ef_class()()
    return _ef_instance


def reset_embedding_function_for_testing() -> None:
    """Drop the cached EF instance (tests point CHROMA_DB_PATH at tmp
    dirs / change env knobs). The ONNX session is released with it."""
    global _ef_instance, _EF_CLASS  # noqa: PLW0603 — process-wide lazy singleton (cf. rag._client)
    with _ef_lock:
        _ef_instance = None
        _EF_CLASS = None


def embed_texts(texts: list[str]) -> list[Any]:
    """Embed texts with the tuned function (cached per text).

    Raises on model failure — callers that can degrade (recall/RAG)
    catch it and fall back to the stock path; callers that cannot
    (indexing) fall back to a plain ``add`` and let the collection's
    own EF embed.
    """
    if not texts:
        return []
    return list(get_embedding_function()(list(texts)))


def embedding_cache_info() -> dict[str, int]:
    """Cache counters for probes/tests (0/0 before first use)."""
    ef = _ef_instance
    if ef is None:
        return {"hits": 0, "misses": 0, "size": 0}
    return {"hits": int(ef.cache_hits), "misses": int(ef.cache_misses),
            "size": len(ef._cache)}


def query_embedded(
    collection: Any,
    query: str,
    *,
    n_results: int,
    where: dict[str, Any] | None = None,
    include: list[str] | None = None,
) -> dict[str, Any]:
    """Query a Chroma collection with a precomputed embedding.

    Falls back to the stock ``query_texts`` path when the tuned
    embedding fails (model missing/corrupt) or when the collection
    rejects the precomputed vector for ANY reason — the collection's
    own embedding function is authoritative, and the precomputed
    384-dim vector is only valid for a default-EF collection. The
    concrete case: a collection whose EF returns a different
    dimension (a test patching ``collection._embed`` to 2-dim
    vectors, or any custom EF) raises ``InvalidArgumentError``
    (dimension mismatch) on ``query_embeddings``; the fallback
    re-embeds through the collection's own EF and succeeds. A
    failure of the fallback itself propagates unchanged — exactly
    the pre-OPT-4 behaviour — so no error is ever swallowed.
    """
    kwargs: dict[str, Any] = {"n_results": n_results}
    if where:
        kwargs["where"] = where
    if include is not None:
        kwargs["include"] = include
    try:
        emb = embed_texts([query])[0]
    except Exception as exc:  # noqa: BLE001 — fall back to stock path
        logger.debug("tuned embedding failed, stock query_texts: %s", exc)
        return collection.query(query_texts=[query], **kwargs)
    try:
        return collection.query(query_embeddings=[emb], **kwargs)
    except Exception as exc:  # noqa: BLE001 — collection's EF is authoritative
        # Dimension mismatch, TypeError on old fakes/Chroma, or any
        # other rejection of the precomputed vector: re-embed through
        # the collection's own EF (pre-OPT-4 behaviour).
        logger.debug("query_embeddings rejected (%s), stock query_texts", exc)
        return collection.query(query_texts=[query], **kwargs)


def _write_embedded(collection: Any, verb: str, *, ids: list[str],
                    documents: list[str],
                    metadatas: list[dict[str, Any]] | None) -> None:
    write = getattr(collection, verb)
    try:
        embeddings = embed_texts(list(documents))
    except Exception as exc:  # noqa: BLE001 — fall back to stock write
        logger.debug("tuned embedding failed, stock %s: %s", verb, exc)
        write(ids=ids, documents=documents, metadatas=metadatas)
        return
    kwargs: dict[str, Any] = {
        "ids": ids, "documents": documents, "embeddings": embeddings}
    if metadatas is not None:
        kwargs["metadatas"] = metadatas
    try:
        write(**kwargs)
    except Exception as exc:  # noqa: BLE001 — collection's EF is authoritative
        # Dimension mismatch, TypeError on old fakes/Chroma, or any
        # other rejection of the precomputed vectors: let the
        # collection's own EF embed (pre-OPT-4 behaviour).
        logger.debug("%s with embeddings rejected (%s), stock %s",
                     verb, exc, verb)
        write(ids=ids, documents=documents, metadatas=metadatas)


def add_embedded(
    collection: Any,
    *,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict[str, Any]] | None = None,
) -> None:
    """Add documents with precomputed embeddings (same model as the
    collection's default EF, so stored vectors are identical).

    Falls back to a plain ``add`` (the collection's own EF embeds)
    when the tuned embedding fails or the collection rejects the
    precomputed vectors for any reason (dimension mismatch on a
    custom-EF collection, ``TypeError`` on old fakes/Chroma) — the
    collection's own EF is authoritative; a failure of the fallback
    itself propagates unchanged (pre-OPT-4 behaviour).
    """
    _write_embedded(collection, "add", ids=ids, documents=documents,
                    metadatas=metadatas)


def upsert_embedded(
    collection: Any,
    *,
    ids: list[str],
    documents: list[str],
    metadatas: list[dict[str, Any]] | None = None,
) -> None:
    """Upsert documents with precomputed embeddings (P22-RAG-EXTRACT).

    Same fallback contract as :func:`add_embedded`. Upsert is what
    makes reindexing safe: new chunks replace same-id old chunks in
    place, so a failure mid-reindex never leaves a file with no
    chunks (the old delete-then-add order did exactly that).
    """
    _write_embedded(collection, "upsert", ids=ids, documents=documents,
                    metadatas=metadatas)
