"""FIX50-A probe: menus/themes/keyboard/zoom/notice/rich-reply audit.
Run: TMPDIR=/dev/shm/s50a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix50_a.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F50_SHOTS", "/tmp/s50a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const r=e=>{if(!e)return null;const b=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
   right:Math.round(b.right),bottom:Math.round(b.bottom),bg:s.backgroundColor,color:s.color,
   border:s.borderTopWidth+' '+s.borderTopColor,outline:s.outlineWidth+' '+s.outlineStyle+' '+s.outlineColor,
   shadow:s.boxShadow.slice(0,40),op:s.opacity,overflowX:s.overflowX,overflowY:s.overflowY,
   scrollH:e.scrollHeight,clientH:e.clientHeight,
   t:(e.innerText||e.getAttribute('aria-label')||e.value||'').trim().replace(/\s+/g,' ').slice(0,60)}};
 const vis=e=>{try{const b=e.getBoundingClientRect();
   return e.checkVisibility({checkOpacity:false})&&b.width>0&&b.height>0;}catch(_){return false;}};
 const all=(sel,n=16)=>[...document.querySelectorAll(sel)].filter(vis).slice(0,n).map(r);
 const clipped=[...document.querySelectorAll('.msg *,#composer *,[data-design-groups] *,.model-dropdown *,.composer-more *,.composer-popover *,.msg-more-menu *')]
   .filter(vis).filter(e=>{const b=e.getBoundingClientRect();
     return b.right>innerWidth+1||b.left<-1||b.bottom>innerHeight+1||b.top<-1;}).slice(0,14)
   .map(e=>({cls:(e.className||'').toString().slice(0,46),...r(e)}));
 return {vw:innerWidth,vh:innerHeight,theme:document.documentElement.dataset.theme,
  overflow:document.documentElement.scrollWidth-innerWidth,
  coarse:matchMedia('(pointer:coarse)').matches, clipped,
  bodyBg:getComputedStyle(document.body).backgroundColor,
  composer:r(document.querySelector('#composer')),
  input:r(document.querySelector('#messageInput')),
  controls:all('#composer .composer-controls > button, #composer .model-selector-btn',10),
  modelBtn:r(document.querySelector('#modelSelectorBtn')),
  modelDrop:r(document.querySelector('#modelDropdown')),
  modelItems:all('#modelList > *, .model-item, .model-option',8),
  more:r(document.querySelector('#composerMore:not([hidden])')),
  moreKids:all('#composerMore .pill-control, #composerMore label',14),
  popovers:all('.composer-popover:not(.hidden)',4),
  popKids:all('.composer-popover:not(.hidden) button, .composer-popover:not(.hidden) label, .composer-popover:not(.hidden) select, .composer-popover:not(.hidden) input',16),
  msgs:all('.msg',6), asst:r(document.querySelector('.msg.assistant')),
  resp:r(document.querySelector('.assistant-response')),
  reasoning:all('.msg-reasoning details, .msg-reasoning summary',4),
  notice:r(document.querySelector('.msg-truncated-notice')),
  continueBtn:r(document.querySelector('.msg-truncated-notice .continue-reply-btn')),
  actions:all('.msg-actions',4), actionBtns:all('.msg.assistant .msg-actions > button',10),
  moreMenu:r(document.querySelector('.msg-more-menu:not(.hidden)')),
  moreMenuBtns:all('.msg-more-menu:not(.hidden) button',12),
  codeHeads:all('.code-block-controls',3), codeBtns:all('.code-block-controls button',10),
  codeLang:all('.code-lang',3), codeBlock:r(document.querySelector('.code-block')),
  blockquote:r(document.querySelector('.assistant-response blockquote')),
  taskItems:all('.assistant-response li',10),
  checkboxes:all('.assistant-response input[type=checkbox]',6),
  img:r(document.querySelector('.assistant-response img')),
  kbd:all('.assistant-response kbd',4),
  hr:r(document.querySelector('.assistant-response hr')),
  chips:all('.chat-followup-chip',6),
  starters:all('.suggestion-card',6),
  designGroups:all('.design-group',8), segments:all('.sg-segment',20),
  ranges:all('[data-design-groups] input[type=range]',8),
  selects:all('[data-design-groups] select, .studio-panel select',8),
  smallTargets:[...document.querySelectorAll('#composer button,.msg-actions button,.chat-followup-chip,.sg-segment,.code-block-controls button,.composer-popover button,.msg-more-menu button,.model-dropdown button,.continue-reply-btn,.msg-reasoning summary')]
    .filter(vis).filter(e=>{const b=e.getBoundingClientRect();return b.height<44||b.width<24;})
    .slice(0,16).map(r),
 };
}"""

