"""FIX38-A probe3: queue/stop/followups/pager/palette/message-more."""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_uiux as base
import probe_fix11_chatbox as harness
import probe_fix26_chat as f26
from probe_fix27_chat import wait_done
from probe_fix38_chat import dump, clear, SHOTS
from playwright.sync_api import sync_playwright
def run(furl,burl):
    base.api(burl,"/api/auth/register",{"username":"fix38c","password":"Probe-Test-Password-123"})
    with sync_playwright() as pw:
        browser=pw.chromium.launch(args=["--no-sandbox"])
        c=browser.new_context(viewport={"width":1440,"height":900},service_workers="block",
                              permissions=["clipboard-read","clipboard-write"])
        c.add_init_script(f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
        p=c.new_page();errs=[];p.on("pageerror",lambda e:errs.append(str(e)[:160]))
        f26.login(p,furl,user="fix38c");p.wait_for_timeout(1500);dump(p,"empty")
        inp=p.locator("#messageInput")
        # suggestion card with draft typed (should not eat draft?)
        inp.click();p.keyboard.type("my precious draft");p.wait_for_timeout(400)
        cards=p.locator(".suggestion-card:visible")
        print("cards",cards.count(),[cards.nth(i).inner_text()[:40] for i in range(min(4,cards.count()))])
        if cards.count(): cards.first.click();p.wait_for_timeout(900);dump(p,"card-with-draft")
        clear(p)
        # send, follow-up chips click
        inp.click();p.keyboard.type("Tell me about the moon please");p.keyboard.press("Enter")
        wait_done(p);p.wait_for_timeout(3500);dump(p,"reply-chips")
        chips=p.locator(".chat-followup-chip:visible")
        print("chips",chips.count())
        if chips.count():
            chips.first.click();p.wait_for_timeout(700);dump(p,"chip-clicked")
            wait_done(p);p.wait_for_timeout(3000);dump(p,"chip-done")
        # regenerate -> version pager walk
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()-1,-1,-1):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("Regenerate"):
                btns.nth(i).click();break
        wait_done(p);p.wait_for_timeout(3000);dump(p,"regen2-done")
        for label in ["View earlier version","View earlier version","View later version"]:
            b=p.locator(f"button[aria-label='{label}']:visible")
            print(label,b.count(),[b.nth(i).is_disabled() for i in range(b.count())])
            if b.count() and not b.last.is_disabled():
                b.last.focus();p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,label)
        # message More mouse: open, list, click outside
        btns=p.locator(".msg .msg-actions button:visible")
        for i in range(btns.count()):
            if (btns.nth(i).get_attribute("aria-label") or "").startswith("More message"):
                btns.nth(i).click();p.wait_for_timeout(600);dump(p,"msgmore-open");break
        p.mouse.click(700,200);p.wait_for_timeout(500);dump(p,"msgmore-outside-click")
        # palette Ctrl+P with draft, Escape focus return
        inp.click();p.keyboard.type("draft stays");p.keyboard.press("Control+p");p.wait_for_timeout(900);dump(p,"palette-open")
        p.keyboard.press("Escape");p.wait_for_timeout(600);dump(p,"palette-esc")
        # search chats Ctrl+Shift+K, type, Escape
        p.keyboard.press("Control+Shift+k");p.wait_for_timeout(800);dump(p,"search-open")
        p.keyboard.type("moon");p.wait_for_timeout(800);dump(p,"search-typed")
        p.keyboard.press("Escape");p.wait_for_timeout(600);dump(p,"search-esc")
        clear(p)
        # queue: long send (mock slow), queue follow-up, Put back, requeue, stop
        inp.click();p.keyboard.insert_text("Explain photosynthesis in very great detail with many examples and history and chemistry and biology please now")
        p.keyboard.press("Enter");p.wait_for_timeout(1200);dump(p,"generating")
        inp.click();p.keyboard.type("queued follow up one");p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"queued")
        pb=p.locator(".chat-queue button:visible")
        print("queue btns",pb.count(),[pb.nth(i).inner_text()[:30] for i in range(pb.count())])
        if pb.count(): pb.first.click();p.wait_for_timeout(700);dump(p,"queue-putback")
        p.keyboard.press("Enter");p.wait_for_timeout(700);dump(p,"queue-requeued")
        stop=p.locator("#stopBtn:visible")
        print("stop",stop.count())
        if stop.count(): stop.first.click();p.wait_for_timeout(1500);dump(p,"stopped")
        wait_done(p);p.wait_for_timeout(3000);dump(p,"stop-settled")
        print("errs",errs);p.screenshot(path=str(SHOTS/"desktop3.png"));c.close();browser.close()
if __name__=="__main__":
    harness.SHOTS=SHOTS;harness.run=run;harness.main()
