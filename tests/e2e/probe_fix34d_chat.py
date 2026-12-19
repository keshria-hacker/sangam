"""FIX34-A probe 4: generation interruption paths, control shift, phone chips."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix34_chat import dump, SHOTS
from probe_fix34c_chat import DELAY_JS, msgtext
from playwright.sync_api import sync_playwright
CONTROLS = """()=>{const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility())return null;const r=el.getBoundingClientRect();
  return[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
 return{model:b(q('#modelSelectorBtn')),attach:b(q('#attachBtn')),sources:b(q('#sourcesBtn')),
  more:b(q('#composerMoreBtn')),format:b(q('#formatBtn,[data-format-toggle],.format-toggle')),
  token:b(q('#tokenCounter')),send:b(q('#sendBtn')),stop:b(q('#stopBtn')),mic:b(q('#micBtn')),
  composer:b(q('#composer'))}}"""
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix34d","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(DELAY_JS)
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34d");p.wait_for_timeout(1500)
        inp=p.locator("#messageInput")
        print("controls empty",json.dumps(p.evaluate(CONTROLS)))
        inp.click();p.keyboard.type("word "*120);p.wait_for_timeout(600)
        print("controls long",json.dumps(p.evaluate(CONTROLS)))
        p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(400)
        print("controls cleared",json.dumps(p.evaluate(CONTROLS)))
        # model menu keys
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(700)
        p.keyboard.press("ArrowDown");p.wait_for_timeout(400);dump(p,"model-down")
        p.keyboard.press("ArrowDown");p.wait_for_timeout(300);dump(p,"model-down2")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"model-esc")
        # voice failure: More stays? toast overlap?
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(500)
        vs=p.locator("#voiceSessionBtn:visible")
        if vs.count():
            vs.first.click();p.wait_for_timeout(1200);dump(p,"voice-fail")
            print("toast/menu boxes",p.evaluate("""()=>{const t=document.querySelector('.toast');
              const m=document.querySelector('#composerMore');
              const b=e=>{if(!e||!e.checkVisibility())return null;const r=e.getBoundingClientRect();
               return[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]};
              return{toast:b(t),menu:b(m)}}"""))
            p.screenshot(path=str(SHOTS/"voice-fail.png"))
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"voice-fail-esc")
        # generating: edit/regen/new-chat during
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("Explain gravity simply please");p.keyboard.press("Enter")
        p.wait_for_timeout(1200);dump(p,"generating")
        print("sidebar during",p.evaluate("()=>document.querySelector('.sidebar')?.innerText.replace(/\\s+/g,' ').slice(0,200)"))
        # thinking toggle during
        th=p.locator(".msg-thinking button:visible,.thinking-toggle:visible,button:has-text('Connecting'):visible")
        print("connecting btn",th.count(),th.first.bounding_box() if th.count() else None,
              th.first.get_attribute("aria-expanded") if th.count() else None)
        if th.count():
            th.first.click();p.wait_for_timeout(600);dump(p,"connecting-expanded")
            print("expanded text:",msgtext(p))
        nb=p.locator(".sidebar button:has-text('New chat'):visible")
        nb.first.click();p.wait_for_timeout(1200);dump(p,"newchat-during-gen")
        print("sidebar after newchat",p.evaluate("()=>document.querySelector('.sidebar')?.innerText.replace(/\\s+/g,' ').slice(0,250)"))
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        p.wait_for_timeout(9000);dump(p,"gen-finished-elsewhere")
        rows=p.locator(".chat-item:visible");print("rows",rows.count())
        if rows.count():
            rows.first.click();p.wait_for_timeout(1800);dump(p,"reopened-gen-chat")
            print("reopened text:",msgtext(p))
        # edit/regen during generation (second turn delayed)
        p.evaluate("()=>localStorage.setItem('f34-delay','9000')")
        inp.click();p.keyboard.type("Second question about rivers");p.keyboard.press("Enter")
        p.wait_for_timeout(1200);dump(p,"generating2")
        acts=p.evaluate("""()=>[...document.querySelectorAll('.msg-actions button,.message-actions button')]
          .filter(e=>e.checkVisibility()).map(e=>[e.getAttribute('aria-label'),e.disabled])""")
        print("actions during gen",json.dumps(acts))
        regen=p.locator("button[aria-label='Regenerate response']:visible")
        print("regen visible during",regen.count())
        p.evaluate("()=>localStorage.setItem('f34-delay','0')")
        stop=p.locator("#stopBtn:visible")
        if stop.count(): stop.first.click()
        p.wait_for_timeout(2000);dump(p,"stopped2")
        print("stopped2 text:",msgtext(p))
        print("errs",errs);c.close()
        # phone chips long names + more submenu
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34d");p.wait_for_timeout(1500);dump(p,"phone-empty")
        f1=SHOTS/"a-very-long-file-name-for-my-college-project-notes-final-version.txt"
        f1.write_text("long name body\n"*10)
        f2=SHOTS/"second-file.txt";f2.write_text("second\n"*10)
        p.locator("#fileInput").set_input_files([str(f1),str(f2)]);p.wait_for_timeout(4000);dump(p,"phone-chips")
        p.screenshot(path=str(SHOTS/"phone-chips.png"))
        print("phone controls",json.dumps(p.evaluate(CONTROLS)))
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
