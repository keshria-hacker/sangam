"""P51B120-C probe: Design your Sangam saved/restore/reset/Current.

Audit at base d797f086e (1280x900 + 390x844, real backend +
Chromium). Clean at base: overflow 0 with details open and a
64-char saved name, every Design target >=40px and named,
ready looks/saved/accent order, segment names unique, saved
apply restores density/accent/mode, reset design restores
defaults and keeps saved themes, focus lands after resets.
Measured defects at base, fixed here:
- A saved look whose background is your own image read Current
  even after the image link changed, and Apply did not restore
  the saved link (it is never captured) -- a false Current.
- Applying a saved theme silently replaced colours set by hand
  (ready looks already ask first; saved themes did not).
- Beginner jargon: "0 overrides", "Reset all theme tokens?",
  "WCAG AA", "Theme JSON", duplicate-name errors; a refused
  import left focus on the button and the pasted words unmarked.
Run: TMPDIR=/tmp/s120c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b120_c_design.py
"""
from __future__ import annotations
import gzip, json, re, sys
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

GET = """async(keys)=>{const m=await import('/js/shared/settings_store.js');
  return Object.fromEntries(keys.map(k=>[k,m.getSetting(k)]))}"""
SET = """async([k,v])=>{const m=await import('/js/shared/settings_store.js');
  m.setSetting(k,v)}"""

def open_design(p, furl, user):
    f29.login(p, furl, user); p.wait_for_timeout(900)
    p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');"
               "m.showTool('settings');}")
    p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(500)
    p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]').click()")
    p.wait_for_timeout(800)

def presets(p):
    return p.evaluate("()=>Object.fromEntries([...document.querySelectorAll"
                      "('[data-theme-preset]')].map(b=>[b.dataset.themePreset,"
                      "b.innerText.includes('Current')]))")
def rows(p):
    return p.evaluate("()=>[...document.querySelectorAll('[data-saved-row]')]"
                      ".map(r=>r.innerText.replace(/\\n/g,' | '))")
def focus(p):
    return p.evaluate("()=>{const e=document.activeElement;return e.tagName+' '"
                      "+(e.getAttribute?.('aria-label')||e.innerText||"
                      "e.placeholder||'').trim().slice(0,60)}")
def click_confirm(p, ok):
    p.evaluate("(ok)=>document.querySelector(ok?'[data-confirm-ok]':"
               "'[data-confirm-cancel]')?.click()", ok)
