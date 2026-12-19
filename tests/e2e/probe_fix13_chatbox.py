"""FIX13-CHATBOX probe: states fix11/12 did not measure.

Open menus (model/More/nested mode/tools/tune/sources/tab-add),
sidebar open/closed + history, compare bar, thinking/code/table/
long-url/hr/image rendering, message-action rest state, follow-ups,
banners (temporary/queue/offline/voice), column-vs-composer
alignment, long model name, multiline scrollbar, send states.
Real backend + Chromium, internal shots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_chatbox.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("CB_SHOTS", "/tmp/fix13cb")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&!el.hidden;};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,lh:s.lineHeight,
   radius:s.borderRadius,bg:s.backgroundColor,color:s.color,op:s.opacity,pad:s.padding,
   text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,70)};};
 const ctrls=qa('#composer .composer-controls > *').filter(vis).map(el=>({id:el.id||el.className.toString().slice(0,24),...box(el)}));
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  sidebar:box(q('.sidebar')),sidebarToggle:box(q('#sidebarToggle')),
  histItems:qa('.chat-history-item,.history-item,.sidebar-chat-item').filter(vis).slice(0,4).map(box),
  tabstrip:box(q('.tab-strip')),tabs:qa('.tab-strip .tab').filter(vis).map(box),
  tabAdd:box(q('#tabAdd')),compareBar:box(q('#chatCompareBar')),
  compareBtns:qa('#chatCompareBar button').filter(vis).map(box),
  column:box(q('.chat-column')),messages:box(q('.messages')),
  composerWrap:box(q('.composer-wrap')),composer:box(q('#composer')),
  ta:box(q('#messageInput')),ctrls,
  modelBtn:box(q('#modelSelectorBtn')),modelMenu:box(q('#modelDropdown')),
  modelRows:qa('#modelList > *').filter(vis).slice(0,6).map(box),
  moreBtn:box(q('#composerMoreBtn')),moreMenu:box(q('#composerMore')),
  moreItems:qa('#composerMore > *, #composerMore .pill-control').filter(vis).slice(0,14).map(box),
  popovers:qa('.composer-popover').filter(vis).map(box),
  popItems:qa('.composer-popover > *').filter(vis).slice(0,10).map(box),
  sources:box(q('#notebookSourcePicker')),slash:box(q('.slash-menu')),
  followups:box(q('[data-chat-field="chatFollowups"]')),
  followChips:qa('.chat-followup-chip').filter(vis).map(box),
  tempBanner:box(q('[data-chat-field="chatTemporaryBanner"]')),
  queue:box(q('[data-chat-field="chatQueue"]')),offline:box(q('#offlineBoundaryLine')),
  voiceCap:box(q('#voiceCaption')),
  send:{...box(q('#sendBtn')),dis:q('#sendBtn')?.disabled,empty:q('#sendBtn')?.dataset.empty},
  msgs:qa('.msg').filter(vis).slice(-6).map(el=>({cls:el.className,...box(el),
    content:box(el.querySelector('.msg-content')),meta:box(el.querySelector('.msg-meta')),
    actions:box(el.querySelector('.msg-actions')),
    actionBtns:qa('.msg-action-btn').filter(vis).slice(0,8).map(box),
    thinking:box(el.querySelector('.msg-thinking')),
    avatar:box(el.querySelector('.msg-avatar'))})),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30),
  cls:Math.round((window.__cls||0)*1000)/1000};
}"""

