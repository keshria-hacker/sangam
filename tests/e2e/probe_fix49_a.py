"""FIX49-A probe: fresh chat/output/composer/customization states.
Run: TMPDIR=/dev/shm/s49a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix49_a.py
Angles: long unbreakable URL/word/inline-code, wide table, code header,
attachment chips (many/long), follow-up chips long, msg actions,
landscape phone, short desktop, design preset gallery + accent row,
composer with chips+draft, scroll-bottom overlap, empty starters.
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
SHOTS = Path(os.environ.get("F49_SHOTS", "/tmp/s49a")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const r=e=>{if(!e)return null;const b=e.getBoundingClientRect(),s=getComputedStyle(e);
  return{x:Math.round(b.x),y:Math.round(b.y),w:Math.round(b.width),h:Math.round(b.height),
   right:Math.round(b.right),bottom:Math.round(b.bottom),bg:s.backgroundColor,
   font:s.fontSize,op:s.opacity,overflowX:s.overflowX,
   t:(e.innerText||e.getAttribute('aria-label')||e.value||'').trim().replace(/\s+/g,' ').slice(0,70)}};
 const vis=e=>{try{const b=e.getBoundingClientRect();
   return e.checkVisibility({checkOpacity:false})&&b.width>0&&b.height>0;}catch(_){return false;}};
 const all=(sel,n=20)=>[...document.querySelectorAll(sel)].filter(vis).slice(0,n).map(r);
 const wide=[...document.querySelectorAll('.msg *,#composer *,[data-design-groups] *,.studio-accent *')]
   .filter(vis).filter(e=>{const b=e.getBoundingClientRect();
     return b.right>innerWidth+1||b.left<-1;}).slice(0,12)
   .map(e=>({cls:(e.className||'').toString().slice(0,50),...r(e)}));
 return {vw:innerWidth,vh:innerHeight,
  overflow:document.documentElement.scrollWidth-innerWidth,
  coarse:matchMedia('(pointer:coarse)').matches, wide,
  composer:r(document.querySelector('#composer')),
  input:r(document.querySelector('#messageInput')),
  controls:all('#composer .composer-controls button',12),
  msgs:all('.msg',8), userBubbles:all('.msg.user .msg-content',4),
  actions:all('.msg-actions',6), actionBtns:all('.msg.assistant .msg-actions button',10),
  userActionBtns:all('.msg.user .msg-actions button',10),
  chips:all('.chat-followup-chip',8), followBox:r(document.querySelector('.chat-followups:not([hidden])')),
  fileChips:all('.file-chip',8), fileChipsBox:r(document.querySelector('.file-chips')),
  codeHeads:all('.code-block-controls',4), codeBtns:all('.code-block-controls button',10),
  codeLang:all('.code-lang',4),
  codePres:[...document.querySelectorAll('.code-block pre')].map(p=>({...r(p),
    scrollW:p.scrollWidth,clientW:p.clientWidth})),
  tables:[...document.querySelectorAll('.assistant-response table')].map(t=>({...r(t),
    parentScrollW:t.parentElement.scrollWidth,parentClientW:t.parentElement.clientWidth})),
  links:all('.assistant-response a',6), inlineCode:all('.assistant-response code:not(pre code)',6),
  headings:all('.assistant-response h1,.assistant-response h2,.assistant-response h3',6),
  starters:all('.suggestion-card',8), welcome:r(document.querySelector('.welcome,.empty-state')),
  scrollBtn:r(document.querySelector('#scrollBottomBtn:not(.hidden)')),
  designGroups:all('.design-group',8), segments:all('.sg-segment',24),
  presetCards:all('[data-preset-gallery] button,[data-preset-gallery] .preset-card,.preset-card',10),
  accentRow:r(document.querySelector('.studio-accent-row')),
  accentKids:all('.studio-accent-row > *',10),
  studioRows:all('.studio-row',12),
  preview:r(document.querySelector('.studio-preview')),
  smallTargets:[...document.querySelectorAll('#composer button,.msg-actions button,.chat-followup-chip,.sg-segment,.file-chip-remove,.code-block-controls button')]
    .filter(vis).filter(e=>{const b=e.getBoundingClientRect();return b.height<44||b.width<24;})
    .slice(0,16).map(r),
 };
}"""

