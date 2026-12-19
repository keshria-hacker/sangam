"""FIX42-A probe: deeper transparent/premium chat audit.
Real backend + Chromium; internal screenshots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix42_a.py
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
SHOTS = Path(os.environ.get("F42_SHOTS", "/tmp/s42a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const vis=e=>{try{return e&&e.checkVisibility({checkVisibilityCSS:true})}catch(_){return false}};
 const box=e=>{if(!vis(e))return null;const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),bg:s.backgroundColor,color:s.color,
   pad:s.padding,radius:s.borderRadius,border:s.borderTopWidth+'/'+s.borderLeftWidth+' '+s.borderTopColor,
   shadow:s.boxShadow.slice(0,30),font:s.fontSize,lh:s.lineHeight,opacity:s.opacity,
   text:(e.innerText||e.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,70),
   cls:(e.className||'').toString().slice(0,44),id:e.id,title:e.title||'',
   scrollW:e.scrollWidth,clientW:e.clientWidth,scrollH:e.scrollHeight,clientH:e.clientHeight}};
 const all=s=>[...document.querySelectorAll(s)].filter(vis).map(box);
 const msgs=[...document.querySelectorAll('.msg')];
 const gaps=[];for(let i=1;i<msgs.length;i++){const a=msgs[i-1].getBoundingClientRect(),b=msgs[i].getBoundingClientRect();
  gaps.push(Math.round(b.top-a.bottom));}
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const code=[...document.querySelectorAll('.code-block')].at(-1);
 const h=asst?.querySelector('h2,h1,h3');
 const hBefore=h?getComputedStyle(h,'::before'):null;
 const link=asst?.querySelector('a[href^="http"]');
 const linkAfter=link?getComputedStyle(link,'::after'):null;
 return{vw:innerWidth,theme:document.documentElement.dataset.theme,
  overflow:document.documentElement.scrollWidth-innerWidth,gaps,
  composer:box(document.querySelector('#composer')),
  composerRow:box(document.querySelector('#composer .composer-row')),
  controls:all('#composer .composer-controls > *'),
  controlBtns:all('#composer .composer-controls button'),
  suggestions:all('.suggestion-card'),welcomeSub:box(document.querySelector('.welcome-sub')),
  keyhints:all('.welcome-keyhints .keyhint'),
  msgs:msgs.map(m=>box(m)),
  metas:all('.msg .msg-meta'),avatars:all('.msg .msg-avatar'),
  actions:all('.msg .msg-actions'),actionBtns:all('.msg.assistant:last-of-type .msg-actions > button'),
  userActions:all('.msg.user .msg-actions > button'),
  asstResp:box(asst?.querySelector('.assistant-response')),
  blockquote:box(asst?.querySelector('blockquote')),
  tableWrap:box(asst?.querySelector('.table-scroll')),
  thead:box(asst?.querySelector('thead th')),evenRow:box(asst?.querySelector('tbody tr:nth-child(even)')),
  inlineCode:box(asst?.querySelector('code:not(pre code)')),
  heading:box(h),headingBefore:hBefore?{content:hBefore.content,left:hBefore.left,opacity:hBefore.opacity}:null,
  link:box(link),linkAfter:linkAfter?{content:linkAfter.content,opacity:linkAfter.opacity}:null,
  linkDeco:link?getComputedStyle(link).textDecorationLine:null,
  code:box(code),codeControls:box(code?.querySelector('.code-block-controls')),
  codeBtns:code?[...code.querySelectorAll('.code-block-controls button')].filter(vis).map(box):[],
  codeLang:box(code?.querySelector('.code-lang,.code-block-header')),
  codePre:box(code?.querySelector('pre')),
  thinking:all('.msg-thinking details'),thinkingSummary:all('.msg-thinking summary'),
  thinkingBody:box(document.querySelector('.msg-thinking-body')),
  toolCall:box(document.querySelector('.tool-call')),
  toolSummary:box(document.querySelector('.tool-call summary')),
  toolArgs:box(document.querySelector('.tool-call-args')),
  toolArgsCode:box(document.querySelector('.tool-call-args code')),
  citation:box(document.querySelector('.citation-item')),
  clarify:box(document.querySelector('.clarification-card')),
  trunc:box(document.querySelector('.msg-truncated-notice')),
  chips:all('.chat-followup-chip'),followBox:box(document.querySelector('.chat-followups:not([hidden])')),
  active:(document.activeElement?.id||document.activeElement?.getAttribute?.('aria-label')||document.activeElement?.tagName)};
}"""

