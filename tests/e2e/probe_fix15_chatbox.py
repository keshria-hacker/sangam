"""FIX15-CHATBOX probe: composer insets/states vs reference standard.

Real backend + Chromium, internal shots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix15_chatbox.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("CB_SHOTS", "/tmp/fix15cb")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&!el.hidden;};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,lh:s.lineHeight,
   radius:s.radius||s.borderRadius,bg:s.backgroundColor,color:s.color,pad:s.padding,
   border:s.borderTopWidth+' '+s.borderTopColor,
   text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,40)};};
 const comp=q('#composer'), ta=q('#messageInput');
 const ctrls=qa('#composer .composer-controls > *').filter(vis).map(el=>
   ({id:el.id||el.dataset.formatToggle!==undefined&&'format'||el.className.toString().slice(0,20),...box(el),
     icon:(()=>{const i=el.querySelector('i');if(!i||!vis(i))return null;const r=i.getBoundingClientRect();
       return {w:Math.round(r.width),h:Math.round(r.height),font:getComputedStyle(i).fontSize};})()}));
 const cr=comp.getBoundingClientRect(), tr=ta.getBoundingClientRect();
 const send=q('#sendBtn'), sr=send.getBoundingClientRect();
 const first=ctrls[0];
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  theme:document.documentElement.dataset.theme,
  composer:box(comp),ta:{...box(ta),ph:getComputedStyle(ta,'::placeholder').color},
  insets:{textLeft:Math.round(tr.x-cr.x)+parseInt(getComputedStyle(ta).paddingLeft),
    ctrlLeft:first?first.x-Math.round(cr.x):null,
    sendRight:Math.round(cr.right-sr.right),bottom:Math.round(cr.bottom-(ctrls.at(-1)?.bottom||0)),
    topText:Math.round(tr.y-cr.y)+parseInt(getComputedStyle(ta).paddingTop)},
  gaps:ctrls.slice(1).map((c,i)=>c.x-ctrls[i].right),
  ctrls,send:{...box(send),empty:send.dataset.empty},
  token:box(q('#tokenCounter')),meta:box(q('#composer .composer-meta')),
  formatBar:box(q('#composerFormatBar')),
  formatBtns:qa('.format-bar-btn').filter(vis).map(box),
  chips:box(q('#fileChips')),chipItems:qa('.file-chip').filter(vis).map(box),
  followups:box(q('[data-chat-field="chatFollowups"]')),
  followChips:qa('.chat-followup-chip').filter(vis).map(box),
  tempBanner:box(q('[data-chat-field="chatTemporaryBanner"]')),
  queue:box(q('[data-chat-field="chatQueue"]')),
  offline:box(q('#offlineBoundaryLine')),voiceCap:box(q('#voiceCaption')),
  slash:box(q('.slash-menu')),slashItems:qa('.slash-item').filter(vis).slice(0,5).map(box),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,24),
  cls:Math.round((window.__cls||0)*1000)/1000};
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix15cb", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c
        for w,h in [(1440,900),(1280,900),(1024,768),(900,700),(760,700),(700,700),(641,700)]:
            c=ctx(w,h); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            base.login_ui(p,furl,"fix15cb"); p.wait_for_timeout(1000)
            m=p.evaluate(MEASURE)
            print(f"\n{w}x{h} empty errs={errs[:1]} overflow={m['overflow']} cls={m['cls']}")
            print(" composer",m['composer'],"ta",m['ta'])
            print(" insets",m['insets'],"gaps",m['gaps'])
            print(" ctrls",[(x['id'],x['x'],x['y'],x['w'],x['h'],x['font'],x['icon'],x['text'][:18]) for x in m['ctrls']])
            print(" send",m['send'])
            if w==1280:
                p.screenshot(path=str(SHOTS/"cb15-empty.png"))
                # typed: token counter appears -> does anything move?
                before={x['id']:(x['x'],x['w']) for x in m['ctrls']}
                p.locator("#messageInput").click(); p.keyboard.type("Hello Sangam, plan my day in detail please")
                p.wait_for_timeout(600); m2=p.evaluate(MEASURE)
                print(" TYPED insets",m2['insets'],"token",m2['token'],"meta",m2['meta'],"send",m2['send'])
                print("  moved",{x['id']:(before.get(x['id']),(x['x'],x['w'])) for x in m2['ctrls'] if before.get(x['id'])!=(x['x'],x['w'])})
                p.screenshot(path=str(SHOTS/"cb15-typed.png"))
                # slash menu
                p.locator("#messageInput").fill("/"); p.wait_for_timeout(700); m3=p.evaluate(MEASURE)
                print(" SLASH",m3['slash'],m3['slashItems'])
                p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
                # format bar
                p.locator("[data-format-toggle]").click(); p.wait_for_timeout(500); m4=p.evaluate(MEASURE)
                print(" FORMAT bar",m4['formatBar'],"btns",[(x['w'],x['h'],x['text']) for x in m4['formatBtns']],"composer",m4['composer'])
                p.screenshot(path=str(SHOTS/"cb15-format.png"))
                p.locator("[data-format-toggle]").click(); p.wait_for_timeout(300)
                # chips + banners + followups (state geometry, forced visible)
                p.evaluate("""()=>{const fc=document.querySelector('#fileChips');
                  fc.innerHTML='<div class="file-chip"><span class="file-chip-icon"><i class="fa-solid fa-file-pdf"></i></span><span class="file-chip-info"><span class="file-chip-name">quarterly-report-final-v2.pdf</span><span class="file-chip-size">1.2 MB</span></span><button class="file-chip-remove" aria-label="Remove">x</button></div>'
                  +'<div class="file-chip"><span class="file-chip-icon"><i class="fa-solid fa-image"></i></span><span class="file-chip-info"><span class="file-chip-name">photo.png</span><span class="file-chip-size">84 KB</span></span><button class="file-chip-remove" aria-label="Remove">x</button></div>';
                  const tb=document.querySelector('[data-chat-field="chatTemporaryBanner"]');tb.hidden=false;
                  const fu=document.querySelector('[data-chat-field="chatFollowups"]');fu.hidden=false;
                  fu.innerHTML='<button class="chat-followup-chip">Make it cheaper</button><button class="chat-followup-chip">Add a third day</button>';
                  const off=document.querySelector('#offlineBoundaryLine');off.hidden=false;
                  off.textContent='Ollama is not reachable on this computer. Local replies will fail until it starts.';}""")
                p.wait_for_timeout(500); m5=p.evaluate(MEASURE)
                print(" STATES composer",m5['composer'],"chips",m5['chips'],m5['chipItems'])
                print("  temp",m5['tempBanner'],"follow",m5['followups'],m5['followChips'],"offline",m5['offline'])
                p.screenshot(path=str(SHOTS/"cb15-states.png"))
                # dark theme
                p.evaluate("()=>{document.documentElement.dataset.theme='dark'}"); p.wait_for_timeout(400)
                m6=p.evaluate(MEASURE); print(" DARK composer",m6['composer'],"ta",m6['ta'],"send",m6['send'])
                p.screenshot(path=str(SHOTS/"cb15-dark.png"))
                # mic forced visible: right cluster beside Send?
                p.evaluate("()=>{document.documentElement.dataset.theme='light';document.querySelector('#micBtn').classList.remove('hidden')}")
                p.wait_for_timeout(400); m7=p.evaluate(MEASURE)
                print(" MIC ctrls",[(x['id'],x['x'],x['w']) for x in m7['ctrls']])
                p.screenshot(path=str(SHOTS/"cb15-mic.png"))
                # workspace template composer geometry (cloned, CSS only)
                print(" WORKSPACE",p.evaluate("""()=>{const t=document.querySelector('#chatWorkspaceTemplate');
                  const d=document.createElement('div');d.style.cssText='position:fixed;left:0;bottom:0;width:900px;z-index:99';
                  d.appendChild(t.content.cloneNode(true));document.body.appendChild(d);
                  const vis=el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0};
                  const out=[...d.querySelectorAll('.composer-controls > *, .composer-row > *')].filter(vis)
                    .map(el=>{const r=el.getBoundingClientRect();return [el.dataset.chatField||el.className.toString().slice(0,24),Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]});
                  const comp=d.querySelector('.composer').getBoundingClientRect();
                  return {composer:[Math.round(comp.width),Math.round(comp.height)],items:out};}"""))
            c.close()
        # phone protect
        c=ctx(390,844,True); p=c.new_page()
        base.login_ui(p,furl,"fix15cb"); p.wait_for_timeout(1000)
        m=p.evaluate(MEASURE)
        print("\nPHONE 390 composer",m['composer'],"insets",m['insets'],"ctrls",[(x['id'],x['x'],x['y'],x['w'],x['h']) for x in m['ctrls']],"overflow",m['overflow'])
        p.evaluate("()=>document.querySelector('#micBtn').classList.remove('hidden')"); p.wait_for_timeout(400)
        m=p.evaluate(MEASURE)
        print("PHONE MIC ctrls",[(x['id'],x['x'],x['y'],x['w'],x['h']) for x in m['ctrls']],"composer",m['composer'])
        p.screenshot(path=str(SHOTS/"cb15-phone.png")); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
