"""FIX29-A probe: chat/composer hunt. Internal shots /tmp/s29a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done
from probe_fix28_chat import g, EXTRA
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F29_SHOTS", "/tmp/s29a")); SHOTS.mkdir(parents=True, exist_ok=True)

ACT = """() => {const a=document.activeElement; if(!a) return null;
 const r=a.getBoundingClientRect();
 return {id:a.id,cls:(a.className||'').toString().slice(0,60),tag:a.tagName,
  text:(a.innerText||a.getAttribute?.('aria-label')||a.value||'').trim().replace(/\\s+/g,' ').slice(0,60),
  x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
  outline:getComputedStyle(a).outlineStyle+' '+getComputedStyle(a).outlineWidth,
  shadow:getComputedStyle(a).boxShadow.slice(0,50)};}"""
def act(p,label): print(label, json.dumps(p.evaluate(ACT)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix29a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix29a"); return c,p,errs
        c,p,errs=ctx(1440,900)
        g(p,"empty"); shot(p,"empty")
        # Tab order from textarea forward 14 stops, then Shift+Tab back
        p.locator("#messageInput").click()
        for i in range(14):
            p.keyboard.press("Tab"); p.wait_for_timeout(180); act(p,f"tab{i+1}")
        p.locator("#messageInput").focus()
        for i in range(6):
            p.keyboard.press("Shift+Tab"); p.wait_for_timeout(180); act(p,f"shifttab{i+1}")
        # Attach button: click menu? arrows?
        try:
            p.locator("#attachBtn").focus(); act(p,"attach-focus")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(600); g(p,"attach-arrowdown"); act(p,"attach-arrowdown-act")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"attach-esc")
        except Exception as e: print("attach err",str(e)[:200])
        # Sources button arrows + panel keys
        try:
            p.locator("#sourcesBtn").focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(700)
            g(p,"sources-arrowdown"); act(p,"sources-act")
            for k in ["ArrowDown","ArrowDown","End","Home","Tab"]:
                p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"sources-{k}")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"sources-esc")
        except Exception as e: print("sources err",str(e)[:200])
        # More -> Mode: radio arrows; Tune: sliders
        try:
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            btn=p.locator("#composerMore button",has_text="Mode")
            print("mode btn",btn.count())
            if btn.count():
                btn.first.click(); p.wait_for_timeout(700); g(p,"mode-open"); act(p,"mode-act")
                for k in ["ArrowDown","ArrowDown","ArrowUp","End","Home","Space"]:
                    p.keyboard.press(k); p.wait_for_timeout(300); act(p,f"mode-{k}")
                g(p,"mode-after-keys")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"mode-esc")
            # Tune
            if p.locator("#composerMore").is_hidden():
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            tb=p.locator("#tuneBtn")
            print("tune btn",tb.count())
            if tb.count():
                tb.first.click(); p.wait_for_timeout(700); g(p,"tune-open"); act(p,"tune-act")
                print("tune html", p.evaluate("()=>document.querySelector('#tunePopover')?.innerHTML.slice(0,1200)"))
                for k in ["Tab","Tab","ArrowRight","ArrowLeft","Home","End","PageUp"]:
                    p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"tune-{k}")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); act(p,"tune-esc")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("mode/tune err",str(e)[:300])
        # Autogrow: 1,5,15,40 lines; composer height, textarea scroll
        for n in [1,5,15,40]:
            p.locator("#messageInput").fill("\n".join(f"line {i}" for i in range(n)))
            p.wait_for_timeout(400)
            print(f"grow{n}", p.evaluate("""()=>{const t=document.querySelector('#messageInput'),c=document.querySelector('#composer');
             const tr=t.getBoundingClientRect(),cr=c.getBoundingClientRect();
             return {taH:Math.round(tr.height),taScrollH:t.scrollHeight,taClientH:t.clientHeight,
              compH:Math.round(cr.height),compY:Math.round(cr.y),sendY:Math.round(document.querySelector('#sendBtn').getBoundingClientRect().y)};}"""))
        shot(p,"grow40")
        # Ctrl+A, Home in textarea normal; Ctrl+Enter sends?
        p.locator("#messageInput").fill("hello ctrl enter test")
        p.locator("#messageInput").focus(); p.keyboard.press("Control+Enter"); p.wait_for_timeout(1500)
        g(p,"ctrl-enter"); wait_done(p); g(p,"ctrl-enter-done"); shot(p,"after-send")
        # Message actions: hover/focus visibility, tab reach, arrows in actions row
        print("msgs html", p.evaluate("()=>[...document.querySelectorAll('.msg')].map(m=>m.className+' | '+(m.innerText||'').slice(0,60).replace(/\\n/g,' '))"))
        print("actions", p.evaluate("""()=>[...document.querySelectorAll('.msg .msg-actions button')].map(b=>{
          const r=b.getBoundingClientRect(),s=getComputedStyle(b);
          return {label:b.getAttribute('aria-label')||b.innerText.trim(),x:Math.round(r.x),y:Math.round(r.y),
           w:Math.round(r.width),h:Math.round(r.height),op:s.opacity,vis:s.visibility};})"""))
        # focus first action button via keyboard from composer Shift+Tab chain? direct focus then arrows
        try:
            btns=p.locator(".msg .msg-actions button")
            print("action btn count",btns.count())
            if btns.count():
                btns.first.focus(); p.wait_for_timeout(300); act(p,"action-focus")
                print("actions after focus", p.evaluate("""()=>[...document.querySelectorAll('.msg .msg-actions')].map(a=>getComputedStyle(a).opacity)"""))
                for k in ["ArrowRight","ArrowRight","ArrowLeft","End","Home","Tab"]:
                    p.keyboard.press(k); p.wait_for_timeout(250); act(p,f"action-{k}")
        except Exception as e: print("actions err",str(e)[:200])
        # Edit user message: keys
        try:
            edit=p.locator(".msg.user button[aria-label*='dit'], .msg.user .msg-actions button",has_text="Edit")
            print("edit count",edit.count())
            if edit.count():
                edit.first.click(); p.wait_for_timeout(700); g(p,"edit-open"); act(p,"edit-act"); shot(p,"edit")
                print("edit ta", p.evaluate("""()=>{const t=document.querySelector('.msg textarea');if(!t)return null;
                 const r=t.getBoundingClientRect();return {h:Math.round(r.height),scrollH:t.scrollHeight,val:t.value.slice(0,60)};}"""))
                p.keyboard.type(" edited")
                p.keyboard.press("Enter"); p.wait_for_timeout(600); g(p,"edit-enter")
                # if still editing, try Ctrl+Enter
                if p.locator(".msg textarea").count():
                    p.keyboard.press("Control+Enter"); p.wait_for_timeout(1200); g(p,"edit-ctrl-enter")
                wait_done(p); g(p,"edit-done")
        except Exception as e: print("edit err",str(e)[:300])
        # Thinking toggle if present
        print("thinking els", p.evaluate("""()=>[...document.querySelectorAll('.msg [class*=thinking],.msg details,.msg summary')].map(e=>e.tagName+'.'+e.className.toString().slice(0,40)+' '+(e.innerText||'').slice(0,50).replace(/\\n/g,' '))"""))
        # Scroll: send many? check scrollBottomBtn hidden state + focusability
        print("scrollbtn", p.evaluate("""()=>{const b=document.querySelector('#scrollBottomBtn');if(!b)return null;
         const r=b.getBoundingClientRect(),s=getComputedStyle(b);
         return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
          op:s.opacity,vis:s.visibility,display:s.display,tabIndex:b.tabIndex,disabled:b.disabled,
          label:b.getAttribute('aria-label')};}"""))
        # Draft survives new chat switch?
        p.locator("#messageInput").fill("draft to keep 123")
        p.wait_for_timeout(800)
        newchat=p.locator("button",has_text="New chat")
        print("newchat",newchat.count())
        if newchat.count():
            newchat.first.click(); p.wait_for_timeout(900); g(p,"newchat-draft")
            print("draft after newchat",repr(p.evaluate("()=>document.querySelector('#messageInput').value")))
        print("pageerrors",errs); c.close()
        # phone guard + tab/attach
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        dump(p,"phone390")
        p.locator("#messageInput").tap(); p.keyboard.type("hi phone"); p.wait_for_timeout(400); g(p,"phone-typed")
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
