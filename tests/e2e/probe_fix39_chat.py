"""FIX39-A probe: modifier keys in menus, format table/list edges, More Tab."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F39_SHOTS", "/dev/shm/fix39a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;const c=q('#composer')?.getBoundingClientRect();const ta=q('#messageInput');
 return{active:(ae?.id||ae?.getAttribute?.('aria-label')||ae?.className?.toString().slice(0,40)||ae?.tagName),
  val:ta?.value,sel:[ta?.selectionStart,ta?.selectionEnd],
  comp:c&&[Math.round(c.width),Math.round(c.height)],overflow:document.documentElement.scrollWidth-innerWidth,
  menus:[...document.querySelectorAll('.trigger-menu,.slash-menu,#composerMore,#modelDropdown,.msg-more-menu')].filter(vis).map(e=>e.className+'|'+e.innerText.replace(/\\s+/g,' ').slice(0,80)),
  msgs:[...document.querySelectorAll('.msg')].map(m=>m.innerText.replace(/\\s+/g,' ').slice(0,70))}}"""
def dump(p,label): print(label,json.dumps(p.evaluate(STATE)),flush=True)
def setval(p,text,start=None,end=None):
    p.evaluate("""([t,s,e])=>{const ta=document.querySelector('#messageInput');ta.focus();ta.value=t;
      ta.dispatchEvent(new Event('input',{bubbles:true}));
      ta.setSelectionRange(s??t.length,e??s??t.length);}""",[text,start,end])
    p.wait_for_timeout(350)
def clear(p):
    p.locator("#messageInput").click();p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(300)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix39a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix39a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # 1 slash menu + Shift+Enter (want newline, menu closes, no command)
        inp.click();p.keyboard.type("keep /chat");p.wait_for_timeout(600);dump(p,"slash-open")
        p.keyboard.press("Shift+Enter");p.wait_for_timeout(600);dump(p,"slash-shift-enter")
        clear(p)
        # slash + Shift+Tab (want focus move back, no command)
        inp.click();p.keyboard.type("/chat");p.wait_for_timeout(600);dump(p,"slash-open2")
        p.keyboard.press("Shift+Tab");p.wait_for_timeout(600);dump(p,"slash-shift-tab")
        clear(p)
        # trigger :smile + Shift+Enter
        inp.click();p.keyboard.type("hi :smile");p.wait_for_timeout(600);dump(p,"emoji-open")
        p.keyboard.press("Shift+Enter");p.wait_for_timeout(600);dump(p,"emoji-shift-enter")
        clear(p)
        # trigger + Ctrl+Enter (want send as written)
        inp.click();p.keyboard.type("What is 2+2? :smile");p.wait_for_timeout(600);dump(p,"emoji-open2")
        p.keyboard.press("Control+Enter");p.wait_for_timeout(800);dump(p,"emoji-ctrl-enter")
        wait_done(p);p.wait_for_timeout(2500);dump(p,"emoji-ctrl-enter-done")
        # format bar
        p.locator("[data-format-toggle]").click();p.wait_for_timeout(400);dump(p,"format-open")
        # table with selection (want selection preserved)
        setval(p,"keep this text please",5,14)
        p.locator("[data-format-action='table']").click();p.wait_for_timeout(400);dump(p,"table-selection")
        # list with blank line
        setval(p,"apple\n\nbanana",0,13)
        p.locator("[data-format-action='list']").click();p.wait_for_timeout(400);dump(p,"list-blank")
        p.locator("[data-format-action='list']").click();p.wait_for_timeout(400);dump(p,"list-blank-toggleoff")
        # numbered with blank line
        setval(p,"apple\n\nbanana",0,13)
        p.locator("[data-format-action='numbered']").click();p.wait_for_timeout(400);dump(p,"numbered-blank")
        # heading selection ending at start of next line
        setval(p,"title\nbody line",0,6)
        p.locator("[data-format-action='heading']").click();p.wait_for_timeout(400);dump(p,"heading-trailing")
        # quote blank (continuity check)
        setval(p,"one\n\ntwo",0,8)
        p.locator("[data-format-action='quote']").click();p.wait_for_timeout(400);dump(p,"quote-blank")
        setval(p,"",0,0)
        p.locator("[data-format-action='code-block']").click();p.wait_for_timeout(400);dump(p,"codeblock-empty")
        setval(p,"",0,0)
        p.locator("[data-format-action='table']").click();p.wait_for_timeout(400);dump(p,"table-empty")
        clear(p)
        inp.click();p.keyboard.type("keep /chat");p.wait_for_timeout(600)
        p.keyboard.press("Shift+ArrowDown");p.wait_for_timeout(400);dump(p,"slash-shift-down")
        clear(p)
        # slash + Shift+ArrowLeft (want selection extend, menu closes)
        inp.click();p.keyboard.type("keep /chat");p.wait_for_timeout(600);dump(p,"slash-open3")
        p.keyboard.press("Shift+ArrowLeft");p.wait_for_timeout(400);dump(p,"slash-shift-left")
        p.keyboard.press("Control+Home");p.wait_for_timeout(400);dump(p,"slash-ctrl-home")
        clear(p)
        inp.click();p.keyboard.type("What is 2+2?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(2500);dump(p,"sent-for-more")
        # message More: open via keyboard, Tab away (want menu closes)
        more=p.locator(".msg-more-btn:visible")
        print("more count",more.count())
        if more.count():
            more.first.focus();p.keyboard.press("ArrowDown");p.wait_for_timeout(500);dump(p,"more-open")
            for i in range(12):
                p.keyboard.press("Tab");p.wait_for_timeout(250);dump(p,f"more-tab-{i}")
                st=p.evaluate(STATE)
                if not any("msg-more" in m for m in st["menus"]): break
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop.png"));c.close()
        # phone guard
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix39a");p.wait_for_timeout(1800);dump(p,"phone-empty")
        print("phone errs",errs);p.screenshot(path=str(SHOTS/"phone.png"));c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
