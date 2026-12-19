"""FIX27-A probe: chat/composer states not covered by fix26.
Internal screenshots /tmp/s27a only."""
from __future__ import annotations
import json, os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F27_SHOTS", "/tmp/s27a")); SHOTS.mkdir(parents=True, exist_ok=True)

M = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>{try{return el.checkVisibility()}catch(e){return false}})
   .slice(0,24).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,opacity:st.opacity,
     overflowY:st.overflowY,scrollH:el.scrollHeight,clientH:el.clientHeight,
     scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,70),
     cls:(el.className||'').toString().slice(0,46),id:el.id,disabled:!!el.disabled,
     expanded:el.getAttribute('aria-expanded')};});}
 out.vw=innerWidth; out.vh=innerHeight;
 out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,46);
 out.activeText=(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||'').trim().slice(0,40);
 out.inputVal=(document.querySelector('#messageInput')?.value||'').slice(0,60);
 out.inputLen=(document.querySelector('#messageInput')?.value||'').length;
 return out;}"""

SELS = {
 "composer":"#composer","input":"#messageInput","send":"#sendBtn","stop":"#stopBtn",
 "token":"#tokenCounter","moreMenu":"#composerMore","moreBtn":"#composerMoreBtn",
 "modelBtn":"#modelSelectorBtn","modelMenu":"#modelDropdown",
 "slash":"#slashMenu,.slash-menu,[class*=slash-menu]","slashKids":"#slashMenu button,#slashMenu [role=option],.slash-menu button",
 "atKids":"[class*=mention] button,[class*=trigger] button",
 "pop":"#composer .composer-popover:not(.hidden)",
 "sources":"#notebookSourcePicker",
 "chips":"#fileChips .file-chip","chipKids":"#fileChips button",
 "msgs":".msg","msgContent":".msg .msg-content","msgActions":".msg .msg-actions",
 "msgActionBtns":".msg .msg-actions button",
 "code":".msg pre","codeHead":".msg .code-header","table":".msg table",
 "tableWrap":".msg .table-wrap,.msg [class*=table]",
 "followChips":".chat-followup-chip","queue":".chat-queue","queueKids":".chat-queue button",
 "scrollBtn":"#scrollBottomBtn","toast":".toast,#toast,[class*=toast]",
 "dialog":"[role=dialog],dialog,.modal:not(.hidden),.confirm-dialog",
 "dialogKids":"[role=dialog] button,.modal:not(.hidden) button,.confirm-dialog button",
 "drag":"[class*=drag],[class*=drop-overlay]",
 "voice":"#voiceBtn,#micBtn,[data-voice]","formatBar":"#composerFormatBar",
 "formatKids":"#composerFormatBar button","welcome":"#welcomeScreen",
 "welcomeKids":"#welcomeScreen h1,#welcomeScreen .suggestion-card",
 "editArea":".msg-edit-textarea","editBtns":".msg-edit-actions button",
 "controls":"#composer .composer-controls > *",
 "chatScroll":"#chatScroll","msgMenu":".msg-menu,.message-menu,[class*=msg-menu]",
 "msgMenuKids":".msg-menu button,.message-menu button",
}
def dump(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(M,SELS)))
def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])
def wait_done(p):
    for _ in range(15):
        p.wait_for_timeout(1000)
        try:
            if p.locator("#stopBtn").is_hidden(): break
        except Exception: break
    p.wait_for_timeout(600)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix27a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix27a")
            return c,p,errs
        # ---------- 1440 main ----------
        c,p,errs=ctx(1440,900)
        dump(p,"empty1440")
        # whitespace-only
        try:
            p.locator("#messageInput").click(); p.keyboard.type("   ")
            p.wait_for_timeout(500); dump(p,"whitespace-only")
            p.keyboard.press("Enter"); p.wait_for_timeout(600); dump(p,"whitespace-enter")
            p.locator("#messageInput").fill("")
        except Exception as e: print("ws err",str(e)[:140])
        # huge paste 120k
        try:
            p.evaluate("""()=>{const ta=document.querySelector('#messageInput');
              ta.focus(); ta.value='word '.repeat(24000);
              ta.dispatchEvent(new Event('input',{bubbles:true}));}""")
            p.wait_for_timeout(900); dump(p,"huge-120k"); shot(p,"huge")
            p.locator("#messageInput").fill(""); p.wait_for_timeout(400); dump(p,"huge-cleared")
        except Exception as e: print("huge err",str(e)[:140])
        # slash no-results + Enter
        try:
            p.locator("#messageInput").click(); p.keyboard.type("/zzzzqq")
            p.wait_for_timeout(800); dump(p,"slash-noresults"); shot(p,"slash-none")
            p.keyboard.press("Enter"); p.wait_for_timeout(900); dump(p,"slash-noresults-enter")
            wait_done(p); p.locator("#messageInput").fill("")
        except Exception as e: print("slash err",str(e)[:140])
        # @ no-results
        try:
            p.keyboard.press("Control+k"); p.wait_for_timeout(700)
            p.locator("#messageInput").click(); p.keyboard.type("@zzzzqq")
            p.wait_for_timeout(800); dump(p,"at-noresults"); shot(p,"at-none")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            p.locator("#messageInput").fill("")
        except Exception as e: print("at err",str(e)[:140])
        # rich assistant markdown via mock echo (<=200 chars)
        try:
            p.keyboard.press("Control+k"); p.wait_for_timeout(700)
            rich="# Head\n\n| A | B | C | D |\n|---|---|---|---|\n| 1 | 2 | 3 | 4 |\n\n```python\nx='aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa'\n```\n\n> quote\n\n- one\n- two"
            print("rich len",len(rich))
            p.locator("#messageInput").click(); p.keyboard.type(rich)
            p.keyboard.press("Enter"); wait_done(p)
            dump(p,"rich-assistant"); shot(p,"rich")
            # long URL user bubble
            p.locator("#messageInput").click()
            p.keyboard.type("see https://example.com/"+"a"*280+" end")
            p.keyboard.press("Enter"); wait_done(p)
            dump(p,"long-url-bubble"); shot(p,"longurl")
        except Exception as e: print("rich err",str(e)[:160])
        # copy feedback
        try:
            msgs=p.locator(".msg.assistant, .msg:not(.user)")
            print("assistant msgs",msgs.count())
            if msgs.count():
                msgs.last.hover(); p.wait_for_timeout(500)
                cp=msgs.last.locator("button[aria-label*='opy'],button[title*='opy']")
                print("copy btns",cp.count(),[cp.nth(i).get_attribute("aria-label") for i in range(cp.count())])
                if cp.count():
                    cp.first.click(); p.wait_for_timeout(500); dump(p,"after-copy"); shot(p,"copy")
                    p.wait_for_timeout(2600); dump(p,"copy-settled")
        except Exception as e: print("copy err",str(e)[:160])
        # message actions keyboard focus visibility
        try:
            p.evaluate("""()=>{const b=document.querySelector('.msg .msg-actions button');
              if(b){b.focus();}}""")
            p.wait_for_timeout(500); dump(p,"action-focused")
        except Exception as e: print("focus err",str(e)[:140])
        # delete message flow (user msg More)
        try:
            um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(500)
            mb=um.locator("button[aria-label*='ore'],button[title*='ore']")
            print("user more btns",mb.count())
            if mb.count():
                mb.first.click(); p.wait_for_timeout(700); dump(p,"msg-menu"); shot(p,"msgmenu")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"msg-menu-esc")
        except Exception as e: print("msgmenu err",str(e)[:160])
        # many messages -> scroll up -> scroll-bottom button
        try:
            for i in range(5):
                p.locator("#messageInput").click()
                p.keyboard.type(f"Filler message number {i} with some text to take vertical space in the chat column please.")
                p.keyboard.press("Enter"); wait_done(p)
            p.evaluate("""()=>{const s=document.querySelector('#chatScroll')||document.scrollingElement;
              s.scrollTop=0; s.dispatchEvent(new Event('scroll',{bubbles:true}));}""")
            p.wait_for_timeout(900); dump(p,"scrolled-top"); shot(p,"scrolltop")
            sb=p.locator("#scrollBottomBtn")
            print("scrollBtn visible", sb.count() and sb.first.is_visible())
            if sb.count() and sb.first.is_visible():
                sb.first.click(); p.wait_for_timeout(900); dump(p,"after-scroll-bottom")
        except Exception as e: print("scroll err",str(e)[:160])
        # draft across chats + reload
        try:
            p.locator("#messageInput").click(); p.keyboard.type("DRAFT-KEEP-ME draft text")
            p.wait_for_timeout(600)
            p.keyboard.press("Control+k"); p.wait_for_timeout(800); dump(p,"draft-after-newchat")
            # click first sidebar chat
            chats=p.locator(".sidebar-chat,.chat-item,[data-chat-id]")
            print("sidebar chats",chats.count())
            if chats.count():
                chats.first.click(); p.wait_for_timeout(1200); dump(p,"draft-back-in-old")
            p.reload(wait_until="domcontentloaded"); p.wait_for_timeout(2500); dump(p,"draft-after-reload")
        except Exception as e: print("draft err",str(e)[:160])
        # drag overlay (synthetic)
        try:
            p.evaluate("""()=>{const dt=new DataTransfer();
              dt.items.add(new File(['x'],'a.txt',{type:'text/plain'}));
              for(const t of ['dragenter','dragover'])
                document.dispatchEvent(new DragEvent(t,{bubbles:true,dataTransfer:dt}));}""")
            p.wait_for_timeout(600); dump(p,"drag-over"); shot(p,"drag")
            p.evaluate("""()=>{document.dispatchEvent(new DragEvent('dragleave',{bubbles:true,dataTransfer:new DataTransfer()}));}""")
            p.wait_for_timeout(500); dump(p,"drag-leave")
        except Exception as e: print("drag err",str(e)[:140])
        # paste image synthetic
        try:
            p.locator("#messageInput").click()
            p.evaluate("""()=>{const dt=new DataTransfer();
              const c=document.createElement('canvas');c.width=8;c.height=8;
              c.toBlob(b=>{dt.items.add(new File([b],'pasted.png',{type:'image/png'}));
                const ev=new ClipboardEvent('paste',{bubbles:true,clipboardData:dt});
                document.querySelector('#messageInput').dispatchEvent(ev);});}""")
            p.wait_for_timeout(1500); dump(p,"paste-image"); shot(p,"pasteimg")
            rm=p.locator("#fileChips .file-chip-remove")
            if rm.count():
                rm.first.click(); p.wait_for_timeout(700); dump(p,"paste-chip-removed")
        except Exception as e: print("paste err",str(e)[:140])
        # unsupported file + same file twice
        try:
            d=Path(tempfile.mkdtemp()); exe=d/"evil.exe"; exe.write_bytes(b"MZ"+b"x"*100)
            txt=d/"same.txt"; txt.write_text("hello "*20)
            p.locator("#fileInput").set_input_files([str(exe)]); p.wait_for_timeout(1500)
            dump(p,"attach-exe"); shot(p,"exe")
            p.locator("#fileInput").set_input_files([str(txt),str(txt)]); p.wait_for_timeout(2000)
            dump(p,"attach-same-twice")
            rm=p.locator("#fileChips .file-chip-remove")
            while rm.count():
                rm.first.click(); p.wait_for_timeout(400)
            dump(p,"chips-all-removed")
        except Exception as e: print("attach err",str(e)[:160])
        # mic / voice button
        try:
            vb=p.locator("#voiceBtn,#micBtn,button[aria-label*='oice'],button[aria-label*='ictat'],button[aria-label*='icrophone']")
            print("voice btns",vb.count(),[vb.nth(i).get_attribute("aria-label") for i in range(min(4,vb.count()))])
            # click only a visible one inside composer
            for i in range(vb.count()):
                if vb.nth(i).is_visible():
                    vb.nth(i).click(); p.wait_for_timeout(1200); dump(p,"voice-clicked"); shot(p,"voice")
                    p.keyboard.press("Escape"); p.wait_for_timeout(600); dump(p,"voice-esc")
                    break
        except Exception as e: print("voice err",str(e)[:160])
        # resize with More + model menu open
        try:
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600); dump(p,"more-1440")
            p.set_viewport_size({"width":760,"height":700}); p.wait_for_timeout(700); dump(p,"more-resized-760"); shot(p,"more760")
            p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(600); dump(p,"more-back-1440")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700); dump(p,"model-1440")
            p.set_viewport_size({"width":760,"height":700}); p.wait_for_timeout(700); dump(p,"model-resized-760"); shot(p,"model760")
            p.set_viewport_size({"width":1440,"height":900}); p.wait_for_timeout(500)
            p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"model-esc")
        except Exception as e: print("resize err",str(e)[:160])
        # edit save whitespace / long edit
        try:
            um=p.locator(".msg.user").last; um.scroll_into_view_if_needed(); um.hover(); p.wait_for_timeout(500)
            eb=um.locator("button[aria-label*='dit'],button[title*='dit']")
            if eb.count():
                eb.first.click(); p.wait_for_timeout(700)
                ea=p.locator(".msg-edit-textarea").first
                ea.fill("\n".join(f"edit line {i}" for i in range(20)))
                p.wait_for_timeout(600); dump(p,"edit-20lines"); shot(p,"editlong")
                ea.fill("   "); p.wait_for_timeout(400); dump(p,"edit-whitespace")
                sv=p.locator(".msg-edit-actions button")
                print("edit btns",[sv.nth(i).inner_text() for i in range(sv.count())],
                      [sv.nth(i).is_disabled() for i in range(sv.count())])
                p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,"edit-esc2")
        except Exception as e: print("edit err",str(e)[:160])
        print("1440 pageerrors",errs); c.close()
        # ---------- short viewport ----------
        c,p,errs=ctx(1280,480)
        dump(p,"empty-1280x480"); shot(p,"short-empty")
        for label,act in [
            ("model-short",lambda: p.locator("#modelSelectorBtn").click()),
            ("more-short",lambda: p.locator("#composerMoreBtn").click()),
        ]:
            try:
                act(); p.wait_for_timeout(800); dump(p,label); shot(p,label)
                p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,label+"-esc")
            except Exception as e: print(label,"err",str(e)[:140])
        try:
            p.locator("#messageInput").click(); p.keyboard.type("/")
            p.wait_for_timeout(800); dump(p,"slash-short"); shot(p,"slashshort")
            p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
            p.keyboard.type("@"); p.wait_for_timeout(800); dump(p,"at-short"); shot(p,"atshort")
            p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        except Exception as e: print("short menus err",str(e)[:140])
        try:
            p.locator("#sourcesBtn").click(); p.wait_for_timeout(900); dump(p,"sources-short"); shot(p,"sourcesshort")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("sources short err",str(e)[:140])
        print("short pageerrors",errs); c.close()
        # ---------- tablet widths ----------
        for w in (641,768,900):
            c,p,errs=ctx(w,800)
            dump(p,f"empty-{w}"); shot(p,f"w{w}")
            try:
                p.locator("#messageInput").click(); p.keyboard.type("tablet typing test")
                p.wait_for_timeout(600); dump(p,f"typed-{w}")
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600); dump(p,f"more-{w}")
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e: print(w,"err",str(e)[:140])
            print(w,"pageerrors",errs); c.close()
        # ---------- phone guard ----------
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        dump(p,"empty-390"); shot(p,"phone")
        print("390 pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
