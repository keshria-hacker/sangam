"""Refine lane E: chat journeys end-to-end polish.

Reproduced in Chromium (real backend, mock model, desktop
1280x800 + 390x844) before fixing:
- Welcome Tab cycle landed on the hidden native language select
  (tabindex -1, aria-hidden, 1px): Begin -> invisible select ->
  language button, and Shift+Tab from the language button escaped
  the aria-modal overlay to <body>.
- Model picker on desktop: the Connect-a-provider footer sat below
  the menu edge (footer bottom 590 vs menu bottom 555 at 1280x800),
  so its button was clipped and unreachable. The 440px cap predated
  the footer; search + status + filters + list floor + footer need
  ~474px.
- A stale model catalogue ("Showing the last loaded models while
  they refresh." + retry button) never cleared: the server refreshes
  in the background but nothing asked again, so the notice stayed
  all session after e.g. a Settings visit.
- Settings at 390px: the tap that opened Settings left :hover stuck
  on Agents & Safety, shaded beside the active General row.
- A reopened reply showed a bare "2.2s" with no explanation, while
  the live reply had said "Thought for 2.3s".

Journeys verified clean and left alone: wrong-password and
no-model plain words with the draft kept, failed-send error with
Retry restoring the turn once, suggestion cards sending with the
draft guard, draft surviving Settings/model-picker/reload, model
and chat search empty states, settings search empty state.
"""
import asyncio
import gzip
import os
import re
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("TEST_MODE", "1")
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))
FE = ROOT / "mainfiles/frontend"
AUTH = (FE / "js/features/auth/auth.js").read_text(encoding="utf-8")
MODELS = (FE / "js/features/models/models.js").read_text(encoding="utf-8")
MESSAGE_VIEW = (FE / "js/features/chat/message_view.js").read_text(
    encoding="utf-8")
STYLE = (FE / "css/style.css").read_text(encoding="utf-8")
SURFACES = (FE / "css/surfaces.css").read_text(encoding="utf-8")


def test_auth_tab_trap_skips_hidden_language_select():
    block = AUTH[AUTH.index("The overlay claims aria-modal"):]
    block = block[:block.index("Forgot password button")]
    # tabindex -1 controls (the hidden native select) are not stops.
    assert "el.tabIndex >= 0" in block
    assert "el.offsetParent !== null" in block


def test_model_menu_footer_stays_inside_menu():
    block = MODELS[MODELS.index("function fitModelDropdown()"):]
    block = block[:block.index("export function openModelDropdown()")]
    # PPT-A4: 580 cap so whole rows + selected fit under the heading.
    assert "Math.max(160, Math.min(580," in block
    assert "bottom - 14" in block
    assert ".model-dropdown{max-height:min(500px," in STYLE
    # The menu holds its height and the list flexes inside, so
    # short windows shrink the list instead of clipping the footer.
    assert "d.style.minHeight = window.innerWidth >= 641" in block
    assert ".model-list{min-height:0;}" in STYLE


def test_stale_catalogue_rechecks_until_fresh():
    assert "let staleRechecks = 0;" in MODELS
    block = MODELS[MODELS.index("const { models, partial, stale }"):]
    block = block[:block.index("if (!models.length)")]
    assert "stale && !partial && staleRechecks < 3" in block
    assert "catalogState === 'stale'" in block
    assert "loadProvidersAndModels()" in block
    # A fresh answer resets the budget for the next stale episode.
    assert "else if (!stale) staleRechecks = 0;" in block


def test_ollama_not_running_does_not_label_catalogue_stale_forever():
    # Root cause measured in Chromium: incomplete={"ollama"} on every
    # /models answer, so every cached answer was labelled stale and
    # the picker notice never cleared for anyone without Ollama.
    from backend.api_routes import models_routes as mr
    from backend.schemas import ModelInfo

    class _SessionCtx:
        async def __aenter__(self):
            return None

        async def __aexit__(self, *args):
            return False

    calls = 0

    async def fetch_no_ollama(db, user_id):
        nonlocal calls
        calls += 1
        return [ModelInfo(id="mock::smoke", name="Mock", provider="mock",
                          litellm_id="mock/smoke")], {"ollama"}

    async def fetch_with_ollama(db, user_id):
        nonlocal calls
        calls += 1
        return [ModelInfo(id="ollama::ollama/q", name="q",
                          provider="ollama",
                          litellm_id="ollama/q")], {"ollama"}

    async def run():
        mr.reset_model_catalog_cache()
        with patch.object(mr, "AsyncSessionLocal", _SessionCtx):
            # No Ollama models listed: fresh window is really fresh.
            with patch.object(mr, "_fetch_catalog", fetch_no_ollama), \
                    patch.object(mr, "_catalog_fingerprint",
                                 AsyncMock(return_value="e1")):
                _, incomplete, stale = await mr._cached_catalog(None, "u1")
                assert incomplete == {"ollama"} and stale is False
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is False and calls == 1  # no re-probe
            # Ollama models listed but incomplete: still revalidates.
            with patch.object(mr, "_fetch_catalog", fetch_with_ollama), \
                    patch.object(mr, "_catalog_fingerprint",
                                 AsyncMock(return_value="e2")):
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is False
                _, _, stale = await mr._cached_catalog(None, "u1")
                assert stale is True
                await asyncio.sleep(0.05)  # let the refresh land
        mr.reset_model_catalog_cache()

    asyncio.run(run())


def test_settings_category_hover_only_where_hover_exists():
    assert "@media (hover:hover){.sp-cat:hover{" in SURFACES
    # The active row keeps its own shading on every device.
    assert ".sp-cat.active{background:var(--bg-active);" in SURFACES


def test_response_time_explains_itself():
    assert 'class="msg-response-time" title="Reply took ' in MESSAGE_VIEW


def test_first_load_within_budget():
    import_re = re.compile(
        r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
        r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [FE / "js/app.js"]
    while stack:
        path = stack.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        for match in import_re.finditer(
                path.read_text(errors="ignore", encoding="utf-8")):
            stack.append((path.parent / (match.group(1)
                                         or match.group(2))).resolve())
    files = list(seen) + [FE / rel for rel in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js",
        "js/vendor/highlight/github-dark.min.css", "manifest.json")]
    source_gz = sum(len(gzip.compress(p.read_bytes(), 9, mtime=0))
                    for p in files)
    assert source_gz <= 455_000, source_gz
