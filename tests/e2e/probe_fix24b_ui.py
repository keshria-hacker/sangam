"""FIX24-UI probe B: shortcuts/notif/palette/tool tabs/settings/dark/tabs."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix24_ui as p24
from playwright.sync_api import sync_playwright
SHOTS = Path(os.environ.get("F24_SHOTS", "/tmp/s24")); SHOTS.mkdir(parents=True, exist_ok=True)
dump, audit, shot, login, CHROME = p24.dump, p24.audit, p24.shot, p24.login, p24.CHROME

EXTRA = dict(CHROME)
EXTRA.update({
 "picker":"#tabPicker","pickerKids":"#tabPicker button,#tabPicker [role=menuitem],#tabPicker h3,#tabPicker .tool-picker-group",
 "chatTools":".chat-tools,.chat-toolbar","chatToolBtns":"#chatFindBtn,#chatInstructionsBtn,#chatBranchesBtn,#chatCompareBtn",
 "historyRows":".chat-item","rowMenu":".chat-context-menu,.context-menu",
 "rowMenuKids":".chat-context-menu button,.context-menu button",
 "spCats":".sp-cat","spHead":".sp-header,.settings-header",
 "spKids":"#toolViewBody .sp-row,#toolViewBody label,#toolViewBody select,#toolViewBody input,#toolViewBody h2,#toolViewBody h3",
 "editKids":".msg-edit,.msg-edit textarea,.msg-edit button",
 "paletteKids2":"[class*=palette] button,[class*=palette] input",
 "notifBtn":"[aria-label=Notifications]"})

def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix24ui","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block")
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page(); p.set_default_timeout(9000); errs=[]
        p.on("pageerror",lambda e:errs.append(str(e)[:140]))
        login(p,furl)
        # invisible model dropdown intercept?
        print("dropdown state", p.evaluate("""()=>{const d=document.querySelector('#modelDropdown');
          const r=d.getBoundingClientRect(),st=getComputedStyle(d);
          const cx=r.x+r.width/2, cy=r.y+40;
          const hit=document.elementFromPoint(cx,cy);
          return {x:Math.round(r.x),y:Math.round(r.y),w:Math.round(r.width),h:Math.round(r.height),
            opacity:st.opacity,visibility:st.visibility,display:st.display,pointer:st.pointerEvents,
            hit:hit?(hit.id||hit.className.toString().slice(0,40)):null,
            hitInDropdown:!!(hit&&d.contains(hit))}}"""))
        dump(p,"empty-toolsrow",EXTRA)
        # 5 files at once: how many chips survive?
        try:
            files=[]
            for i in range(5):
                f=SHOTS/f"batch-{i}.txt"; f.write_text(f"file {i} "+"x "*100); files.append(str(f))
            p.locator("#fileInput").set_input_files(files); p.wait_for_timeout(4000)
            print("5-file chips", p.locator("#fileChips .file-chip").count(),
                  "toasts", p.locator("#toastContainer .toast").all_inner_texts())
            dump(p,"chips5",EXTRA); shot(p,"chips5")
            # remove all chips
            while p.locator("#fileChips .file-chip-remove").count():
                p.locator("#fileChips .file-chip-remove").first.click(); p.wait_for_timeout(250)
            print("chips cleared, composer h", p.evaluate(
                "Math.round(document.querySelector('#composer').getBoundingClientRect().height)"))
        except Exception as e: print("chips5 err",str(e)[:160])
        # long-name single chip
        try:
            f=SHOTS/"a-very-long-report-name-for-the-quarterly-review-final-v2.txt"
            p.locator("#fileInput").set_input_files([str(f)]); p.wait_for_timeout(2500)
            dump(p,"chip-long",EXTRA); shot(p,"chip-long")
            while p.locator("#fileChips .file-chip-remove").count():
                p.locator("#fileChips .file-chip-remove").first.click(); p.wait_for_timeout(250)
        except Exception as e: print("chiplong err",str(e)[:140])
        # send msg for history/edit/tools row
        try:
            p.locator("#messageInput").click(); p.keyboard.type("Plan my week in three lines")
            p.keyboard.press("Enter"); p.wait_for_timeout(9000)
            dump(p,"after-msg",EXTRA); audit(p,"after-msg"); shot(p,"after-msg")
            # edit user message
            p.locator(".msg.user").first.hover(); p.wait_for_timeout(400)
            eb=p.locator(".msg.user .msg-action-btn").first
            print("user action btns", p.locator(".msg.user .msg-action-btn").count(),
                  p.locator(".msg.user .msg-actions").first.inner_text().replace("\n"," ")[:80])
            eb.click(); p.wait_for_timeout(700)
            dump(p,"edit-mode",EXTRA); audit(p,"edit-mode"); shot(p,"edit-mode")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("edit after esc", p.locator(".msg-edit").count())
        except Exception as e: print("msg/edit err",str(e)[:160])
        # chat row menu + search no results
        try:
            row=p.locator(".chat-item").first
            row.hover(); p.wait_for_timeout(400)
            p.locator(".chat-item-menu-btn").first.click(); p.wait_for_timeout(700)
            dump(p,"row-menu",EXTRA); audit(p,"row-menu"); shot(p,"row-menu")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            p.locator("#searchChats").fill("zzzz-no-match"); p.wait_for_timeout(900)
            dump(p,"search-nomatch",EXTRA); shot(p,"search-nomatch")
            p.locator("#searchChats").fill(""); p.wait_for_timeout(600)
        except Exception as e: print("rowmenu err",str(e)[:160])
        # shortcuts via profile
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(500)
            p.locator("#shortcutsBtn").click(); p.wait_for_timeout(800)
            dump(p,"shortcuts",EXTRA); audit(p,"shortcuts"); shot(p,"shortcuts")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            print("shortcuts esc visible", p.locator("#shortcutsOverlay").is_visible(),
                  "active", p.evaluate("document.activeElement.id"))
        except Exception as e: print("shortcuts err",str(e)[:160])
        # notifications
        try:
            nb=p.locator("[aria-label='Notifications']:visible").first
            print("notif btn count", p.locator("[aria-label='Notifications']").count())
            nb.click(); p.wait_for_timeout(900)
            dump(p,"notif",EXTRA); audit(p,"notif"); shot(p,"notif")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("notif err",str(e)[:160])
        # command palette
        try:
            p.locator("#messageInput").click(); p.keyboard.press("Control+k"); p.wait_for_timeout(900)
            dump(p,"palette",EXTRA); audit(p,"palette"); shot(p,"palette")
            p.keyboard.type("settings"); p.wait_for_timeout(700)
            dump(p,"palette-typed",EXTRA); shot(p,"palette-typed")
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
        except Exception as e: print("palette err",str(e)[:160])
        # tab picker items + open several tool tabs
        try:
            p.locator("#tabAdd").click(); p.wait_for_timeout(800)
            dump(p,"picker",EXTRA); audit(p,"picker"); shot(p,"picker")
            items=p.locator("#tabPicker button")
            names=[items.nth(i).inner_text().strip().replace("\n"," ")[:40] for i in range(items.count())]
            print("picker buttons",items.count(),names)
            p.keyboard.press("Escape"); p.wait_for_timeout(400)
            for want in ["Documents","Automations","Overview","Image"]:
                p.locator("#tabAdd").click(); p.wait_for_timeout(700)
                btn=p.locator("#tabPicker button",has_text=want).first
                if btn.count()==0: print("picker missing",want); p.keyboard.press("Escape"); continue
                btn.click(); p.wait_for_timeout(1800)
                dump(p,f"tool-{want}",EXTRA); audit(p,f"tool-{want}"); shot(p,f"tool-{want}")
            dump(p,"many-tabs",EXTRA); shot(p,"many-tabs")
        except Exception as e: print("tools err",str(e)[:200])
        # settings categories
        try:
            p.locator("#profileSection").click(); p.wait_for_timeout(500)
            p.locator("#preferencesBtn").click(); p.wait_for_timeout(1600)
            cats=p.locator(".sp-cat")
            names=[cats.nth(i).inner_text().strip()[:28] for i in range(cats.count())]
            print("sp cats",cats.count(),names)
            for i in range(cats.count()):
                try:
                    cats.nth(i).scroll_into_view_if_needed(); cats.nth(i).click(); p.wait_for_timeout(900)
                    print(f"\n-- sp[{i}] {names[i]}")
                    audit(p,f"sp-{i}")
                    if i in (6,7,10): shot(p,f"sp-{i}")
                except Exception as e: print("sp err",i,str(e)[:100])
        except Exception as e: print("settings err",str(e)[:160])
        # dark empty chat + composer
        try:
            p.locator("#mainTab").click(); p.wait_for_timeout(900)
            p.evaluate("document.documentElement.dataset.theme='dark'"); p.wait_for_timeout(600)
            dump(p,"dark",EXTRA); audit(p,"dark"); shot(p,"dark")
            # sidebar collapse
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(700)
            dump(p,"collapsed",EXTRA); shot(p,"collapsed")
            p.locator("#sidebarToggle").click(); p.wait_for_timeout(700)
            dump(p,"expanded",EXTRA)
        except Exception as e: print("dark/collapse err",str(e)[:160])
        print("pageerrors",errs); c.close(); browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS; harness.run=run; harness.main()
