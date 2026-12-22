"""P51B125-C probe: Settings one-place search, Design Current/reset,
draft/save truth (final, no redesign).

Audit at base 68c250f0c (1280x900 + 390x844, real backend + Chromium,
56-query battery both widths): no duplicate results, exact names
first, category full names, Design saved Current/reset-cancel/name
draft, no-result words and result landing were clean. Measured
defects, fixed here:
- Words typed while a profile Save was in flight were marked saved
  by its success toast and silently lost on a category switch
  (field reverted to the sent value, draft marker false).
- A saved profile kept showing untrimmed spaces the server had
  trimmed away.
- 'customize'/'customise'/'speaker' found nothing; 'mic' led with
  Microsoft 365 ahead of Voice; 'appearance' found 2 of its places
  and 'writing' only cleanup (one-word category names skipped the
  category-name search multi-word names already had).
Run: TMPDIR=/tmp/s125c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b125_c_settings.py
"""
from __future__ import annotations
import gzip, json, re, sys, time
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

def open_settings(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(900)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)

def goto(p, cat, chip=None):
    p.evaluate(f"document.querySelector('.sp-cat[data-cat=\"{cat}\"]').click()")
    p.wait_for_timeout(500)
    if chip:
        p.evaluate("""(g)=>{const b=[...document.querySelectorAll('.sp-subnav-chip')]
          .find(x=>x.innerText.trim()===g);b&&b.click()}""", chip)
        p.wait_for_timeout(500)

