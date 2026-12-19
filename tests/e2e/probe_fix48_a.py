"""FIX48-A probe: chat/output/composer/customization deeper states.
Run: TMPDIR=/dev/shm/s48a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix48_a.py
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
SHOTS = Path(os.environ.get("F48_SHOTS", "/tmp/s48a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const r=e=>{if(!e)return null;const b=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
   right:Math.round(b.right),bg:s.backgroundColor,color:s.color,op:s.opacity,
   font:s.fontSize,radius:s.borderTopLeftRadius,outline:s.outlineWidth+' '+s.outlineStyle+' '+s.outlineColor,
   shadow:s.boxShadow.slice(0,40),
   t:(e.innerText||e.getAttribute('aria-label')||e.value||'').trim().replace(/\s+/g,' ').slice(0,60)}};
 const vis=e=>{try{const b=e.getBoundingClientRect();
   return e.checkVisibility({checkOpacity:false})&&b.width>0&&b.height>0;}catch(_){return false;}};
 const out={vw:innerWidth,overflow:document.documentElement.scrollWidth-innerWidth,
  coarse:matchMedia('(pointer:coarse)').matches,
  composer:r(document.querySelector('#composer')),
  send:r(document.querySelector('#sendBtn')),
  sendDisabled:document.querySelector('#sendBtn')?.disabled,
  sendAria:document.querySelector('#sendBtn')?.getAttribute('aria-label'),
  input:r(document.querySelector('#messageInput')),
  inputScroll:(()=>{const i=document.querySelector('#messageInput');
    return i?{scrollH:i.scrollHeight,clientH:i.clientHeight}:null;})(),
  controls:[...document.querySelectorAll('#composer .composer-controls button')].filter(vis).map(r),
  modelName:r(document.querySelector('.model-name')),
  msgs:[...document.querySelectorAll('.msg')].map(m=>({...r(m),cls:m.className})),
  userBubbles:[...document.querySelectorAll('.msg.user .msg-content')].map(r),
  assistantBg:[...document.querySelectorAll('.msg.assistant,.msg.assistant .msg-body')]
    .map(e=>getComputedStyle(e).backgroundColor+'/'+getComputedStyle(e).borderTopWidth),
  codeHeads:[...document.querySelectorAll('.code-block-controls')].filter(vis).map(c=>({
    head:r(c),btns:[...c.querySelectorAll('button')].filter(vis).map(r)})),
  codePres:[...document.querySelectorAll('.code-block pre')].map(p=>({
    ...r(p),scrollH:p.scrollHeight,clientH:p.clientHeight,scrollW:p.scrollWidth,clientW:p.clientWidth})),
  tables:[...document.querySelectorAll('.assistant-response table')].map(t=>({
    ...r(t),parentScrollW:t.parentElement.scrollWidth,parentClientW:t.parentElement.clientWidth})),
  chips:[...document.querySelectorAll('.chat-followup-chip')].filter(vis).map(r),
  suggestions:[...document.querySelectorAll('[class*=suggestion],[class*=starter],[class*=prompt-card]')]
    .filter(vis).slice(0,12).map(r),
  emptyState:r(document.querySelector('.empty-state,.chat-empty,[class*=empty]')),
  scrollBtn:r(document.querySelector('#scrollBottomBtn:not(.hidden)')),
  menus:[...document.querySelectorAll('[role=menu],[class*=dropdown],[class*=popover],[class*=menu]')]
    .filter(vis).slice(0,6).map(r),
  active:(()=>{const a=document.activeElement;return a?{tag:a.tagName,cls:(a.className||'').toString().slice(0,50),
    ...r(a)}:null;})(),
 };
 // Design your Sangam structure
 out.designRows=[...document.querySelectorAll('.design-row,.design-control')].filter(vis)
   .slice(0,30).map(e=>({cls:(e.className||'').toString().slice(0,40),...r(e),
     kids:[...e.children].filter(vis).map(r)}));
 out.segments=[...document.querySelectorAll('.sg-segment')].filter(vis).slice(0,40).map(b=>({
   ...r(b),pressed:b.getAttribute('aria-pressed'),checked:b.getAttribute('aria-checked'),
   role:b.getAttribute('role'),sel:b.className.includes('active')||b.className.includes('selected')}));
 out.segmentGroups=[...document.querySelectorAll('.sg-segmented')].filter(vis).slice(0,20).map(g=>({
   ...r(g),role:g.getAttribute('role'),label:g.getAttribute('aria-label')}));
 out.ranges=[...document.querySelectorAll('input[type=range]')].filter(vis).map(e=>({
   ...r(e),val:e.value,min:e.min,max:e.max,
   label:e.closest('label')?r(e.closest('label')):null}));
 out.checkboxes=[...document.querySelectorAll('input[type=checkbox]')].filter(vis).slice(0,10).map(e=>({
   ...r(e),label:e.closest('label')?r(e.closest('label')):null,
   row:e.closest('.settings-row,.design-row')?r(e.closest('.settings-row,.design-row')):null}));
 out.designHeadings=[...document.querySelectorAll('.design-group-title,.design-section-title,h3,h4')]
   .filter(vis).slice(0,20).map(r);
 return out;
}"""

