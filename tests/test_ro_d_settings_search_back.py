"""Round O lane D: phone Back from settings search.

Real-Chromium evidence (isolated backend, phone 390x844 touch +
desktop 1280x800): Settings > search "colour vision" > tap the
result, then Back went straight to the Chat tab and the next Back
left Sangam — searching and landing pushed no history, so Back ate
the Settings tab entry and the search words were lost. Back from
the results themselves did the same.

Fix: the search registers with the overlay Back stack
(shared/focus_trap.js, the RM-E one-entry stack). Back from a
result landing returns to the results (words restored; desktop
refocuses the search box, a phone does not pop its keyboard),
Back from the results clears the search and stays in Settings,
and only then does Back leave Settings. Clearing by tap, Escape,
category or section chip consumes the entry (no dead Back), and
leaving the Settings tab disarms it so Back elsewhere is never
swallowed. Verified in Chromium: landing/results/clear/Chat,
clear-tap then Back, category-tap then Back, and tab-switch away
and Back (words kept, no dead Back), phone and desktop.

The node harness drives the real focus_trap module through the
search stages; the wiring itself is pinned in source because the
search state lives in the settings page closure.
"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_settings_search_registers_for_back():
    page = _read("js/features/settings/settings_page.js")
    assert ("import { pushOverlayHistory, popOverlayHistory } "
            "from '../../shared/focus_trap.js';") in page
    # Landing restores the words and re-arms: next Back clears.
    assert "const restoreSearch = () => {" in page
    assert "pushOverlayHistory(searchBack); // next Back clears" in page
    # Phone Back must not pop the keyboard over the results.
    assert "if (!matchMedia('(pointer:coarse)').matches) searchInput.focus();" in page
    # Every state change syncs: typing, landing/plain navigation
    # (showCategory), the back-row button and the section chips.
    assert page.count("syncSearchBack();") >= 4
    assert "syncSearchBack(); // RO-D: first word arms Back; erasing disarms" in page
    assert "syncSearchBack(); // RO-D: landing stays armed; plain nav disarms" in page
    assert "syncSearchBack(); // RO-D: leaving the landing disarms" in page
    # Leaving Settings disarms; a re-render replaces the registration.
    assert "if (event.detail?.destination !== 'settings') disarmSettingsSearchBack?.();" in page
    assert "disarmSettingsSearchBack = () => popOverlayHistory(searchBack);" in page
    # The in-page way back still exists and keeps its plain words.
    assert "Back to search results for" in page


def test_search_back_stages_in_node():
    node = shutil.which("node")
    assert node, "node is required for the overlay-history harness"
    script = r"""
const entries = [{ blank: true }, { sangamTab: 'main' },
                 { sangamTab: 'tool-settings' }];
let idx = 2;
let popstate = null;
globalThis.history = {
  get state() { return entries[idx]; },
  pushState(s) { entries.length = idx + 1; entries.push(s); idx += 1; },
  replaceState(s) { entries[idx] = s; },
  back() { if (idx > 0) { idx -= 1; popstate?.(); } },
};
const m = await import(process.argv[1]);
popstate = () => m.overlayHistoryBack();
const tick = () => new Promise((r) => setTimeout(r, 15));
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
// Mirror of the settings search state machine in settings_page.js.
let query = '', backQuery = '';
const searchBack = () => {
  if (backQuery && !query) {
    query = backQuery; backQuery = '';
    m.pushOverlayHistory(searchBack);
  } else if (query) {
    query = '';
  }
};
const sync = () => {
  if (query || backQuery) m.pushOverlayHistory(searchBack);
  else m.popOverlayHistory(searchBack);
};
const back = () => { idx -= 1; popstate(); };

// 1. Search -> landing -> Back = results, Back = cleared in
//    Settings, Back = previous tab. No stage is skipped or dead.
query = 'colour vision'; sync();
check('search arms one overlay entry',
  idx === 3 && entries[idx].sangamOverlay === 1);
backQuery = query; query = ''; sync(); // landing (showCategory)
check('landing keeps the same entry', idx === 3);
back();
check('Back from landing restores the words',
  query === 'colour vision' && backQuery === '' && idx === 3
  && entries[idx].sangamOverlay === 1);
back();
check('Back from results clears, still in Settings',
  query === '' && idx === 2 && entries[idx].sangamTab === 'tool-settings');
back();
check('next Back leaves Settings', idx === 1
  && entries[idx].sangamTab === 'main');

// 2. Clearing by tap consumes the entry: Back leaves at once.
idx = 2; entries.length = 3;
query = 'backup'; sync();
query = ''; sync(); // clear tap / Escape / category
await tick();
check('manual clear consumes the entry', idx === 2
  && !entries[idx].sangamOverlay);
back();
check('Back after manual clear leaves Settings', idx === 1);

// 3. A dialog over the landing: Back closes the dialog first,
//    the search stages follow in order.
idx = 2; entries.length = 3;
query = 'backup'; sync();
backQuery = query; query = ''; sync();
let dialogOpen = true;
const dialogClose = () => { dialogOpen = false; m.popOverlayHistory(dialogClose); };
m.pushOverlayHistory(dialogClose);
check('dialog shares the one entry', idx === 3);
back();
check('Back closes the dialog, landing kept',
  !dialogOpen && backQuery === 'backup' && idx === 3);
back();
check('Back then returns to results', query === 'backup' && idx === 3);
back();
check('Back then clears in Settings', query === '' && idx === 2);
"""
    result = subprocess.run(
        [node, "--input-type=module", "-e", script,
         str(FE / "js/shared/focus_trap.js")],
        capture_output=True, text=True, timeout=60, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