def search(p, q):
    p.evaluate("""(q)=>{const i=document.querySelector('#spSearchInput');i.focus();
      document.execCommand('selectAll',false,null);
      document.execCommand('insertText',false,q);}""", q)
    p.wait_for_timeout(450)
    return p.evaluate("""()=>[...document.querySelectorAll('#spList .sp-setting-row')]
      .filter(e=>e.checkVisibility()).map(r=>[(r.querySelector('.sp-setting-label')
      ?.innerText||r.querySelector('button')?.innerText||'')
      .replace(/\\(changed from default\\)/,'').replace(/\\s+/g,' ').trim(),
      r.querySelector('.sp-cat-badge')?.innerText||''])""")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b125probe", "password": "Probe-Test-Password-123"})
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
            delay = {"on": False}
            def route(r):
                if delay["on"] and r.request.method == "PUT" \
                        and "/user/profile" in r.request.url:
                    time.sleep(2.2)
                r.continue_()
            p.route("**/api/user/profile", route)
            open_settings(p, furl, "p51b125probe")

            # One place: exact name first, never a duplicate result.
            for q, first in [("web search", "Web search"), ("language", "Language"),
                             ("password", "Change password"),
                             ("theme", "Theme (Paper or Ink)"),
                             ("font size", "Text size")]:
                labels = [r[0] for r in search(p, q)]
                check(f"{w} search {q!r} exact first, no duplicates",
                      labels[:1] == [first] and len(labels) == len(set(labels)),
                      str(labels[:3]))
            check(f"{w} 'dark mode' one place",
                  [r[0] for r in search(p, "dark mode")] == ["Theme (Paper or Ink)"])
            # Everyday words reach their one place (were dead ends /
            # a prefix lookalike first at base).
            for q in ("customize", "customise"):
                res = search(p, q)
                check(f"{w} search {q!r} leads Design your Sangam",
                      [r[0] for r in res][:1] == ["Design your Sangam"], str(res[:3]))
            res = search(p, "speaker")
            check(f"{w} search 'speaker' leads Voice",
                  res[:1] and res[0][1] in ("Voice", "Voice & Output"), str(res[:3]))
            res = search(p, "mic")
            check(f"{w} search 'mic' leads Voice, not Microsoft",
                  res[:1] and res[0][1] in ("Voice", "Voice & Output"), str(res[:3]))
            # Category names find that category, one-word ones too.
            res = search(p, "appearance")
            labels = [r[0] for r in res]
            check(f"{w} 'appearance' finds its places, no duplicates",
                  len(res) >= 8 and labels[:1] == ["Theme (Paper or Ink)"]
                  and len(labels) == len(set(labels)), str(res[:4]))
            res = search(p, "writing")
            check(f"{w} 'writing' finds more than cleanup",
                  len(res) >= 5 and len({r[0] for r in res}) == len(res), str(res[:4]))
            res = search(p, "models & providers")
            check(f"{w} 'models & providers' leads with a main place",
                  [r[0] for r in res][:1] in (["Model catalogue"],
                      ["Provider API keys"], ["Default & pinned models"],
                      ["Default model"]) and len(res) >= 10, str(res[:3]))
            res = search(p, "zzzqqq")
            check(f"{w} no-match words are plain",
                  res == [] and "No settings match" in p.evaluate(
                      "()=>document.querySelector('#spList')?.innerText"))
            check(f"{w} overflow 0 in search",
                  p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") <= 1)

            # Design: Current truth, reset cancel keeps, reset
            # confirm restores defaults + Paper Current, saved kept.
            goto(p, "appearance"); p.wait_for_timeout(700)
            p.locator("[data-saved-name]").fill(f"Look125-{w}")
            p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
            rows = p.evaluate("()=>[...document.querySelectorAll('[data-saved-row]')]"
                              ".map(r=>r.innerText.replace(/\\n/g,' | '))")
            mine = [r for r in rows if f"Look125-{w}" in r]
            check(f"{w} saved look Current after save",
                  len(mine) == 1 and "Current" in mine[0], str(mine))
            p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
            p.wait_for_timeout(500)
            rows = p.evaluate("()=>[...document.querySelectorAll('[data-saved-row]')]"
                              ".map(r=>r.innerText.replace(/\\n/g,' | '))")
            mine = [r for r in rows if f"Look125-{w}" in r]
            check(f"{w} diverged look no longer Current",
                  len(mine) == 1 and "Current" not in mine[0], str(mine))
            p.locator("[data-appearance-reset-all]").click(); p.wait_for_timeout(600)
            p.evaluate("()=>document.querySelector('[data-confirm-cancel]')?.click()")
            p.wait_for_timeout(600)
            check(f"{w} reset cancel keeps look + focus back",
                  p.evaluate("""async()=>{const m=await import(
                    '/js/shared/settings_store.js');
                    return m.getSetting('density')}""") == "roomy"
                  and "Reset design" in p.evaluate(
                      "()=>document.activeElement?.innerText||''"))
            p.locator("[data-appearance-reset-all]").click(); p.wait_for_timeout(600)
            p.evaluate("()=>document.querySelector('[data-confirm-ok]')?.click()")
            p.wait_for_timeout(1000)
            vals = p.evaluate("""async()=>{const m=await import(
              '/js/shared/settings_store.js');
              return [m.getSetting('theme'), m.getSetting('density'),
                [...document.querySelectorAll('[data-theme-preset]')]
                  .find(b=>b.dataset.themePreset==='paper-light')
                  ?.innerText.includes('Current'),
                [...document.querySelectorAll('[data-saved-row]')]
                  .some(r=>r.innerText.includes('Look125-""" + str(w) + """'))]}""")
            check(f"{w} reset confirm defaults + Paper Current + saved kept",
                  vals == ["light", "comfortable", True, True], str(vals))
            check(f"{w} overflow 0 in Design",
                  p.evaluate("()=>document.documentElement.scrollWidth-innerWidth") <= 1)

            # Draft/save truth: edit during a slow save stays unsaved.
            goto(p, "general", "You"); p.wait_for_selector("[data-profile-name]")
            p.wait_for_timeout(700)
            p.locator("[data-profile-name]").fill(f"First125-{w}")
            delay["on"] = True
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(500)
            p.locator("[data-profile-name]").fill(f"Second125-{w}")
            p.wait_for_timeout(3200); delay["on"] = False
            state = p.evaluate("""()=>[document.querySelector(
              '[data-settings-section="profile"]')?.dataset.workspaceDraft,
              document.querySelector('[data-profile-name]')?.value]""")
            check(f"{w} words typed during save stay an unsaved draft",
                  state == ["true", f"Second125-{w}"], str(state))
            goto(p, "chat"); goto(p, "general", "You"); p.wait_for_timeout(900)
            check(f"{w} in-flight edit kept on category round-trip",
                  p.evaluate("()=>document.querySelector('[data-profile-name]')?.value")
                  == f"Second125-{w}")
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(1600)
            check(f"{w} its own Save clears the draft marker",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="profile"]')?.dataset.workspaceDraft""")
                  == "false")
            # Saved words shown are the stored (trimmed) words.
            p.locator("[data-profile-name]").fill(f"  Spaced125-{w}  ")
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(1600)
            state = p.evaluate("""()=>[document.querySelector(
              '[data-settings-section="profile"]')?.dataset.workspaceDraft,
              document.querySelector('[data-profile-name]')?.value]""")
            check(f"{w} saved profile shows trimmed stored words, no draft",
                  state == ["false", f"Spaced125-{w}"], str(state))
            # Refused number still says not saved and reverts.
            goto(p, "chat"); p.wait_for_timeout(500)
            before = p.evaluate(
                "()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value")
            p.evaluate("""()=>{const e=document.querySelector(
              '[aria-label="Chat width (exact pixels)"]');e.scrollIntoView();
              e.focus();document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'99999')}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(1000)
            check(f"{w} refused number says not saved, value reverts",
                  "not saved" in (p.evaluate(
                      "()=>document.querySelector('.toast-container')?.innerText") or "")
                  and p.evaluate("()=>document.querySelector("
                      "'[aria-label=\"Chat width (exact pixels)\"]')?.value") == before)
            ctx.close()
        browser.close()

    fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
    rx = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
                    r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        cur = stack.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore", encoding="utf-8")):
            stack.append((cur.parent / (mo.group(1) or mo.group(2))).resolve())
    files = list(seen) + [fe / r for r in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js", "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                for f in files)
    check("first-load gzip <=455000", total <= 455000,
          f"first_load_gz={total} headroom={455000 - total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS) - len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
