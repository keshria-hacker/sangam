"""FIX13-UI-TABS probe: sidebar/tab-strip/artifacts placement perfection.

Every control deliberate: alignment edges/centres, gaps, overlaps,
floating/duplicated controls, radii/shadow/type rhythm, a11y targets,
keyboard, contrast, RTL, narrow/wide sidebar, many tabs, closed
sidebar, profile popup, tab picker/context menu, beside panel, phone
drawer (protected). Real backend + Chromium, internal shots only.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix13_uitabs.py
"""
from __future__ import annotations
import functools, json, os, shutil, socket, subprocess, sys, tempfile
import threading, time, urllib.request
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
SHOTS = Path(os.environ.get("UT_SHOTS", "/tmp/fix13ut")); SHOTS.mkdir(parents=True, exist_ok=True)

MEASURE = r"""() => {
 const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
 const vis=el=>{if(!el)return false;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden'&&!el.hidden;};
 const box=el=>{if(!vis(el))return null;const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  return {x:Math.round(r.x*10)/10,y:Math.round(r.y*10)/10,w:Math.round(r.width*10)/10,
   h:Math.round(r.height*10)/10,right:Math.round(r.right*10)/10,bottom:Math.round(r.bottom*10)/10,
   cx:Math.round((r.x+r.width/2)*10)/10,cy:Math.round((r.y+r.height/2)*10)/10,
   font:s.fontSize,fw:s.fontWeight,radius:s.borderRadius,bg:s.backgroundColor,color:s.color,
   border:s.borderTopWidth+'/'+s.borderBottomWidth+' '+s.borderTopColor,shadow:s.boxShadow.slice(0,50),
   op:s.opacity,pad:s.padding,
   text:(el.innerText||el.getAttribute('aria-label')||'').trim().replace(/\s+/g,' ').slice(0,44)};};
 const one=s=>box(q(s));
 const items=qa('.chat-item').filter(vis);
 return {vw:innerWidth,vh:innerHeight,overflow:document.documentElement.scrollWidth-innerWidth,
  dir:document.documentElement.dir,theme:document.documentElement.dataset.theme,
  sidebar:one('.sidebar'),inner:one('.sidebar-inner'),header:one('.sidebar-header'),
  brand:one('.sidebar-header .brand'),logo:one('.sidebar-logo-mark'),brandName:one('.brand-name'),
  toggle:one('#sidebarToggle'),drawerClose:one('#sidebarDrawerClose'),
  newChat:one('#newChatBtn'),newChatIcon:one('#newChatBtn i'),
  search:one('.sidebar-search'),searchIcon:one('.sidebar-search > i'),
  searchInput:one('#searchChats'),filter:one('#chatHistoryFilters'),
  history:one('#chatHistory'),labels:qa('.chat-history-label').filter(vis).map(box),
  items:items.slice(0,6).map(el=>({row:box(el),icon:box(el.querySelector('.chat-icon')),
    title:box(el.querySelector('span')),menu:box(el.querySelector('.chat-item-menu-btn')),
    menuOp:el.querySelector('.chat-item-menu-btn')?getComputedStyle(el.querySelector('.chat-item-menu-btn')).opacity:null,
    tab:el.tabIndex,menuTab:el.querySelector('.chat-item-menu-btn')?.tabIndex,
    role:el.getAttribute('role'),aria:el.getAttribute('aria-label')})),
  itemCount:items.length,emptyHint:one('.sidebar-empty-hint'),noResults:one('.no-results'),
  footer:one('.sidebar-footer'),profile:one('#profileSection'),avatar:one('#profileAvatar'),
  profileMeta:one('.profile-meta'),profileName:one('#profileName'),profilePlan:one('.profile-plan'),
  profileEllipsis:one('#profileSection > i'),resize:one('#sidebarResize'),
  strip:one('#tabStrip'),mainTab:one('#mainTab'),tabList:one('#toolTabList'),
  tabs:qa('#tabStrip [role="tab"]').filter(vis).map(el=>({id:el.dataset.tabId,...box(el),
    sel:el.getAttribute('aria-selected'),tab:el.tabIndex,beside:el.hasAttribute('data-beside'),
    close:box(el.querySelector('.tab-close')),icon:box(el.querySelector('i')),
    label:box(el.querySelector('span'))})),
  tabAdd:one('#tabAdd'),main:one('.main-panel'),compareBar:one('#chatCompareBar'),
  topbar:one('.mobile-topbar'),scrim:one('#sidebarScrim'),
  popup:one('#profilePopup'),picker:one('.tab-picker-menu'),ctx:one('.tab-context-menu'),
  splitClose:one('.tool-split-close'),divider:one('.panel-divider'),
  views:one('#workspaceViews'),
  tabbablesSidebar:qa('.sidebar button,.sidebar input,.sidebar [tabindex]').filter(el=>vis(el)&&el.tabIndex>=0).length,
  active:document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30),
  cls:Math.round((window.__cls||0)*1000)/1000};
}"""

