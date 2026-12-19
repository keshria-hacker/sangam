"""FIX47-A probe: chat/output/composer/customization. Internal only.
Run: TMPDIR=/dev/shm/sangam-fix47a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix47_a.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F47_SHOTS", "/tmp/s47a")); SHOTS.mkdir(parents=True, exist_ok=True)

AUDIT = r"""() => {
 const vis=e=>{try{const r=e.getBoundingClientRect();
  return e.checkVisibility({checkOpacity:false})&&r.width>0&&r.height>0
   &&getComputedStyle(e).visibility!=='hidden';}catch(_){return false;}};
 const name=e=>(e.getAttribute('aria-label')||e.innerText||e.value||e.title||e.placeholder||'')
  .trim().replace(/\s+/g,' ');
 const lum=c=>{const m=c.match(/[\d.]+/g);if(!m)return null;
  let[r,g,b,a=1]=m.map(Number); if(a===0)return null;
  const f=v=>{v/=255;return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4);};
  return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b);};
 const bgOf=e=>{let n=e;while(n){const bg=getComputedStyle(n).backgroundColor;
   const m=bg.match(/[\d.]+/g); if(lum(bg)!==null&&(!m||m.length<4||Number(m[3])>0.5))return bg;n=n.parentElement;}return 'rgb(255,255,255)';};
 const contrast=e=>{const s=getComputedStyle(e),L1=lum(s.color),L2=lum(bgOf(e));
  if(L1===null||L2===null)return null;
  return Math.round(((Math.max(L1,L2)+0.05)/(Math.min(L1,L2)+0.05))*100)/100;};
 const out={vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
  coarse:matchMedia('(pointer:coarse)').matches};
 const scope=document.body;
 const btns=[...scope.querySelectorAll('button,[role=button],summary')].filter(vis);
 out.smallBtns=[...new Set(btns.filter(b=>{const r=b.getBoundingClientRect();
   return r.height<40||r.width<24;}).map(b=>{const r=b.getBoundingClientRect();
   return Math.round(r.width)+'x'+Math.round(r.height)+' "'+name(b).slice(0,30)+'" .'
    +(b.className||'').toString().slice(0,40)+' op='+getComputedStyle(b).opacity;}))].slice(0,25);
 out.noName=btns.filter(b=>!name(b)).map(b=>(b.className||'').toString().slice(0,40)).slice(0,10);
 // text contrast: small text elements in chat/settings
 const texts=[...scope.querySelectorAll('.msg-meta,.msg-time,.chat-followup-chip,'
   +'.code-lang,.table-controls,.msg-thinking summary,.composer-hint,'
   +'[class*=hint],[class*=muted],small,label,legend,.settings-hint')]
  .filter(vis).filter(e=>(e.innerText||'').trim());
 out.lowContrast=[...new Set(texts.map(e=>({c:contrast(e),fs:parseFloat(getComputedStyle(e).fontSize),
   t:(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,36),
   cls:(e.className||'').toString().slice(0,30)}))
  .filter(x=>x.c&&x.c<4.5).map(x=>x.c+':1 '+x.fs+'px "'+x.t+'" .'+x.cls))].slice(0,20);
 // inputs: label association + size + font
 const inputs=[...scope.querySelectorAll('input,select,textarea')].filter(vis)
  .filter(e=>e.type!=='hidden');
 out.inputs=inputs.map(e=>{const r=e.getBoundingClientRect();
  const lab=e.id?document.querySelector(`label[for="${CSS.escape(e.id)}"]`):null;
  return Math.round(r.width)+'x'+Math.round(r.height)+' '+e.tagName+'/'+(e.type||'')
   +' fs='+getComputedStyle(e).fontSize+' name="'+name(e).slice(0,28)+'"'
   +(lab||e.closest('label')||e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')?'':' NO-LABEL');}).slice(0,40);
 // chat specifics
 const q=s=>document.querySelector(s);
 const rect=e=>e?(()=>{const r=e.getBoundingClientRect();
   return Math.round(r.width)+'x'+Math.round(r.height)+'@'+Math.round(r.x)+','+Math.round(r.y);})():null;
 out.composer=rect(q('#composer'));
 out.assistantBg=[...document.querySelectorAll('.msg.assistant,.msg.assistant .msg-body')]
  .map(e=>getComputedStyle(e).backgroundColor+'/'+getComputedStyle(e).borderTopWidth
   +'/'+getComputedStyle(e).boxShadow.slice(0,20));
 out.msgOverflow=[...document.querySelectorAll('.msg')].map(m=>
   m.scrollWidth-m.clientWidth).filter(v=>v>0);
 out.wideKids=[...document.querySelectorAll('.assistant-response *')].filter(vis)
  .filter(e=>e.getBoundingClientRect().right>innerWidth+1)
  .map(e=>e.tagName+'.'+(e.className||'').toString().slice(0,30)+' right='
   +Math.round(e.getBoundingClientRect().right)).slice(0,10);
 out.chips=[...document.querySelectorAll('.chat-followup-chip')].filter(vis)
  .map(c=>rect(c)+' "'+c.textContent.trim().slice(0,40)+'"');
 out.msgActions=[...document.querySelectorAll('.msg-actions')].map(a=>
  rect(a)+' op='+getComputedStyle(a).opacity+' btns='
  +[...a.querySelectorAll('button')].filter(vis).map(b=>rect(b)+' "'+name(b).slice(0,16)+'"').join(' | '));
 out.segmented=[...document.querySelectorAll('.design-control .sg-segmented')].filter(vis)
  .slice(0,4).map(e=>rect(e)+' radius='+getComputedStyle(e).borderTopLeftRadius
   +' segs='+[...e.querySelectorAll('.sg-segment')].map(b=>rect(b)).join(',')); 
 out.modelName=(()=>{const e=document.querySelector('.model-name');return e?rect(e)+' "'+e.textContent+'" scrollW='+e.scrollWidth:'';})();
 out.pillLabels=[...document.querySelectorAll('.composer-controls .pill-label')]
  .map(e=>e.textContent+':'+getComputedStyle(e).display);
 out.chatTitles=[...document.querySelectorAll('.chat-item-title')].map(e=>e.textContent);
 return out;
}"""

RICH = ("\n\n## Plan\n\nText with `inline_code()` and a [link](https://example.com) "
 "plus averyverylongunbrokenwordthatkeepsgoingandgoingandgoingandgoing1234567890 end.\n\n"
 "| Item | Cost | Note | Extra column here | Another |\n|---|---|---|---|---|\n"
 "| Books | 500 | Term start note that is fairly long | value | value |\n\n"
 "```python\n" + "".join(f"print('line {i} with some longer content here')\n" for i in range(20)) + "```\n")

def send(p, text):
    inp = p.locator("#messageInput"); inp.click(); inp.fill(text)
    p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(1800)

def show(label, data):
    print(f"\n-- {label}"); print(json.dumps(data, indent=1), flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix47a", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1440, 900), (390, 844), (320, 640)]:
            touch = w <= 390
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=touch, is_mobile=touch, service_workers="block",
                permissions=["clipboard-read", "clipboard-write"])
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix47a"); p.wait_for_timeout(1500)
            if w == 1440:
                send(p, RICH)
                send(p, "Short answer please")
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(3000)
            show(f"chat {w}", p.evaluate(AUDIT))
            p.screenshot(path=str(SHOTS / f"chat-{w}.png"))
            # Design your Sangam: settings -> appearance/design category
            try:
                if f29.open_tool(p, "settings.models"):
                    p.wait_for_timeout(800)
                    cats = p.evaluate("""[...document.querySelectorAll(
                      '[data-settings-cat],[data-cat]')].filter(e=>e.checkVisibility())
                      .map(e=>(e.dataset.settingsCat||e.dataset.cat)+'='+(e.innerText||'').trim().slice(0,30))""")
                    print("cats", cats, flush=True)
                    clicked = p.evaluate("""() => {
                      const els=[...document.querySelectorAll('[data-settings-cat],[data-cat]')];
                      const t=els.find(e=>/design|appearance|look|theme|colou?r/i.test(
                        (e.dataset.settingsCat||e.dataset.cat)+' '+(e.innerText||'')));
                      if(t){t.click();return t.dataset.settingsCat||t.dataset.cat;} return null;}""")
                    print("design cat clicked:", clicked, flush=True)
                    p.wait_for_timeout(1200)
                    show(f"design {w}", p.evaluate(AUDIT))
                    p.screenshot(path=str(SHOTS / f"design-{w}.png"), full_page=False)
            except Exception as e:
                print("design leg error", repr(e)[:200], flush=True)
            print("pageerrors", errs, flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