INJECT = r"""() => {
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const body=asst.querySelector('.msg-body');
 const resp=asst.querySelector('.assistant-response');
 const think=document.createElement('div');
 think.className='msg-reasoning msg-thinking';
 think.innerHTML=`<details open><summary class="msg-phase-status done"><span class="thinking-dot"></span><span class="thinking-label">Thought for 3s</span><span class="think-elapsed"></span><i class="fa-solid fa-chevron-down thinking-chevron"></i></summary><div class="msg-thinking-body"><ul class="msg-thinking-steps"><li>Asking the model</li><li>Reading your files</li></ul><div class="msg-reasoning-content">First I check the budget, then I compare the two plans carefully.</div></div></details>`;
 body.insertBefore(think, resp);
 const extra=document.createElement('div');
 extra.innerHTML=`
  <div class="msg-tool-calls"><details class="tool-call" open>
    <summary><i class="fa-solid fa-wrench"></i><span class="tool-call-name">Creating your calendar event</span><span class="tool-call-status complete">Done</span></summary>
    <div class="tool-call-args"><pre><code>{"title":"Dentist","when":"tomorrow 10am"}</code></pre></div>
    <div class="tool-call-result"><pre><code>Created event 42</code></pre></div>
  </details></div>
  <div class="msg-citations"><div class="citation-item" data-content="A long source excerpt that explains the finding in detail for the reader."><span class="citation-badge">1</span><span class="citation-title">A very long source title about household budgets and savings plans</span><a class="citation-link" href="https://example.com">Open</a></div></div>
  <div class="clarification-card"><p class="clarify-prompt">Which plan do you mean?</p><div class="clarify-options"><button class="clarify-btn">Monthly</button><button class="clarify-btn">Yearly</button></div></div>
  <div class="msg-truncated-notice" role="status"><span class="msg-stopped"><strong>Stopped at the length limit.</strong> This reply is incomplete and the code may not run. Continue reply carries on from here.</span><button type="button" class="continue-reply-btn">Continue reply</button></div>`;
 body.insertBefore(extra, body.querySelector('.msg-actions'));
}"""

RICH = ("Explain my budget plan in detail please\n\n"
        "## Costs\nRent and food come first. See [the guide](https://example.com/guide) "
        "and run `budget.py` daily.\n\n"
        "> Save first, spend later. This quote should sit quietly on the page.\n\n"
        "| Item | Monthly | Yearly |\n|---|---|---|\n| Rent | 12000 | 144000 |\n"
        "| Food | 6000 | 72000 |\n| Travel | 2000 | 24000 |\n\n"
        "## Risks\nJob loss and health costs are the main risks to plan for here.\n\n"
        "```python\n" + "print('hello budget')\n" * 20 + "```")

def dump(p, label):
    print(f"\n-- {label}"); print(json.dumps(p.evaluate(MEASURE)), flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix42a", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1440, 900), (1024, 768), (390, 844), (320, 640)]:
            touch = w <= 390
            c = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                    is_mobile=touch, service_workers="block",
                                    permissions=["clipboard-read", "clipboard-write"])
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix42a"); p.wait_for_timeout(1500)
            print(f"\n##### {w}x{h} errs={errs}")
            dump(p, f"empty {w}")
            p.screenshot(path=str(SHOTS / f"empty-{w}.png"))
            if w == 1440:
                inp = p.locator("#messageInput"); inp.click(); p.keyboard.type("hi")
                p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(2000)
                inp.click(); p.locator("#messageInput").fill(RICH)
                p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(2500)
                dump(p, "rich 1440")
                inp.click(); p.locator("#messageInput").fill(
                    "Show code:\n\n```python\n" + "print('hello budget')\n" * 20 + "```")
                p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(2500)
                dump(p, "code 1440"); p.screenshot(path=str(SHOTS / "code-1440.png"))
                inp.click(); p.locator("#messageInput").fill(
                    "Table:\n\n| Item | Monthly | Yearly |\n|---|---|---|\n"
                    "| Rent | 12000 | 144000 |\n| Food | 6000 | 72000 |")
                p.keyboard.press("Enter"); wait_done(p); p.wait_for_timeout(3000)
                dump(p, "table 1440")
            else:
                if not p.locator(".msg.user").count():
                    try:
                        p.evaluate("document.querySelector('.chat-item')?.click()")
                        p.wait_for_timeout(2500)
                    except Exception as e:
                        print("hist err", e)
                p.wait_for_timeout(1500)
            dump(p, f"chat {w}")
            p.screenshot(path=str(SHOTS / f"chat-{w}.png"))
            # synthetic-but-real-class surfaces: thinking/tool/citation/clarify/truncated
            if p.locator(".msg.assistant").count():
                p.evaluate(INJECT); p.wait_for_timeout(500)
                dump(p, f"injected {w}")
                p.screenshot(path=str(SHOTS / f"injected-{w}.png"))
            for theme in ["dark", "oled"]:
                p.evaluate(f"document.documentElement.dataset.theme='{theme}'")
                p.wait_for_timeout(350); dump(p, f"{theme} {w}")
            p.evaluate("document.documentElement.dataset.theme='light'")
            print("pageerrors", errs); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
