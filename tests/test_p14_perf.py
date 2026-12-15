"""Phase 14 P14-PERF: Font Awesome font subsets + project-search FTS.

Measured on base 0f97c889 (docs/planning/phase14/P14-PERF.md):

- fa-solid-900.woff2 was the largest first-paint asset: 156,496 B
  for ~1,400 glyphs while Sangam's UI names 176 solid codepoints.
  fa-brands-400.woff2 was 117,372 B for 5 used codepoints and
  fa-regular-400.woff2 25,452 B for 47. P12-PERF subset the CSS
  sheet; the font files themselves were still full. The three
  primary faces now serve generated subset fonts (16.5 KB / 1.6 KB /
  5.8 KB) scoped by unicode-range to exactly the kept codepoints, so
  a non-UI icon never matches a subset face: the lazy full sheet
  (message HTML, custom CSS naming Font Awesome) covers it with the
  full fonts exactly as before. Alias faces (Font Awesome 5 *,
  FontAwesome) keep the full fonts.
- Project search scanned every message body in the project with a
  LIKE predicate although chat search already had the P13 trigram
  FTS candidate filter; it now shares chat_text_matches (identical
  semantics, pinned below against the old predicate).

subset-manifest.json pins used codepoints, per-family kept
codepoints, and each subset font's size + sha256 to the used-icon
scan, so adding a UI icon without regenerating fails here instead
of rendering an invisible icon.
"""
from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import os
import re
import sqlite3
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


def _manifest() -> dict:
    return json.loads((FA_DIR / "subset-manifest.json").read_text(
        encoding="utf-8"))


def _expand_unicode_range(value: str) -> list[int]:
    out: list[int] = []
    for raw in value.split(","):
        part = raw.strip().removeprefix("u+")
        if "-" in part:
            lo, hi = part.split("-", 1)
            out.extend(range(int(lo, 16), int(hi, 16) + 1))
        else:
            out.append(int(part, 16))
    return sorted(out)


# --- Font subsets: manifest, files, faces -----------------------------------

def test_manifest_matches_used_icon_scan_and_font_files():
    import subset_fontawesome

    manifest = _manifest()
    assert manifest["used_codepoints"] == \
        subset_fontawesome.used_codepoints()
    assert set(manifest["families"]) == {
        "fa-brands-400", "fa-regular-400", "fa-solid-900"}
    total_subset = total_full = 0
    for stem, family in manifest["families"].items():
        kept = family["codepoints"]
        assert kept and kept == sorted(kept)
        assert set(kept) <= set(manifest["used_codepoints"])
        subset = FA_DIR / "webfonts" / f"{stem}-subset.woff2"
        full = FA_DIR / "webfonts" / f"{stem}.woff2"
        assert subset.is_file() and full.is_file()
        data = subset.read_bytes()
        assert len(data) == family["bytes"]
        assert hashlib.sha256(data).hexdigest() == family["sha256"]
        assert full.stat().st_size == family["full_bytes"]
        total_subset += len(data)
        total_full += full.stat().st_size
    # Measured: 23.8 KB of subset fonts vs 299,320 B full; the solid
    # subset alone removes ~140 KB from first paint.
    assert total_full > 290_000
    assert total_subset < 30_000, total_subset
    assert manifest["families"]["fa-solid-900"]["bytes"] < 20_000
    assert manifest["families"]["fa-brands-400"]["bytes"] < 3_000
    assert manifest["families"]["fa-regular-400"]["bytes"] < 8_000
    assert len(manifest["families"]["fa-solid-900"]["codepoints"]) > 150


def test_subset_faces_are_unicode_range_scoped_aliases_stay_full():
    manifest = _manifest()
    css = (FA_DIR / "css-subset.min.css").read_text(encoding="utf-8")
    faces = re.findall(r"@font-face\{([^}]*)\}", css)
    assert len(faces) == 10
    primary = {}
    for face in faces:
        family = re.search(r'font-family:"([^"]+)"', face).group(1)
        weight = re.search(r"font-weight:(\d+)", face)
        key = (family, weight.group(1) if weight else None)
        if family.startswith("Font Awesome 6"):
            primary[key] = face
        else:
            # Legacy alias families keep the full fonts: they only
            # download if actually used, and then every glyph works.
            assert "-subset.woff2" not in face, face
    expected = {
        ("Font Awesome 6 Brands", "400"): "fa-brands-400",
        ("Font Awesome 6 Free", "400"): "fa-regular-400",
        ("Font Awesome 6 Free", "900"): "fa-solid-900",
    }
    assert set(primary) == set(expected)
    for key, stem in expected.items():
        face = primary[key]
        assert f"url(webfonts/{stem}-subset.woff2)" in face
        assert f"url(webfonts/{stem}.woff2)" not in face
        # The dead .ttf fallback (files Sangam does not ship) is gone
        # from subset faces.
        assert ".ttf" not in face
        range_match = re.search(r"unicode-range:([^}]+)", face)
        assert range_match, face
        # Exactly the kept codepoints: a non-UI icon cannot match
        # this face, so the lazy full sheet's faces cover it.
        assert _expand_unicode_range(range_match.group(1)) == \
            manifest["families"][stem]["codepoints"]


def test_subset_sheet_matches_generator_output():
    import subset_fontawesome

    expected = subset_fontawesome.build_subset()
    actual = (FA_DIR / "css-subset.min.css").read_text(encoding="utf-8")
    assert actual == expected


