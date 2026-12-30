"""Round Y lane G — independent judge findings A2/A3/D1/D2.

Reproduced first in real Chromium at 390px (real backend, isolated
scratch): A2 a chat rename whose PATCH answered 500 kept showing
the unsaved name ("Unsaved new name") until reload; A3 the publish
picker expiry select and description input measured 40px beside
44px source/search/Publish controls; D1 combo and alias delete
removed the item instantly with no confirm or undo; D2 Settings
Keys / Connected services showed raw OAUTH_GITHUB_CLIENT_ID/SECRET
names. After the fix the same journey passes 13/13: title reverts
to the old name with the plain toast and a later successful rename
still saves; combo/alias delete asks first naming the item, Cancel
keeps it, confirm deletes the combo; expiry/description measure
44px; no OAUTH_ name is visible until "Developer detail" is opened,
which then shows the server setting names; no page errors.

Unchecked, honestly: live provider connect flow, Windows GUI and
the owner's phone/laptop retest remain owed. Not perfect.
"""
from __future__ import annotations

import gzip
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_FE = _ROOT / "mainfiles" / "frontend"


def _read(rel: str) -> str:
    return (_FE / rel).read_text(encoding="utf-8")


def test_a2_failed_rename_reverts_title():
    src = _read("js/features/sidebar/sidebar.js")
    # The old name rides into the save so failure can restore it.
    assert "async function renameChat(chatId, newTitle, previousTitle)" in src
    assert "renameChat(chatId, val, currentTitle);" in src
    # Revert only the row still showing this attempt's name, so a
    # newer rename is never clobbered by an older failure.
    assert "span.textContent === t && previousTitle" in src
    assert "span.textContent = previousTitle;" in src
    # Plain failure toast stays.
    assert "title: 'Rename failed'" in src


def test_a3_publish_picker_controls_44px():
    src = _read("js/features/settings/distribution.js")
    assert '<select data-pub-expiry aria-label="Link expiry" ' \
        'style="min-height:var(--touch-target)">' in src
    assert 'data-pub-desc' in src
    assert 'style="flex:1;min-height:var(--touch-target)"' in src
    # The rest of the picker row was already 44px; keep it so.
    assert '<select data-pub-source' in src and 'min-height:var(--touch-target)' in src


def test_d1_combo_alias_delete_asks_first_naming_item():
    src = _read("js/features/routing/routes.js")
    assert 'aria-label="Delete combo ${escapeHtml(c.name)}"' in src
    assert "title: `Delete combo “${combo.name}”?`" in src
    assert "confirmLabel: 'Delete combo'" in src
    assert "title: `Delete alias “${name}”?`" in src
    assert "confirmLabel: 'Delete alias'" in src
    # Changed-while-deciding deletes nothing and says so plainly.
    # RZ-C: routing-rule delete joined combo/alias (3 sites).
    assert src.count("Nothing was deleted. Review the refreshed list.") == 3
    # No instant-delete handler remains for combo/alias.
    assert "list.querySelectorAll('[data-del]').forEach((b) => " \
        "b.addEventListener('click', async () => {" in src
    assert "list.querySelectorAll('[data-alias-del]').forEach((b) => " \
        "b.addEventListener('click', async () => {" in src


def test_d2_connector_hint_plain_words_developer_detail(monkeypatch):
    monkeypatch.delenv("OAUTH_GITHUB_CLIENT_ID", raising=False)
    monkeypatch.delenv("OAUTH_GITHUB_CLIENT_SECRET", raising=False)
    from backend.api_routes.connectors_routes import _connector_out
    from backend.connectors import get_registry

    out = _connector_out(get_registry()["github"], None, False)
    assert "OAUTH_" not in out["setup_hint"]
    assert "client ID and secret" in out["setup_hint"]
    assert "OAUTH_GITHUB_CLIENT_ID" in out["developer_setup_hint"]
    assert "OAUTH_GITHUB_CLIENT_SECRET" in out["developer_setup_hint"]
    # Frontend: plain hint visible, raw names behind one click.
    src = _read("js/features/settings/sections.js")
    assert "c.developer_setup_hint" in src
    assert "<summary" in src and "Developer detail</summary>" in src


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [_FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    # Routing/distribution/settings sections stay lazy.
    names = {p.name for p in seen}
    assert "routes.js" not in names
    assert "distribution.js" not in names
    files = list(seen) + [_FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css",
        "js/vendor/marked.min.js", "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    total = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                for p in files)
    # 452,725 B gz measured on this lane (seam 452,961).
    assert total <= 452_961, total
    assert total <= 455_000  # budget, never raised
