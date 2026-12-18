"""FIX16-UI probe: desktop premium audit beyond fix15 surfaces.

Message list (seeded mock reply), menus/dialogs (palette, search,
profile, composer More/model, confirm), sidebar history, many tabs,
and tool surfaces fix15 did not open, at 1440/1024 (+390 phone guard).
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix16_ui.py
"""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix15_ui as f15
from playwright.sync_api import sync_playwright

SHOTS = Path(os.environ.get("F16_SHOTS", "/dev/shm/s16ui/shots")); SHOTS.mkdir(parents=True, exist_ok=True)

FEATS = ["work.agents", "work.code", "work.activity", "work.artifacts",
         "work.calendar", "work.email", "work.night", "create.image",
         "create.voice", "create.design", "create.media", "create.data",
         "create.diagrams", "knowledge.files", "knowledge.research",
         "knowledge.projects", "library.skills", "library.templates",
         "library.reference", "work.security"]

GEO = r"""(sels) => {
 const out={};
 for(const [k,s] of Object.entries(sels)){
   const els=[...document.querySelectorAll(s)].filter(el=>el.checkVisibility&&el.checkVisibility());
   out[k]=els.slice(0,10).map(el=>{const r=el.getBoundingClientRect(),st=getComputedStyle(el);
     return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
       right:Math.round(r.right),bottom:Math.round(r.bottom),font:st.fontSize,lh:st.lineHeight,
       radius:st.borderRadius,pad:st.padding,op:st.opacity,bg:st.backgroundColor,
       text:(el.innerText||el.getAttribute('aria-label')||el.placeholder||'').trim().replace(/\s+/g,' ').slice(0,52),
       cls:(el.className||'').toString().slice(0,44)};});
 }
 out.vw=innerWidth; out.overflow=document.documentElement.scrollWidth-innerWidth;
 out.active=document.activeElement?.id||document.activeElement?.className?.toString().slice(0,30);
 return out;
}"""

def show(page, feat, wait=1300):
    page.evaluate(f"async () => {{ const m=await import('/js/features/tabs/tabs.js'); m.showTool({json.dumps(feat)}); }}")
    page.wait_for_timeout(wait)

def run(furl, burl):
    base.api(burl, "/api/auth/register", {"username": "fix16ui", "password": "Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h, touch in [(1440, 900, False), (1024, 800, False), (390, 844, True)]:
            c = browser.new_context(viewport={"width": w, "height": h}, has_touch=touch,
                                    is_mobile=touch, service_workers="block")
            c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); errs = []
            p.on("pageerror", lambda e: errs.append(str(e)[:140]))
            base.login_ui(p, furl, "fix16ui"); p.wait_for_timeout(1100)
            print(f"\n##### WIDTH {w} errs={errs[:3]}")
            # empty chat / welcome-in-chat
            print("EMPTYCHAT", json.dumps(p.evaluate(GEO, {
                "composer": "#composer", "input": "#messageInput",
                "suggest": ".suggestion-chip,.starter-chip,.welcome-chip,[class*=suggestion] button",
                "greet": ".chat-welcome h1,.welcome-greeting,.empty-chat h1,.chat-empty h1",
                "sidebar": "#sidebar", "tabs": "#tabStrip .tab",
                "topbar": ".top-bar,.app-topbar,header"})), )
            p.screenshot(path=str(SHOTS / f"empty-{w}.png"))
            # send a mock message -> message list geometry
            try:
                p.locator("#messageInput").click()
                p.keyboard.type("Explain photosynthesis in short, with a list and code")
                p.keyboard.press("Enter"); p.wait_for_timeout(3500)
                print("MESSAGES", json.dumps(p.evaluate(GEO, {
                    "msg": ".message,.msg-row,[class*=message-row]",
                    "userBubble": ".message.user .message-content,.user-message,.message-user .bubble",
                    "asst": ".message.assistant .message-content,.assistant-message",
                    "actions": ".message-actions button,.msg-actions button",
                    "meta": ".message-meta,.msg-meta,.message-header",
                    "composer": "#composer", "scrollBtn": "#scrollBottomBtn,.scroll-bottom"}))[:3000])
                p.screenshot(path=str(SHOTS / f"messages-{w}.png"))
                # second message for rhythm
                p.locator("#messageInput").click(); p.keyboard.type("thanks, one more short answer")
                p.keyboard.press("Enter"); p.wait_for_timeout(3000)
                f15.report(p, f"chat-with-messages {w}")
            except Exception as e:
                print("chat err", e)
            if w == 390:
                print("pageerrors", errs[:4]); c.close(); continue
            # menus / dialogs
            for name, act in [
                ("more", lambda: p.locator("#composerMoreBtn").click()),
                ("model", lambda: p.locator("#modelSelectorBtn").click()),
                ("sources", lambda: p.locator("#sourcesBtn").click()),
                ("attach", lambda: p.locator("#attachBtn").click()),
            ]:
                try:
                    act(); p.wait_for_timeout(650)
                    print(f"MENU-{name} {w}", json.dumps(p.evaluate(GEO, {
                        "menu": "#composerMore:not([hidden]),#modelDropdown,.nb-source-picker:not(.hidden)",
                        "trigger": "#composerMoreBtn,#modelSelectorBtn,#sourcesBtn,#attachBtn",
                        "composer": "#composer"}))[:2600])
                    p.screenshot(path=str(SHOTS / f"menu-{name}-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(350)
                except Exception as e:
                    print(f"menu {name} err", e); p.keyboard.press("Escape")
            # command palette + search
            for name, keys in [("palette", "Control+p"), ("search", "Control+Shift+f")]:
                try:
                    p.keyboard.press(keys); p.wait_for_timeout(700)
                    print(f"DIALOG-{name} {w}", json.dumps(p.evaluate(GEO, {
                        "dlg": "[role=dialog],.modal,.palette,[class*=palette],[class*=search-overlay]",
                        "input": "[role=dialog] input,.palette input,[class*=search] input",
                        "items": "[role=dialog] button,.palette [role=option],[class*=palette] li"}))[:2200])
                    p.screenshot(path=str(SHOTS / f"dialog-{name}-{w}.png"))
                    p.keyboard.press("Escape"); p.wait_for_timeout(350)
                except Exception as e:
                    print(name, "err", e)
            # sidebar history + profile
            print("SIDEBAR", json.dumps(p.evaluate(f15.CHROME))[:2600])
            # tool surfaces fix15 did not open (1440 full, 1024 subset)
            feats = FEATS if w == 1440 else FEATS[::3]
            for feat in feats:
                try:
                    show(p, feat); f15.report(p, f"{feat} {w}")
                    print(f"EDGE {feat} {w}", json.dumps(p.evaluate(GEO, {
                        "panel": ".tool-tab-body:not(.hidden) .sg-panel,.tool-tab-body:not(.hidden) .calendar-toolbar,.tool-tab-body:not(.hidden) .email-toolbar,.tool-tab-body:not(.hidden) .library,.tool-tab-body:not(.hidden) .lib-toolbar,.tool-tab-body:not(.hidden) .sg-toolbar",
                        "lead": ".tool-tab-body:not(.hidden) .library-tabs"}))[:900])
                    if w == 1440: p.screenshot(path=str(SHOTS / f"{feat.replace('.','-')}-1440.png"))
                except Exception as e:
                    print(f"{feat} {w} PROBE-ERR {e}")
            print("pageerrors", errs[:4])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.SHOTS = SHOTS; harness.run = run; harness.main()