def test_full_sheet_fallback_covers_message_html_and_custom_css():
    markdown = (FRONTEND / "js/shared/markdown.js").read_text(
        encoding="utf-8")
    assert "export function ensureFullFontAwesomeSheet" in markdown
    assert "export function ensureFullFontAwesome" in markdown
    assert "assets/fontawesome/css-all.min.css" in markdown
    # Both message render paths (final + streaming) run the check.
    assert markdown.count("ensureFullFontAwesome(") >= 3
    appearance = (FRONTEND / "js/features/settings/appearance.js").read_text(
        encoding="utf-8")
    # Custom CSS naming Font Awesome lazy-loads the full sheet too.
    assert "ensureFullFontAwesomeSheet" in appearance
    assert "font\\s*awesome" in appearance
    index = (FRONTEND / "index.html").read_text(encoding="utf-8")
    assert "assets/fontawesome/css-subset.min.css" in index
    assert "assets/fontawesome/css-all.min.css" not in index


def test_first_load_text_budget_holds_with_font_subsets():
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
    # 447,656 B on base; unicode-range faces + fallback wiring add
    # ~0.9 KB gz while the solid font subset removes ~140 KB from
    # first paint. Budget unchanged.
    assert total_gz < 455_000, total_gz


# --- Project search: FTS predicate, identical semantics ---------------------

def _seed_project_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE chats (id VARCHAR(12) PRIMARY KEY, title VARCHAR(255),
            model VARCHAR(64), updated_at DATETIME, archived_at DATETIME,
            owner_id VARCHAR(12), project_id VARCHAR(12));
        CREATE TABLE messages (id VARCHAR(12) PRIMARY KEY,
            chat_id VARCHAR(12), role VARCHAR(16), content TEXT,
            created_at DATETIME);
        """
    )
    rows = [
        ("aaaaaaaaaaa1", "Alpha", "proj00000001", "needleXYZ in body"),
        ("aaaaaaaaaaa2", "needleXYZ title", "proj00000001", "plain"),
        ("aaaaaaaaaaa3", "Beta", "proj00000001", "100% sure_now café"),
        ("aaaaaaaaaaa4", "Gamma", "proj00000002", "needleXYZ other project"),
        ("aaaaaaaaaaa5", "Delta", None, "needleXYZ no project"),
    ]
    for i, (cid, title, project_id, content) in enumerate(rows):
        con.execute(
            "INSERT INTO chats VALUES (?,?,?,?,NULL,NULL,?)",
            (cid, title, "", f"2026-12-0{i + 1} 00:00:00", project_id))
        con.execute(
            "INSERT INTO messages VALUES (?,?,?,?,?)",
            (f"bbbbbbbbbbb{i}", cid, "user", content,
             "2026-12-01 00:00:00"))
    con.commit()
    con.close()


def _ensure(path: Path) -> None:
    from backend.database import ensure_perf_indexes
    from sqlalchemy.ext.asyncio import create_async_engine

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            async with engine.begin() as conn:
                await ensure_perf_indexes(conn)
        finally:
            await engine.dispose()

    asyncio.run(run())


def _project_search_ids(path: Path, term: str) -> list[str]:
    """Project-scoped ids via the real clause search_project uses."""
    from backend.api_routes.common import chat_text_matches
    from backend.models import Chat
    from sqlalchemy import select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    async def run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
        try:
            maker = async_sessionmaker(engine)
            async with maker() as session:
                rows = await session.scalars(
                    select(Chat.id)
                    .where(Chat.project_id == "proj00000001",
                           chat_text_matches(term))
                    .order_by(Chat.id))
                return list(rows)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _old_project_like_ids(path: Path, term: str) -> list[str]:
    # P22-RAG-EXTRACT: non-ASCII terms match any common case form
    # (SQLite LIKE folds ASCII only); oracle = union over forms.
    variants = [term] if term.isascii() else list(dict.fromkeys(
        [term, term.lower(), term.upper(), term.capitalize(),
         term.title(), term.casefold()]))
    found: set[str] = set()
    con = sqlite3.connect(path)
    try:
        for variant in variants:
            esc = (variant.replace("\\", "\\\\").replace("%", "\\%")
                   .replace("_", "\\_"))
            found.update(r[0] for r in con.execute(
                "SELECT id FROM chats WHERE project_id = 'proj00000001' AND "
                "(title LIKE ? ESCAPE '\\' OR "
                "EXISTS (SELECT 1 FROM messages WHERE chat_id = chats.id "
                "AND content LIKE ? ESCAPE '\\'))",
                (f"%{esc}%", f"%{esc}%")))
        return sorted(found)
    finally:
        con.close()


def test_project_search_uses_shared_fts_predicate_identically(tmp_path):
    from backend import database

    source = (ROOT / "mainfiles/backend/api_routes/projects_routes.py"
              ).read_text(encoding="utf-8")
    assert "chat_text_matches(term)" in source
    db = tmp_path / "project.db"
    _seed_project_db(db)
    _ensure(db)
    assert database.chat_fts_ready()
    for term in ("needleXYZ", "NEEDLEXYZ", "% sure_", "café", "CAFÉ",
                 "plain", "zzqqx", "e"):
        assert _project_search_ids(db, term) == \
            _old_project_like_ids(db, term), term
    # Other-project and project-less chats never leak in.
    assert _project_search_ids(db, "needleXYZ") == [
        "aaaaaaaaaaa1", "aaaaaaaaaaa2"]
    # The FTS leg is an IN subquery (candidates materialised once),
    # not a correlated EXISTS that re-runs MATCH per chat row:
    # seeded 5,000 chats / 60,000 messages, no-match search measured
    # 204 ms CPU correlated vs 2.3 ms IN form.
    from backend.api_routes.common import chat_text_matches
    from sqlalchemy.dialects import sqlite

    compiled = str(chat_text_matches("needleXYZ").compile(
        dialect=sqlite.dialect()))
    assert "chats.id IN (SELECT msg.chat_id FROM messages_fts" in compiled
    assert "EXISTS (SELECT 1 FROM messages_fts" not in compiled
