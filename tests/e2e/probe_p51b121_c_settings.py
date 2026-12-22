"""P51B121-C probe: Settings self-organized re-probe (rename truth).

Audit at base 4faeaf439 (1280x900 + 390x844, real backend + Chromium):
12 categories/order/hints, one editor per setting (76 schema keys
across every group, 0 duplicates), exact-label search sweep (76
non-friendly labels, 0 not-first), draft kept, save truth, keyboard
and tap targets were clean. Measured defects: the 120-H rename to
"Models & providers" left two visible notes pointing at the old
"Providers & routing" name, and typing a category's full name in
search found almost nothing of it ('chat & composer' 1 result,
'voice & output' 1, 'agents & safety' led with a Privacy result,
'models & providers' led with Allow remote benchmark).
Run: TMPDIR=/tmp/s121c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b121_c_settings.py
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
    p.wait_for_timeout(500)
    return p.evaluate("""()=>[...document.querySelectorAll('#spList .sp-setting-row')]
      .filter(e=>e.checkVisibility()).map(r=>[(r.querySelector('.sp-setting-label')
      ?.innerText||r.querySelector('button')?.innerText||'')
      .replace(/\\(changed from default\\)/,'').replace(/\\s+/g,' ').trim(),
      r.querySelector('.sp-cat-badge')?.innerText||''])""")

CATS = ["General", "Appearance", "Chat & Composer", "Writing",
        "Voice & Output", "Knowledge & Memory", "Research & Web",
        "Models & providers", "Agents & Safety", "Usage",
        "Privacy & Data", "Devices"]

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b121probe", "password": "Probe-Test-Password-123"})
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
            open_settings(p, furl, "p51b121probe")

            cats = p.evaluate("""()=>[...document.querySelectorAll('.sp-cat')]
              .map(b=>[b.dataset.cat,b.querySelector('span').innerText.trim()])""")
            check(f"{w} 12 categories in order, Models & providers named",
                  [c[1] for c in cats] == CATS, str(cats))

            # Every category: title is its name, hint says what lives
            # there; scan every group for one-editor, tap and overflow.
            seen, dup_labels, small, hints_ok = {}, [], [], True
            for cat, label in cats:
                goto(p, cat)
                title = p.evaluate("()=>document.querySelector('#spTitle')?.innerText")
                hint = p.evaluate("()=>document.querySelector('#spCatHint')?.innerText") or ""
                hints_ok &= title == label and len(hint) > 12
                if cat == "models":
                    check(f"{w} models hint names keys + local models",
                          "local models" in hint and "keys" in hint.lower(), hint)
                chips = p.evaluate(
                    "()=>[...document.querySelectorAll('.sp-subnav-chip')].map(b=>b.innerText.trim())")
                for chip in (chips or [None]):
                    if chip:
                        goto(p, cat, chip)
                    p.wait_for_timeout(300)
                    info = p.evaluate("""()=>{
                      const rows=[...document.querySelectorAll('#spList .sp-setting-row')]
                        .filter(e=>e.checkVisibility());
                      const labels=rows.map(r=>(r.querySelector('.sp-setting-label')
                        ?.innerText||'').replace(/\\(changed from default\\)/,'')
                        .replace(/\\s+/g,' ').trim()).filter(Boolean);
                      const small=[...document.querySelectorAll(
                        '#spList button,#spList input,#spList select,#spList textarea,#spList a[href]')]
                        .filter(e=>e.checkVisibility()).filter(e=>{
                          const r=e.getBoundingClientRect();
                          const lr=e.closest('label')?.getBoundingClientRect();
                          return r.height<40 && !(lr && lr.height>=40);})
                        .map(e=>(e.innerText||e.getAttribute('aria-label')||e.tagName)
                          .replace(/\\s+/g,' ').trim().slice(0,40));
                      return {keys:rows.map(r=>r.dataset.key).filter(Boolean),
                        dupLabels:labels.filter((x,i)=>labels.indexOf(x)!==i),
                        small, overflow:document.documentElement.scrollWidth-innerWidth};
                    }""")
                    for k in info["keys"]:
                        seen.setdefault(k, []).append(f"{cat}/{chip}")
                    dup_labels += info["dupLabels"]
                    small += [f"{cat}/{chip}:{s}" for s in info["small"]]
                    if info["overflow"] > 1:
                        small.append(f"{cat}/{chip}:overflow{info['overflow']}")
            check(f"{w} every category title + plain hint", hints_ok)
            check(f"{w} one editor per setting across all groups",
                  len(seen) >= 70 and all(len(v) == 1 for v in seen.values())
                  and not dup_labels,
                  f"keys={len(seen)} dupKeys={[k for k,v in seen.items() if len(v)>1]} dupLabels={dup_labels}")
            check(f"{w} tap targets >=40 and overflow 0 in every group",
                  not small, str(small[:6]))

            # Rename truth: no visible note points at the old name.
            goto(p, "general", "You")
            p.wait_for_function(
                "()=>(document.querySelector('#spList')?.innerText.match(/Models & providers/g)||[]).length>=2",
                timeout=15000)
            text = p.evaluate("()=>document.querySelector('#spList')?.innerText") or ""
            check(f"{w} notes name Models & providers, never the old name",
                  "Providers & routing" not in text
                  and text.count("Models & providers") >= 2,
                  f"new={text.count('Models & providers')}")

            # Search: exact name first, one result per setting.
            for q, first in [("web search", "Web search"), ("language", "Language"),
                             ("default model", "Default model"),
                             ("chat width", "Chat width (exact pixels)"),
                             ("password", "Change password"),
                             ("theme", "Theme (Paper or Ink)")]:
                res = search(p, q)
                labels = [r[0] for r in res]
                check(f"{w} search {q!r} exact first, no duplicates",
                      labels[:1] == [first] and len(labels) == len(set(labels)),
                      str(labels[:3]))
            res = search(p, "dark mode")
            check(f"{w} 'dark mode' one place", [r[0] for r in res] == ["Theme (Paper or Ink)"], str(res))

            # Typing a category's full name finds that category.
            res = search(p, "models & providers")
            labels = [r[0] for r in res]
            check(f"{w} 'models & providers' leads with a main place",
                  labels[:1] in (["Model catalogue"], ["Provider API keys"],
                                 ["Default & pinned models"], ["Default model"])
                  and "Allow remote benchmark" not in labels[:3]
                  and len(labels) >= 10, str(labels[:4]))
            res = search(p, "chat & composer")
            check(f"{w} 'chat & composer' finds the chat places",
                  len(res) >= 10 and res[0][1] == "Chat & Composer", str(res[:3]))
            res = search(p, "voice & output")
            check(f"{w} 'voice & output' leads with Voice",
                  [r[0] for r in res][:1] == ["Voice"] and len(res) >= 3, str(res[:3]))
            res = search(p, "agents & safety")
            check(f"{w} 'agents & safety' leads with its own places",
                  res[0][1] == "Agents & Safety" and len(res) >= 3, str(res[:3]))
            res = search(p, "privacy & data")
            check(f"{w} 'privacy & data' leads with Data overview",
                  [r[0] for r in res][:1] == ["Data overview"], str(res[:3]))
            res = search(p, "knowledge & memory")
            check(f"{w} 'knowledge & memory' finds its places",
                  len(res) >= 3 and res[0][0] != "Usage analytics", str(res[:3]))

            # Keyboard: category arrows move, Enter opens; search
            # ArrowUp returns without editing, Escape clears.
            goto(p, "general")
            p.evaluate("document.querySelector('.sp-cat[data-cat=\"general\"]').focus()")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(200)
            moved = p.evaluate("()=>document.activeElement?.dataset?.cat")
            p.keyboard.press("Enter"); p.wait_for_timeout(600)
            check(f"{w} category ArrowDown + Enter opens Appearance",
                  moved == "appearance"
                  and p.evaluate("()=>document.querySelector('#spTitle')?.innerText") == "Appearance")
            goto(p, "chat")
            before = p.evaluate(
                "()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value")
            search(p, "chat width")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            p.keyboard.press("ArrowUp"); p.wait_for_timeout(250)
            check(f"{w} ArrowUp returns to search, value untouched",
                  p.evaluate("()=>document.activeElement?.id") == "spSearchInput"
                  and p.evaluate("()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value") == before)
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(250)
            p.keyboard.press("Escape"); p.wait_for_timeout(500)
            check(f"{w} Escape in results clears search, focus back",
                  p.evaluate("()=>[document.querySelector('#spSearchInput').value,"
                             "document.activeElement?.id]") == ["", "spSearchInput"])

            # Draft kept on switch + save truth.
            goto(p, "general", "You"); p.wait_for_selector("[data-profile-name]")
            p.wait_for_timeout(600)
            p.evaluate("""()=>{const e=document.querySelector('[data-profile-name]');
              e.scrollIntoView();e.focus();document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'Draft121XYZ')}""")
            p.wait_for_timeout(250)
            goto(p, "chat"); goto(p, "general", "You"); p.wait_for_timeout(800)
            check(f"{w} typed profile words kept on round-trip",
                  p.evaluate("()=>document.querySelector('[data-profile-name]')?.value")
                  == "Draft121XYZ")
            p.evaluate("document.querySelector('[data-profile-save]').click()")
            p.wait_for_timeout(1400)
            check(f"{w} profile save clears draft marker",
                  p.evaluate("""()=>document.querySelector(
                    '[data-settings-section="profile"]')?.dataset.workspaceDraft""")
                  == "false")
            goto(p, "chat"); p.wait_for_timeout(500)
            p.evaluate("""()=>{const e=document.querySelector('[aria-label="Chat width (exact pixels)"]');
              e.scrollIntoView();e.focus();document.execCommand('selectAll',false,null);
              document.execCommand('insertText',false,'99999')}""")
            p.keyboard.press("Enter"); p.wait_for_timeout(1000)
            check(f"{w} refused number says not saved, value reverts",
                  "not saved" in (p.evaluate(
                      "()=>document.querySelector('.toast-container')?.innerText") or "")
                  and p.evaluate("()=>document.querySelector('[aria-label=\"Chat width (exact pixels)\"]')?.value") == before)
            toggle_before = p.evaluate(
                "()=>document.querySelector('.sp-setting-row[data-key=\"showThinking\"] select')?.value")
            toggle_after = "hide" if toggle_before != "hide" else "expand"
            p.evaluate("""(v)=>{const e=document.querySelector(
              '.sp-setting-row[data-key="showThinking"] select');
              e.value=v;e.dispatchEvent(new Event('change',{bubbles:true}));}""", toggle_after)
            p.wait_for_timeout(1000)
            p.reload(); p.wait_for_timeout(1500)
            p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js');m.showTool('settings');}")
            p.wait_for_selector("#spSearchInput"); p.wait_for_timeout(600)
            goto(p, "chat"); p.wait_for_timeout(600)
            check(f"{w} setting save persists across reload",
                  p.evaluate("()=>document.querySelector('.sp-setting-row[data-key=\"showThinking\"] select')?.value")
                  == toggle_after)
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