INJECT = r"""() => {
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const body=asst.querySelector('.msg-body');
 const resp=asst.querySelector('.assistant-response');
 const svg='data:image/svg+xml;utf8,'+encodeURIComponent(
   '<svg xmlns="http://www.w3.org/2000/svg" width="1600" height="900"><rect width="1600" height="900" fill="#8a6d3b"/></svg>');
 resp.innerHTML=`
  <p>Before the quote, a normal paragraph that wraps across the column nicely.</p>
  <blockquote><p>A quoted line from the book that is long enough to wrap onto a second line here.</p>
  <blockquote><p>Nested quote inside the first one, also wrapping.</p></blockquote></blockquote>
  <ul><li><input type="checkbox" checked disabled> Done task with a longer description that wraps</li>
  <li><input type="checkbox" disabled> Pending task</li>
  <li>Plain bullet without a checkbox for comparison of the indent</li></ul>
  <hr>
  <p>Press <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Enter</kbd> then <kbd>Esc</kbd> to close.</p>
  <p><img src="${svg}" alt="Wide generated picture"></p>
  <div class="code-block"><div class="code-block-controls">
   <span class="code-lang">typescriptreact-with-a-very-long-language-name</span>
   <button type="button" class="copy-code-btn" aria-label="Copy code"><i class="fa-solid fa-copy"></i></button>
   <button type="button" class="copy-code-btn run-code-btn">Run</button>
   <span class="code-more-wrap"><button type="button" class="copy-code-btn code-more-btn" aria-label="More code actions"><i class="fa-solid fa-ellipsis"></i></button></span>
  </div><pre><code>${"const x = computeSomething(argumentOne, argumentTwo); // note\n".repeat(5)}</code></pre></div>`;
 const reasoning=document.createElement('div');
 reasoning.className='msg-reasoning';
 reasoning.innerHTML=`<details open><summary><i class="fa-solid fa-brain"></i> Thinking · 3 steps</summary>
   <div class="msg-reasoning-content"><p>First I checked the budget numbers, then compared the two plans side by side, then picked the cheaper one.</p></div></details>`;
 body.insertBefore(reasoning, resp);
 const notice=document.createElement('div');
 notice.className='msg-truncated-notice'; notice.setAttribute('role','status');
 notice.innerHTML=`<span class="msg-stopped" data-test-id="msg-truncated"><strong>Stopped at the length limit.</strong> This reply is incomplete and the code may not run. Continue reply carries on from here; a small local model may still make mistakes — a bigger model writes code more reliably.</span>
   <button type="button" class="continue-reply-btn" data-test-id="continue-reply-btn">Continue reply</button>`;
 const actions=body.querySelector('.msg-actions');
 body.insertBefore(notice, actions);
 const fb=document.querySelector('.chat-followups');
 if(fb){fb.hidden=false;fb.innerHTML='<span class="chat-followups-label">Next</span>'+
   ['Explain this in simple words','Make a table of all the costs for the whole year please','Quiz me'].map(t=>
    `<button type="button" class="chat-followup-chip">${t}</button>`).join('');}
}"""

def show(label, data):
    print(f"\n-- {label}"); print(json.dumps(data), flush=True)

