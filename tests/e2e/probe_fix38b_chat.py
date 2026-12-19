"""FIX38-A probe2: format toggles, edit/regenerate focus, mouse menus, scroll, render."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix38_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix38b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix38b");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # multiline via insertText (paste-like, no Enter sends)
        inp.click();p.keyboard.insert_text("\n".join(f"line {i} some words here" for i in range(20)))
        p.wait_for_timeout(500);dump(p,"grow-insert20")
        p.keyboard.press("Control+Home");p.wait_for_timeout(300);dump(p,"grow-home")
        p.keyboard.press("Control+a");p.keyboard.press("Backspace");p.wait_for_timeout(500);dump(p,"grow-shrunk2")
        # format toggle matrix (select-all each time)
        for label,text,key in [("italic-on-bold","**bold me**","Control+i"),
                               ("bold-on-italic","*ital me*","Control+b"),
                               ("italic-off-both","***both***","Control+i"),
                               ("bold-off-both","***both***","Control+b"),
                               ("code-on-code","`code`","Control+e"),
                               ("bold-word-in-bold","**bold me**",None)]:
            inp.click();p.keyboard.insert_text(text);p.wait_for_timeout(250)
            if key: p.keyboard.press("Control+a");p.keyboard.press(key)
            else:  # select only inner word, Ctrl+I
                p.evaluate("()=>{const t=document.querySelector('#messageInput');t.focus();t.setSelectionRange(2,9)}")
                p.keyboard.press("Control+i")
            p.wait_for_timeout(350);dump(p,label);clear(p)
        # link format twice via toolbar
        inp.click();p.keyboard.insert_text("click here");p.keyboard.press("Control+a")
        p.locator("[data-format-toggle]").click();p.wait_for_timeout(400);dump(p,"format-bar-open")
        p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-once")
        p.keyboard.press("Control+a")
        p.locator("[data-format-action=link]").click();p.wait_for_timeout(350);dump(p,"link-twice")
        p.keyboard.press("Escape");clear(p)
        # send markdown code+table+link, inspect rendering
        inp.click();p.keyboard.insert_text("see [docs](https://example.com/x) and:\n```python\nprint('hi')  # a very long line of code that keeps going and going and going and going\n```\n| A | B |\n|---|---|\n| 1 | 2 |")
        p.wait_for_timeout(400);dump(p,"md-typed")
        p.locator("#sendBtn").click();wait_done(p);p.wait_for_timeout(3000);dump(p,"md-reply")
        print("render",p.evaluate("""()=>{const q=s=>[...document.querySelectorAll(s)];
          return{links:q('.msg a').map(a=>[a.href,a.target,a.rel,a.innerText.slice(0,20)]),
           pres:q('.msg pre').map(e=>[e.scrollWidth,e.clientWidth,e.innerText.slice(0,50)]),
           codeBtns:q('.msg pre button,.msg .code-header button,.msg [class*=code] button').map(b=>b.getAttribute('aria-label')||b.innerText.slice(0,20)),
           tables:q('.msg table').map(e=>[e.scrollWidth,e.clientWidth])}}"""))
        # Alt+E edit last prompt
        inp.click();p.keyboard.press("Alt+e");p.wait_for_timeout(700);dump(p,"alt-e-editlast")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"alt-e-esc")
        # regenerate last (button) focus + version pager
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("Regenerate"):
                btns.nth(i).focus();p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"regen-start");break
        wait_done(p);p.wait_for_timeout(3000);dump(p,"regen-done")
        print("pager",p.evaluate("""()=>[...document.querySelectorAll('.msg button')].filter(e=>e.checkVisibility()).map(b=>b.getAttribute('aria-label')||b.innerText.slice(0,25))"""))
        # edit save with Enter: focus after
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("Edit"):
                btns.nth(i).click();p.wait_for_timeout(600);dump(p,"edit2-open")
                p.keyboard.press("End");p.keyboard.type(" v2");p.keyboard.press("Enter")
                p.wait_for_timeout(900);dump(p,"edit2-enter-save");break
        wait_done(p);p.wait_for_timeout(3000);dump(p,"edit2-done")
        # slash mouse click on an option; @ mouse click
        inp.click();p.keyboard.type("/cha");p.wait_for_timeout(700);dump(p,"slash-mouse-open")
        opts=p.locator(".slash-menu [role=option]:visible")
        print("slash opts",opts.count())
        if opts.count(): opts.first.hover();p.wait_for_timeout(300);dump(p,"slash-hover");opts.first.click();p.wait_for_timeout(700);dump(p,"slash-clicked")
        clear(p)
        inp.click();p.keyboard.type("hi @");p.wait_for_timeout(700);dump(p,"at-mouse-open")
        opts=p.locator(".trigger-menu [role=option]:visible")
        print("at opts",opts.count(),[opts.nth(i).inner_text()[:40] for i in range(min(3,opts.count()))])
        if opts.count()>1: opts.nth(1).click();p.wait_for_timeout(700);dump(p,"at-clicked")
        clear(p)
        # scroll up in long-ish chat, scroll-to-bottom button
        p.evaluate("()=>{const s=document.querySelector('#chatScroll')||document.querySelector('#messages');if(s)s.scrollTop=0}")
        p.wait_for_timeout(600);dump(p,"scrolled-top")
        sb=p.locator("#scrollBottomBtn:visible")
        print("scrollbtn",sb.count())
        if sb.count(): sb.first.click();p.wait_for_timeout(800);dump(p,"scrollbtn-clicked")
        # Ctrl+Shift+C copy last while draft typed; draft kept?
        inp.click();p.keyboard.type("keep this draft");p.keyboard.press("Control+Shift+c")
        p.wait_for_timeout(600);dump(p,"copy-last-shortcut")
        print("clip2",repr(p.evaluate("navigator.clipboard.readText()"))[:160])
        clear(p)
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop2.png"));c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