RICH = ("\n\n## Plan for today\n\nSome text with `inline_code()` and a "
        "[link](https://example.com) inside a normal paragraph.\n\n"
        "> A quoted line from the notes.\n\n"
        "| Item | Cost | Note | Extra | Another |\n| --- | --- | --- | --- | --- |\n"
        "| Books | 500 | Term start note fairly long | v | v |\n"
        "| Travel | 200 | Bus pass | v | v |\n\n"
        "- First point\n- Second point\n\n"
        "```python\n" + "".join(f"print('line {i} with longer content here')\n" for i in range(18)) + "```\n")

def send(p, text):
    inp = p.locator("#messageInput"); inp.click(); inp.fill(text)
    before = p.locator(".msg").count()
    for _ in range(3):
        p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(1800)
        if p.locator(".msg").count() > before:
            return
    print("send did not land", before, p.locator(".msg").count(), flush=True)

def show(label, data):
    print(f"\n-- {label}"); print(json.dumps(data), flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix48a", "password": "Probe-Test-Password-123"})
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
            f26.login(p, furl, user="fix48a"); p.wait_for_timeout(1500)
            show(f"empty {w}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"empty-{w}.png"))
            if w == 1440:
                send(p, RICH)
                send(p, "Short answer please")
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(3000)
            show(f"chat {w}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"chat48-{w}.png"))
            # composer multiline draft (not sent)
            try:
                inp = p.locator("#messageInput"); inp.click()
                inp.fill("\n".join(f"Draft line {i} with some words here" for i in range(12)))
                p.wait_for_timeout(600)
                show(f"draft12 {w}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"draft-{w}.png"))
                inp.fill(""); p.wait_for_timeout(400)
                show(f"draft-cleared {w}", p.evaluate(MEASURE))
            except Exception as e:
                print("draft leg error", repr(e)[:200], flush=True)
            # More menu
            try:
                p.evaluate("""[...document.querySelectorAll('#composer button')]
                  .find(b=>/More/.test(b.getAttribute('aria-label')||b.innerText))?.click()""")
                p.wait_for_timeout(700)
                show(f"more-menu {w}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"more-{w}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(400)
            except Exception as e:
                print("more leg error", repr(e)[:200], flush=True)
            # keyboard focus walk (desktop only meaningful, do all)
            try:
                p.evaluate("document.body.focus()")
                seq = []
                for _ in range(14):
                    p.keyboard.press("Tab"); p.wait_for_timeout(120)
                    seq.append(p.evaluate("""(()=>{const a=document.activeElement;
                      if(!a)return null;const b=a.getBoundingClientRect(),s=getComputedStyle(a);
                      return a.tagName+'.'+(a.className||'').toString().slice(0,36)+' "'
                       +(a.getAttribute('aria-label')||a.innerText||a.placeholder||'').trim().slice(0,28)
                       +'" '+Math.round(b.width)+'x'+Math.round(b.height)
                       +' outline='+s.outlineWidth+'/'+s.outlineStyle
                       +' shadow='+s.boxShadow.slice(0,30)+' op='+s.opacity;})()"""))
                print(f"tabwalk {w}", json.dumps(seq), flush=True)
            except Exception as e:
                print("tab leg error", repr(e)[:200], flush=True)
            # Design your Sangam
            try:
                if f29.open_tool(p, "settings.models"):
                    p.wait_for_timeout(800)
                    p.evaluate("""() => {
                      const els=[...document.querySelectorAll('[data-settings-cat],[data-cat]')];
                      const t=els.find(e=>/appearance/i.test(
                        (e.dataset.settingsCat||e.dataset.cat)+' '+(e.innerText||'')));
                      if(t)t.click();}""")
                    p.wait_for_timeout(1200)
                    show(f"design {w}", p.evaluate(MEASURE))
                    p.screenshot(path=str(SHOTS / f"design48-{w}.png"))
                    # switch Mode to Ink (dark) then measure, then back to Paper
                    for mode in ["Ink", "Paper"]:
                        clicked = p.evaluate("""(mode) => {
                          const b=[...document.querySelectorAll('.sg-segment')]
                            .find(e=>e.textContent.trim()===mode && e.checkVisibility());
                          if(b){b.click();return true;} return false;}""", mode)
                        p.wait_for_timeout(900)
                        print(f"mode {mode} clicked={clicked}", flush=True)
                        show(f"design-{mode} {w}", p.evaluate(MEASURE))
                        p.screenshot(path=str(SHOTS / f"design-{mode}-{w}.png"))
            except Exception as e:
                print("design leg error", repr(e)[:300], flush=True)
            print("pageerrors", errs, flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