INJECT = r"""() => {
 const asst=[...document.querySelectorAll('.msg.assistant')].at(-1);
 const resp=asst.querySelector('.assistant-response');
 const long='https://example.com/'+'verylongpathsegment'.repeat(6)+'?q='+'x'.repeat(60);
 resp.innerHTML=`
  <h2>A very long heading about planning the whole school year budget carefully</h2>
  <p>See <a href="${long}">${long}</a> and run
   <code>python manage.py runserver_with_a_very_long_command_name_here --settings=production</code>
   then check ${'supercalifragilisticexpialidocious'.repeat(3)} done.</p>
  <div class="table-scroll"><div class="table-controls"></div><table>
   <thead><tr><th>Item name</th><th>Monthly cost</th><th>Yearly cost</th><th>Notes for the family</th><th>Owner</th></tr></thead>
   <tbody><tr><td>Rent and maintenance</td><td>12000</td><td>144000</td><td>Pay before the fifth of every month</td><td>Abhishek</td></tr>
   <tr><td>Food</td><td>6000</td><td>72000</td><td>Weekly market</td><td>Family</td></tr></tbody></table></div>
  <div class="code-block"><div class="code-block-controls">
   <span class="code-lang">python</span>
   <button type="button" class="copy-code-btn" aria-label="Copy code"><i class="fa-solid fa-copy"></i></button>
   <button type="button" class="copy-code-btn run-code-btn">Run</button>
   <span class="code-more-wrap"><button type="button" class="copy-code-btn code-more-btn" aria-label="More code actions"><i class="fa-solid fa-ellipsis"></i></button></span>
  </div><pre><code>${"print('a long line of code that keeps going and going here')  # comment\n".repeat(6)}</code></pre></div>
  <ul><li>First point with a nested list<ul><li>Nested point one</li><li>Nested point two with more words to wrap around the line</li></ul></li><li>Second point</li></ul>`;
 const fb=document.querySelector('.chat-followups');
 if(fb){fb.hidden=false;fb.innerHTML='<span class="chat-followups-label">Next</span>'+
   ['Explain this in simple words','Make a table of all the costs for the whole year please',
    'Give me a step by step plan','Quiz me'].map(t=>
    `<button type="button" class="chat-followup-chip">${t}</button>`).join('');}
 const fc=document.querySelector('.file-chips');
 if(fc){fc.innerHTML=[['a-very-long-file-name-for-the-college-project-report-final-v2.pdf','2.4 MB'],
   ['photo.png','840 KB'],['notes-from-the-meeting-about-the-budget-plan.docx','120 KB']]
   .map(([n,s])=>`<span class="file-chip"><span class="file-chip-icon"><i class="fa-solid fa-file"></i></span>
    <span class="file-chip-info"><button type="button" class="file-chip-name file-chip-preview">${n}</button>
    <span class="file-chip-size">${s}</span></span>
    <button type="button" class="file-chip-remove" aria-label="Remove ${n}"><i class="fa-solid fa-xmark"></i></button></span>`).join('');}
}"""

def show(label, data):
    print(f"\n-- {label}"); print(json.dumps(data), flush=True)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "fix49a", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1440, 900), (844, 390), (390, 844), (320, 640), (1024, 600)]:
            touch = w <= 844
            c = browser.new_context(viewport={"width": w, "height": h},
                has_touch=touch, is_mobile=w <= 390, service_workers="block",
                permissions=["clipboard-read", "clipboard-write"])
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            f26.login(p, furl, user="fix49a"); p.wait_for_timeout(1500)
            show(f"empty {w}x{h}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"empty-{w}x{h}.png"))
            if w == 1440:
                inp = p.locator("#messageInput"); inp.click()
                inp.fill("Please explain my budget plan in detail with a table and code")
                p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(2500)
                # long unbreakable user message
                inp.click()
                inp.fill("Check this link https://example.com/" + "verylongpathsegment"*6 + " please")
                p.locator("#sendBtn").click(); wait_done(p); p.wait_for_timeout(2500)
            else:
                p.evaluate("document.querySelector('.chat-item')?.click()")
                p.wait_for_timeout(3000)
            if p.locator(".msg.assistant").count():
                p.evaluate(INJECT); p.wait_for_timeout(600)
            show(f"injected {w}x{h}", p.evaluate(MEASURE))
            p.screenshot(path=str(SHOTS / f"injected-{w}x{h}.png"))
            # scroll up: scroll-bottom button vs composer
            try:
                p.evaluate("document.querySelector('.messages')?.scrollTo(0,0)")
                p.wait_for_timeout(700)
                show(f"scrolled-top {w}x{h}", p.evaluate(MEASURE))
            except Exception as e:
                print("scroll leg", repr(e)[:160], flush=True)
            # design panel
            try:
                if f29.open_tool(p, "settings.models"):
                    p.wait_for_timeout(800)
                    p.evaluate("""() => {
                      const els=[...document.querySelectorAll('[data-settings-cat],[data-cat]')];
                      const t=els.find(e=>/appearance/i.test(
                        (e.dataset.settingsCat||e.dataset.cat)+' '+(e.innerText||'')));
                      if(t)t.click();}""")
                    p.wait_for_timeout(1200)
                    show(f"design {w}x{h}", p.evaluate(MEASURE))
                    p.screenshot(path=str(SHOTS / f"design-{w}x{h}.png"))
                    p.evaluate("document.querySelector('.studio-accent')?.scrollIntoView()")
                    p.wait_for_timeout(600)
                    show(f"accent {w}x{h}", p.evaluate(MEASURE))
                    p.screenshot(path=str(SHOTS / f"accent-{w}x{h}.png"))
                    p.evaluate("document.querySelector('[data-preset-gallery]')?.scrollIntoView()")
                    p.wait_for_timeout(600)
                    show(f"presets {w}x{h}", p.evaluate(MEASURE))
                    p.screenshot(path=str(SHOTS / f"presets-{w}x{h}.png"))
            except Exception as e:
                print("design leg error", repr(e)[:300], flush=True)
            print("pageerrors", errs, flush=True); c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
