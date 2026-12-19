"""FIX41-A probe: bubble/transparent reply/code+chat overflow/chips/continue.
Real backend + Chromium; internal screenshots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix41_a.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F41_SHOTS", "/tmp/s41a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const vis=e=>{try{return e&&e.checkVisibility({checkVisibilityCSS:true})}catch(_){return false}};
 const box=e=>{if(!vis(e))return null;const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bg:s.backgroundColor,color:s.color,pad:s.padding,
   radius:s.borderRadius,border:s.borderTopWidth+' '+s.borderTopColor,
   shadow:s.boxShadow.slice(0,40),font:s.fontSize,opacity:s.opacity,
   text:(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,60),
   cls:(e.className||'').toString().slice(0,44),id:e.id,
   expanded:e.getAttribute('aria-expanded'),pressed:e.getAttribute('aria-pressed')}};
 const all=s=>[...document.querySelectorAll(s)].filter(vis).map(box);
 const user=[...document.querySelectorAll('.msg.user')].at(-1);
 const userFirst=document.querySelector('.msg.user');
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const code=[...document.querySelectorAll('.code-block')].at(-1);
 return{vw:innerWidth,theme:document.documentElement.dataset.theme,
  bubblePref:document.body.dataset.prefChatBubble,
  overflow:document.documentElement.scrollWidth-innerWidth,
  composer:box(document.querySelector('#composer')),
  userOuter:box(user),userInner:box(user?.querySelector('.msg-content')),
  userFirstOuter:box(userFirst),userFirstInner:box(userFirst?.querySelector('.msg-content')),
  userMeta:box(user?.querySelector('.msg-meta')),userAvatar:box(user?.querySelector('.msg-avatar')),
  asstOuter:box(asst),asstBody:box(asst?.querySelector('.msg-body')),
  asstResp:box(asst?.querySelector('.assistant-response')),
  asstMeta:box(asst?.querySelector('.msg-meta')),
  topBar:box(document.querySelector('#chatView .chat-compare-bar')),
  topBtns:all('#chatView .chat-compare-bar button'),
  code:box(code),codeBtns:code?[...code.querySelectorAll('.code-block-controls button')].filter(vis).map(box):[],
  codeAllBtns:code?[...code.querySelectorAll('.code-block-controls button')].map(b=>
    (b.innerText||b.getAttribute('aria-label')||'').trim()):[],
  chips:all('.chat-followup-chip'),followBox:box(document.querySelector('#chatFollowups')),
  trunc:all('[data-test-id="msg-truncated"],.msg-truncated-notice'),
  continueBtns:all('.continue-reply-btn'),
  active:(document.activeElement?.id||document.activeElement?.getAttribute?.('aria-label')||
    (document.activeElement?.innerText||'').trim().slice(0,40)||document.activeElement?.tagName)};
}"""

def dump(p,label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(MEASURE)),flush=True)

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix41a","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w,h in [(1440,900),(1024,768),(390,844),(320,640)]:
            touch=w<=390
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,
                                  is_mobile=touch,service_workers="block",
                                  permissions=["clipboard-read","clipboard-write"])
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:140]))
            f26.login(p,furl,user="fix41a");p.wait_for_timeout(1500)
            if w==1440:
                inp=p.locator("#messageInput");inp.click();p.keyboard.type("hi")
                p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(2500)
                code="Show this:\n\n```python\n"+"print('hello')\n"*20+"```"
                inp.click();p.locator("#messageInput").fill(code)
                p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(3000)
            else:
                # reopen the seeded chat from history if not already open
                if not p.locator(".msg.user").count():
                    try:
                        p.evaluate("document.querySelector('.chat-item')?.click()")
                        p.wait_for_timeout(2500)
                    except Exception as e:print("hist err",e)
                p.wait_for_timeout(1500)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p,f"chat {w}")
            # owner state: bubble UI preference on (white/black + brown boxes)
            p.evaluate("document.body.dataset.prefChatBubble='true';"
                       "document.body.dataset.prefAssistantBubble='true'")
            p.wait_for_timeout(400);dump(p,f"bubble-pref {w}")
            p.screenshot(path=str(SHOTS/f"chat-{w}.png"))
            # dark + oled transparent check
            for theme in ["dark","oled"]:
                p.evaluate(f"document.documentElement.dataset.theme='{theme}'")
                p.wait_for_timeout(350);dump(p,f"{theme} {w}")
            p.evaluate("document.documentElement.dataset.theme='light'")
            # overflow menus if present
            for name,sel in [("code-more",".code-more-btn"),("chat-tools",".chat-tools-btn")]:
                btn=p.locator(sel).last
                if btn.count() and btn.is_visible():
                    btn.scroll_into_view_if_needed();btn.click();p.wait_for_timeout(450)
                    dump(p,f"{name}-open {w}")
                    p.screenshot(path=str(SHOTS/f"{name}-{w}.png"))
                    p.keyboard.press("Escape");p.wait_for_timeout(350)
                    dump(p,f"{name}-esc {w}")
            if w==1440:
                # relevant chips: reply with headings earns plain chips
                inp=p.locator("#messageInput");inp.click()
                p.locator("#messageInput").fill(
                    "Explain my budget plan in detail please\n\n"
                    "## Costs\nRent and food.\n\n## Risks\nJob loss.")
                p.keyboard.press("Enter");wait_done(p);p.wait_for_timeout(3500)
                dump(p,"chips-relevant 1440")
                p.screenshot(path=str(SHOTS/"chips-1440.png"))
            print("pageerrors",errs);c.close()
        browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
