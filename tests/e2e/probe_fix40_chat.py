"""FIX40-A probe: menu hover/disabled/repeat, modifier format keys, ghost."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F40_SHOTS", "/dev/shm/fix40a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);const vis=e=>e&&e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true});
 const ae=document.activeElement;const c=q('#composer')?.getBoundingClientRect();const ta=q('#messageInput');
 const items=[...document.querySelectorAll('.slash-menu .slash-item,.trigger-menu .slash-item')].filter(vis)
   .map(e=>({t:e.innerText.replace(/\\s+/g,' ').slice(0,40),active:e.classList.contains('active'),
     dis:e.getAttribute('aria-disabled'),bg:getComputedStyle(e).backgroundColor,hover:e.matches(':hover')}));
 return{active:(ae?.id||ae?.getAttribute?.('aria-label')||ae?.className?.toString().slice(0,40)||ae?.tagName),
  val:ta?.value,sel:[ta?.selectionStart,ta?.selectionEnd],
  comp:c&&[Math.round(c.width),Math.round(c.height)],overflow:document.documentElement.scrollWidth-innerWidth,
  items:items.slice(0,12),desc:ta?.getAttribute('aria-activedescendant'),
  ghost:q('.ghost-completion')&&!q('.ghost-completion').hidden?q('.ghost-completion').textContent:null,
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
    base.api(burl,"/api/auth/register",{"username":"fix40a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix40a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # 1 hover slash item (want hovered = highlighted/active)
        inp.click();p.keyboard.type("/");p.wait_for_timeout(700);dump(p,"slash-open")
        items=p.locator(".slash-menu .slash-item:visible")
        print("slash count",items.count())
        if items.count()>3:
            items.nth(3).hover();p.wait_for_timeout(400);dump(p,"slash-hover-3")
        p.keyboard.press("Escape");clear(p)
        inp.click();p.keyboard.type(":s");p.wait_for_timeout(700);dump(p,"emoji-open")
        eitems=p.locator(".trigger-menu .slash-item:visible")
        if eitems.count()>2:
            eitems.nth(2).hover();p.wait_for_timeout(400);dump(p,"emoji-hover-2")
        p.keyboard.press("Escape");clear(p)
        # 2 # menu arrows onto disabled hint row
        inp.click();p.keyboard.type("#");p.wait_for_timeout(900);dump(p,"hash-open")
        for i in range(4):
            p.keyboard.press("ArrowDown");p.wait_for_timeout(300);dump(p,f"hash-down-{i}")
        p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"hash-enter-on-active")
        p.keyboard.press("Escape");clear(p)
        # : no-match disabled + ArrowDown wrap
        inp.click();p.keyboard.type(":zzzz");p.wait_for_timeout(700);dump(p,"emoji-nomatch")
        p.keyboard.press("ArrowDown");p.wait_for_timeout(300);dump(p,"emoji-nomatch-down")
        p.keyboard.press("Escape");clear(p)
        # 3 hold Enter on slash (want run once, NOT then send draft)
        inp.click();p.keyboard.type("What is 2+2? /chat");p.wait_for_timeout(700);dump(p,"slash-hold-open")
        p.keyboard.down("Enter");p.wait_for_timeout(1100);p.keyboard.up("Enter")
        p.wait_for_timeout(800);dump(p,"slash-hold-enter")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"slash-hold-done")
        clear(p)
        # hold Enter on trigger emoji
        inp.click();p.keyboard.type("What is 3+3? :smile");p.wait_for_timeout(700);dump(p,"emoji-hold-open")
        p.keyboard.down("Enter");p.wait_for_timeout(1100);p.keyboard.up("Enter")
        p.wait_for_timeout(800);dump(p,"emoji-hold-enter")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"emoji-hold-done")
        clear(p)
        # 4 Ctrl+Shift+B/I/E (want NOT bold/italic/code)
        setval(p,"hello world",0,5)
        p.keyboard.press("Control+Shift+B");p.wait_for_timeout(400);dump(p,"ctrl-shift-b")
        setval(p,"hello world",0,5)
        p.keyboard.press("Control+Shift+I");p.wait_for_timeout(400);dump(p,"ctrl-shift-i")
        setval(p,"hello world",0,5)
        p.keyboard.press("Control+B");p.wait_for_timeout(400);dump(p,"ctrl-b-plain")
        clear(p)
        # format edges: code with backtick, link multiline, code-block toggle, heading nospace
        p.locator("[data-format-toggle]").click();p.wait_for_timeout(400)
        setval(p,"use a ` b here",4,9)
        p.locator("[data-format-action='code']").click();p.wait_for_timeout(400);dump(p,"code-backtick")
        setval(p,"line one\nline two",0,17)
        p.locator("[data-format-action='link']").click();p.wait_for_timeout(400);dump(p,"link-multiline")
        setval(p,"see [draft] notes",4,11)
        p.locator("[data-format-action='link']").click();p.wait_for_timeout(400);dump(p,"link-brackets")
        setval(p,"```\ncode here\n```",0,17)
        p.locator("[data-format-action='code-block']").click();p.wait_for_timeout(400);dump(p,"codeblock-toggle")
        setval(p,"#title\nbody",0,6)
        p.locator("[data-format-action='heading']").click();p.wait_for_timeout(400);dump(p,"heading-nospace")
        setval(p,"a `tick` b",2,8)
        p.locator("[data-format-action='code']").click();p.wait_for_timeout(400);dump(p,"code-toggle-off")
        clear(p)
        # 5 ghost Shift+Tab (enable autocomplete, wait for ghost)
        print("ghost-enable",p.evaluate("""async()=>{const base=localStorage.getItem('sangam-api-base');
          const tok=localStorage.getItem('sangam-access-token');
          const h={'Content-Type':'application/json',Authorization:'Bearer '+tok};
          const cur=await (await fetch(base+'/user/settings',{headers:h})).json();
          const settings={...(cur.settings||cur),promptAutocomplete:true};
          const r=await fetch(base+'/user/settings',{method:'PUT',headers:h,body:JSON.stringify({settings})});
          for(const k of Object.keys(localStorage)) if(k.includes('settings-cache')){
            try{const s=JSON.parse(localStorage.getItem(k)||'{}');s.promptAutocomplete=true;
            localStorage.setItem(k,JSON.stringify(s));}catch(e){}}
          return r.status;}"""))
        p.reload();p.wait_for_timeout(2500);dump(p,"ghost-reloaded")
        inp.click();p.keyboard.type("Please explain how photosynthesis works in simple")
        p.wait_for_timeout(2500);dump(p,"ghost-maybe")
        st=p.evaluate(STATE)
        if st.get("ghost"):
            p.keyboard.press("Shift+Tab");p.wait_for_timeout(500);dump(p,"ghost-shift-tab")
        clear(p)
        # 6 message edit hold Enter (want save once, not reopen)
        inp.click();p.keyboard.type("What is 4+4?");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(2000);dump(p,"sent-for-edit")
        edit=p.locator(".msg-edit-btn:visible, [aria-label='Edit message']:visible")
        print("edit count",edit.count())
        if edit.count():
            edit.first.click();p.wait_for_timeout(600);dump(p,"edit-open")
            ta=p.locator(".msg-edit-textarea:visible, textarea.msg-edit-input:visible")
            print("edit ta",ta.count())
            if ta.count():
                ta.first.click();p.keyboard.press("End");p.keyboard.type(" please")
                p.keyboard.down("Enter");p.wait_for_timeout(1100);p.keyboard.up("Enter")
                p.wait_for_timeout(1000);dump(p,"edit-hold-enter")
                wait_done(p);p.wait_for_timeout(1500);dump(p,"edit-hold-done")
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop.png"));c.close()
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix40a");p.wait_for_timeout(1800);dump(p,"phone-empty")
        print("phone errs",errs);p.screenshot(path=str(SHOTS/"phone.png"));c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
