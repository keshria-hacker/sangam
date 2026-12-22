"""P51B110-C probe: settings typed words kept + row label truth.

Audit at base 6193601a6 (1280x900 + 390x844, all 12 categories):
overflow 0, no duplicate labels, search clean. Measured defects:
typed-but-unsaved words in every explicit-Save custom form were
silently lost on a category switch (profile, personalization,
telling, Gotify, notification channels, budgets, search tuning —
only gateway/provider keys kept theirs); schema row names were
plain divs, so clicking the words did nothing; the changed-from-
default dot was title-only (screen readers never heard it); the
multiselect options had no group name; typed schema numbers/strings
had no leave warning before commit.
Run: TMPDIR=/dev/shm/s110c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b110_c_settings.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

FORMS = [
    ("profile", "general", "You", "[data-profile-save]"),
    ("personalization", "general", "You", "[data-p-save]"),
    ("gotify", "general", "Notifications", "[data-gotify-save]"),
    ("channel", "general", "Notifications", "[data-channel-save]"),
    ("budgets", "usage", None, "#budgetSave"),
    ("tuning", "knowledge", None, "[data-tuning-save]"),
]

def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(900)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)

def goto(p, cat, chip=None):
    p.evaluate(f"document.querySelector('.sp-cat[data-cat=\"{cat}\"]').click()")
    p.wait_for_timeout(650)
    if chip:
        p.evaluate("""(g)=>{const b=[...document.querySelectorAll('.sp-subnav-chip')]
          .find(x=>x.innerText.trim()===g);b&&b.click()}""", chip)
        p.wait_for_timeout(650)

def type_first(p, save, w=1280):
    return p.evaluate("""([save,w])=>{const b=document.querySelector(save);
      const host=b.closest('[data-settings-section]');
      const e=[...host.querySelectorAll('input,textarea')].find(x=>
        x.checkVisibility()&&!x.disabled&&['text','url','number',''].includes(x.type));
      if(!e)return null;e.scrollIntoView();e.focus();
      const v=e.type==='number'?'7.77':'TypedUnsavedXYZ'+w;
      document.execCommand('selectAll',false,null);
      document.execCommand('insertText',false,v);
      return [e.type,e.value,host.dataset.workspaceDraft]}""", [save, w])

def kept(p, save):
    return p.evaluate("""(save)=>{const b=document.querySelector(save);
      if(!b)return [];
      const host=b.closest('[data-settings-section]');
      return [...host.querySelectorAll('input,textarea')]
        .filter(e=>e.checkVisibility()).map(e=>String(e.value))
        .filter(v=>v.includes('TypedUnsaved')||v==='7.77')}""", save)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b110probe", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            open_settings(p, furl, "p51b110probe")

            for name, cat, chip, save in FORMS:
                goto(p, cat, chip); p.wait_for_selector(save); p.wait_for_timeout(900)
                typed = type_first(p, save, w); p.wait_for_timeout(250)
                goto(p, "chat"); goto(p, cat, chip); p.wait_for_timeout(900)
                check(f"{w} {name} typed words kept on category round-trip",
                      bool(kept(p, save)), f"typed={typed} kept={kept(p, save)}")

            # Telling timezone (time inputs resist synthetic typing).
            goto(p, "general", "Notifications"); p.wait_for_timeout(900)
            p.evaluate("""()=>{const e=document.querySelector(
              '[data-settings-section="telling"] input[type="text"]');
              e.scrollIntoView();e.focus();
              document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'Asia/Kolkata')}""")
            p.wait_for_timeout(250)
            goto(p, "chat"); goto(p, "general", "Notifications")
            p.wait_for_timeout(900)
            check(f"{w} telling timezone kept",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="telling"] input[type="text"]')?.value""")
                  == "Asia/Kolkata")

            # Saving profile clears the draft marker.
            goto(p, "general", "You"); p.wait_for_timeout(900)
            check(f"{w} profile draft marker before save",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="profile"]')?.dataset.workspaceDraft""")
                  == "true")
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(1500)
            check(f"{w} profile draft marker cleared after save",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="profile"]')?.dataset.workspaceDraft""")
                  == "false")

            # Row label click toggles a switch and focuses a number.
            goto(p, "chat")
            before = p.evaluate(
                "()=>document.querySelector('[data-key] input[type=checkbox]')?.checked")
            p.evaluate("""()=>{const r=[...document.querySelectorAll('.sp-setting-row')]
              .find(x=>x.querySelector('input[type=checkbox]'));
              r.querySelector('.sp-setting-label').click()}""")
            p.wait_for_timeout(500)
            check(f"{w} label click toggles switch",
                  p.evaluate("()=>document.querySelector('[data-key] input[type=checkbox]')?.checked")
                  != before)
            p.evaluate("""()=>{const e=document.querySelector(
              '[aria-label="Chat width (exact pixels)"]');
              e.closest('.sp-setting-row').querySelector('.sp-setting-label').click()}""")
            p.wait_for_timeout(300)
            check(f"{w} label click focuses number field",
                  p.evaluate("()=>document.activeElement?.getAttribute('aria-label')")
                  == "Chat width (exact pixels)")
            # Typed schema number carries the draft marker until commit.
            p.keyboard.press("Control+A"); p.keyboard.type("800")
            p.wait_for_timeout(250)
            check(f"{w} typed schema number marked unsaved",
                  p.evaluate("()=>document.activeElement?.dataset.workspaceDraft") == "true")
            p.keyboard.press("Enter"); p.wait_for_timeout(900)
            check(f"{w} committed schema number marker cleared + changed note",
                  p.evaluate("""()=>{const e=document.querySelector(
                    '[aria-label="Chat width (exact pixels)"]');
                    const note=e.closest('.sp-setting-row')
                      .querySelector('.sp-setting-label .sr-only');
                    return [e.dataset.workspaceDraft,note?.textContent,
                      note?.classList.contains('hidden')]}""")
                  == ["false", "(changed from default)", False])
            # Reset restores and hides the note.
            p.evaluate("""()=>document.querySelector(
              '[aria-label="Chat width (exact pixels)"]')
              .closest('.sp-setting-row').querySelector('.sp-reset-btn').click()""")
            p.wait_for_timeout(700)
            check(f"{w} reset hides changed note",
                  p.evaluate("""()=>document.querySelector(
                    '[aria-label="Chat width (exact pixels)"]')
                    .closest('.sp-setting-row')
                    .querySelector('.sp-setting-label .sr-only')
                    ?.classList.contains('hidden')""") is True)

            # Multiselect group name.
            goto(p, "agents")
            check(f"{w} multiselect group named",
                  p.evaluate("""()=>{const e=document.querySelector('.sp-multiselect');
                    return e&&[e.getAttribute('role'),e.getAttribute('aria-label')]}""")
                  == ["group", "Require approval for"])
            check(f"{w} overflow 0",
                  p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") <= 1)
            ctx.close()
        browser.close()
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
