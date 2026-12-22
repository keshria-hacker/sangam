"""P51B127-I probe: measured cosmetic (retry of blocked 126-I).
Welcome/login/chat/settings/design at 1280x900+390x844, light+dark
+ custom accents (pale/black/white) on chat+design, real backend+
Chromium: overflow/clipped/emoji/tiny, worst text/button/icon
contrast, spacing/alignment (tab heights/tops, settings category
lefts/heights, label lefts, composer control centres, row gaps),
logo transparent, reply transparent. Shots /tmp/s127i/shots.
Run: TMPDIR=/tmp/s127i ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b127_i_cosmetic.py
"""
from __future__ import annotations
import gzip, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright
CHECKS=[]
def check(name,ok,detail=""):
    CHECKS.append((name,ok)); print(f"{'PASS' if ok else 'FAIL'} {name} {detail}",flush=True)
M = r"""()=>{const q=s=>document.querySelector(s),qa=s=>[...document.querySelectorAll(s)];
 const vis=e=>{try{const r=e.getBoundingClientRect();
   return e.checkVisibility({checkVisibilityCSS:true,checkOpacity:true})
     &&r.width>0&&r.height>0&&!e.closest('[inert]')}catch(_){return false}};
 const nm=e=>(e.getAttribute('aria-label')||e.innerText||e.placeholder||'')
   .trim().replace(/\s+/g,' ').slice(0,40);
 const parse=c=>{const m=String(c).match(/[\d.]+/g);if(!m)return null;
   let[r,g,b,a]=m.map(Number);if(a===undefined)a=1;
   if(String(c).startsWith('color(')){r*=255;g*=255;b*=255}
   return[r,g,b,a]};
 const lum=([r,g,b])=>{const f=v=>{v/=255;
   return v<=0.03928?v/12.92:Math.pow((v+0.055)/1.055,2.4)};
   return .2126*f(r)+.7152*f(g)+.0722*f(b)};
 const bgOf=e=>{let n=e;while(n){const c=parse(getComputedStyle(n).backgroundColor);
   if(c&&c[3]>0.9)return c;n=n.parentElement}return[255,255,255,1]};
 const opOf=e=>{let o=1,n=e;while(n&&n!==document.body){
   o*=parseFloat(getComputedStyle(n).opacity);n=n.parentElement}return o};
 const ratioC=(fg,bg,o)=>{const mix=fg.map((v,i)=>v*o+bg[i]*(1-o));
   const a=lum(mix),b=lum(bg);
   return Math.round(((Math.max(a,b)+.05)/(Math.min(a,b)+.05))*100)/100};
 const ratio=e=>ratioC(parse(getComputedStyle(e).color),bgOf(e),opOf(e));
 const worst=sel=>qa(sel).filter(vis)
   .filter(e=>(e.innerText||'').trim().length>2
     &&!e.closest('[aria-hidden="true"],.sr-only')&&!e.disabled
     &&opOf(e)>0.05)
   .map(e=>({t:nm(e),r:ratio(e),cls:(e.className||'').toString().slice(0,28)}))
   .sort((a,b)=>a.r-b.r).slice(0,3);
 const icons=qa('i[class*="fa-"]').filter(vis)
   .filter(e=>!e.closest('.sr-only,[disabled]')&&opOf(e)>0.5)
   .map(e=>({cls:(e.className||'').toString().slice(0,36),r:ratio(e)}))
   .sort((a,b)=>a.r-b.r);
 const clipped=qa('button,[role="tab"],label').filter(vis)
   .filter(e=>!e.closest('[aria-hidden="true"]'))
   .filter(e=>e.scrollWidth>e.clientWidth+3
     &&['hidden','clip'].includes(getComputedStyle(e).overflowX)
     &&(e.innerText||'').trim()).map(e=>nm(e));
 const emojiRe=/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/u;
 const emoji=qa('button,a,label,h1,h2,h3').filter(vis)
   .filter(e=>emojiRe.test(e.innerText||'')).map(e=>nm(e));
 const tiny=[];const seen=new Set();
 qa('body *').filter(vis).forEach(e=>{
   if(e.closest('svg,[aria-hidden="true"]'))return;
   if(![...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim().length>1))return;
   const fs=parseFloat(getComputedStyle(e).fontSize);
   if(fs<11){const k=fs+(e.className||'');if(!seen.has(k)){seen.add(k);tiny.push(nm(e))}}});
 const root=document.documentElement,rs=getComputedStyle(root);
 return{ov:document.documentElement.scrollWidth-innerWidth,
  theme:root.dataset.theme,accentVar:rs.getPropertyValue('--accent').trim(),
  clipped:[...new Set(clipped)],emoji:[...new Set(emoji)],tiny,
  worstText:worst('p,span,div,li,label,h1,h2,h3,td,th,a'),
  worstBtn:worst('button'),
  worstIcon:icons.slice(0,3),nIcons:icons.length,
  logos:qa('img.app-logo').filter(vis).map(e=>({src:e.getAttribute('src'),
    nat:e.naturalWidth,bg:getComputedStyle(e).backgroundColor,
    pbg:getComputedStyle(e.parentElement).backgroundColor,
    w:Math.round(e.getBoundingClientRect().width)})),
  replyBg:(()=>{const e=q('.assistant-response,.msg-assistant,.message-assistant');
    return e?getComputedStyle(e).backgroundColor:null})(),
  align:(()=>{const rects=sel=>qa(sel).filter(vis).map(e=>e.getBoundingClientRect());
   const spread=a=>a.length?Math.round((Math.max(...a)-Math.min(...a))*10)/10:null;
   const tabs=rects('[role="tab"]'),cats=rects('.sp-cat'),
     labels=rects('.sp-setting-label'),rows=rects('.sp-setting-row'),
     comp=rects('.composer-controls button,.composer-row > button');
   const centres=comp.map(r=>r.top+r.height/2).sort((a,b)=>a-b);
   const clusters=[];centres.forEach(c=>{const last=clusters[clusters.length-1];
     if(last&&c-last[last.length-1]<=10)last.push(c);else clusters.push([c])});
   const gaps=[];for(let i=1;i<rows.length;i++){
     const g=Math.round(rows[i].top-(rows[i-1].top+rows[i-1].height));
     if(g>=-2&&g<=80)gaps.push(g)}
   return{tabH:spread(tabs.map(r=>r.height)),tabTop:spread(tabs.map(r=>r.top)),
     nTabs:tabs.length,catLeft:spread(cats.map(r=>r.left)),
     catH:spread(cats.map(r=>r.height)),nCats:cats.length,
     labelLeft:spread(labels.map(r=>r.left)),nLabels:labels.length,
     labelIndents:labels.length?[...new Set(labels.map(r=>
       Math.round(r.left-Math.min(...labels.map(x=>x.left)))))]
       .sort((a,b)=>a-b):[],
     compSpread:clusters.length?Math.max(...clusters.map(c=>spread(c))):null,
     nComp:comp.length,rowGaps:[...new Set(gaps)].sort((a,b)=>a-b)}})()}}"""
