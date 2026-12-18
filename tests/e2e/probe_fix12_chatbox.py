"""FIX12-CHATBOX probe: fresh angles beyond fix11 (widths/states/messages)."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("CB_SHOTS", "/tmp/fix12cb")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&!el.hidden;};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
   right:Math.round(r.right),bottom:Math.round(r.bottom),font:s.fontSize,lh:s.lineHeight,
   radius:s.borderRadius,bg:s.backgroundColor,color:s.color,op:s.opacity,
   text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,60)};};
 const comp=q('#composer');
 const ctrls=qa('#composer .composer-controls > *').filter(vis).map(el=>({id:el.id||el.className.toString().slice(0,24),...box(el)}));
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  sidebar:box(q('.sidebar')), header:box(q('.chat-header'))||box(q('header')),
  tabbar:box(q('.tab-bar'))||box(q('.tabbar')),
  welcome:box(q('.welcome-screen')), h1:box(q('.welcome-screen h1')),
  sub:box(q('.welcome-sub')), sugg:qa('.suggestion-card').filter(vis).map(box),
  keyhints:box(q('.welcome-keyhints')),
  column:box(q('.chat-column')), scroll:box(q('.chat-scroll')),
  composer:box(comp), ta:box(q('#messageInput')),
  taPh:q('#messageInput')?.placeholder, ctrls,
  rows:[...new Set(ctrls.map(c=>c.y))],
  meta:box(q('#composer .composer-meta')), send:{...box(q('#sendBtn')),dis:q('#sendBtn')?.disabled,empty:q('#sendBtn')?.dataset.empty},
  stop:box(q('#stopBtn')), chips:qa('.file-chip').filter(vis).map(box),
  moreMenu:box(q('#composerMore')), modelMenu:box(q('#modelDropdown')),
  slash:box(q('.slash-menu'))||box(q('#slashMenu')),
  msgs:qa('.msg').filter(vis).slice(-4).map(el=>({cls:el.className,...box(el),
    content:box(el.querySelector('.msg-content')),meta:box(el.querySelector('.msg-meta')),
    actions:box(el.querySelector('.msg-actions')),avatar:box(el.querySelector('.msg-avatar'))})),
  scrollBtn:box(q('.scroll-bottom-btn')),
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30),
  cls:Math.round((window.__cls||0)*1000)/1000};
}"""

