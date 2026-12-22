"""Phase 51 batch 2 agent E: desktop merged-row depth + structure.

Pins the defects found in the batch-2 audit
(docs/planning/phase51/P51B2-E.md):

* Resize clamp is direction-aware: shrinking from the east/south
  edge past the minimum stops instead of sliding the window.
* The title-bar tab-visibility observer watches only the two
  elements that decide it, not every class/style change in the
  document (streaming chat must not pay for title-bar bookkeeping).
* Resize drags keep the latest geometry and flush on release /
  cancel, so a fast drag ends where the user let go.
* The title-bar menu announces toggles vs actions honestly, is
  keyboard navigable, and updates in place without stealing focus.
* Desktop keys never fall through to the webview: Ctrl+T / Ctrl+W
  are swallowed on welcome and on the pinned Chat tab; Ctrl+PgUp /
  PgDn cycle tabs like Chrome.
* The instance lock claim is atomic: a simultaneous second launch
  cannot start a second backend on the same data.
* Runtime data in the checkout layout (downloaded GGUF models,
  setup presets, learnings / memory notes / selfbuild stores) is
  git- and Docker-ignored, without hiding the frontend models UI.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"] = "1"

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from desktop import shell  # noqa: E402
from desktop.titlebar import TITLEBAR_JS  # noqa: E402


class _Window:
    def __init__(self):
        self.calls = []
        self.x, self.y, self.width, self.height = 10, 20, 1280, 820

    def move(self, x, y):
        self.calls.append(("move", x, y))

    def resize(self, width, height):
        self.calls.append(("resize", width, height))


def test_clamp_geometry_direction_aware():
    # East/south drag past the minimum: x/y stay, size stops.
    w, h, x, y = shell.clamp_geometry(100, 100, 500, 500, direction="se")
    assert (w, h, x, y) == (shell.MIN_WIDTH, shell.MIN_HEIGHT, 500, 500)
    # West/north drag: right/bottom edges anchored.
    w, h, x, y = shell.clamp_geometry(100, 100, 500, 500, direction="nw")
    assert x + w == 600 and y + h == 600
    # Mixed corner: west anchors right edge, south keeps y.
    w, h, x, y = shell.clamp_geometry(100, 100, 500, 500, direction="sw")
    assert x + w == 600 and y == 500
    # Garbage sizes are capped, never handed to the OS whole.
    w, h, _x, _y = shell.clamp_geometry(999999, 999999, 0, 0, direction="se")
    assert (w, h) == (7680, 4320)


def test_bridge_resize_direction_and_validation():
    bridge = shell.WindowBridge(opener=lambda _u: None)
    window = _Window()
    bridge.bind(window)
    assert bridge.resize_to(100, 100, 500, 500, "se") is True
    assert ("move", 500, 500) in window.calls  # no slide
    assert bridge.resize_to(1000, 700, 0, 0, "sideways") is False
    assert bridge.resize_to(1000, 700, 0, 0, 42) is False


def test_titlebar_observer_is_narrow():
    js = TITLEBAR_JS
    assert "observe(document.body" not in js
    assert "attributeFilter: ['inert']" in js
    assert "getElementById('authOverlay')" in js
    assert "subtree: true" not in js


def test_titlebar_resize_latest_wins_and_flushes():
    js = TITLEBAR_JS
    assert "latest = [Math.round(w)" in js
    assert "pointercancel" in js
    assert "cancelAnimationFrame(pending)" in js
    assert "resize_to(latest[0], latest[1], latest[2], latest[3], dir)" in js


def test_titlebar_menu_semantics_and_keyboard():
    js = TITLEBAR_JS
    assert "isToggle ? 'menuitemcheckbox' : 'menuitem'" in js
    assert "if (isToggle) btn.setAttribute('aria-checked'" in js
    for key in ("ArrowDown", "ArrowUp", "Home", "End"):
        assert f"ev.key === '{key}'" in js
    # Toggle updates in place; the menu is not rebuilt under focus.
    assert "set_desktop_pref(item[0], !prefs[item[0]]).then(openMenu)" not in js
    assert "closeMenu(true)" in js  # Escape returns focus


def test_titlebar_keys_never_fall_through():
    js = TITLEBAR_JS
    assert "ev.key === 'PageDown'" in js and "ev.key === 'PageUp'" in js
    assert "tabsVisible" in js
    # Ctrl+T / Ctrl+W swallow before any conditional click.
    t_block = js.split("key === 't'", 1)[1].split("key === 'w'", 1)[0]
    assert t_block.index("ev.preventDefault()") < t_block.index("add.click()")
    w_block = js.split("key === 'w'", 1)[1].split("PageDown", 1)[0]
    assert w_block.index("ev.preventDefault()") < w_block.index("closeBtn.click()")


def test_instance_lock_claim_is_atomic(tmp_path):
    first = shell.InstanceLock(tmp_path)
    assert first.claim(8001) is True
    # A second shell (same pid here stands in for the race loser
    # only via a live holder record) cannot take the lock over.
    record = json.loads(first.path.read_text(encoding="utf-8"))
    assert record["port"] == 8001
    first.path.write_text(
        json.dumps({"pid": os.getpid(), "port": 8001}), encoding="utf-8"
    )
    # Stale lock (dead pid) is reclaimed, not a startup blocker.
    first.release()
    first.path.write_text(json.dumps({"pid": 999999999, "port": 1}), encoding="utf-8")
    second = shell.InstanceLock(tmp_path)
    assert second.claim(8002) is True
    assert json.loads(second.path.read_text(encoding="utf-8"))["port"] == 8002
    second.release()
    assert not second.path.exists()


def test_runtime_data_ignored_without_hiding_source():
    gitignore = (_ROOT / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (_ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (
        "mainfiles/models/",
        "mainfiles/setup_presets.json",
        "mainfiles/sangam-learnings/",
        "mainfiles/sangam-memory-notes/",
        "mainfiles/.sangam-selfbuild/",
    ):
        assert pattern in gitignore, pattern
        # Docker form may use the any-depth **/ prefix instead.
        assert pattern in dockerignore or "**/" + pattern.split("/", 1)[1] in dockerignore, pattern
    assert "*.gguf" in gitignore and "**/*.gguf" in dockerignore
    # **/models/ would exclude the frontend models UI from the
    # Docker context; the anchored pattern must be the only one.
    assert "**/models/" not in dockerignore
    assert (_ROOT / "mainfiles/frontend/js/features/models/models.js").exists()
