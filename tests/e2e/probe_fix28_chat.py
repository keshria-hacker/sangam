"""FIX28-A probe: chat/composer states. Internal shots /tmp/s28a."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import dump, shot, wait_done, M, SELS
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F28_SHOTS", "/tmp/s28a")); SHOTS.mkdir(parents=True, exist_ok=True)

EXTRA = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{try{return el&&el.checkVisibility()}catch(e){return false}};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),st=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,opacity:st.opacity,
   mask:(st.maskImage||'').slice(0,40),scrollH:el.scrollHeight,clientH:el.clientHeight,
   scrollTop:Math.round(el.scrollTop),scrollW:el.scrollWidth,clientW:el.clientWidth,
   text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,80),
   cls:(el.className||'').toString().slice(0,50),id:el.id,disabled:!!el.disabled,
   expanded:el.getAttribute('aria-expanded'),checked:el.getAttribute('aria-checked'),
   pressed:el.getAttribute('aria-pressed'),role:el.getAttribute('role')};};
 const kids=s=>qa(s).filter(vis).slice(0,30).map(box);
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  active:document.activeElement?.id||(document.activeElement?.className||'').toString().slice(0,50),
  activeText:(document.activeElement?.innerText||document.activeElement?.getAttribute?.('aria-label')||'').trim().slice(0,50),
  inputVal:(q('#messageInput')?.value||'').slice(0,80),
  composer:box(q('#composer')),input:box(q('#messageInput')),send:box(q('#sendBtn')),
  controls:kids('#composer .composer-controls > *, #composer .composer-controls button'),
  modelBtn:box(q('#modelSelectorBtn')),modelMenu:box(q('#modelDropdown')),
  modelList:box(q('.model-list')),modelOpts:kids('.model-option'),
  modelSearch:box(q('.model-dropdown-search input')),providerChips:kids('.model-provider-filters button'),
  moreBtn:box(q('#composerMoreBtn')),more:box(q('#composerMore')),moreKids:kids('#composerMore > *, #composerMore button'),
  pop:box(q('#composer .composer-popover:not(.hidden)')),popKids:kids('#composer .composer-popover:not(.hidden) button, #composer .composer-popover:not(.hidden) input, #composer .composer-popover:not(.hidden) select'),
  formatBtn:box(q('#formatBtn,[aria-label*="ormat"]')),formatBar:box(q('#composerFormatBar')),formatKids:kids('#composerFormatBar button'),
  sourcesBtn:box(q('#sourcesBtn')),sources:box(q('#notebookSourcePicker')),sourcesKids:kids('#notebookSourcePicker button,#notebookSourcePicker input'),
  attachBtn:box(q('#attachBtn')),mic:box(q('#micBtn')),
  msgs:kids('.msg'),msgContent:kids('.msg .msg-content'),userBubble:kids('.msg.user .msg-content,.msg.user .msg-bubble'),
  msgActions:kids('.msg .msg-actions'),msgActionBtns:kids('.msg .msg-actions button'),
  thinking:kids('.msg .thinking,.msg [class*=thinking],.msg .msg-phase-status'),
  follow:kids('.chat-followup-chip'),followWrap:box(q('.chat-followups')),
  code:kids('.msg pre'),codeHead:kids('.msg .code-header'),table:kids('.msg table'),
  toast:kids('.toast'),scrollBtn:box(q('#scrollBottomBtn')),
  queue:box(q('.chat-queue')),queueKids:kids('.chat-queue button'),
  ghost:box(q('[class*=ghost]')),slash:box(q('#slashMenu,.slash-menu')),slashKids:kids('#slashMenu button,.slash-menu button'),
 };}"""

