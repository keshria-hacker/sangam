"""FIX27-A probe2: verify candidates + rich rendering + closed-menu tabbability."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import M, SELS, dump, shot, wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path("/tmp/s27a"); SHOTS.mkdir(parents=True, exist_ok=True)

EXTRA = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const cs=el=>el?getComputedStyle(el):null;
 const info=el=>{if(!el)return null;const s=cs(el),r=el.getBoundingClientRect();
   return {cls:(el.className||'').toString().slice(0,40),display:s.display,vis:s.visibility,
    opacity:s.opacity,pe:s.pointerEvents,x:Math.round(r.x),y:Math.round(r.y),
    w:Math.round(r.width),h:Math.round(r.height),hidden:el.hidden,
    ariaHidden:el.getAttribute('aria-hidden'),inert:!!el.inert};};
 return {
  modelMenu:info(q('#modelDropdown')), moreMenu:info(q('#composerMore')),
  sources:info(q('#notebookSourcePicker')),
  slash:info(q('#slashMenu,.slash-menu')),
  sendBg:cs(q('#sendBtn'))?.backgroundColor, sendCls:q('#sendBtn')?.className,
  sendAria:q('#sendBtn')?.getAttribute('aria-label'),
  active:document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,40),
  activeText:(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||'').trim().slice(0,40),
  inputVal:(q('#messageInput')?.value||'').slice(0,50),
  msgs:qa('.msg').map(m=>({cls:m.className.slice(0,30),
    actOpacity:cs(m.querySelector('.msg-actions'))?.opacity,
    html:m.innerHTML.slice(0,0),
    kids:[...m.children].map(k=>(k.className||k.tagName).toString().slice(0,30)),
    text:(m.innerText||'').replace(/\s+/g,' ').slice(0,120)})),
  dropText:qa('body *').filter(e=>e.children.length===0&&/drop/i.test(e.textContent||''))
    .slice(0,5).map(e=>({t:e.textContent.trim().slice(0,50),cls:(e.className||'').toString().slice(0,40),
      vis:cs(e).visibility,op:cs(e).opacity,disp:cs(e).display})),
  composerCls:q('#composer')?.className,
  links:qa('.msg a').map(a=>({href:a.getAttribute('href'),target:a.target,rel:a.rel,
    text:a.textContent.slice(0,30)})),
  imgs:qa('.msg img').map(i=>{const r=i.getBoundingClientRect();
    return {alt:i.alt,w:Math.round(r.width),h:Math.round(r.height),complete:i.complete,nw:i.naturalWidth};}),
  tables:qa('.msg table').map(t=>{const r=t.getBoundingClientRect();
    return {x:Math.round(r.x),w:Math.round(r.width),sw:t.scrollWidth,
     parentCls:(t.parentElement.className||'').toString().slice(0,40),
     parentOverflow:cs(t.parentElement).overflowX};}),
  pres:qa('.msg pre').map(t=>{const r=t.getBoundingClientRect();
    return {x:Math.round(r.x),w:Math.round(r.width),h:Math.round(r.height),sw:t.scrollWidth,
     overflowX:cs(t).overflowX};}),
  headings:qa('.msg h1,.msg h2,.msg h3').map(h=>({tag:h.tagName,
    font:cs(h).fontSize,text:h.textContent.slice(0,30)})),
 };}"""