def run(furl, burl):
    base_register = f26  # noqa
    import probe_fix8_uiux as base
    base.api(burl, "/api/auth/register",
             {"username": "fix50a", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1440, 900), (1024, 768), (768, 1024), (390, 844), (320, 640)]:
            touch = w <= 768
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=touch, is_mobile=w <= 390, service_workers="block",
                permissions=["clipboard-read", "clipboard-write"])
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix50a"); p.wait_for_timeout(1500)
            show(f"empty {w}x{h}", p.evaluate(MEASURE))
            if w == 1440:
                inp = p.locator("#messageInput"); inp.click()
                inp.fill("Please explain my budget plan in detail")
                p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(2500)
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(3000)
            if p.locator(".msg.assistant").count():
                p.evaluate(INJECT); p.wait_for_timeout(700)
            show(f"rich {w}x{h}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"rich-{w}x{h}.png"))
            # msg More menu
            try:
                p.evaluate("document.querySelector('.msg.assistant .msg-more-btn')?.scrollIntoView({block:'center'})")
                p.wait_for_timeout(300)
                p.locator(".msg.assistant .msg-more-btn").last.click(); p.wait_for_timeout(500)
                show(f"msg-more {w}x{h}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"msgmore-{w}x{h}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                show(f"msg-more-after-esc {w}x{h}", p.evaluate(
                    "() => ({menuHidden: document.querySelector('.msg-more-menu')?.classList.contains('hidden'),"
                    " focus: document.activeElement?.className?.toString().slice(0,50)})"))
            except Exception as e:
                print("msg-more leg", repr(e)[:200], flush=True)
            # themes
            for theme in ["dark", "oled"]:
                p.evaluate(f"document.documentElement.dataset.theme='{theme}'")
                p.wait_for_timeout(400)
                show(f"rich-{theme} {w}x{h}", p.evaluate(MEASURE))
                if w in (1440, 390):
                    p.screenshot(path=str(SHOTS / f"rich-{theme}-{w}x{h}.png"))
            p.evaluate("document.documentElement.dataset.theme='light'")
            p.wait_for_timeout(300)
            # model dropdown
            try:
                p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
                show(f"model-menu {w}x{h}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"model-{w}x{h}.png"))
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
                show(f"model-after-esc {w}x{h}", p.evaluate(
                    "() => ({expanded: document.querySelector('#modelSelectorBtn')?.getAttribute('aria-expanded'),"
                    " dropVisible: !!document.querySelector('#modelDropdown') && document.querySelector('#modelDropdown').checkVisibility(),"
                    " focus: document.activeElement?.id || document.activeElement?.className?.toString().slice(0,50)})"))
            except Exception as e:
                print("model leg", repr(e)[:200], flush=True)
            # More panel + popovers
            try:
                p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
                show(f"more {w}x{h}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"more-{w}x{h}.png"))
                for btn in ["#modeBtn", "#toolsBtn", "#tuneBtn"]:
                    try:
                        p.locator(btn).click(); p.wait_for_timeout(500)
                        show(f"pop {btn} {w}x{h}", p.evaluate(MEASURE))
                        p.screenshot(path=str(SHOTS / f"pop{btn[1:]}-{w}x{h}.png"))
                        p.keyboard.press("Escape"); p.wait_for_timeout(300)
                    except Exception as e:
                        print("pop leg", btn, repr(e)[:160], flush=True)
                p.keyboard.press("Escape"); p.wait_for_timeout(300)
            except Exception as e:
                print("more leg", repr(e)[:200], flush=True)
            # long draft
            try:
                inp = p.locator("#messageInput"); inp.click()
                inp.fill("\n".join(f"Line {i} of a long draft message I am still writing" for i in range(1, 16)))
                p.wait_for_timeout(500)
                show(f"longdraft {w}x{h}", p.evaluate(MEASURE))
                p.screenshot(path=str(SHOTS / f"draft-{w}x{h}.png"))
                inp.fill(""); p.wait_for_timeout(300)
            except Exception as e:
                print("draft leg", repr(e)[:200], flush=True)
            # keyboard tab walk (desktop/tablet)
            if w >= 768:
                p.evaluate("document.body.focus(); window.scrollTo(0,0)")
                seq = []
                for _ in range(18):
                    p.keyboard.press("Tab"); p.wait_for_timeout(120)
                    seq.append(p.evaluate("""() => {const e=document.activeElement; if(!e) return null;
                      const s=getComputedStyle(e), b=e.getBoundingClientRect();
                      return {tag:e.tagName, id:e.id||'', cls:(e.className||'').toString().slice(0,40),
                        t:(e.innerText||e.getAttribute('aria-label')||'').trim().slice(0,34),
                        x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
                        outline:s.outlineWidth+' '+s.outlineStyle, shadow:s.boxShadow.slice(0,30)};}"""))
                show(f"tabwalk {w}x{h}", seq)
            # 200% text zoom
            p.evaluate("document.documentElement.style.fontSize='32px'")
            p.wait_for_timeout(500)
            show(f"text200 {w}x{h}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"text200-{w}x{h}.png"))
            p.evaluate("document.documentElement.style.fontSize=''")
            p.wait_for_timeout(300)
            # design panel (768/390/1440)
            if w in (1440, 768, 390):
                try:
                    if f29.open_tool(p, "settings.models"):
                        p.wait_for_timeout(800)
                        p.evaluate("""() => {
                          const els=[...document.querySelectorAll('[data-settings-cat],[data-cat]')];
                          const t=els.find(e=>/appearance/i.test(
                            (e.dataset.settingsCat||e.dataset.cat)+' '+(e.innerText||'')));
                          if(t)t.click();}""")
                        p.wait_for_timeout(1200)
                        p.evaluate("document.documentElement.dataset.theme='dark'")
                        p.wait_for_timeout(400)
                        show(f"design-dark {w}x{h}", p.evaluate(MEASURE))
                        p.screenshot(path=str(SHOTS / f"design-dark-{w}x{h}.png"))
                        p.evaluate("document.querySelector('[data-design-groups]')?.scrollIntoView()")
                        p.wait_for_timeout(500)
                        show(f"design-groups-dark {w}x{h}", p.evaluate(MEASURE))
                        p.screenshot(path=str(SHOTS / f"designgroups-dark-{w}x{h}.png"))
                except Exception as e:
                    print("design leg", repr(e)[:240], flush=True)
            print("pageerrors", errs, flush=True); c.close()
        # forced colors + reduced motion at desktop/phone
        for w, h in [(1440, 900), (390, 844)]:
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=w <= 390, is_mobile=w <= 390, service_workers="block",
                forced_colors="active", reduced_motion="reduce")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix50a"); p.wait_for_timeout(1500)
            p.evaluate("document.querySelector('.chat-item')?.click()")
            p.wait_for_timeout(2500)
            if p.locator(".msg.assistant").count():
                p.evaluate(INJECT); p.wait_for_timeout(600)
            show(f"forced-colors {w}x{h}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"forced-{w}x{h}.png"))
            print("pageerrors", errs, flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