def dialog(p):
    return p.evaluate("()=>document.querySelector('.confirm-dialog')"
                      "?.innerText.replace(/\\n+/g,' | ')||''")

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b120probe", "password": "Probe-Test-Password-123"})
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
            open_design(p, furl, "p51b120probe")
            if w == 1280:
                p.locator("[data-saved-name]").fill(
                    "A very long saved theme name for my whole Sangam look 1234567890")
                p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
            p.evaluate("document.querySelectorAll('.sp-list details')"
                       ".forEach(d=>d.open=true)"); p.wait_for_timeout(500)
            m = p.evaluate("""()=>{const sec=document.querySelector(
             '[data-preset-gallery]').closest('.sp-custom-section');
             const small=[],noname=[];
             for(const e of sec.querySelectorAll('button,input,select,textarea,summary')){
              if(!e.checkVisibility()||e.disabled)continue;
              const r=e.getBoundingClientRect();
              const name=(e.getAttribute('aria-label')||e.innerText||e.placeholder||'')
                .trim().slice(0,45);
              if(r.height<39.5||r.width<39.5)
                small.push([e.tagName,e.type||'',name,Math.round(r.width),Math.round(r.height)]);
              const labelled=e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')
                ||(e.id&&document.querySelector(`label[for="${e.id}"]`))
                ||e.closest('label')||(e.innerText||'').trim();
              if(!labelled)noname.push([e.tagName,e.type||'']);}
             const seg=[...sec.querySelectorAll('[data-design-key]')]
               .map(b=>b.getAttribute('aria-label'));
             return {small:small.slice(0,6),noname,
              ov:document.documentElement.scrollWidth-innerWidth,
              heads:[...sec.querySelectorAll('h3,h4')].map(e=>e.innerText.trim()).slice(0,4),
              segUnique:seg.length===new Set(seg).size&&seg.every(Boolean),
              text:sec.innerText};}""")
            check(f"{w} Design targets>=40 named overflow0 long-name",
                  not m["small"] and not m["noname"] and m["ov"] == 0,
                  str(m["small"]) + str(m["noname"]) + f" ov={m['ov']}")
            check(f"{w} order ready/saved/accent + segment names unique",
                  m["heads"] == ["Design your Sangam", "Ready looks",
                                 "Saved themes", "Accent"] and m["segUnique"],
                  str(m["heads"]))
            check(f"{w} plain words (no overrides/WCAG/token/JSON jargon)",
                  all(s not in m["text"] for s in
                      ("overrides", "WCAG", "theme tokens", "Theme JSON",
                       "Override ", "Semantic", "Code chrome"))
                  and "own colours" in m["text"], "")
            check(f"{w} Paper Current at default", presets(p)["paper-light"] is True,
                  str(presets(p)))
            ctx.close()

        ctx = browser.new_context(viewport={"width": 1280, "height": 900},
                                  service_workers="block")
        ctx.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
        p = ctx.new_page(); p.set_default_timeout(20000)
        p.on("pageerror", lambda e: errors.append(str(e)))
        open_design(p, furl, "p51b120probe")
        check("saved look Current after save", "Current" in rows(p)[0], rows(p)[0])
        # Diverge look-only, apply restores without a dialog.
        p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
        p.wait_for_timeout(500)
        p.locator('[data-accent-swatch="teal"]').click(); p.wait_for_timeout(500)
        check("diverged -> saved not Current", "Current" not in rows(p)[0], rows(p)[0])
        p.locator("[data-saved-apply]").first.click(); p.wait_for_timeout(800)
        vals = p.evaluate(GET, ["density", "accentColor", "theme"])
        check("apply saved restores look + Current, no dialog",
              vals == {"density": "comfortable", "accentColor": "amber",
                       "theme": "light"} and "Current" in rows(p)[0]
              and not dialog(p), f"{vals} {rows(p)[0]}")
        # Colours set by hand: applying a saved theme must ask first.
        p.locator("[data-accent-input]").fill("#123456")
        p.locator("[data-accent-input]").press("Enter"); p.wait_for_timeout(700)
        p.locator("[data-saved-apply]").first.click(); p.wait_for_timeout(700)
        d = dialog(p)
        check("apply saved asks before replacing own colours (plain)",
              "colours you set yourself" in d and "token" not in d.lower(), d)
        click_confirm(p, False)
        p.wait_for_timeout(600)
        check("cancel keeps own colour + focus back on Apply",
              p.evaluate(GET, ["customThemeTokens"])["customThemeTokens"]
              == '{"--accent":"#123456"}' and "Apply theme" in focus(p), focus(p))
        p.locator("[data-saved-apply]").first.click(); p.wait_for_timeout(700)
        click_confirm(p, True)
        p.wait_for_timeout(800)
        check("confirm apply restores + Current",
              p.evaluate(GET, ["customThemeTokens"])["customThemeTokens"] == "{}"
              and "Current" in rows(p)[0], rows(p)[0])
        # Own-image background: link is never captured, so no Current.
        p.evaluate(SET, ["chatBackground", "image"])
        p.evaluate(SET, ["chatBackgroundImage", "https://example.com/a.png"])
        p.wait_for_timeout(600)
        p.locator("[data-saved-name]").fill("Image look")
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
        check("image look does not claim Current (link not saved)",
              "Current" not in rows(p)[-1], rows(p)[-1])
        p.evaluate(SET, ["chatBackgroundImage", "https://example.com/b.png"])
        p.wait_for_timeout(600)
        p.locator("[data-saved-apply]").last.click(); p.wait_for_timeout(800)
        check("apply image look keeps your link, still not Current",
              p.evaluate(GET, ["chatBackgroundImage"])["chatBackgroundImage"]
              == "https://example.com/b.png" and "Current" not in rows(p)[-1],
              rows(p)[-1])
        p.evaluate(SET, ["chatBackground", "scene-lotus-dawn"])
        p.evaluate(SET, ["chatBackgroundImage", ""]); p.wait_for_timeout(600)
        # Banner words: saved Current honesty stands.
        p.evaluate(SET, ["announcementBanner", "Hello"]); p.wait_for_timeout(500)
        p.locator("[data-saved-name]").fill("Banner look")
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(800)
        banner_current = "Current" in rows(p)[-1]
        p.evaluate(SET, ["announcementBanner", ""]); p.wait_for_timeout(600)
        check("banner look Current only once banner cleared",
              not banner_current and "Current" in rows(p)[-1], rows(p)[-1])
        # Plain name errors, focus in the field.
        p.locator("[data-saved-name]").fill("Banner look")
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(500)
        err = p.evaluate("()=>document.querySelector('[data-saved-error]').innerText")
        check("duplicate name refused plainly + focus in name field",
              "already uses that name" in err and "Name for" in focus(p),
              err + " " + focus(p))
        p.locator("[data-saved-name]").fill("x" * 65)
        p.locator("[data-saved-create]").click(); p.wait_for_timeout(500)
        err = p.evaluate("()=>document.querySelector('[data-saved-error]').innerText")
        check("too-long name refused plainly", "64 characters" in err, err)
        # Import refusals: plain, pasted words marked + focused.
        p.evaluate("document.querySelector('.studio-import-export').open=true")
        p.wait_for_timeout(300)
        p.locator("[data-import-paste]").fill(
            '{"kind":"sangam-theme","version":1,"name":"Banner look",'
            '"theme":"dark","tokens":{}}')
        p.locator("[data-import-paste-btn]").click(); p.wait_for_timeout(600)
        st = p.evaluate("()=>document.querySelector('[data-import-status]').innerText")
        check("import duplicate plain + focus in pasted words",
              "already uses that name" in st
              and p.evaluate("()=>document.activeElement.hasAttribute"
                             "('data-import-paste')"), st + " " + focus(p))
        p.locator("[data-import-paste]").fill("not json")
        p.locator("[data-import-paste-btn]").click(); p.wait_for_timeout(500)
        st = p.evaluate("()=>document.querySelector('[data-import-status]').innerText")
        check("import unreadable plain + marked",
              "could not read" in st
              and p.evaluate("()=>document.querySelector('[data-import-paste]')"
                             ".getAttribute('aria-invalid')") == "true", st)
        # Reset colours: plain dialog, cancel/confirm focus truth.
        p.locator("[data-accent-input]").fill("#654321")
        p.locator("[data-accent-input]").press("Enter"); p.wait_for_timeout(700)
        p.locator("[data-tokens-reset-all]").click(); p.wait_for_timeout(700)
        d = dialog(p)
        check("reset colours dialog plain words",
              "Reset your own colours?" in d and "token" not in d.lower(), d)
        click_confirm(p, False)
        p.wait_for_timeout(600)
        check("reset colours cancel keeps colour + focus back",
              "#654321" in p.evaluate(GET, ["customThemeTokens"])["customThemeTokens"]
              and "Reset colours" in focus(p), focus(p))
        p.locator("[data-tokens-reset-all]").click(); p.wait_for_timeout(700)
        click_confirm(p, True)
        p.wait_for_timeout(800)
        check("reset colours clears + focus on Reset design",
              p.evaluate(GET, ["customThemeTokens"])["customThemeTokens"] == "{}"
              and "Reset design" in focus(p), focus(p))
        # Ready look restore stands.
        p.locator('[data-theme-preset="sangam-dark"]').click(); p.wait_for_timeout(800)
        p.locator('[data-design-key="density"][data-design-value="roomy"]').click()
        p.wait_for_timeout(500)
        p.locator('[data-theme-preset="sangam-dark"]').click(); p.wait_for_timeout(800)
        check("Ink re-apply restores + Current",
              presets(p)["sangam-dark"]
              and p.evaluate(GET, ["density"])["density"] == "comfortable",
              str(presets(p)))
        # Reset design: defaults, Paper Current, saved kept, survives reload.
        p.evaluate(SET, ["reduceMotion", True]); p.wait_for_timeout(400)
        p.locator("[data-appearance-reset-all]").click(); p.wait_for_timeout(700)
        click_confirm(p, True)
        p.wait_for_timeout(1000)
        vals = p.evaluate(GET, ["theme", "accentColor", "density", "fontSize",
                                "customThemeTokens", "reduceMotion"])
        check("reset design defaults + Paper Current + saved kept + focus",
              vals == {"theme": "light", "accentColor": "amber",
                       "density": "comfortable", "fontSize": 14,
                       "customThemeTokens": "{}", "reduceMotion": False}
              and presets(p)["paper-light"] and len(rows(p)) == 3
              and "Reset design" in focus(p), f"{vals} {rows(p)} {focus(p)}")
        p.wait_for_timeout(2200)  # settings save debounce + PUT
        p.reload(); p.wait_for_timeout(1600)
        p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');"
                   "m.showTool('settings');}"); p.wait_for_timeout(600)
        p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]').click()")
        p.wait_for_timeout(900)
        check("after reload Paper Current + saved themes restored",
              presets(p)["paper-light"] and len(rows(p)) == 3,
              f"{presets(p)} {rows(p)}")
        ctx.close(); browser.close()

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