def show(tag, m):
    print(f"\n=== {tag} vw={m['vw']} overflow={m['overflow']} cls={m['cls']} items={m['itemCount']} tabbablesSidebar={m['tabbablesSidebar']}")
    for k in ("sidebar","header","brand","toggle","drawerClose","newChat","search","searchIcon","searchInput","filter","history","footer","profile","avatar","profileEllipsis","strip","mainTab","tabAdd","topbar","popup","picker","ctx","splitClose","compareBar"):
        if m.get(k): print(f" {k}: {m[k]}")
    print(" labels", m["labels"])
    for it in m["items"][:4]: print(" item", it)
    for t in m["tabs"]: print(" tab", t)

def seed_chats(page, n=14):
    # Real rows through the app's own state path is complex; inject DOM rows
    # cloned from a real rendered row if present, else build same markup.
    page.evaluate("""(n)=>{const h=document.querySelector('#chatHistory');
      const titles=['Plan a two day train trip to Jaipur with a small budget','x','Fix the login bug',
       'A very long conversation title that should truncate cleanly in the sidebar row without pushing the menu out',
       'Notes','Weekly review','Recipe for dal','Code review: sidebar','Trip','Ideas','Budget 2026','Reading list','Draft email','Old chat'];
      h.innerHTML='<div class="chat-history-label">Today</div>'+titles.slice(0,n).map((t,i)=>
       `<div class="chat-item${i===1?' active':''}" tabindex="0" aria-label="Open chat: ${t}" data-chat-id="probe${i}">
        <i class="fa-solid fa-message chat-icon" aria-hidden="true"></i><span>${t}</span>
        <button type="button" class="chat-item-menu-btn" tabindex="-1" title="More actions" aria-label="More actions for ${t}"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i></button></div>`).join('')
       +'<div class="chat-history-label">Previous 7 days</div>'
       +`<div class="chat-item" tabindex="0" aria-label="Open chat: Older"><i class="fa-solid fa-message chat-icon" aria-hidden="true"></i><span>Older chat</span><button type="button" class="chat-item-menu-btn" tabindex="-1" aria-label="More actions for Older"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i></button></div>`;
    }""", n)

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix13ut", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        def ctx(w,h,touch=False,**kw):
            c=browser.new_context(viewport={"width":w,"height":h},has_touch=touch,is_mobile=touch,service_workers="block",**kw)
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            c.add_init_script(base.CLS_INIT); return c
        # desktop widths, empty then seeded
        for w,h in [(1440,900),(1280,900),(1024,768),(901,700)]:
            c=ctx(w,h); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            base.login_ui(p,furl,"fix13ut"); p.wait_for_timeout(1000)
            m=p.evaluate(MEASURE); show(f"{w}x{h} empty errs={errs[:2]}",m)
            seed_chats(p); p.wait_for_timeout(300)
            m=p.evaluate(MEASURE); show(f"{w} seeded",m)
            p.screenshot(path=str(SHOTS/f"ut-{w}.png")); c.close()
        # main journey 1280
        c=ctx(1280,900); p=c.new_page(); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:120]))
        base.login_ui(p,furl,"fix13ut"); p.wait_for_timeout(1000); seed_chats(p)
        # open several tool tabs via tabs module (same path as picker)
        for feat in ["home","settings","library","work.email","create.documents","knowledge","agents","calendar"]:
            try:
                p.evaluate(f"async()=>{{const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)});}}")
                p.wait_for_timeout(650)
            except Exception as e: print("showTool",feat,"ERR",str(e)[:120])
        m=p.evaluate(MEASURE); show("1280 many tabs",m); p.screenshot(path=str(SHOTS/"ut-manytabs.png"))
        # tab keyboard: focus active, arrows/Home/End/Delete behaviour + focus visibility
        p.evaluate("()=>document.querySelector('#tabStrip [role=tab][tabindex=\"0\"]')?.focus()")
        for key in ["ArrowRight","ArrowLeft","Home","End","ArrowRight"]:
            p.keyboard.press(key); p.wait_for_timeout(350)
            print(" tabkey",key,p.evaluate("()=>({a:document.activeElement?.dataset?.tabId,sel:document.activeElement?.getAttribute('aria-selected'),outline:getComputedStyle(document.activeElement).outline})"))
        # tab picker placement
        p.locator("#tabAdd").click(); p.wait_for_timeout(500)
        m=p.evaluate(MEASURE); show("tab picker open",m); p.screenshot(path=str(SHOTS/"ut-picker.png"))
        print(" picker items", p.evaluate("()=>[...document.querySelectorAll('.tab-picker-menu button')].slice(0,8).map(b=>{const r=b.getBoundingClientRect();return [b.innerText.trim().slice(0,30),Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]})"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print(" after picker Esc focus", p.evaluate("()=>document.activeElement?.id"))
        # context menu on a tool tab
        tabs=p.locator("#toolTabList .tab")
        if tabs.count():
            tabs.first.click(button="right"); p.wait_for_timeout(500)
            m=p.evaluate(MEASURE); show("tab ctx menu",m); p.screenshot(path=str(SHOTS/"ut-ctx.png"))
            p.keyboard.press("Escape"); p.wait_for_timeout(300)
            print(" after ctx Esc focus", p.evaluate("()=>document.activeElement?.dataset?.tabId||document.activeElement?.id"))
        # beside / artifact panel via ctx menu if available: use module API search
        print(" tabs exports", p.evaluate("async()=>Object.keys(await import('/js/features/tabs/tabs.js'))"))
        # profile popup placement
        p.locator("#profileSection").click(); p.wait_for_timeout(500)
        m=p.evaluate(MEASURE); show("profile popup",m); p.screenshot(path=str(SHOTS/"ut-profile.png"))
        print(" popup items", p.evaluate("()=>[...document.querySelectorAll('#profilePopup button')].map(b=>{const r=b.getBoundingClientRect();return [b.innerText.trim().slice(0,28),Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)]})"))
        p.keyboard.press("Escape"); p.wait_for_timeout(300)
        print(" after profile Esc focus", p.evaluate("()=>document.activeElement?.id"))
        # sidebar closed: floating toggle vs strip/content
        p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
        m=p.evaluate(MEASURE); show("sidebar closed",m); p.screenshot(path=str(SHOTS/"ut-closed.png"))
        print(" closed: element under toggle centre / overlaps welcome?", p.evaluate("""()=>{const t=document.querySelector('#sidebarToggle').getBoundingClientRect();
          const els=document.elementsFromPoint(t.x+t.width/2,t.y+t.height/2).map(e=>e.id||e.className.toString().slice(0,30));
          const w=document.querySelector('.welcome-screen')?.getBoundingClientRect();
          const cb=document.querySelector('#chatCompareBar')?.getBoundingClientRect();
          return {stack:els.slice(0,5),welcome:w&&[w.x,w.y,w.width,w.height],compare:cb&&[cb.x,cb.y,cb.width,cb.height]};}"""))
        p.locator("#sidebarToggle").click(); p.wait_for_timeout(600)
        # sidebar widths min/max via keyboard on resize separator
        p.locator("#sidebarResize").focus()
        for key,n in [("ArrowLeft",8),("ArrowRight",16)]:
            for _ in range(n): p.keyboard.press(key)
            p.wait_for_timeout(400); m=p.evaluate(MEASURE); show(f"resize {key}x{n}",m)
            p.screenshot(path=str(SHOTS/f"ut-resize-{key}.png"))
        # dark theme + RTL + 200% font
        p.evaluate("()=>{document.documentElement.dataset.theme='dark';}")
        p.wait_for_timeout(400); m=p.evaluate(MEASURE); show("dark",m); p.screenshot(path=str(SHOTS/"ut-dark.png"))
        p.evaluate("()=>{document.documentElement.dataset.theme='light';document.documentElement.dir='rtl';}")
        p.wait_for_timeout(400); m=p.evaluate(MEASURE); show("RTL",m); p.screenshot(path=str(SHOTS/"ut-rtl.png"))
        p.evaluate("()=>{document.documentElement.dir='ltr';document.documentElement.style.fontSize='200%';}")
        p.wait_for_timeout(400); m=p.evaluate(MEASURE); show("200% font",m); p.screenshot(path=str(SHOTS/"ut-200.png"))
        print("journey errs",errs[:4]); c.close()
        # phone protected: drawer open/closed, tab strip targets
        for w,h in [(390,844),(360,740),(320,640)]:
            c=ctx(w,h,touch=True); p=c.new_page(); errs=[]
            p.on("pageerror",lambda e:errs.append(str(e)[:100]))
            base.login_ui(p,furl,"fix13ut"); p.wait_for_timeout(1000); seed_chats(p)
            for feat in ["home","settings"]:
                p.evaluate(f"async()=>{{const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)});}}"); p.wait_for_timeout(600)
            m=p.evaluate(MEASURE); show(f"phone {w} closed drawer errs={errs[:2]}",m)
            p.locator("#mobileSidebarToggle").click(); p.wait_for_timeout(600)
            m=p.evaluate(MEASURE); show(f"phone {w} drawer open",m)
            p.screenshot(path=str(SHOTS/f"ut-phone-{w}.png")); c.close()
        # coarse-pointer desktop (touch laptop / tablet 1024)
        c=ctx(1024,768,touch=True); p=c.new_page()
        base.login_ui(p,furl,"fix13ut"); p.wait_for_timeout(1000); seed_chats(p)
        p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js'); m.showTool('home');}"); p.wait_for_timeout(700)
        m=p.evaluate(MEASURE); show("tablet coarse 1024",m); p.screenshot(path=str(SHOTS/"ut-tablet.png")); c.close()

def main():
    with tempfile.TemporaryDirectory(prefix="sangam-fix13ut-") as tmp:
        snap=Path(tmp)
        paths=subprocess.check_output(["git","ls-files","-z","mainfiles"],cwd=ROOT).decode().split("\0")
        new=subprocess.check_output(["git","ls-files","--others","--exclude-standard","-z","mainfiles/frontend","mainfiles/backend"],cwd=ROOT).decode().split("\0")
        paths.extend(p for p in new if p.endswith((".py",".js",".css",".html")))
        for rel in filter(None,dict.fromkeys(paths)):
            src=ROOT/rel
            if src.is_file():
                d=snap/rel; d.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,d)
        frontend=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(base.Quiet,directory=str(snap/"mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,daemon=True).start()
        with socket.socket() as s: s.bind(("127.0.0.1",0)); port=s.getsockname()[1]
        furl=f"http://127.0.0.1:{frontend.server_port}"; falias=f"http://localhost:{frontend.server_port}"
        burl=f"http://127.0.0.1:{port}"; bcwd=snap/"backend-cwd"; bcwd.mkdir()
        env={k:v for k,v in os.environ.items() if k.upper() in {"PATH","HOME","TEMP","TMP"}}
        env.update(TEST_MODE="1",SANGAM_MOCK_PROVIDER="1",PYTHONUNBUFFERED="1",PYTHONPATH=str(snap/"mainfiles"),
                   MASTER_KEY=Fernet.generate_key().decode(),
                   DATABASE_URL=f"sqlite+aiosqlite:///{snap}/probe.db",
                   ALLOWED_ORIGINS=json.dumps([furl,falias]),FEATURE_MCP="false",OLLAMA_AUTO_START="false",
                   VOICE_TTS_ENGINE="none",VOICE_STT_ENGINE="none",IMAGE_GEN_ENGINE="none")
        with (SHOTS/"backend.log").open("w",encoding="utf-8") as log:
            proc=subprocess.Popen([sys.executable,"-u","-c",base.BOOT.format(port=port)],cwd=bcwd,env=env,stdout=log,stderr=subprocess.STDOUT)
            try:
                opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
                deadline=time.monotonic()+120
                while time.monotonic()<deadline:
                    if proc.poll() is not None: raise RuntimeError(f"backend exited {proc.returncode}")
                    try:
                        with opener.open(burl+"/api/health",timeout=1) as r:
                            if r.status==200: break
                    except Exception: time.sleep(0.5)
                else: raise RuntimeError("startup timeout")
                run(furl,burl)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    with suppress(subprocess.TimeoutExpired): proc.wait(timeout=10)
                frontend.shutdown()

if __name__=="__main__":
    main()
