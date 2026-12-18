"""Phase 12 P12-PERF: measured performance wins, behaviour pinned.

Measured on base 92bd8167 (see docs/planning/phase12/P12-PERF.md):
- Font Awesome css-all defined 2,465 icons (102,559 B raw / 21,896 B
  gzipped of first load) while Sangam's own UI names 183 fa-* tokens
  (the only dynamic construction is fa-align-{left,center,right} in
  the poster canvas). First load now ships a generated subset
  (css-subset.min.css, every used icon, no unused icon rules); the
  full sheet stays on disk as the regeneration source and lazy-loads
  if model/user raw HTML in a message uses fa-* classes, so even
  that incidental surface keeps rendering every icon.
- BM25 built a full-vocabulary df map and a full tf map per document
  although only query terms are ever scored; restricting both to the
  query terms is score-identical and ~2x faster at pool sizes
  500-2,000 on a realistic-vocabulary fixture.
"""
from __future__ import annotations

import gzip
import math
import os
import re
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "mainfiles" / "frontend"
FA_DIR = FRONTEND / "assets" / "fontawesome"
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))


def _used_icons() -> set[str]:
    used: set[str] = set()
    paths = [p for p in (FRONTEND / "js").rglob("*.js")
             if "vendor" not in p.parts]
    paths += [FRONTEND / "index.html", FRONTEND / "css" / "style.css"]
    for path in paths:
        for name in re.findall(r"\b(fa-[a-z][a-z0-9-]*)",
                               path.read_text(encoding="utf-8")):
            if not name.endswith("-") and not name.endswith("-subset"):  # font preload filename
                used.add(name)
    # poster-canvas.js: fa-align-${align} for align in left/center/right.
    used |= {"fa-align-left", "fa-align-center", "fa-align-right"}
    return used


def _defined_icons(css: str) -> set[str]:
    return set(re.findall(r"\.(fa-[a-z0-9-]+):before", css))


# --- Font Awesome subset ----------------------------------------------------

def test_index_loads_subset_and_every_used_icon_is_defined():
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert "assets/fontawesome/css-subset.min.css" in index
    assert "assets/fontawesome/css-all.min.css" not in index
    subset = (FA_DIR / "css-subset.min.css").read_text(encoding="utf-8")
    defined = _defined_icons(subset)
    used = _used_icons()
    style_classes = {"fa-solid", "fa-regular", "fa-brands", "fa-spin"}
    missing = (used - style_classes) - defined
    assert not missing, f"invisible icons (not in subset): {sorted(missing)}"
    unused = defined - used
    assert not unused, f"subset carries unused icons: {sorted(unused)[:10]}"
    # Base machinery survives subsetting: font faces + animation rules.
    assert subset.count("@font-face") == 10
    assert "@media (prefers-reduced-motion:reduce)" in subset
    assert ".fa-solid" in subset and ".fa-brands" in subset
    full = (FA_DIR / "css-all.min.css").read_bytes()
    sub = (FA_DIR / "css-subset.min.css").read_bytes()
    assert len(gzip.compress(sub, 9, mtime=0)) < \
        len(gzip.compress(full, 9, mtime=0)) // 3


def test_subset_matches_generator_output():
    """No drift: the shipped subset is exactly what the generator
    derives from css-all + the used-icon scan. Adding an icon to the
    UI without regenerating fails here (and the missing-icon test)."""
    import subset_fontawesome

    expected = subset_fontawesome.build_subset()
    actual = (FA_DIR / "css-subset.min.css").read_text(encoding="utf-8")
    assert actual == expected


def test_full_fontawesome_lazy_loads_for_message_html():
    markdown = (FRONTEND / "js/shared/markdown.js").read_text(
        encoding="utf-8")
    assert "export function ensureFullFontAwesome" in markdown
    assert "assets/fontawesome/css-all.min.css" in markdown
    # Both render paths (final + streaming) run the check.
    assert markdown.count("ensureFullFontAwesome(") >= 3


def test_first_load_text_budget_after_subset():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen: set[Path] = set()
    stack = [FRONTEND / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FRONTEND / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9,
                                     mtime=0)) for p in files)
    # Measured 462,610 B on base 92bd8167; FA subset removes ~17.3 KB.
    # Budget keeps ~10 KB headroom while catching an eager-lib relapse.
    assert total_gz < 455_000, total_gz


# --- BM25 query-term restriction ---------------------------------------------

def _reference_bm25(query, documents):
    """The pre-P12 algorithm: full-vocabulary df, full tf per document."""
    from backend.hybrid_retrieval import BM25_B, BM25_K1, tokenize

    query_terms = tokenize(query)
    if not query_terms or not documents:
        return [0.0] * len(documents)
    tokenized = [tokenize(d) for d in documents]
    n = len(documents)
    doc_lens = [len(t) for t in tokenized]
    avg_len = sum(doc_lens) / n if n else 0.0
    df: dict[str, int] = {}
    for toks in tokenized:
        for term in set(toks):
            df[term] = df.get(term, 0) + 1
    scores = []
    for toks, doc_len in zip(tokenized, doc_lens, strict=True):
        tf: dict[str, int] = {}
        for t in toks:
            tf[t] = tf.get(t, 0) + 1
        norm = 1.0 - BM25_B + BM25_B * (doc_len / avg_len) if avg_len else 1.0
        total = 0.0
        for term in set(query_terms):
            if term not in tf:
                continue
            idf = math.log(1.0 + (n - df[term] + 0.5) / (df[term] + 0.5))
            f = tf[term]
            total += idf * (f * (BM25_K1 + 1.0)) / (f + BM25_K1 * norm)
        scores.append(total)
    return scores


def test_bm25_scores_identical_to_reference():
    from backend.hybrid_retrieval import bm25_scores, tokenize

    corpora = [
        ("sangam memory recall",
         ["sangam memory recall sangam", "unrelated words only here",
          "memory memory memory", "", "the and of"]),
        ("zebra widgets", ["teal widgets", "zebra zebra widgets widgets"]),
        ("what is the", ["anything at all", "what is the"]),
        ("single", ["single"]),
        ("dup dup dup", ["dup", "dup dup", "other"]),
        ("", ["a b c"]),
        ("query", []),
    ]
    for query, docs in corpora:
        expected = _reference_bm25(query, docs)
        actual = bm25_scores(query, docs)
        assert len(actual) == len(expected)
        for a, e in zip(actual, expected, strict=True):
            assert math.isclose(a, e, rel_tol=0, abs_tol=1e-12), \
                (query, docs, actual, expected)
        # Pre-tokenized path stays identical too.
        pre = [tokenize(d) for d in docs]
        assert bm25_scores(query, docs, tokenized=pre) == actual