def xdump(p,label):
    print(f"\n==X {label}"); print(json.dumps(p.evaluate(EXTRA)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix27b","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        f26.login(p,furl,user="fix27b")
        xdump(p,"empty-closed-menus")
        # tab sequence from input backwards/forwards: focus input, Tab x14 record
        try:
            p.locator("#messageInput").click()
            seq=[]
            for _ in range(16):
                p.keyboard.press("Tab"); p.wait_for_timeout(160)
                seq.append(p.evaluate("""()=>{const a=document.activeElement;
                  const r=a.getBoundingClientRect();
                  return (a.id||a.className.toString().slice(0,26))+'|'+
                   ((a.innerText||a.getAttribute('aria-label')||a.placeholder||'').trim().slice(0,26))+
                   '|'+Math.round(r.x)+','+Math.round(r.y)+','+Math.round(r.width)+'x'+Math.round(r.height)+
                   '|op'+getComputedStyle(a).opacity;}"""))
            print("TABSEQ",json.dumps(seq))
        except Exception as e: print("tab err",str(e)[:140])
        # whitespace send visual vs typed
        try:
            p.locator("#messageInput").click(); p.keyboard.type("   "); p.wait_for_timeout(500)
            xdump(p,"whitespace")
            p.locator("#messageInput").fill("hello"); p.wait_for_timeout(500); xdump(p,"typed-hello")
            p.locator("#messageInput").fill("")
        except Exception as e: print("ws err",str(e)[:140])
        # rich markdown with leading newline so echo fence/heading start a line
        try:
            rich="\n# Head\n\n| A | B | C | D | E | F | G | H |\n|---|---|---|---|---|---|---|---|\n| aaaa | bbbb | cccc | dddd | eeee | ffff | gggg | hhhh |\n\n```python\nx='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n```"
            print("rich2 len",len(rich))
            p.locator("#messageInput").click(); p.keyboard.type(rich)
            p.keyboard.press("Enter"); wait_done(p)
            xdump(p,"rich2"); dump(p,"rich2-geo"); shot(p,"rich2")
            # link + image + bold in user, echo renders in assistant
            p.locator("#messageInput").click()
            p.keyboard.type("\n**bold** [link](https://example.com) ![alt text](https://example.com/nope.png)")
            p.keyboard.press("Enter"); wait_done(p)
            xdump(p,"link-img"); shot(p,"linkimg")
        except Exception as e: print("rich err",str(e)[:160])
        # focus-within on first user msg actions specifically
        try:
            p.evaluate("""()=>{document.querySelector('.msg.user .msg-actions button')?.focus();}""")
            p.wait_for_timeout(600); xdump(p,"focus-first-user-action")
            # tab through that msg actions
            seq=[]
            for _ in range(5):
                p.keyboard.press("Tab"); p.wait_for_timeout(200)
                seq.append(p.evaluate("""()=>{const a=document.activeElement;
                  const row=a.closest('.msg-actions');
                  return (a.innerText||a.getAttribute('aria-label')||'').trim().slice(0,24)+
                   ' rowOp='+(row?getComputedStyle(row).opacity:'-');}"""))
            print("MSGTAB",json.dumps(seq))
        except Exception as e: print("focus err",str(e)[:140])
        # msg menu full items + delete presence
        try:
            um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
            mb=um.locator("button[aria-label*='ore']"); mb.first.click(); p.wait_for_timeout(700)
            items=p.evaluate("""()=>[...document.querySelectorAll('.msg-actions button')]
              .filter(b=>b.checkVisibility()).map(b=>b.innerText.trim().slice(0,40))""")
            print("MSGMENU-ITEMS",json.dumps(items)); xdump(p,"msg-menu-open"); shot(p,"msgmenu2")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            # assistant menu
            am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
            mb2=am.locator("button[aria-label*='ore']")
            if mb2.count():
                mb2.first.click(); p.wait_for_timeout(700)
                items2=p.evaluate("""()=>[...document.querySelectorAll('.msg-actions button')]
                  .filter(b=>b.checkVisibility()).map(b=>b.innerText.trim().slice(0,40))""")
                print("AMSGMENU-ITEMS",json.dumps(items2)); shot(p,"amsgmenu")
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("menu err",str(e)[:160])
        # regenerate
        try:
            am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
            rg=am.locator("button:has-text('Regenerate')")
            print("regen count",rg.count())
            if rg.count():
                rg.first.click(); wait_done(p); xdump(p,"after-regen"); dump(p,"regen-geo"); shot(p,"regen")
        except Exception as e: print("regen err",str(e)[:160])
        # edit whitespace + long (chat has msgs now)
        try:
            um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
            eb=um.locator("button[aria-label*='dit']")
            if eb.count():
                eb.first.click(); p.wait_for_timeout(700)
                ea=p.locator(".msg-edit-textarea").first
                ea.fill("\n".join(f"edit line {i}" for i in range(20))); p.wait_for_timeout(500)
                dump(p,"edit-20"); shot(p,"edit20")
                ea.fill("   "); p.wait_for_timeout(400); dump(p,"edit-ws")
                sv=p.locator(".msg-edit-actions button")
                print("edit btns",[sv.nth(i).inner_text() for i in range(sv.count())],
                      [sv.nth(i).is_disabled() for i in range(sv.count())])
                # click Save with whitespace if enabled
                for i in range(sv.count()):
                    if "Save" in sv.nth(i).inner_text() and not sv.nth(i).is_disabled():
                        sv.nth(i).click(); p.wait_for_timeout(900); xdump(p,"edit-ws-saved"); break
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("edit err",str(e)[:160])
        # drag on composer element
        try:
            p.evaluate("""()=>{const dt=new DataTransfer();
              dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));
              const el=document.querySelector('#composer');
              for(const t of ['dragenter','dragover'])
                el.dispatchEvent(new DragEvent(t,{bubbles:true,cancelable:true,dataTransfer:dt}));}""")
            p.wait_for_timeout(600); xdump(p,"drag-composer"); shot(p,"drag2")
            p.evaluate("""()=>{const el=document.querySelector('#composer');
              el.dispatchEvent(new DragEvent('dragleave',{bubbles:true,dataTransfer:new DataTransfer()}));}""")
            p.wait_for_timeout(500); xdump(p,"drag-leave2")
        except Exception as e: print("drag err",str(e)[:140])
        # slash no-results DOM state
        try:
            p.keyboard.press("Control+k"); p.wait_for_timeout(700)
            p.locator("#messageInput").click(); p.keyboard.type("/zzzzqq"); p.wait_for_timeout(800)
            xdump(p,"slash-none2"); shot(p,"slashnone2")
            # arrow keys then Enter
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); xdump(p,"slash-none-down")
            p.keyboard.press("Escape"); p.wait_for_timeout(300); xdump(p,"slash-none-esc")
            p.locator("#messageInput").fill("")
            p.keyboard.type("@zzzzqq"); p.wait_for_timeout(800); xdump(p,"at-none2"); shot(p,"atnone2")
            p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        except Exception as e: print("slash err",str(e)[:140])
        # draft reload + reopen
        try:
            chats=p.locator(".sidebar-chat,.chat-item,[data-chat-id]")
            print("chats",chats.count())
            if chats.count():
                chats.first.click(); p.wait_for_timeout(1200)
                p.locator("#messageInput").click(); p.keyboard.type("RELOAD-DRAFT-XYZ")
                p.wait_for_timeout(900)  # debounce save?
                print("ls keys",p.evaluate("()=>Object.keys(localStorage).filter(k=>k.includes('draft'))"))
                p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2800)
                xdump(p,"after-reload")
                chats=p.locator(".sidebar-chat,.chat-item,[data-chat-id]")
                print("chats after reload",chats.count())
                if chats.count():
                    chats.first.click(); p.wait_for_timeout(1500); xdump(p,"reopen-after-reload")
        except Exception as e: print("draft err",str(e)[:160])
        # follow-up chip click behaviour
        try:
            chips=p.locator(".chat-followup-chip")
            print("follow chips",chips.count(),
                  [chips.nth(i).inner_text()[:40] for i in range(min(4,chips.count()))])
            if chips.count():
                chips.first.click(); p.wait_for_timeout(800); xdump(p,"chip-clicked")
                wait_done(p); xdump(p,"chip-done")
        except Exception as e: print("chip err",str(e)[:140])
        # sidebar collapse alignment
        try:
            dump(p,"before-collapse")
            tog=p.locator("button[aria-label*='idebar'],button[aria-label*='ollapse'],#sidebarToggle")
            print("sidebar toggles",tog.count(),
                  [tog.nth(i).get_attribute("aria-label") for i in range(min(4,tog.count()))])
            for i in range(tog.count()):
                if tog.nth(i).is_visible():
                    tog.nth(i).click(); p.wait_for_timeout(800); dump(p,"collapsed"); shot(p,"collapsed")
                    tog.nth(i).click(); p.wait_for_timeout(800); dump(p,"expanded-again")
                    break
        except Exception as e: print("sidebar err",str(e)[:140])
        print("pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
