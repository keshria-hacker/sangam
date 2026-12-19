"""FIX26-A probe: composer/message states. Internal screenshots /tmp/s26a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26a")); SHOTS.mkdir(parents=True, exist_ok=True)

GEO = r"""(sels) => { const out={};
 for(const [k,s] of Object.entries(sels)){
  out[k]=[...document.querySelectorAll(s)].filter(el=>{try{return el.checkVisibility()}catch(e){return false}})
   .slice(0,30).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
    return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
     right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
     radius:st.borderRadius,pad:st.padding,opacity:st.opacity,overflowY:st.overflowY,
     scrollH:el.scrollHeight,clientH:el.clientHeight,scrollW:el.scrollWidth,clientW:el.clientWidth,
     text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,60),
     cls:(el.className||'').toString().slice(0,50),id:el.id,disabled:!!el.disabled,
     expanded:el.getAttribute('aria-expanded'),pressed:el.getAttribute('aria-pressed')};});}
 out.vw=innerWidth; out.vh=innerHeight; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,50);
 out.activeText=(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||'').trim().slice(0,40);
 return out;}"""

SELS={"composer":"#composer","input":"#messageInput","controls":"#composer .composer-controls > *",
 "controlBtns":"#composer .composer-controls button","send":"#sendBtn","stop":"#stopBtn",
 "token":"#tokenCounter","more":"#composerMore","moreKids":"#composerMore button,#composerMore label,#composerMore select",
 "formatBar":"#composerFormatBar","formatKids":"#composerFormatBar button",
 "slash":"[class*=slash]:not(.hidden),#slashMenu,.slash-menu","slashKids":"[class*=slash] button,[class*=slash] [role=option]",
 "pop":"#composer .composer-popover:not(.hidden)","popKids":"#composer .composer-popover:not(.hidden) button,#composer .composer-popover:not(.hidden) label,#composer .composer-popover:not(.hidden) input,#composer .composer-popover:not(.hidden) select",
 "sources":"#notebookSourcePicker","sourcesKids":"#notebookSourcePicker button,#notebookSourcePicker input,#notebookSourcePicker label",
 "chips":"#fileChips .file-chip","chipKids":"#fileChips button",
 "msgs":".msg","msgContent":".msg .msg-content","msgMeta":".msg .msg-meta","msgActions":".msg .msg-actions",
 "msgActionBtns":".msg .msg-actions button","code":".msg pre","codeHead":".msg .code-header,.msg [class*=code-head]",
 "table":".msg table","thinking":".msg .msg-reasoning,.msg .thinking,.msg details",
 "followups":".chat-followups","followChips":".chat-followup-chip",
 "queue":".chat-queue","queueKids":".chat-queue button,.chat-queue > *",
 "editArea":".msg-edit-textarea","editBtns":".msg-edit-actions button",
 "welcomeKids":"#welcomeScreen h1,#welcomeScreen .suggestion-card,#welcomeScreen .welcome-sub,#welcomeScreen .keyhint",
 "chatCol":"#chatColumn","chatScroll":"#chatScroll","scrollBtn":"#scrollBottomBtn",
 "modelBtn":"#modelSelectorBtn","modelMenu":"#modelDropdown",
 "tempBanner":".chat-temporary-banner","voiceCap":"#voiceCaption"}

def dump(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(GEO,SELS)))
def shot(p,name):
    try: p.screenshot(path=str(SHOTS/f"{name}.png"))
    except Exception as e: print("shot err",name,str(e)[:80])
def login(p,furl,user="fix26a"):
    p.goto(furl,wait_until="domcontentloaded",timeout=60000); p.wait_for_timeout(1400)
    if p.locator("#messageInput").is_visible() and not p.locator("#authOverlay").is_visible():
        p.keyboard.press("Escape"); p.wait_for_timeout(300); return
    try: p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
    except Exception: pass
    p.locator("#authUsername").fill(user); p.locator("#authPassword").fill("Probe-Test-Password-123")
    p.locator("#authSubmit").click(); p.wait_for_timeout(2800)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for (w,h) in [(1440,900),(1024,768),(390,844)]:
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",
                                  has_touch=(w==390),is_mobile=(w==390))
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            login(p,furl)
            dump(p,f"empty {w}"); shot(p,f"empty-{w}")
            # typing: token counter appearance / send state / layout shift of controls
            try:
                p.locator("#messageInput").click(); p.keyboard.type("Hello Sangam, this is a short test")
                p.wait_for_timeout(700); dump(p,f"typed-short {w}"); shot(p,f"typed-{w}")
                # long multiline paste (20 lines) - growth cap + scroll
                p.locator("#messageInput").fill("\n".join(f"Line {i}: the quick brown fox jumps over the lazy dog again and again" for i in range(20)))
                p.wait_for_timeout(700); dump(p,f"multiline20 {w}"); shot(p,f"multi-{w}")
                # very long single word / URL no spaces
                p.locator("#messageInput").fill("https://example.com/"+"a"*300)
                p.wait_for_timeout(500); dump(p,f"longword {w}")
                p.locator("#messageInput").fill(""); p.wait_for_timeout(400)
                dump(p,f"cleared {w}")
            except Exception as e: print("type err",w,str(e)[:160])
            if w==1440:
                # slash menu
                try:
                    p.locator("#messageInput").click(); p.keyboard.type("/")
                    p.wait_for_timeout(800); dump(p,"slash"); shot(p,"slash")
                    p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); dump(p,"slash-down")
                    p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"slash-esc")
                    p.locator("#messageInput").fill("")
                except Exception as e: print("slash err",str(e)[:160])
                # @ mention?
                try:
                    p.locator("#messageInput").click(); p.keyboard.type("@")
                    p.wait_for_timeout(800); dump(p,"at"); shot(p,"at")
                    p.keyboard.press("Escape"); p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
                except Exception as e: print("at err",str(e)[:160])
                # Format bar
                try:
                    fb=p.locator("#composerFormatToggle,button:has-text('Format')").first
                    print("format btn count",p.locator("button:has-text('Format')").count())
                    if fb.count(): fb.click(); p.wait_for_timeout(600); dump(p,"format-open"); shot(p,"format")
                    # type, select all, bold
                    p.locator("#messageInput").click(); p.keyboard.type("make me bold please")
                    p.keyboard.press("Control+a"); p.wait_for_timeout(300)
                    bold=p.locator("#composerFormatBar button").first
                    if bold.count(): bold.click(); p.wait_for_timeout(400)
                    print("after bold value",p.locator("#messageInput").input_value())
                    dump(p,"format-bold")
                    p.locator("#messageInput").fill("")
                    if fb.count(): fb.click(); p.wait_for_timeout(400); dump(p,"format-closed")
                except Exception as e: print("format err",str(e)[:200])
                # More menu + each popover inside
                try:
                    p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
                    dump(p,"more-open"); shot(p,"more")
                    for bid in ["#modeBtn","#toolsBtn","#tuneBtn"]:
                        try:
                            p.locator(bid).click(); p.wait_for_timeout(600)
                            dump(p,f"pop {bid}"); shot(p,"pop-"+bid[1:])
                            p.keyboard.press("Escape"); p.wait_for_timeout(400)
                            dump(p,f"pop-esc {bid}")
                            # reopen more if esc closed it
                            if not p.locator("#composerMore").is_visible():
                                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
                        except Exception as e: print("pop err",bid,str(e)[:140])
                    p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"more-esc")
                except Exception as e: print("more err",str(e)[:200])
                # Sources
                try:
                    p.locator("#sourcesBtn").click(); p.wait_for_timeout(900)
                    dump(p,"sources"); shot(p,"sources")
                    p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"sources-esc")
                except Exception as e: print("sources err",str(e)[:160])
                # attach files: 3 files incl long name
                try:
                    import tempfile
                    d=Path(tempfile.mkdtemp())
                    files=[]
                    for name,content in [("notes.txt","hello world "*50),
                        ("a-very-long-file-name-that-keeps-going-and-going-for-testing-purposes-final-version-2.txt","x"*2000),
                        ("data.csv","a,b\n1,2\n"*100)]:
                        fp=d/name; fp.write_text(content); files.append(str(fp))
                    p.locator("#fileInput").set_input_files(files); p.wait_for_timeout(2500)
                    dump(p,"chips-3"); shot(p,"chips")
                    # remove middle chip
                    rm=p.locator("#fileChips .file-chip-remove")
                    print("chip remove count",rm.count())
                    if rm.count()>1: rm.nth(1).click(); p.wait_for_timeout(800); dump(p,"chips-after-remove")
                except Exception as e: print("attach err",str(e)[:200])
                # send with attachment + rich markdown request
                try:
                    p.locator("#messageInput").click()
                    p.keyboard.type("Reply with: a heading, a 4-column table, a python code block with a very long line, a bullet list, and a blockquote.")
                    p.keyboard.press("Enter")
                    for i in range(12):
                        p.wait_for_timeout(2000)
                        if p.locator("#stopBtn").is_hidden(): break
                    dump(p,"after-send-rich"); shot(p,"rich")
                    # hover assistant, actions
                    msgs=p.locator(".msg"); print("msgs",msgs.count())
                    if msgs.count(): msgs.last.hover(); p.wait_for_timeout(600); dump(p,"msg-hover"); shot(p,"msg-hover")
                    # edit user message
                    um=p.locator(".msg.user").last
                    if um.count():
                        um.hover(); p.wait_for_timeout(500)
                        eb=um.locator("button[aria-label*='dit'],button[title*='dit']")
                        print("edit btns",eb.count(),[eb.nth(i).get_attribute("aria-label") for i in range(eb.count())])
                        if eb.count():
                            eb.first.click(); p.wait_for_timeout(700); dump(p,"edit-open"); shot(p,"edit")
                            p.keyboard.press("Escape"); p.wait_for_timeout(500); dump(p,"edit-esc")
                except Exception as e: print("send err",str(e)[:200])
                # queue: send then immediately type+send another while generating? mock may be fast; try long
                try:
                    p.locator("#messageInput").click(); p.keyboard.type("Write a long essay about rivers of India in detail")
                    p.keyboard.press("Enter"); p.wait_for_timeout(600)
                    dump(p,"generating"); shot(p,"generating")
                    p.locator("#messageInput").click(); p.keyboard.type("queued follow-up question here")
                    p.wait_for_timeout(400); dump(p,"typed-while-gen")
                    p.keyboard.press("Enter"); p.wait_for_timeout(800); dump(p,"queued"); shot(p,"queued")
                    for i in range(15):
                        p.wait_for_timeout(2000)
                        if p.locator("#stopBtn").is_hidden(): break
                    dump(p,"after-queue-done")
                except Exception as e: print("queue err",str(e)[:200])
                # temporary toggle banner
                try:
                    p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
                    tb=p.locator("[data-chat-field='chatTemporaryBtn']").first
                    if tb.count(): tb.click(); p.wait_for_timeout(800); dump(p,"temporary-on"); shot(p,"temporary")
                    p.keyboard.press("Escape"); p.wait_for_timeout(300)
                except Exception as e: print("temp err",str(e)[:160])
            print(w,"pageerrors",errs); c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
