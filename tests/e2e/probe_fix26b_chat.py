"""FIX26-A probe2: verify candidates + density/width/font variants."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F26_SHOTS", "/tmp/s26a")); SHOTS.mkdir(parents=True, exist_ok=True)
from probe_fix26_chat import GEO, SELS, login

def dump(p,label):
    d=p.evaluate(GEO,SELS)
    def f(k,n=10): return [(x['x'],x['y'],x['w'],x['h'],x['text'][:26]) for x in (d.get(k) or [])[:n]]
    print(f"\n== {label} vw={d['vw']} ov={d['overflow']} active={d['active']}/{d['activeText']}")
    for k in ['composer','input','send','token','more','followups','followChips','chips','editArea','editBtns','tempBanner','welcomeKids','msgActions','msgActionBtns','slash','queue']:
        if d.get(k): print(k,f(k))
    comp=(d.get('composer') or [{}])[0]
    btns=[x for x in d.get('controlBtns',[]) if comp and x['y']>=comp['y'] and x['y']<comp['y']+comp['h']]
    print('ctrlRow',[(x['id'] or x['text'][:14],x['x'],x['y'],x['w'],x['h']) for x in btns])
    print('moreDot',p.evaluate("""()=>{const d=document.querySelector('.composer-more-dot');
      if(!d)return null;const r=d.getBoundingClientRect(),s=getComputedStyle(d);
      return {hidden:d.hidden,x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),pos:s.position,display:s.display};}"""))
    print('followScroll',p.evaluate("""()=>{const e=document.querySelector('.chat-followups');
      return e&&!e.hidden?{sw:e.scrollWidth,cw:e.clientWidth,sl:e.scrollLeft,mask:getComputedStyle(e).maskImage.slice(0,60)}:null;}"""))

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix26a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); errs=[]; p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        dump(p,"empty")
        # variants via body prefs (what settings apply)
        for label,js in [
          ("density-compact","document.body.dataset.prefComposerDensity='compact'"),
          ("density-roomy","document.body.dataset.prefComposerDensity='roomy'"),
          ("density-default","delete document.body.dataset.prefComposerDensity"),
          ("chatwidth-wide","document.body.dataset.chatWidth='wide'"),
          ("chatwidth-narrow","document.body.dataset.chatWidth='narrow'"),
          ("chatwidth-default","document.body.dataset.chatWidth='default'"),
          ("font-large","document.body.dataset.fontSize='large';document.documentElement.style.setProperty('--font-scale','1.15')"),
          ("font-reset","document.body.dataset.fontSize='medium';document.documentElement.style.removeProperty('--font-scale')"),
          ("dark","document.documentElement.dataset.theme='dark'"),
          ("light","document.documentElement.dataset.theme='light'")]:
            p.evaluate(js); p.wait_for_timeout(350); dump(p,label)
            p.screenshot(path=str(SHOTS/f"var-{label}.png"))
        # send, wait followups
        p.locator("#messageInput").click(); p.keyboard.type("Say hello")
        p.keyboard.press("Enter")
        for i in range(15):
            p.wait_for_timeout(1500)
            if p.locator(".chat-followup-chip").count(): break
        dump(p,"after-reply-followups")
        # scroll followups to end: last chip fully clear of fade?
        p.evaluate("document.querySelector('.chat-followups').scrollLeft=9999")
        p.wait_for_timeout(400); dump(p,"followups-scrolled-end")
        p.screenshot(path=str(SHOTS/"follow-end.png"))
        # New chat via Ctrl+K -> stale chips?
        p.keyboard.press("Control+k"); p.wait_for_timeout(1200); dump(p,"after-ctrlk-newchat")
        p.screenshot(path=str(SHOTS/"newchat-stale.png"))
        # reopen chat from history, then More > My sources only checkbox -> dot jump
        try:
            p.locator("#chatHistory .chat-history-item").first.click(); p.wait_for_timeout(1500)
        except Exception as e: print("reopen err",str(e)[:120])
        dump(p,"reopened")
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500); dump(p,"more-open2")
        cb=p.locator("#composerMore input[type=checkbox]").first
        print("more checkboxes",p.locator("#composerMore input[type=checkbox]").count())
        if cb.count(): cb.click(); p.wait_for_timeout(500); dump(p,"more-checkbox-on")
        p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"more-closed-dot-on")
        # uncheck
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(400)
        if cb.count(): cb.click(); p.wait_for_timeout(400)
        p.keyboard.press("Escape"); p.wait_for_timeout(400); dump(p,"more-closed-dot-off")
        # 8 file chips
        try:
            import tempfile
            d=Path(tempfile.mkdtemp()); files=[]
            for i in range(8):
                fp=d/f"file-{i}-report.txt"; fp.write_text("x"*500); files.append(str(fp))
            p.locator("#fileInput").set_input_files(files); p.wait_for_timeout(3000)
            dump(p,"chips-8"); p.screenshot(path=str(SHOTS/"chips8.png"))
        except Exception as e: print("chips8 err",str(e)[:160])
        print("pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
