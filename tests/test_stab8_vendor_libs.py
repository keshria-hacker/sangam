"""Stabilisation batch 8 (D-STAB8-2/D-STAB8-4): vendored frontend libraries.

The app used to load marked, DOMPurify, highlight.js, KaTeX and Mermaid from
cdnjs/jsdelivr at runtime, so an offline first load lost highlighting, math,
diagrams, and the DOMPurify sanitizer. The exact same versions are now
vendored under mainfiles/frontend/js/vendor/ and pinned by hash in
scripts/vendor_manifest.json. These tests pin the offline contract:

- no CDN origin anywhere in the shipped frontend tree,
- every vendored file's bytes match the manifest,
- the injected markdown CSP carries no CDN origin,
- the manifest agrees with scripts/verify_browser_release.py FIXTURES
  for the 5 JS files both pin,
- every local asset index.html / the theme code references actually exists,
  including the KaTeX fonts the vendored CSS references.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_ROOT / "scripts"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import verify_browser_release  # noqa: E402

FRONTEND = _ROOT / "mainfiles" / "frontend"
VENDOR = FRONTEND / "js" / "vendor"
MANIFEST_PATH = _ROOT / "scripts" / "vendor_manifest.json"
INDEX_HTML = FRONTEND / "index.html"
MARKDOWN_JS = FRONTEND / "js" / "shared" / "markdown.js"
CONSTANTS_JS = FRONTEND / "js" / "shared" / "constants.js"
SERVICE_WORKER = FRONTEND / "sw.js"

CDN_ORIGINS = ("cdnjs.cloudflare.com", "cdn.jsdelivr.net")

# verify_browser_release.py fixture filename -> vendored path.
FIXTURE_TO_VENDOR = {
    "marked-15.0.7.min.js": "marked.min.js",
    "purify-3.2.4.min.js": "purify.min.js",
    "highlight-11.11.0.min.js": "highlight.min.js",
    "katex-0.16.9.min.js": "katex/katex.min.js",
    "mermaid-10.6.1.min.js": "mermaid.min.js",
}


def _load_manifest() -> dict:
    return json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def test_index_html_references_no_cdn_origin():
    text = INDEX_HTML.read_text(encoding="utf-8")
    for origin in CDN_ORIGINS:
        assert origin not in text, f"index.html still references {origin}"
    assert "https://cdnjs" not in text and "https://cdn.jsdelivr" not in text


def test_no_cdn_origin_anywhere_in_shipped_frontend():
    offenders = []
    for path in sorted(FRONTEND.rglob("*")):
        if not path.is_file() or path.suffix in {".png"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary asset (KaTeX fonts); covered by the hash test
        for origin in CDN_ORIGINS:
            if origin in text:
                offenders.append(f"{path.relative_to(_ROOT).as_posix()}: {origin}")
    assert offenders == [], f"CDN origins remain in the frontend: {offenders}"


def test_every_vendored_file_matches_manifest():
    manifest = _load_manifest()
    assert len(manifest["files"]) >= 11, "manifest lost its library entries"
    for entry in manifest["files"]:
        path = FRONTEND / entry["path"]
        assert path.is_file(), f"vendored file missing: {entry['path']}"
        assert _sha256(path) == entry["sha256"], (
            f"hash mismatch for {entry['path']}: file no longer matches the pinned manifest hash"
        )
        assert path.stat().st_size == entry["bytes"]


def test_manifest_agrees_with_browser_release_fixtures():
    """The two pins for the same bytes must not drift apart."""
    manifest = _load_manifest()
    by_path = {entry["path"]: entry for entry in manifest["files"]}
    assert len(verify_browser_release.FIXTURES) == 5
    for fixture_name, (_url, expected_hash) in verify_browser_release.FIXTURES.items():
        vendor_rel = FIXTURE_TO_VENDOR[fixture_name]
        entry = by_path[f"js/vendor/{vendor_rel}"]
        assert entry["sha256"] == expected_hash, (
            f"manifest hash for {vendor_rel} disagrees with "
            f"verify_browser_release.py FIXTURES[{fixture_name}]"
        )
        assert _sha256(FRONTEND / entry["path"]) == expected_hash


def test_markdown_csp_carries_no_cdn_origin():
    text = MARKDOWN_JS.read_text(encoding="utf-8")
    for origin in CDN_ORIGINS:
        assert origin not in text, f"markdown.js still references {origin}"
    assert "script-src 'self' 'unsafe-inline'" in text
    assert "style-src 'self' 'unsafe-inline'" in text
    assert "font-src 'self' data:" in text
    # The theme swap must point at the vendored themes, not the CDN.
    # P4-B2 removed markdown.js's inline theme swap (the `const base =
    # 'js/vendor/highlight/'` block); the swap now lives in
    # features/settings/appearance.js via CODE_THEME_URLS in
    # shared/constants.js — pinned by
    # test_code_theme_urls_are_local_and_exist below.


def test_code_theme_urls_are_local_and_exist():
    text = CONSTANTS_JS.read_text(encoding="utf-8")
    for origin in CDN_ORIGINS:
        assert origin not in text, f"constants.js still references {origin}"
    urls = re.findall(r"'([a-z-]+)':\s*'(js/vendor/highlight/[^']+)'", text)
    assert urls, "CODE_THEME_URLS has no vendored entries"
    assert {name for name, _ in urls} == {
        "github-dark",
        "atom-one-dark",
        "nord",
        "github",
    }, "a code theme URL was lost or added without vendoring it"
    for _name, url in urls:
        assert (FRONTEND / url).is_file(), f"vendored theme missing: {url}"


def test_index_html_vendor_assets_exist_on_disk():
    text = INDEX_HTML.read_text(encoding="utf-8")
    refs = re.findall(r'(?:src|href)="(js/vendor/[^"]+)"', text)
    # OPT-8: mermaid + KaTeX (+ the dead auto-render) load lazily on first
    # use via shared/markdown.js; P11-PERF made highlight.js lazy too, so
    # index.html carries only the 3 eager vendor refs (marked, DOMPurify,
    # hljs theme CSS).
    assert len(refs) == 3, f"expected 3 eager vendored refs in index.html, got {refs}"
    for ref in refs:
        assert (FRONTEND / ref).is_file(), f"index.html references missing file: {ref}"


def test_mermaid_and_katex_are_lazy_not_eager():
    """OPT-8 (D-OPT8-2): the 2.9 MB mermaid + 277 KB KaTeX must not load on
    first load. index.html carries no script/link tag for them; the lazy
    loaders in shared/markdown.js reference the same vendored files (which
    still exist on disk and still match the manifest — see the hash test)."""
    text = INDEX_HTML.read_text(encoding="utf-8")
    assert "mermaid.min.js" not in text
    assert "katex.min.js" not in text
    assert "auto-render.min.js" not in text
    assert "katex.min.css" not in text
    markdown = MARKDOWN_JS.read_text(encoding="utf-8")
    assert "export function ensureMermaid()" in markdown
    assert "export function ensureKaTeX()" in markdown
    assert "js/vendor/mermaid.min.js" in markdown
    assert "js/vendor/katex/katex.min.js" in markdown
    assert "js/vendor/katex/katex.min.css" in markdown
    # The KaTeX SRI hash moved with the loader (it must still match the
    # integrity attribute index.html used to carry).
    assert "sha384-XjKyOOlGwcjNTAIQHIpgOno0Hl1YQqzUOEleOLALmuqehneUG+vnGctmUb0ZY0l8" in markdown
    assert (VENDOR / "mermaid.min.js").is_file()
    assert (VENDOR / "katex" / "katex.min.js").is_file()
    assert (VENDOR / "katex" / "katex.min.css").is_file()


def test_katex_css_font_references_all_resolve_locally():
    css = (VENDOR / "katex" / "katex.min.css").read_text(encoding="utf-8")
    fonts = sorted(set(re.findall(r"url\(fonts/([^)]+)\)", css)))
    assert len(fonts) == 60, f"expected 60 KaTeX font refs, got {len(fonts)}"
    for font in fonts:
        assert (VENDOR / "katex" / "fonts" / font).is_file(), (
            f"KaTeX CSS references missing font: {font}"
        )


def test_service_worker_has_no_cdn_patterns_and_bumped_cache():
    text = SERVICE_WORKER.read_text(encoding="utf-8")
    for origin in ("cdnjs", "jsdelivr", "googleapis"):
        assert origin not in text, f"sw.js still mentions {origin}"
    assert "const CACHE = 'sangam-shell-' + SHELL_VERSION;" in text
