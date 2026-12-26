"""Round M lane E: nested-overlay dead Back entry + native dialogs.

Real-Chromium evidence (isolated backend, phone 390x844 touch):
drawer > profile, then tap-outside closed both but left a dead
history entry (next Back did nothing visible, the one after left
Sangam); choosing Settings from the nested profile left the same
dead entry (Back to Chat, Back again still Chat, then out). A native
<dialog> (Settings import review) was never registered: Back switched
the tab underneath it and then left Sangam with the dialog open; the
shared confirm dialog (Reset all settings) behaved the same.

Fix: one history entry represents the whole overlay stack however
deeply nested; Back closes the top overlay and re-pushes the entry
while more remain, closing the last by tap/Escape consumes it, and a
destination replaces it. Every showModal() registers centrally in
focus_trap.js (Back is the Escape twin — a busy dialog preventing
'cancel' while saving also refuses Back); the confirm dialog
registers its cancel close. The node harness below drives the real
module through those sequences; Chromium re-verified them in the app
(drawer/profile/Settings, import-review dialog, reset confirm, busy
dialog over drawer, welcome/sign-in).
"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FE = ROOT / "mainfiles/frontend"


def _read(rel):
    return (FE / rel).read_text(encoding="utf-8")


def test_single_entry_stack_and_central_dialog_registration():
    trap = _read("js/shared/focus_trap.js")
    assert "let entryLive = false;" in trap
    assert "HTMLDialogElement.prototype.showModal = function" in trap
    assert "new Event('cancel', { cancelable: true })" in trap
    assert "addEventListener('close', () => popOverlayHistory(close))" in trap
    # Tabs still own popstate and ask the helper first.
    assert "if (overlayHistoryBack()) return;" in _read(
        "js/features/tabs/tabs.js")
    confirm = _read("js/shared/confirm_dialog.js")
    assert "pushOverlayHistory(backClose)" in confirm
    assert "popOverlayHistory(backClose)" in confirm
    assert "const backClose = () => close(false);" in confirm


def test_overlay_stack_sequences_in_node():
    node = shutil.which("node")
    assert node, "node is required for the overlay-history harness"
    script = r"""
const entries = [{ blank: true }, { sangamTab: 'main' }];
let idx = 1;
let popstate = null;
globalThis.history = {
  get state() { return entries[idx]; },
  get length() { return entries.length; },
  pushState(s) { entries.length = idx + 1; entries.push(s); idx += 1; },
  replaceState(s) { entries[idx] = s; },
  back() { if (idx > 0) { idx -= 1; popstate?.(); } },
};
globalThis.HTMLDialogElement = class {
  constructor() { this.open = false; this._l = {}; this.busy = false; }
  addEventListener(t, fn) { (this._l[t] ??= []).push(fn); }
  dispatchEvent(e) {
    for (const fn of this._l[e.type] || []) fn(e);
    return !e.defaultPrevented;
  }
  showModal() {
    if (this.open) throw new Error('already open');
    this.open = true;
  }
  close() {
    if (!this.open) return;
    this.open = false;
    this.dispatchEvent(new Event('close'));
  }
};
const m = await import(process.argv[1]);
popstate = () => m.overlayHistoryBack();
const tick = () => new Promise((r) => setTimeout(r, 15));
const check = (name, cond) => {
  if (!cond) throw new Error('FAIL ' + name);
  console.log('ok', name);
};
const atBase = () => idx === 1 && !entries[idx].sangamOverlay;
function overlay(name, open) {
  const close = () => { open[name] = false; m.popOverlayHistory(close); };
  open[name] = true;
  m.pushOverlayHistory(close);
  return close;
}

// 1. Nested manual close of both: entry consumed, no dead Back.
{
  const open = {};
  const a = overlay('drawer', open);
  const b = overlay('profile', open);
  check('nested shares one entry', entries.length === 3 && idx === 2);
  b(); a(); await tick();
  check('manual close both lands at base', atBase());
  history.back(); // user Back: leaves, no dead press first
  check('next Back leaves directly', idx === 0);
  idx = 1; entries.length = 2;
}
// 2. Nested Back, Back: top first, then the rest, then out.
{
  const open = {};
  overlay('drawer', open); overlay('profile', open);
  history.back();
  check('Back closes profile only', !open.profile && open.drawer);
  check('entry re-pushed for drawer', entries[idx].sangamOverlay === 1);
  history.back();
  check('Back closes drawer at base', !open.drawer && atBase());
  history.back();
  check('Back leaves when nothing open', idx === 0);
  idx = 1; entries.length = 2;
}
// 3. Destination chosen from nested overlay replaces the one entry.
{
  const open = {};
  const a = overlay('drawer', open);
  const b = overlay('profile', open);
  b(); a();
  history.replaceState({ sangamTab: 'tool-settings' }); // tabs.js
  await tick();
  check('destination entry kept', entries[idx].sangamTab === 'tool-settings');
  history.back();
  check('Back from destination goes straight to base', atBase());
  entries.length = 2;
}
// 4. Native dialog over an overlay: Back closes dialog only;
//    manual dialog close leaves the overlay's Back intact.
{
  const open = {};
  overlay('drawer', open);
  const d = new HTMLDialogElement();
  d.showModal();
  check('dialog shares the entry', entries.length === 3 && idx === 2);
  history.back();
  check('Back closes dialog, drawer stays', !d.open && open.drawer);
  d.showModal();
  d.close(); await tick(); // manual close (button/Escape path)
  check('manual dialog close keeps drawer entry',
    open.drawer && entries[idx].sangamOverlay === 1);
  history.back();
  check('Back then closes drawer at base', !open.drawer && atBase());
  entries.length = 2;
}
// 5. Busy dialog prevents cancel: Back refused, entry stays armed.
{
  const d = new HTMLDialogElement();
  d.addEventListener('cancel', (e) => { if (d.busy) e.preventDefault(); });
  d.busy = true;
  d.showModal();
  history.back();
  check('busy dialog refuses Back', d.open && entries[idx].sangamOverlay === 1);
  d.busy = false;
  history.back();
  check('Back closes once not busy', !d.open && atBase());
  entries.length = 2;
}
// 6. Close then reopen in the same tick reuses the entry.
{
  const open = {};
  const a = overlay('menu', open);
  a();
  overlay('menu2', open);
  await tick();
  check('reopen reuses entry', open.menu2 && entries[idx].sangamOverlay === 1);
  history.back();
  check('Back closes reopened overlay', !open.menu2 && atBase());
  entries.length = 2;
}
console.log('ALL OK');
"""
    module = (FE / "js/shared/focus_trap.js").as_uri()
    out = subprocess.run(
        [node, "--input-type=module", "-e", script, module],
        capture_output=True, text=True, timeout=60, check=False)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "ALL OK" in out.stdout
    assert out.stdout.count("ok ") == 17, out.stdout