def g(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(EXTRA)))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix28a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix28a"); return c,p,errs
        c,p,errs=ctx(1440,900)
        g(p,"empty1440"); shot(p,"empty")
        # model menu: fade, search no-results, arrows, esc focus, outside click
        try:
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(800); g(p,"model-open"); shot(p,"model")
            # scroll list to bottom
            p.evaluate("()=>{const m=document.querySelector('.model-list'); if(m)m.scrollTop=m.scrollHeight;}")
            p.wait_for_timeout(400); g(p,"model-list-bottom")
            p.evaluate("()=>{const m=document.querySelector('.model-list'); if(m)m.scrollTop=0;}")
            # search no results
            si=p.locator(".model-dropdown-search input")
            if si.count():
                si.first.click(); p.keyboard.type("zzzzqqnomodel"); p.wait_for_timeout(700); g(p,"model-search-none"); shot(p,"model-none")
                p.keyboard.press("Enter"); p.wait_for_timeout(500); g(p,"model-search-none-enter")
                p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"model-search-esc1")
                p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"model-esc2")
            else:
                p.keyboard.press("Escape"); p.wait_for_timeout(400); g(p,"model-esc")
        except Exception as e: print("model err",str(e)[:200])
        # model menu keyboard arrows from button
        try:
            p.locator("#modelSelectorBtn").focus(); p.keyboard.press("ArrowDown"); p.wait_for_timeout(700); g(p,"model-arrowdown-from-btn")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); g(p,"model-arrow2")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); g(p,"model-arrow-esc")
        except Exception as e: print("model kb err",str(e)[:200])
        # More menu + Mode/Tune drill fade + esc/back focus
        try:
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(700); g(p,"more-open"); shot(p,"more")
            # click Mode row if present
            for name in ["Mode","Tune","Tools"]:
                btn=p.locator("#composerMore button",has_text=name)
                if btn.count():
                    btn.first.click(); p.wait_for_timeout(700); g(p,f"more-{name}"); shot(p,f"more-{name}")
                    p.evaluate("()=>{const m=document.querySelector('#composer .composer-popover:not(.hidden)'); if(m)m.scrollTop=m.scrollHeight;}")
                    p.wait_for_timeout(400); g(p,f"more-{name}-bottom")
                    p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,f"more-{name}-esc")
                    # reopen More for next
                    if p.locator("#composerMore").is_hidden():
                        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
            p.keyboard.press("Escape"); p.wait_for_timeout(400); g(p,"more-esc-final")
        except Exception as e: print("more err",str(e)[:200])
        # More keyboard arrows
        try:
            p.locator("#composerMoreBtn").focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600); g(p,"more-enter-open")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); g(p,"more-arrow1")
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(300); g(p,"more-arrow2")
            p.keyboard.press("End"); p.wait_for_timeout(300); g(p,"more-end")
            p.keyboard.press("Home"); p.wait_for_timeout(300); g(p,"more-home")
            p.keyboard.press("Escape"); p.wait_for_timeout(400); g(p,"more-kb-esc")
        except Exception as e: print("more kb err",str(e)[:200])
        # Format bar
        try:
            fb=p.locator("#composer button[aria-label*='ormat'], #formatBtn")
            print("format btn count",fb.count())
            if fb.count():
                fb.first.click(); p.wait_for_timeout(700); g(p,"format-open"); shot(p,"format")
                p.locator("#messageInput").click(); p.keyboard.type("hello world"); p.wait_for_timeout(400)
                p.evaluate("()=>{const t=document.querySelector('#messageInput');t.focus();t.setSelectionRange(0,5);}")
                # click bold if exists
                bold=p.locator("#composerFormatBar button[aria-label*='old'], #composerFormatBar button[title*='old']")
                print("bold count",bold.count())
                if bold.count():
                    bold.first.click(); p.wait_for_timeout(500); g(p,"format-bold-applied")
                p.keyboard.press("Escape"); p.wait_for_timeout(400); g(p,"format-esc")
                p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
                # close format if still open
                if p.locator("#composerFormatBar").is_visible():
                    fb.first.click(); p.wait_for_timeout(400); g(p,"format-closed")
        except Exception as e: print("format err",str(e)[:200])
        # Sources panel search none + esc
        try:
            sb=p.locator("#sourcesBtn")
            if sb.count():
                sb.first.click(); p.wait_for_timeout(900); g(p,"sources-open"); shot(p,"sources")
                si=p.locator("#notebookSourcePicker input")
                if si.count():
                    si.first.click(); p.keyboard.type("zzzzqq"); p.wait_for_timeout(700); g(p,"sources-search-none")
                p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"sources-esc")
        except Exception as e: print("sources err",str(e)[:200])
        # Tab order through composer controls
        try:
            p.locator("#messageInput").click(); p.wait_for_timeout(300)
            seq=[]
            for i in range(14):
                p.keyboard.press("Tab"); p.wait_for_timeout(180)
                seq.append(p.evaluate("()=>{const a=document.activeElement;return (a.id||a.className||a.tagName)+'|'+(a.innerText||a.getAttribute('aria-label')||'').trim().slice(0,30)}"))
            print("TABSEQ",json.dumps(seq))
            g(p,"after-tab-seq")
        except Exception as e: print("tab err",str(e)[:200])
        # Long unbroken word user + assistant echo, long URL
        try:
            p.locator("#messageInput").click()
            p.locator("#messageInput").fill("x"*180)
            p.keyboard.press("Enter"); wait_done(p); g(p,"longword"); shot(p,"longword")
            p.locator("#messageInput").fill("see https://example.com/"+"a"*120+" end")
            p.keyboard.press("Enter"); wait_done(p); g(p,"longurl"); shot(p,"longurl")
        except Exception as e: print("long err",str(e)[:200])
        # Multi-line user message alignment + edit cancel focus
        try:
            p.locator("#messageInput").fill("line one\nline two\n\npara two")
            p.keyboard.press("Enter"); wait_done(p); g(p,"multiline")
            um=p.locator(".msg.user").last; um.hover(); p.wait_for_timeout(400)
            eb=um.locator("button[aria-label*='dit']")
            if eb.count():
                eb.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600); g(p,"edit-open-focus")
                p.keyboard.press("Escape"); p.wait_for_timeout(500); g(p,"edit-esc-focus")
        except Exception as e: print("edit err",str(e)[:200])
        # Message action keyboard: copy via keyboard, focus after
        try:
            am=p.locator(".msg.assistant").last; am.hover(); p.wait_for_timeout(400)
            cp=am.locator("button[aria-label*='opy'],button:has-text('Copy')")
            if cp.count():
                cp.first.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(700); g(p,"copy-kb")
        except Exception as e: print("copy err",str(e)[:200])
        # Thinking expand keyboard if present
        try:
            th=p.locator(".msg .thinking button,.msg [class*=thinking] button,.msg button[aria-expanded]")
            print("thinking btns",th.count())
            if th.count():
                th.last.focus(); p.keyboard.press("Enter"); p.wait_for_timeout(600); g(p,"thinking-toggle")
        except Exception as e: print("think err",str(e)[:200])
        # Slash arrows wrap + Home/End + PageDown
        try:
            p.locator("#messageInput").click(); p.keyboard.type("/"); p.wait_for_timeout(800); g(p,"slash-open")
            for k in ["ArrowUp","ArrowDown","End","Home","PageDown","PageUp"]:
                p.keyboard.press(k); p.wait_for_timeout(300); g(p,f"slash-{k}")
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            p.locator("#messageInput").fill("")
        except Exception as e: print("slash kb err",str(e)[:200])
        # Send empty via button click, send whitespace
        try:
            p.locator("#messageInput").fill("   "); p.wait_for_timeout(400)
            p.locator("#sendBtn").click(); p.wait_for_timeout(600); g(p,"send-whitespace-click")
            p.locator("#messageInput").fill("")
        except Exception as e: print("send err",str(e)[:200])
        # Ctrl+Enter / Alt+Enter behaviour (preference enter default?)
        try:
            p.locator("#messageInput").click(); p.keyboard.type("alt enter test")
            p.keyboard.press("Alt+Enter"); p.wait_for_timeout(600); g(p,"alt-enter")
            p.locator("#messageInput").fill("")
        except Exception as e: print("alt err",str(e)[:200])
        print("pageerrors",errs); c.close()
        # short viewport model/more
        c,p,errs=ctx(1280,480)
        try:
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(800); g(p,"short-model"); shot(p,"short-model")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(700); g(p,"short-more"); shot(p,"short-more")
        except Exception as e: print("short err",str(e)[:200])
        print("short errors",errs); c.close()
        # phone guard
        c,p,errs=ctx(390,844,has_touch=True,is_mobile=True)
        dump(p,"phone390"); g(p,"phone390-extra")
        try:
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(800); g(p,"phone-model"); shot(p,"phone-model")
        except Exception as e: print("phone model err",str(e)[:200])
        print("phone errors",errs); c.close(); browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