RICH2 = r"""() => {
 const wrap=document.querySelector('.messages'); if(!wrap) return 'no';
 document.querySelector('.welcome-screen')?.classList.add('hidden');
 const mk=(cls,html)=>{const d=document.createElement('div');d.className=cls;d.innerHTML=html;wrap.appendChild(d);return d;};
 mk('msg user','<div class="msg-avatar" aria-hidden="true"><i class="fa-solid fa-user"></i></div><div class="msg-body"><div class="msg-meta"><span class="msg-author">You</span><span class="msg-time">10:41</span></div><div class="msg-content">ok</div><div class="msg-actions always-visible"><button class="msg-action-btn">Edit</button><button class="msg-action-btn">Copy</button></div></div>');
 mk('msg assistant','<div class="msg-body"><div class="msg-meta"><span class="msg-author">Sangam</span><span class="msg-time">10:42</span><span class="msg-response-time">2.1s</span></div>'
  +'<section class="msg-reasoning msg-thinking"><details><summary class="msg-phase-status"><span class="thinking-label">Thought for 3s</span><i class="fa-solid fa-chevron-down thinking-chevron"></i></summary></details></section>'
  +'<article class="msg-content assistant-response"><p>Short answer first. Then detail with a very long link <a href="#">https://example.com/some/really/long/path/that/keeps/going/without/any/breaks/at/all/segment</a> and more text after it to wrap.</p>'
  +'<hr><h3>Steps</h3><ol><li>First step with nested detail<ul><li>sub point one</li><li>sub point two is longer and wraps onto a second line for rhythm</li></ul></li><li>Second step</li></ol>'
  +'<div class="code-block"><div class="code-block-header"><span class="code-lang">python</span><div class="code-block-controls"><button class="copy-code-btn">Copy</button></div></div><pre><code>def plan(days, budget):\n    return [d for d in days if d.cost &lt;= budget]  # a long line that should scroll sideways inside the block, not push the page wide at all</code></pre></div>'
  +'<div class="table-scroll"><table><thead><tr><th>City</th><th>Train</th><th>Stay</th><th>Food</th><th>Local travel</th><th>Total</th></tr></thead><tbody><tr><td>Jaipur</td><td>2400</td><td>3000</td><td>1800</td><td>600</td><td>7800</td></tr><tr><td>Udaipur</td><td>3200</td><td>3600</td><td>2000</td><td>700</td><td>9500</td></tr></tbody></table></div>'
  +'<p>Done.</p></article>'
  +'<div class="msg-actions always-visible" role="group" aria-label="Message actions"><button class="msg-action-btn">Copy</button><button class="msg-action-btn">Regenerate</button></div></div>');
 const sc=document.querySelector('.chat-scroll'); if(sc) sc.scrollTop=0;
 return wrap.children.length;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix13cb", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c
        c=ctx(1280,900); p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:120]))
        base.login_ui(p,furl,"fix13cb"); p.wait_for_timeout(1100)
        m=p.evaluate(MEASURE)
        print("EMPTY errs",errs[:2],"overflow",m['overflow'],"cls",m['cls'])
        print(" sidebar",m['sidebar'],"toggle",m['sidebarToggle'],"hist",m['histItems'])
        print(" tabstrip",m['tabstrip'],"tabs",m['tabs'],"add",m['tabAdd'],"compare",m['compareBar'])
        print(" column",m['column'],"composer",m['composer'],"wrap",m['composerWrap'])
        print(" ctrls",[(x['id'],x['x'],x['y'],x['w'],x['h'],x['text'][:24]) for x in m['ctrls']])
        print(" send",m['send'])
        p.screenshot(path=str(SHOTS/"cb13-empty.png"))
        # model menu open
        p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(700)
        m=p.evaluate(MEASURE); print("\nMODEL MENU",m['modelMenu'],"btn",m['modelBtn'],"rows",m['modelRows'],"active",m['active'])
        p.screenshot(path=str(SHOTS/"cb13-model.png"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print(" after esc modelMenu",p.evaluate(MEASURE)['modelMenu'],"active",p.evaluate(MEASURE)['active'])
        # More menu + nested popovers
        p.locator("#composerMoreBtn").click(); p.wait_for_timeout(600)
        m=p.evaluate(MEASURE); print("\nMORE MENU",m['moreMenu'],"items",[(x['text'][:28],x['x'],x['y'],x['w'],x['h']) for x in m['moreItems']])
        p.screenshot(path=str(SHOTS/"cb13-more.png"))
        for bid in ["#modeBtn","#toolsBtn","#tuneBtn"]:
            try:
                p.locator(bid).click(); p.wait_for_timeout(500)
                m=p.evaluate(MEASURE); print(f" {bid} popovers",m['popovers'],"items",[(x['text'][:30],x['w'],x['h']) for x in m['popItems']],"overflow",m['overflow'])
                p.screenshot(path=str(SHOTS/f"cb13-more{bid[1:]}.png"))
            except Exception as e: print(bid,"err",str(e)[:120])
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        m=p.evaluate(MEASURE); print(" after esc more",m['moreMenu'],"popovers",m['popovers'],"active",m['active'])
        # sources picker (close More first: one menu at a time)
        try:
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(300)
            p.locator("#sourcesBtn").click(); p.wait_for_selector("#notebookSourcePicker:not([hidden])",timeout=10000); p.wait_for_timeout(400)
            m=p.evaluate(MEASURE); print("\nSOURCES",m['sources'],"composer",m['composer'])
            p.screenshot(path=str(SHOTS/"cb13-sources.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            m=p.evaluate(MEASURE); print("SOURCES after Escape",m['sources'],"composer",m['composer'],"active",m['active'])
            p.evaluate("()=>document.querySelector('#nbPickerDone')?.click()"); p.wait_for_timeout(300)
        except Exception as e: print("sources err",str(e)[:120])
        # tab add menu
        try:
            p.locator("#tabAdd").click(); p.wait_for_timeout(600)
            m=p.evaluate(MEASURE); print("\nTABADD tabs",m['tabs'],"overflow",m['overflow'],"active",m['active'])
            print(" menus visible",p.evaluate(r"""()=>[...document.querySelectorAll('[class*=menu],[class*=popover],[class*=dropdown]')].filter(e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(e).display!=='none'}).map(e=>{const r=e.getBoundingClientRect();return [e.id||e.className.toString().slice(0,40),Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height),(e.innerText||'').trim().replace(/\s+/g,' ').slice(0,60)]})"""))
            p.screenshot(path=str(SHOTS/"cb13-tabadd.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
        except Exception as e: print("tabadd err",str(e)[:120])
        # sidebar close/open
        try:
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
            m=p.evaluate(MEASURE); print("\nSIDEBAR CLOSED",m['sidebar'],"toggle",m['sidebarToggle'],"column",m['column'],"composer",m['composer'],"tabstrip",m['tabstrip'])
            p.screenshot(path=str(SHOTS/"cb13-sidebar-closed.png"))
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
            m=p.evaluate(MEASURE); print("SIDEBAR OPEN",m['sidebar'],"column",m['column'],"composer",m['composer'])
        except Exception as e: print("sidebar err",str(e)[:120])
        # rich2 rendering + alignment + action rest state
        print("\nrich2",p.evaluate(RICH2)); p.wait_for_timeout(600)
        m=p.evaluate(MEASURE); print("RICH2 column",m['column'],"messages",m['messages'],"composer",m['composer'],"overflow",m['overflow'])
        print(" msgs",json.dumps(m['msgs'],indent=1))
        print(" rich detail",p.evaluate(r"""()=>{const a=[...document.querySelectorAll('.assistant-response')].pop();
          const g=s=>{const e=a?.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect(),c=getComputedStyle(e);
           return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),font:c.fontSize,lh:c.lineHeight,margin:c.margin,pad:c.padding,bg:c.backgroundColor,radius:c.borderRadius,overflowX:c.overflowX};};
          const th=document.querySelector('.msg-thinking');const tr=th?.getBoundingClientRect();
          return {p:g('p'),hr:g('hr'),h3:g('h3'),ol:g('ol'),codeBlock:g('.code-block'),codeHead:g('.code-block-header'),pre:g('pre'),table:g('table'),tableScroll:g('.table-scroll'),
           thinking:tr?{x:Math.round(tr.x),y:Math.round(tr.y),w:Math.round(tr.width),h:Math.round(tr.height)}:null};}"""))
        p.screenshot(path=str(SHOTS/"cb13-rich2.png"))
        # follow-ups + banners injected with real classes (state geometry)
        p.evaluate(r"""()=>{
          const fu=document.querySelector('[data-chat-field="chatFollowups"]');
          if(fu){fu.hidden=false;fu.innerHTML='<button class="chat-followup-chip">Make it cheaper</button><button class="chat-followup-chip">Add a third day in Jaipur with food places</button><button class="chat-followup-chip">Book the train</button>';}
          const tb=document.querySelector('[data-chat-field="chatTemporaryBanner"]'); if(tb) tb.hidden=false;
        }""")
        p.wait_for_timeout(400); m=p.evaluate(MEASURE)
        print("\nFOLLOWUPS",m['followups'],m['followChips'],"temp",m['tempBanner'],"composer",m['composer'])
        p.screenshot(path=str(SHOTS/"cb13-followups.png"))
        p.evaluate(r"""()=>{const fu=document.querySelector('[data-chat-field="chatFollowups"]');if(fu){fu.hidden=true;fu.innerHTML='';}
          const tb=document.querySelector('[data-chat-field="chatTemporaryBanner"]');if(tb)tb.hidden=true;}""")
        # long model name (state: provider with long name)
        p.evaluate(r"""()=>{const n=document.querySelector('#modelSelectorBtn .model-name');if(n)n.textContent='llama-3.3-70b-versatile-instruct-long-name';
          const pr=document.querySelector('#modelSelectorBtn .model-provider');if(pr)pr.textContent='Some Provider';}""")
        p.wait_for_timeout(300); m=p.evaluate(MEASURE)
        print("\nLONG MODEL btn",m['modelBtn'],"ctrls",[(x['id'],x['x'],x['w']) for x in m['ctrls']],"composer",m['composer'],"overflow",m['overflow'])
        p.screenshot(path=str(SHOTS/"cb13-longmodel.png"))
        # multiline cap + scrollbar + send enabled
        p.locator("#messageInput").fill("\n".join(f"Line {i} of a long draft message" for i in range(20)))
        p.wait_for_timeout(400); m=p.evaluate(MEASURE)
        print("\nMULTILINE composer",m['composer'],"ta",m['ta'],"send",m['send'])
        print(" ta scroll",p.evaluate("()=>{const t=document.querySelector('#messageInput');return {sh:t.scrollHeight,ch:t.clientHeight,sw:t.scrollWidth,cw:t.clientWidth}}"))
        p.screenshot(path=str(SHOTS/"cb13-multiline.png"))
        p.locator("#messageInput").fill(""); p.wait_for_timeout(300)
        # compare bar forced visible (state geometry)
        p.evaluate("()=>{document.querySelector('#chatCompareBar').hidden=false}")
        p.wait_for_timeout(300); m=p.evaluate(MEASURE)
        print("\nCOMPARE",m['compareBar'],m['compareBtns'])
        p.screenshot(path=str(SHOTS/"cb13-compare.png"))
        c.close()
        # short window menus (model/More must fit / scroll, not clip)
        for w,h in [(1280,520),(1024,480),(800,600)]:
            c=ctx(w,h); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            base.login_ui(p,furl,"fix13cb"); p.wait_for_timeout(900)
            p.locator("#modelSelectorBtn").click(); p.wait_for_timeout(500)
            m=p.evaluate(MEASURE); print(f"\n{w}x{h} MODEL",m['modelMenu'],"composer",m['composer'],"overflow",m['overflow'],"errs",errs[:1])
            p.screenshot(path=str(SHOTS/f"cb13-model-{w}x{h}.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(250)
            p.locator("#composerMoreBtn").click(); p.wait_for_timeout(500)
            m=p.evaluate(MEASURE); print(f"{w}x{h} MORE",m['moreMenu'],"composer",m['composer'])
            p.screenshot(path=str(SHOTS/f"cb13-more-{w}x{h}.png"))
            c.close()
        # phone protect
        c=ctx(390,844,True); p=c.new_page()
        base.login_ui(p,furl,"fix13cb"); p.wait_for_timeout(900)
        p.evaluate(RICH2); p.wait_for_timeout(500)
        m=p.evaluate(MEASURE); print("\nPHONE 390 composer",m['composer'],"column",m['column'],"overflow",m['overflow'],"msgs",[(x['cls'],x['w'],x['h']) for x in m['msgs']])
        p.screenshot(path=str(SHOTS/"cb13-phone-rich2.png")); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