RICH = r"""() => {
 const wrap=document.querySelector('.messages'); if(!wrap) return 'no-messages';
 const mk=(cls,html)=>{const d=document.createElement('div');d.className=cls;
  d.innerHTML=html;wrap.appendChild(d);return d;};
 mk('msg user','<div class="msg-body"><div class="msg-content">Please plan a two day trip and keep the budget under ten thousand rupees, with trains.</div></div><div class="msg-avatar"><i class="fa-solid fa-user"></i></div>');
 mk('msg assistant','<div class="msg-body"><div class="msg-meta"><span class="msg-author">Sangam</span><span class="msg-time">10:42</span></div><div class="msg-content assistant-response"><h2>Plan</h2><p>Here is a calm plan with <strong>trains first</strong> and a short list. Read <a href="#">the guide</a> and run <code>plan --fast</code>.</p><ul><li>Day one: arrive, settle, evening walk</li><li>Day two: museum, market, return</li></ul><blockquote><p>Travel light.</p></blockquote><pre><code>total = train + stay + food\nprint(total)</code></pre><div class="table-scroll"><table><thead><tr><th>Item</th><th>Cost</th><th>Notes</th></tr></thead><tbody><tr><td>Train</td><td>2400</td><td>Return, sleeper</td></tr><tr><td>Stay</td><td>3000</td><td>Two nights</td></tr></tbody></table></div><p>That leaves room for food and local travel without rushing.</p></div><div class="msg-actions"><button class="msg-action-btn">Copy</button></div></div>');
 document.querySelector('.welcome-screen')?.classList.add('hidden');
 const sc=document.querySelector('.chat-scroll'); if(sc) sc.scrollTop=sc.scrollHeight;
 return wrap.children.length;
}"""

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix12cb", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c
        # widths incl narrow desktop / tablet / short window
        for w,h in [(1920,1080),(1440,900),(1280,900),(1024,768),(900,700),(768,1024),(700,800),(640,800),(560,800),(480,800),(1280,520),(1024,480)]:
            c=ctx(w,h); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            base.login_ui(p,furl,"fix12cb"); p.wait_for_timeout(900)
            m=p.evaluate(MEASURE)
            print(f"\n=== {w}x{h} errs={errs[:2]} overflow={m['overflow']} cls={m['cls']}")
            print(" sidebar",m['sidebar'],"header",m['header'],"tabbar",m['tabbar'])
            print(" welcome",m['welcome'],"h1",m['h1'],"sub",m['sub'],"sugg",[(s['w'],s['h'],s['y']) for s in m['sugg']],"hints",m['keyhints'])
            print(" composer",m['composer'],"ta",m['ta'],"ph",repr(m['taPh']))
            print(" rows",m['rows'],"ctrls",[(x['id'],x['x'],x['y'],x['w'],x['h']) for x in m['ctrls']])
            print(" meta",m['meta'],"send",m['send'])
            p.screenshot(path=str(SHOTS/f"cb12-{w}x{h}-empty.png")); c.close()
        # main desktop journey
        c=ctx(1280,900); p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:120]))
        base.login_ui(p,furl,"fix12cb"); p.wait_for_timeout(1000)
        # tab order from textarea
        p.locator("#messageInput").click(); order=[]
        for _ in range(12):
            p.keyboard.press("Tab"); p.wait_for_timeout(120)
            order.append(p.evaluate("()=>document.activeElement?.id||document.activeElement?.getAttribute('aria-label')||document.activeElement?.className?.toString().slice(0,28)"))
        print("\nTAB from textarea:",order)
        p.locator("#messageInput").click()
        p.keyboard.type("/"); p.wait_for_timeout(600)
        m=p.evaluate(MEASURE); print("SLASH",m['slash'],"composer",m['composer'])
        p.screenshot(path=str(SHOTS/"cb12-slash.png"))
        p.keyboard.press("Escape"); p.locator("#messageInput").fill("")
        # attachment chip (long name) via file input if present
        fi=p.locator("input[type=file]").first
        print("file inputs",p.locator("input[type=file]").count())
        try:
            fi.set_input_files({"name":"a-very-long-document-name-for-the-college-project-final-version-2.pdf","mimeType":"application/pdf","buffer":b"%PDF-1.4 test"})
            p.wait_for_timeout(800); m=p.evaluate(MEASURE)
            print("CHIP composer",m['composer'],"chips",m['chips'])
            p.screenshot(path=str(SHOTS/"cb12-chip.png"))
        except Exception as e: print("chip err",e)
        # send real message (mock provider); chip removed first so an
        # in-flight upload cannot hold the send
        p.evaluate("()=>document.querySelector('.file-chip-remove')?.click()")
        p.wait_for_timeout(500)
        p.locator("#messageInput").click(); p.keyboard.type("Hello Sangam, plan my day in three steps")
        p.wait_for_timeout(300); p.keyboard.press("Enter")
        p.wait_for_timeout(4500); m=p.evaluate(MEASURE)
        print("AFTER SEND errs",errs[:3],"msgs",json.dumps(m['msgs'],indent=1))
        print(" composer",m['composer'],"send",m['send'],"stop",m['stop'],"ta",m['ta'])
        p.screenshot(path=str(SHOTS/"cb12-sent.png"))
        # rich message CSS
        print("rich inject",p.evaluate(RICH)); p.wait_for_timeout(500)
        m=p.evaluate(MEASURE); print("RICH msgs",json.dumps(m['msgs'],indent=1))
        print("rich detail",p.evaluate(r"""()=>{const a=[...document.querySelectorAll('.assistant-response')].pop();
          const g=s=>{const e=a?.querySelector(s);if(!e)return null;const r=e.getBoundingClientRect(),c=getComputedStyle(e);
           return {w:Math.round(r.width),h:Math.round(r.height),font:c.fontSize,lh:c.lineHeight,margin:c.margin,pad:c.padding,bg:c.backgroundColor,radius:c.borderRadius};};
          return {h2:g('h2'),p:g('p'),ul:g('ul'),li:g('li'),quote:g('blockquote'),pre:g('pre'),table:g('table'),th:g('th'),td:g('td'),code:g('code'),a:g('a')};}"""))
        p.screenshot(path=str(SHOTS/"cb12-rich.png"))
        # scroll up -> scroll-bottom btn vs composer (filler first so
        # the distance-from-bottom threshold is honestly crossed)
        p.evaluate(r"""()=>{const w=document.querySelector('.messages');
          for(let i=0;i<6;i++){const d=document.createElement('div');
            d.className='msg assistant';
            d.innerHTML='<div class="msg-body"><div class="msg-content assistant-response"><p>Filler reply '+i+' with enough text to take vertical room in the conversation column for scrolling.</p></div></div>';
            w.appendChild(d);}
          const s=document.querySelector('.chat-scroll');
          s.scrollTop=s.scrollHeight;} """)
        p.wait_for_timeout(400)
        p.evaluate("()=>{const s=document.querySelector('.chat-scroll');s.scrollTop=0;s.dispatchEvent(new Event('scroll'));}")
        p.wait_for_timeout(700); m=p.evaluate(MEASURE)
        print("SCROLLED UP scrollBtn",m['scrollBtn'],"composer",m['composer'],"scroll",m['scroll'])
        p.screenshot(path=str(SHOTS/"cb12-scrollup.png"))
        # long paste cap + long word
        p.locator("#messageInput").fill("word "*400); p.wait_for_timeout(400)
        m=p.evaluate(MEASURE); print("LONG composer",m['composer'],"ta",m['ta'],"rows",m['rows'])
        p.screenshot(path=str(SHOTS/"cb12-long.png"))
        p.locator("#messageInput").fill("x"*300); p.wait_for_timeout(400)
        m=p.evaluate(MEASURE); print("LONGWORD composer",m['composer'],"ta",m['ta'],"overflow",m['overflow'])
        p.screenshot(path=str(SHOTS/"cb12-longword.png"))
        c.close()
        # dark + oled sent state, phone protect check
        for theme,w,h,touch in [("dark",1280,900,False),("oled",1280,900,False),("light",390,844,True)]:
            c=ctx(w,h,touch); p=c.new_page()
            base.login_ui(p,furl,"fix12cb"); p.wait_for_timeout(800)
            if theme!="light":
                p.evaluate(f"()=>{{document.documentElement.dataset.theme='{theme}';document.body.dataset.theme='{theme}';}}")
                p.wait_for_timeout(400)
            p.evaluate(RICH); p.wait_for_timeout(500)
            m=p.evaluate(MEASURE); print(f"\n{theme} {w} composer",m['composer'],"msgs",[(x['cls'],x['w'],x['h']) for x in m['msgs']],"overflow",m['overflow'])
            p.screenshot(path=str(SHOTS/f"cb12-{theme}-{w}-rich.png")); c.close()
        browser.close()

if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
