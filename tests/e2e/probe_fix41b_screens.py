"""FIX41-D probe B: real Tab-walk focus indicator, Writing output box
measurement (transparent-output owner order, non-chat), slide editor
thumbs, poster hint, Files aria-busy settle, Settings sections audit,
sidebar chat-row F2 rename. Same AUDIT as probe_fix41_screens.
Run: TMPDIR=/dev/shm/s41d ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41b_screens.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix41_screens as f41
from playwright.sync_api import sync_playwright
login, open_tool = f29.login, f29.open_tool
AUDIT = f41.AUDIT

def show(label, r):
    keep = {k: v for k, v in r.items() if v}
    print(f"== {label} {json.dumps(keep)}", flush=True)

TABWALK = r"""() => {
 const e=document.activeElement;
 if(!e||e===document.body)return null;
 const s=getComputedStyle(e);
 return {tag:e.tagName, cls:(e.className||'').toString().slice(0,30),
   name:(e.getAttribute('aria-label')||e.innerText||e.placeholder||e.title||'')
     .trim().replace(/\s+/g,' ').slice(0,36),
   fv:e.matches(':focus-visible'),
   outline:s.outlineStyle+' '+s.outlineWidth,
   shadow:s.boxShadow.slice(0,40)};
}"""

def tabwalk(p, label, stops=50):
    p.evaluate("()=>{document.activeElement?.blur();}")
    seen, bad = [], []
    for _ in range(stops):
        p.keyboard.press("Tab")
        p.wait_for_timeout(60)
        r = p.evaluate(TABWALK)
        if not r:
            continue
        key = r["tag"] + r["cls"] + r["name"]
        if key in seen:
            break
        seen.append(key)
        has = (not r["outline"].startswith("none")) or r["shadow"] != "none"
        if not has:
            bad.append(r)
    print(f"== tabwalk {label} stops={len(seen)} noIndicator={json.dumps(bad[:10])}",
          flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix41seed", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in (1440, 390):
            c = browser.new_context(viewport={"width": w, "height": 900},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix41seed")
            if w == 1440:
                tabwalk(p, "chat")
            # Writing studio output measurement
            try:
                if open_tool(p, "create.documents"):
                    p.locator("[data-create-more]").first.click()
                    p.wait_for_timeout(400)
                    p.locator('[data-createsub="writing"]').first.click()
                    p.wait_for_timeout(700)
                    show(f"{w} writing", p.evaluate(AUDIT))
                    p.locator("[data-ws-purge-input]").fill(
                        "Hello\u200b world.\nSecond line of cleaned text.")
                    p.locator("[data-ws-purge-run]").click()
                    p.wait_for_timeout(600)
                    m = p.evaluate(r"""() => {
                      const out=document.querySelector('[data-ws-purge-out]');
                      const panel=out?.closest('.writing-panel');
                      const cs=e=>{if(!e)return null;const s=getComputedStyle(e);
                        const r=e.getBoundingClientRect();
                        return {bg:s.backgroundColor,border:s.borderTopWidth+' '+s.borderTopStyle,
                          radius:s.borderRadius,font:s.fontFamily.split(',')[0],
                          size:s.fontSize,pad:s.padding,w:Math.round(r.width),h:Math.round(r.height),
                          hidden:out.hidden,text:(out.innerText||'').slice(0,40)};};
                      return {output:cs(out),panel:cs(panel),
                        panels:document.querySelectorAll('.writing-panel').length};}""")
                    print(f"== {w} writing-measure {json.dumps(m)}", flush=True)
                    if w == 1440:
                        tabwalk(p, "writing", 30)
            except Exception as e:
                print("writing err", w, str(e)[:200], flush=True)
            # Slides editor via template
            try:
                if open_tool(p, "create.documents"):
                    p.wait_for_timeout(500)
                    btn = p.get_by_role("button", name="Lesson slides")
                    if btn.count():
                        btn.first.click(); p.wait_for_timeout(1200)
                    show(f"{w} slides-editor", p.evaluate(AUDIT))
                    m = p.evaluate(r"""() => [...document.querySelectorAll('.slide-thumb')]
                      .slice(0,3).map(e=>({tag:e.tagName,role:e.getAttribute('role'),
                        ti:e.tabIndex,label:e.getAttribute('aria-label'),
                        current:e.getAttribute('aria-current'),
                        nestedBtns:e.querySelectorAll('button').length}))""")
                    print(f"== {w} slide-thumbs {json.dumps(m)}", flush=True)
            except Exception as e:
                print("slides err", w, str(e)[:200], flush=True)
            # Poster hint full text
            try:
                if open_tool(p, "create.poster"):
                    hints = p.evaluate(r"""() => [...document.querySelectorAll('.settings-hint')]
                      .map(e=>e.innerText.trim()).filter(t=>/drag/i.test(t))""")
                    print(f"== {w} poster-hints {json.dumps(hints)}", flush=True)
            except Exception as e:
                print("poster err", w, str(e)[:160], flush=True)
            # Files aria-busy after settle
            try:
                if open_tool(p, "knowledge.files"):
                    p.wait_for_timeout(3000)
                    busy = p.evaluate(r"""() => [...document.querySelectorAll('[aria-busy="true"]')]
                      .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,30))""")
                    print(f"== {w} files-busy-settled {json.dumps(busy)}", flush=True)
            except Exception as e:
                print("files err", w, str(e)[:160], flush=True)
            # Settings every section
            try:
                if open_tool(p, "settings.models"):
                    cats = p.locator(".sp-cat")
                    n = cats.count()
                    for i in range(n):
                        try:
                            cats.nth(i).click(); p.wait_for_timeout(450)
                            label = cats.nth(i).inner_text().strip().split("\n")[0]
                            show(f"{w} settings[{label}]", p.evaluate(AUDIT))
                        except Exception as e:
                            print("settings cat err", i, str(e)[:120], flush=True)
                    if w == 1440:
                        tabwalk(p, "settings", 40)
            except Exception as e:
                print("settings err", w, str(e)[:200], flush=True)
            c.close()
        # Sidebar chat row F2 (desktop)
        c = browser.new_context(viewport={"width": 1440, "height": 900},
                                service_workers="block")
        c.add_init_script(
            f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p = c.new_page(); p.set_default_timeout(9000)
        login(p, furl, user="fix41seed")
        try:
            p.locator("#messageInput").fill("Rename me please")
            p.keyboard.press("Enter")
            p.wait_for_timeout(3500)
            rows = p.locator(".chat-item")
            print("sidebar rows", rows.count(), flush=True)
            if rows.count():
                info = rows.first.evaluate(r"""e=>({tag:e.tagName,role:e.getAttribute('role'),
                  ti:e.tabIndex,label:e.getAttribute('aria-label'),title:e.title,
                  text:e.innerText.trim().slice(0,50)})""")
                print(f"== sidebar-row {json.dumps(info)}", flush=True)
                rows.first.focus()
                p.keyboard.press("F2")
                p.wait_for_timeout(500)
                ren = p.evaluate(r"""() => {
                  const i=document.querySelector('.chat-item input, input[aria-label^="Rename chat"]');
                  return {renameInput:!!i, active:document.activeElement?.tagName,
                    activeLabel:document.activeElement?.getAttribute?.('aria-label')};}""")
                print(f"== sidebar-F2 {json.dumps(ren)}", flush=True)
        except Exception as e:
            print("sidebar err", str(e)[:240], flush=True)
        c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
