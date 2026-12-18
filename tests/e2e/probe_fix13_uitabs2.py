"""FIX13-UI-TABS probe 2: dot cause, summary/pinned/group rows, menus,
beside/artifact panel, contrast, focus. Reuses probe_fix13_uitabs harness."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base  # noqa: E402
import probe_fix13_uitabs as p1  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix13ut2", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        c = browser.new_context(viewport={"width":1280,"height":900}, service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        c.add_init_script(base.CLS_INIT)
        p = c.new_page(); errs=[]
        p.on("pageerror", lambda e: errs.append(str(e)[:120]))
        base.login_ui(p, furl, "fix13ut2"); p.wait_for_timeout(1000)
        for feat in ["home","settings","create.documents"]:
            p.evaluate(f"async()=>{{const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)});}}")
            p.wait_for_timeout(800)
            print(feat, p.evaluate("""()=>[...document.querySelectorAll('#toolTabList .tab')].map(t=>({
              id:t.dataset.tabId, attrs:[...t.attributes].map(a=>a.name+'='+a.value).filter(s=>s.includes('unsaved')||s.includes('beside')),
              aria:t.getAttribute('aria-label'),
              mountDrafts:(()=>{const m=document.getElementById('tabbody-'+t.dataset.tabId);
                return m?[...m.querySelectorAll('[data-workspace-draft],[data-document-dirty],[data-notebook-dirty]')]
                  .slice(0,4).map(e=>e.tagName+'.'+e.className.toString().slice(0,30)+' wd='+e.getAttribute('data-workspace-draft')+' dd='+e.getAttribute('data-document-dirty')):null;})(),
              before:getComputedStyle(t,'::before').content,
              flex:getComputedStyle(t).flex, justify:getComputedStyle(t).justifyContent}))"""))
        # summary + pinned + group rows (real buildChatItem markup)
        p.evaluate("""()=>{const h=document.querySelector('#chatHistory');
          h.innerHTML=`<div class="chat-history-label"><i class="fa-solid fa-thumbtack" aria-hidden="true"></i> Pinned</div>
          <div class="chat-item pinned" tabindex="0" role="button" aria-label="Open chat: Pinned one" title="Pinned one">
            <i class="fa-solid fa-thumbtack chat-icon" aria-hidden="true"></i><span class="chat-item-text"><span class="chat-item-title">Pinned one</span></span>
            <button type="button" class="chat-item-menu-btn" tabindex="-1" aria-label="More actions for Pinned one"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i></button></div>
          <div class="chat-history-label chat-group-label"><span>Work projects</span>
            <button type="button" class="chat-group-export-btn" title="Export" aria-label="Export folder Work projects"><i class="fa-solid fa-download" aria-hidden="true"></i></button></div>
          <div class="chat-item" tabindex="0" role="button" aria-label="Open chat: With summary" title="With summary">
            <i class="fa-regular fa-message chat-icon" aria-hidden="true"></i><span class="chat-item-text"><span class="chat-item-title">With summary title here</span><span class="chat-item-summary">The rolling summary of this conversation goes here</span></span>
            <button type="button" class="chat-item-menu-btn" tabindex="-1" aria-label="More actions for With summary"><i class="fa-solid fa-ellipsis" aria-hidden="true"></i></button></div>`;}""")
        p.wait_for_timeout(300)
        print("rows", p.evaluate("""()=>[...document.querySelectorAll('#chatHistory > *')].map(el=>{
          const r=el.getBoundingClientRect();
          return {cls:el.className,x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
            kids:[...el.children].map(k=>{const kr=k.getBoundingClientRect();
              return [k.className.toString().slice(0,24),Math.round(kr.x),Math.round(kr.y),Math.round(kr.width),Math.round(kr.height)];})};})"""))
        p.screenshot(path="/tmp/fix13ut/ut-rows.png")
        # chat context menu geometry via real menu button click on seeded real row?
        # Use module path: click menu btn of summary row (no handler) -> instead
        # measure a manually shown menu through sidebar contextmenu? Rows are
        # synthetic; use real chats: create via New chat + mock send is heavy.
        # Contrast pairs
        print("contrast inputs", p.evaluate("""()=>{const g=s=>{const e=document.querySelector(s);
          return e?[getComputedStyle(e).color,getComputedStyle(e).backgroundColor]:null;};
          return {label:g('.chat-history-label'),item:g('.chat-item'),tab:g('#toolTabList .tab'),
            plan:g('.profile-plan'),searchPh:getComputedStyle(document.querySelector('#searchChats'),'::placeholder').color,
            sidebarBg:getComputedStyle(document.querySelector('.sidebar')).backgroundColor,
            stripBg:getComputedStyle(document.querySelector('#tabStrip')).backgroundColor,
            bodyBg:getComputedStyle(document.body).backgroundColor};}"""))
        # beside panel: open Documents beside chat via tab ctx menu
        p.evaluate("async()=>{const m=await import('/js/features/tabs/tabs.js'); m.showTool('create.documents');}")
        p.wait_for_timeout(800)
        tabs=p.locator("#toolTabList .tab")
        print("tabs before beside", tabs.count())
        # right-click Chat main tab -> Show beside candidates? main is active? switch to main first
        p.locator("#mainTab").click(); p.wait_for_timeout(500)
        tabs.first.click(button="right"); p.wait_for_timeout(500)
        print("ctx items", p.evaluate("()=>[...document.querySelectorAll('.tab-context-menu button')].map(b=>b.innerText)"))
        btn=p.locator(".tab-context-menu button", has_text="Show beside")
        if btn.count():
            btn.first.click(); p.wait_for_timeout(900)
            m=p.evaluate(p1.MEASURE); p1.show("beside panel", m)
            print("views detail", p.evaluate("""()=>{const v=document.querySelector('#workspaceViews');
              return {split:v.dataset.mainSplit,side:v.dataset.panelSide,
                kids:[...v.children].map(k=>{const r=k.getBoundingClientRect();
                  return [k.id||k.className.toString().slice(0,24),Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)];}),
                splitClose:(()=>{const e=document.querySelector('.tool-split-close');if(!e)return null;
                  const r=e.getBoundingClientRect();return [Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height),e.getAttribute('aria-label')];})(),
                divider:(()=>{const e=document.querySelector('.panel-divider');if(!e)return null;
                  const r=e.getBoundingClientRect();const s=getComputedStyle(e);
                  return [Math.round(r.x),Math.round(r.width),e.getAttribute('role'),e.tabIndex,s.cursor];})()};}"""))
            p.screenshot(path="/tmp/fix13ut/ut-beside.png")
        # focus outline on chat item + history container tab stops
        p.evaluate("()=>document.querySelector('.chat-item')?.focus()")
        p.wait_for_timeout(200)
        print("item focus", p.evaluate("""()=>{const e=document.activeElement,s=getComputedStyle(e);
          return {cls:e.className,outline:s.outline,shadow:s.boxShadow};}"""))
        # RTL toggle mirrors to the sidebar edge
        p.evaluate("()=>{document.documentElement.dir='rtl';}"); p.wait_for_timeout(500)
        print("RTL", p.evaluate(p1.MEASURE)['toggle'], p.evaluate(p1.MEASURE)['sidebar'])
        p.evaluate("()=>{document.documentElement.dir='ltr';}")
        print("errs", errs[:3]); c.close()
        # phone drawer opaque + targets
        c2=browser.new_context(viewport={"width":390,"height":844},has_touch=True,is_mobile=True,service_workers="block")
        c2.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p2=c2.new_page(); base.login_ui(p2,furl,"fix13ut2"); p2.wait_for_timeout(1000)
        p1.seed_chats(p2)
        p2.locator("#mobileSidebarToggle").click(); p2.wait_for_timeout(600)
        m=p2.evaluate(p1.MEASURE); p1.show("phone drawer after",m)
        print("drawer bg", p2.evaluate("()=>getComputedStyle(document.querySelector('.sidebar')).backgroundColor"))
        p2.screenshot(path="/tmp/fix13ut/ut-phone-after.png"); c2.close()

if __name__ == "__main__":
    p1.run = run
    p1.main()
