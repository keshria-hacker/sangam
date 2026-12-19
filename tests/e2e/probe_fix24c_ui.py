"""FIX24-UI probe C: after-checks for the five fixed groups + guards."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix24_ui as p24
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F24_SHOTS", "/tmp/s24a")); SHOTS.mkdir(parents=True, exist_ok=True)
dump, audit, shot, login = p24.dump, p24.audit, p24.shot, p24.login
SEL = dict(p24.CHROME)
SEL.update({"editKids":".msg-edit-actions,.msg-edit-actions button,.msg-edit-actions .settings-hint,.msg-edit-textarea",
 "shortcutRows":".shortcut-row","kbd":".shortcut-row kbd","grid":".shortcuts-grid",
 "paletteKids2":"[class*=palette] button,[class*=palette] input,[class*=palette] [role=option]"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix24ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        # 1. five files: all five chips survive, no error toast
        files=[]
        for i in range(5):
            f=SHOTS/f"batch-{i}.txt"; f.write_text(f"file {i} "+"x "*100); files.append(str(f))
        p.locator("#fileInput").set_input_files(files); p.wait_for_timeout(600)
        print("chips@600ms",p.locator("#fileChips .file-chip").count(),
              p.locator("#fileChips .file-chip-size").all_inner_texts())
        shot(p,"chips5-queued")
        for _ in range(30):
            if not any("…" in t for t in p.locator("#fileChips .file-chip-size").all_inner_texts()): break
            p.wait_for_timeout(1000)
        print("chips@6.6s",p.locator("#fileChips .file-chip").count(),
              p.locator("#fileChips .file-chip-size").all_inner_texts(),
              "error toasts",p.locator("#toastContainer .toast.error").count())
        dump(p,"chips5-after",SEL); shot(p,"chips5-after")
        # long-name toast title one line: force via duplicate? use unsupported ext batch
        while p.locator("#fileChips .file-chip-remove").count():
            p.locator("#fileChips .file-chip-remove").first.click(); p.wait_for_timeout(200)
        # 2. message + edit row + budget dialog
        p.locator("#messageInput").click(); p.keyboard.type("Plan my week in three lines")
        p.keyboard.press("Enter"); p.wait_for_timeout(9000)
        p.locator(".msg.user").first.hover(); p.wait_for_timeout(400)
        p.locator(".msg.user .msg-action-btn").first.click(); p.wait_for_timeout(700)
        dump(p,"edit-after",SEL); audit(p,"edit-after"); shot(p,"edit-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        p.locator("#messageInput").click()
        p.keyboard.type("count my tokens please this is a longer draft to count")
        p.wait_for_timeout(600); p.locator("#tokenCounter").click(); p.wait_for_timeout(900)
        dump(p,"budget-after",SEL); audit(p,"budget-after"); shot(p,"budget-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
        # 3. shortcuts: pills, scroll reaches last row
        p.locator("#profileSection").click(); p.wait_for_timeout(500)
        p.locator("#shortcutsBtn").click(); p.wait_for_timeout(800)
        print("shortcuts scroll",p.evaluate("""()=>{const g=document.querySelector('.shortcuts-grid');
          const rows=document.querySelectorAll('.shortcut-row');
          const before={scrollH:g.scrollHeight,clientH:g.clientHeight,rows:rows.length};
          g.scrollTop=g.scrollHeight;
          const last=rows[rows.length-1].getBoundingClientRect(),gr=g.getBoundingClientRect();
          return {...before,lastBottom:Math.round(last.bottom),gridBottom:Math.round(gr.bottom),
            lastText:rows[rows.length-1].innerText.trim().slice(0,40)}}"""))
        dump(p,"shortcuts-after",SEL); shot(p,"shortcuts-after")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        # 4. palette Ctrl+P
        p.locator("#messageInput").click(); p.keyboard.press("Control+p"); p.wait_for_timeout(900)
        dump(p,"palette",SEL); audit(p,"palette"); shot(p,"palette")
        p.keyboard.press("Escape"); p.wait_for_timeout(400)
        print("pageerrors",errs); c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",
                              has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl); dump(p,"phone",SEL); shot(p,"phone")
        print("phone pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
