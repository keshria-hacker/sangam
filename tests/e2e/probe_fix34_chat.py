"""FIX34-A probe: chat/composer/message-flow states, before/after."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F34_SHOTS", "/tmp/s34a")); SHOTS.mkdir(parents=True, exist_ok=True)
STATE = """()=>{const q=s=>document.querySelector(s);
 const b=el=>{if(!el||!el.checkVisibility({checkVisibilityCSS:true,checkOpacity:true}))return null;
  const r=el.getBoundingClientRect();return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height)}};
 const ae=document.activeElement;
 return{composer:b(q('#composer')),welcome:b(q('#welcomeScreen')),
  msgs:document.querySelectorAll('.msg').length,
  input:q('#messageInput')?.value, inputH:b(q('#messageInput'))?.h,
  send:{...b(q('#sendBtn')),empty:q('#sendBtn')?.dataset.empty,dis:q('#sendBtn')?.disabled,aria:q('#sendBtn')?.getAttribute('aria-label')},
  stop:b(q('#stopBtn')),mic:b(q('#micBtn')),micAria:q('#micBtn')?.getAttribute('aria-label'),
  chips:[...document.querySelectorAll('.file-chip')].filter(e=>e.checkVisibility()).map(e=>({t:e.innerText.replace(/\\s+/g,' ').slice(0,50),...b(e)})),
  queue:b(q('.queued-followups,.queue-box,[class*=queue]')),
  queueText:q('.queued-followups')?.innerText?.replace(/\\s+/g,' ').slice(0,120),
  menus:{more:b(q('#composerMore')),model:b(q('#modelDropdown')),mode:b(q('#modePopover')),tools:b(q('#toolsPopover')),tune:b(q('#tunePopover')),
   slash:b(q('.slash-menu,.slash-popover,[class*=slash]')),at:b(q('.at-menu,[class*=mention]')),sources:b(q('#notebookSourcePicker'))},
  expanded:{more:q('#composerMoreBtn')?.getAttribute('aria-expanded'),model:q('#modelSelectorBtn')?.getAttribute('aria-expanded'),
   mode:q('#modeBtn')?.getAttribute('aria-expanded'),sources:q('#sourcesBtn')?.getAttribute('aria-expanded')},
  toast:[...document.querySelectorAll('.toast')].filter(e=>e.checkVisibility()).map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,90)),
  active:ae?(ae.id||ae.className?.toString().slice(0,40)||ae.tagName):'none',
  activeText:ae?.innerText?.replace(/\\s+/g,' ').slice(0,40),
  scrollBtn:b(q('.scroll-bottom-btn')),overflow:document.documentElement.scrollWidth-innerWidth}}"""
def dump(p,label):print(label,json.dumps(p.evaluate(STATE)),flush=True)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix34a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox","--use-fake-ui-for-media-stream","--use-fake-device-for-media-stream"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",permissions=["microphone"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34a");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # whitespace-only send attempt
        inp.click();p.keyboard.type("   ");p.wait_for_timeout(300);dump(p,"whitespace")
        p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"whitespace-enter")
        p.keyboard.press("Control+a");p.keyboard.press("Backspace")
        # slash menu layers
        p.keyboard.type("/");p.wait_for_timeout(600);dump(p,"slash-open")
        p.keyboard.press("ArrowDown");p.wait_for_timeout(300);dump(p,"slash-down")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"slash-esc")
        p.keyboard.press("Backspace");p.wait_for_timeout(200)
        # @ menu
        p.keyboard.type("@");p.wait_for_timeout(600);dump(p,"at-open")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"at-esc")
        p.keyboard.press("Backspace")
        # More -> Mode submenu Escape layering
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(500);dump(p,"more-open")
        mb=p.locator("#modeBtn:visible")
        if mb.count():
            mb.first.click();p.wait_for_timeout(500);dump(p,"mode-open")
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"mode-esc1")
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"mode-esc2")
        # model menu focus/search/esc
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(700);dump(p,"model-open")
        p.keyboard.type("qwen");p.wait_for_timeout(500);dump(p,"model-typed")
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"model-esc")
        # sources panel
        sb=p.locator("#sourcesBtn:visible")
        if sb.count():
            sb.first.click();p.wait_for_timeout(800);dump(p,"sources-open")
            p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"sources-esc")
        # attach two files, remove first by keyboard
        f1=SHOTS/"alpha-notes.txt";f1.write_text("alpha content\n"*20)
        f2=SHOTS/"beta-notes.txt";f2.write_text("beta content\n"*20)
        p.locator("#fileInput").set_input_files([str(f1),str(f2)]);p.wait_for_timeout(2500);dump(p,"attached2")
        rm=p.locator(".file-chip-remove:visible")
        print("chip buttons",rm.count(),[rm.nth(i).get_attribute("aria-label") for i in range(rm.count())])
        if rm.count():
            rm.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"chip-removed-kbd")
        # attachment-only send state (one file left, no text)
        dump(p,"attach-only-state")
        rm=p.locator(".file-chip-remove:visible")
        if rm.count():
            rm.first.click();p.wait_for_timeout(600);dump(p,"chip-removed-mouse")
        # normal send + streaming queue + escape stop
        inp.click();p.keyboard.type("Explain gravity simply please and keep going with detail")
        p.keyboard.press("Enter");p.wait_for_timeout(900);dump(p,"streaming")
        inp.click();p.keyboard.type("queued follow up words");p.keyboard.press("Enter");p.wait_for_timeout(600);dump(p,"queued")
        qb=p.locator(".queued-followups button:visible")
        print("queue buttons",qb.count(),[qb.nth(i).get_attribute("aria-label") for i in range(qb.count())])
        if qb.count():
            qb.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"queue-cancel-kbd")
        wait_done(p);p.wait_for_timeout(1500);dump(p,"reply-done")
        p.screenshot(path=str(SHOTS/"reply.png"))
        # thinking toggle
        th=p.locator("button:has-text('Thinking'):visible,.thinking-toggle:visible")
        print("thinking btns",th.count())
        if th.count():
            print("thinking aria",th.first.get_attribute("aria-expanded"),th.first.bounding_box())
            th.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(500);dump(p,"thinking-toggled")
            print("thinking aria2",th.first.get_attribute("aria-expanded"))
        # message actions: copy last assistant
        acts=p.locator(".msg-actions button:visible,.message-actions button:visible")
        print("msg action btns",acts.count(),[ (acts.nth(i).get_attribute("aria-label") or acts.nth(i).inner_text()[:20]) for i in range(min(acts.count(),14))])
        # up-arrow in empty composer
        inp.click();p.keyboard.press("ArrowUp");p.wait_for_timeout(400);dump(p,"arrowup-empty")
        p.keyboard.press("Escape");p.wait_for_timeout(300);dump(p,"esc-idle")
        # draft across reload
        inp.click();p.keyboard.type("my unsent draft words");p.wait_for_timeout(800)
        p.reload();p.wait_for_timeout(2500);dump(p,"after-reload-draft")
        # mic
        mic=p.locator("#micBtn:visible")
        print("mic visible",mic.count())
        if mic.count():
            mic.first.click();p.wait_for_timeout(1200);dump(p,"mic-clicked")
            p.screenshot(path=str(SHOTS/"mic.png"))
            mic2=p.locator("#micBtn:visible")
            if mic2.count(): mic2.first.click();p.wait_for_timeout(800);dump(p,"mic-clicked2")
        # voice session + temporary via More
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(500)
        vs=p.locator("#voiceSessionBtn:visible")
        if vs.count():
            vs.first.click();p.wait_for_timeout(1200);dump(p,"voice-session-on")
            p.screenshot(path=str(SHOTS/"voice.png"))
            stopv=p.locator("[data-voice-stop]:visible")
            if stopv.count():
                stopv.first.focus();p.keyboard.press("Enter");p.wait_for_timeout(800);dump(p,"voice-stopped-kbd")
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(500)
        tmp=p.locator("[data-chat-field='chatTemporaryBtn']:visible")
        if tmp.count():
            tmp.first.click();p.wait_for_timeout(900);dump(p,"temporary-on")
            p.screenshot(path=str(SHOTS/"temporary.png"))
        print("errs",errs);c.close()
        # phone
        c=browser.new_context(viewport={"width":390,"height":844},service_workers="block",has_touch=True,is_mobile=True)
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix34a");p.wait_for_timeout(1500);dump(p,"phone-empty")
        p.locator("#composerMoreBtn").click();p.wait_for_timeout(600);dump(p,"phone-more")
        p.screenshot(path=str(SHOTS/"phone-more.png"))
        p.keyboard.press("Escape");p.wait_for_timeout(400);dump(p,"phone-more-esc")
        p.locator("#modelSelectorBtn").click();p.wait_for_timeout(700);dump(p,"phone-model")
        p.screenshot(path=str(SHOTS/"phone-model.png"))
        print("phone errs",errs);c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