def surface(w,tag,m):
    wt=m["worstText"][0] if m["worstText"] else {"r":99}
    wb=m["worstBtn"][0] if m["worstBtn"] else {"r":99}
    wi=m["worstIcon"][0] if m["worstIcon"] else {"r":99}
    logos_ok=(tag=="welcome" or bool(m["logos"])) and all(l["src"].endswith("assets/logo.png") and l["nat"]==256
        and l["bg"] in ("rgba(0, 0, 0, 0)","transparent") for l in m["logos"])
    a=m["align"]
    # Labels: clean indent levels only (0 or a clear >=16px nest,
    # never ragged few-px offsets); rows never overlap (gap>=0).
    align_ok=((a["tabH"] or 0)<=2 and (a["tabTop"] or 0)<=2
        and (a["catLeft"] or 0)<=2 and (a["compSpread"] or 0)<=6
        and all(i==0 or i>=16 for i in a["labelIndents"])
        and len(a["labelIndents"])<=3
        and all(g>=0 for g in a["rowGaps"]))
    ok=(m["ov"]==0 and not m["clipped"] and not m["emoji"] and not m["tiny"]
        and wt["r"]>=4.5 and wb["r"]>=4.5 and wi["r"]>=3.0 and logos_ok
        and align_ok)
    check(f"{w} {tag}: ov0 clip0 emoji0 tiny0 text/btn>=4.5 icon>=3 logo",
        ok,f"ov={m['ov']} clip={m['clipped'][:4]} emoji={m['emoji'][:2]} "
        f"tiny={m['tiny'][:3]} worstText={m['worstText']} worstBtn={m['worstBtn']} "
        f"worstIcon={m['worstIcon']} align={a} logos={m['logos']} replyBg={m['replyBg']}")
SET="""async([k,v])=>{const m=await import('/js/shared/settings_store.js');m.setSetting(k,v)}"""
def show(p,tool,wait=1500):
    p.evaluate("async(t)=>{const m=await import('/js/features/tabs/tabs.js');m.showTool(t)}",tool)
    p.wait_for_timeout(wait)
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"p127iprobe","password":"Probe-Test-Password-123"})
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        for w,h in [(1280,900),(390,844)]:
            mob=w<500
            ctx=browser.new_context(viewport={"width":w,"height":h},has_touch=mob,is_mobile=mob,service_workers="block")
            ctx.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p=ctx.new_page(); p.set_default_timeout(20000)
            p.on("pageerror",lambda e:errors.append(str(e)[:140]))
            p.goto(furl,wait_until="domcontentloaded"); p.wait_for_timeout(2800)
            surface(w,"welcome",p.evaluate(M)); p.screenshot(path=f"/tmp/s127i/shots/welcome-{w}.png")
            p.get_by_role("button",name="Begin").click(); p.wait_for_timeout(500)
            surface(w,"login",p.evaluate(M))
            p.locator("#authUsername").fill("p127iprobe")
            p.locator("#authPassword").fill("Probe-Test-Password-123")
            p.locator("#authSubmit").click(); p.wait_for_timeout(2800)
            for theme in ("light","dark"):
                p.evaluate(SET,["theme",theme]); p.wait_for_timeout(600)
                p.evaluate(" [...document.querySelectorAll('[role=tab],button')].find(e=>e.checkVisibility()&&e.innerText.trim()==='Chat')?.click()")
                p.wait_for_timeout(1200)
                # transparent reply: real element if present else fixture in real CSS
                p.evaluate("""()=>{if(!document.querySelector('.assistant-response')){
                  const d=document.createElement('div');d.className='assistant-response';
                  d.id='p127reply';d.textContent='Reply text on the ground.';
                  document.body.appendChild(d)}}""")
                p.evaluate("""()=>{const d=document.createElement('div');
                  d.className='assistant-response';d.id='p127reply';
                  d.innerHTML='<p>'+'supercalifragilisticexpialidocious'.repeat(3)+'</p>'
                   +'<pre><code>'+'x'.repeat(220)+'</code></pre>'
                   +'<table><tr>'+'<td>wide cell text</td>'.repeat(8)+'</tr></table>';
                  (document.querySelector('.chat-messages,.messages')||document.body).appendChild(d);
                  d.scrollIntoView()}""")
                p.wait_for_timeout(400)
                m=p.evaluate(M); surface(w,f"chat-{theme}",m)
                check(f"{w} chat-{theme} composer visible",
                    p.evaluate("!![...document.querySelectorAll('textarea')].find(e=>e.checkVisibility())"))
                check(f"{w} chat-{theme} reply transparent",
                    m["replyBg"] in ("rgba(0, 0, 0, 0)","transparent"),str(m["replyBg"]))
                p.evaluate("document.getElementById('p127reply')?.remove()")
                show(p,"settings",1500); surface(w,f"settings-{theme}",p.evaluate(M))
                p.evaluate("document.querySelectorAll('*').forEach(e=>{if(e.scrollHeight>e.clientHeight+50)e.scrollTop=e.scrollHeight})")
                p.wait_for_timeout(500); surface(w,f"settings-{theme}-scrolled",p.evaluate(M))
                p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]')?.click()")
                p.wait_for_timeout(900); surface(w,f"design-{theme}",p.evaluate(M))
                p.evaluate("document.querySelectorAll('details').forEach(d=>d.open=true);document.querySelectorAll('*').forEach(e=>{if(e.scrollHeight>e.clientHeight+50)e.scrollTop=e.scrollHeight})")
                p.wait_for_timeout(600); surface(w,f"design-{theme}-open-scrolled",p.evaluate(M))
                if theme=="light": p.screenshot(path=f"/tmp/s127i/shots/design-{w}.png")
            for theme in ("light","dark"):
                p.evaluate(SET,["theme",theme]); p.wait_for_timeout(400)
                for hexv in ("#F2E38A","#000000","#FFFFFF"):
                    p.evaluate(SET,["customThemeTokens",json.dumps({"--accent":hexv})])
                    p.wait_for_timeout(500)
                    p.evaluate(" [...document.querySelectorAll('[role=tab],button')].find(e=>e.checkVisibility()&&e.innerText.trim()==='Chat')?.click()")
                    p.wait_for_timeout(700)
                    surface(w,f"chat-accent{hexv}-{theme}",p.evaluate(M))
                    show(p,"settings",1100)
                    p.evaluate("document.querySelector('.sp-cat[data-cat=\"appearance\"]')?.click()")
                    p.wait_for_timeout(800)
                    surface(w,f"design-accent{hexv}-{theme}",p.evaluate(M))
            p.evaluate(SET,["customThemeTokens","{}"]); p.wait_for_timeout(400)
            ctx.close()
        browser.close()
    fe=Path(__file__).resolve().parents[2]/"mainfiles/frontend"
    rx=re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen,stack=set(),[fe/"js/app.js"]
    while stack:
        cur=stack.pop()
        if cur in seen or not cur.is_file(): continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore",encoding="utf-8")):
            stack.append((cur.parent/(mo.group(1) or mo.group(2))).resolve())
    files=list(seen)+[fe/r for r in ("index.html","css/style.css","assets/fonts/fonts.css","assets/fontawesome/css-subset.min.css","js/vendor/marked.min.js","js/vendor/purify.min.js","js/vendor/highlight/github-dark.min.css","manifest.json")]
    total=sum(len(gzip.compress(f.read_bytes(),compresslevel=9,mtime=0)) for f in files)
    check("first-load gzip <=455000",total<=455000,f"first_load_gz={total} headroom={455000-total}")
    check("no page errors",not errors,"; ".join(errors[:3]))
    failed=[n for n,ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass",flush=True)
    if failed: raise SystemExit(1)
if __name__=="__main__":
    harness.run=run; harness.main()
