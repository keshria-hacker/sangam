"""P51B127-H probe: application usability, measured, second journey set.

Real backend + Chromium, 1280x900 + 390x844. Different from 126-H
(welcome/login/chat/settings/design/backup/export): search chats ->
profile -> automation create (must never auto-enable) -> document
create + export -> Settings Devices QR state -> phone /pair states.
Clicks, focus order/return, target sizes, plain wording, overflow.
Run: TMPDIR=/tmp/s127h CB_SHOTS=/tmp/s127h ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b127_h_usability.py
"""
from __future__ import annotations
import gzip, json, re, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

def vt(p, sel="body"):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "return e?e.innerText.replace(/\\s+/g,' '):''}")

def box(p, sel):
    return p.evaluate(
        f"()=>{{const e=document.querySelector({json.dumps(sel)});"
        "if(!e)return null;const r=e.getBoundingClientRect();"
        "return[Math.round(r.width),Math.round(r.height)]}")

def focus(p):
    return p.evaluate("()=>{const e=document.activeElement;"
                      "return[e.tagName,e.id,(e.innerText||e.value||'')"
                      ".trim().slice(0,40)]}")

def overflow(p):
    return p.evaluate("()=>document.documentElement.scrollWidth-innerWidth")

def palette_open(p, term):
    p.keyboard.press("Control+p"); p.wait_for_timeout(800)
    p.locator("#paletteInput").fill(term); p.wait_for_timeout(700)
    p.keyboard.press("Enter"); p.wait_for_timeout(2800)

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "u127h", "password": "Probe-Test-Password-123"})
    _, tok = base.api(burl, "/api/auth/login",
                      {"username": "u127h",
                       "password": "Probe-Test-Password-123"})
    token = tok.get("access_token") or tok.get("token")
    for title in ("Zebra planning notes", "Alpha budget review"):
        base.api(burl, "/api/chats",
                 {"title": title, "model": "mock::smoke-test"}, token)
    Path("/tmp/s127h").mkdir(parents=True, exist_ok=True)
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            mob = w < 500
            floor = 44 if mob else 36
            ctx = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mob,
                is_mobile=mob, service_workers="block",
                accept_downloads=True)
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(25000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            base.login_ui(p, furl, "u127h"); p.wait_for_timeout(1500)

            def open_drawer():
                if mob:
                    p.locator("#mobileSidebarToggle").click()
                    p.wait_for_timeout(700)

            # --- Search chats: find, announce, keyboard, clear, none ---
            open_drawer()
            check(f"{w} search: input target, overflow 0",
                  box(p, "#searchChats")[1] >= floor and overflow(p) == 0,
                  f"{box(p, '#searchChats')}")
            p.locator("#searchChats").click()
            p.locator("#searchChats").fill("zebra")
            for _ in range(16):
                p.wait_for_timeout(500)
                if vt(p, "#chatHistoryStatus"):
                    break
            rows = p.evaluate(
                "()=>[...document.querySelectorAll('.chat-item')]"
                ".filter(e=>e.checkVisibility())"
                ".map(e=>e.innerText.replace(/\\s+/g,' ').slice(0,40))")
            status = vt(p, "#chatHistoryStatus")
            check(f"{w} search zebra: one row, clear shown, announced",
                  len(rows) == 1 and "Zebra" in rows[0]
                  and p.locator("#searchChatsClear").is_visible()
                  and box(p, "#searchChatsClear")[1] >= (44 if mob else 32)
                  and status != "",
                  f"rows={rows} clear={box(p, '#searchChatsClear')} "
                  f"status={status!r}")
            p.locator("#searchChats").focus()
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(600)
            down_focus = focus(p)
            p.keyboard.press("ArrowUp"); p.wait_for_timeout(600)
            check(f"{w} search keys: Down to row, Up back to search",
                  "Zebra" in down_focus[2]
                  and focus(p)[1] == "searchChats",
                  f"down={down_focus} up={focus(p)}")
            p.locator("#searchChats").fill("qqqqnothing")
            p.wait_for_timeout(2200)
            none_text = vt(p, "#chatHistory")
            check(f"{w} search none: plain words, clear still there",
                  p.locator("#searchChatsClear").is_visible()
                  and ("No" in none_text or "no" in none_text),
                  f"text={none_text[:140]!r}")
            p.locator("#searchChatsClear").click(); p.wait_for_timeout(1800)
            rows = p.evaluate(
                "()=>[...document.querySelectorAll('.chat-item')]"
                ".filter(e=>e.checkVisibility()).length")
            check(f"{w} search clear: full list back, focus kept",
                  rows >= 2 and focus(p)[1] == "searchChats"
                  and p.evaluate("()=>document.querySelector('#searchChats')"
                                 ".value") == "",
                  f"rows={rows} focus={focus(p)}")
            if mob and p.locator("#sidebarDrawerClose").is_visible():
                p.locator("#sidebarDrawerClose").click()
                p.wait_for_timeout(500)

            # --- Profile: expanded truth, targets, Tab, Escape return ---
            open_drawer()
            p.locator("#profileSection").click(); p.wait_for_timeout(800)
            items = p.evaluate(
                "()=>[...document.querySelectorAll('.profile-popup-item')]"
                ".filter(e=>e.checkVisibility())"
                ".map(e=>[e.id,Math.round(e.getBoundingClientRect().height)])")
            check(f"{w} profile: expanded, focus first, targets",
                  p.evaluate("()=>document.querySelector('#profileSection')"
                             ".getAttribute('aria-expanded')") == "true"
                  and focus(p)[1] == "accountSettingsBtn"
                  and len(items) == 5
                  and all(hh >= floor for _, hh in items)
                  and overflow(p) == 0,
                  f"items={items} focus={focus(p)}")
            tabbed = []
            for _ in range(5):
                p.keyboard.press("Tab"); p.wait_for_timeout(250)
                tabbed.append(focus(p)[1])
            check(f"{w} profile Tab: stays in menu (aria-modal)",
                  all(t in {"accountSettingsBtn", "preferencesBtn",
                            "usageBtn", "shortcutsBtn", "logoutBtn"}
                      for t in tabbed),
                  f"tabbed={tabbed}")
            p.keyboard.press("Escape"); p.wait_for_timeout(600)
            check(f"{w} profile Escape: closed, focus back, expanded false",
                  focus(p)[1] == "profileSection"
                  and p.evaluate("()=>document.querySelector('#profileSection')"
                                 ".getAttribute('aria-expanded')") == "false"
                  and not p.locator("#profilePopup").is_visible(),
                  f"focus={focus(p)}")
            if mob and p.locator("#sidebarDrawerClose").is_visible():
                p.locator("#sidebarDrawerClose").click()
                p.wait_for_timeout(500)

            # --- Automation create: never auto-enable ---
            palette_open(p, "Automations")
            check(f"{w} automations: heading, New target, overflow 0",
                  "Automations" in vt(p)
                  and box(p, "#autoNew")[1] >= floor
                  and overflow(p) == 0, f"new={box(p, '#autoNew')}")
            p.locator("#autoNew").click(); p.wait_for_timeout(900)
            enabled = p.evaluate(
                "()=>{const c=document.querySelector("
                "'#autoForm input[name=enabled]');return c?c.checked:null}")
            form_text = vt(p, "#autoForm")
            check(f"{w} automation form: Name field focused on open",
                  p.evaluate("()=>document.activeElement.name") == "name"
                  and p.evaluate("()=>!!document.activeElement.closest('#autoForm')"),
                  f"focus={focus(p)}")
            check(f"{w} automation form: switched-on unchecked + wording",
                  enabled is False and "starts off" in form_text
                  and box(p, "#autoForm [type=submit]")[1] >= floor,
                  f"enabled={enabled} submit="
                  f"{box(p, '#autoForm [type=submit]')}")
            name = f"Journey brief {w}"
            p.locator("#autoForm input[name=name]").fill(name)
            p.locator("#autoForm [type=submit]").click()
            p.wait_for_timeout(3000)
            card = p.evaluate(
                "()=>{const c=[...document.querySelectorAll('#autoList .hub-card')]"
                f".find(e=>e.innerText.includes({json.dumps(name)}));"
                "if(!c)return null;const t=c.querySelector("
                "'input[data-act=toggle]');"
                "return{text:c.innerText.replace(/\\s+/g,' ').slice(0,160),"
                "checked:t?t.checked:null}}")
            ui_token = p.evaluate(
                "()=>localStorage.getItem('sangam-access-token')")
            astat, autos = base.api(burl, "/api/automations", None,
                                    ui_token or token)
            mine = [a for a in autos.get("automations", autos if isinstance(autos, list) else [])
                    if a.get("name") == name]
            check(f"{w} automation created OFF (card + API), focus kept",
                  card is not None and card["checked"] is False
                  and len(mine) == 1 and mine[0].get("enabled") is False
                  and focus(p)[0] != "BODY",
                  f"card={card} api={mine} astat={astat} keys={list(autos)[:6] if isinstance(autos,dict) else type(autos)} focus={focus(p)}")
            # Cancel path: typed words ask, focus returns to New.
            p.locator("#autoNew").click(); p.wait_for_timeout(800)
            p.locator("#autoForm input[name=name]").fill("Discard me")
            p.locator("#autoFormCancel").click(); p.wait_for_timeout(900)
            dlg = vt(p, "[data-test-id=confirm-overlay]")
            check(f"{w} automation cancel: asks before discard",
                  "Discard" in dlg, f"dialog={dlg[:120]!r} focus={focus(p)}")
            p.evaluate(
                "()=>{const b=[...document.querySelectorAll("
                "'[data-test-id=confirm-overlay] button')]"
                ".find(e=>e.checkVisibility()&&/discard/i.test(e.innerText));"
                "b&&b.click()}")
            p.wait_for_timeout(900)
            check(f"{w} automation discard: form gone, focus on New",
                  p.locator("#autoForm").count() == 0
                  and focus(p)[1] == "autoNew", f"focus={focus(p)}")

            # --- Document create + save + export ---
            palette_open(p, "Documents")
            check(f"{w} documents: New blank target, overflow 0",
                  p.locator("#createNewBtn").is_visible()
                  and box(p, "#createNewBtn")[1] >= floor
                  and overflow(p) == 0,
                  f"new={box(p, '#createNewBtn')}")
            p.locator("#createNewBtn").click(); p.wait_for_timeout(700)
            doc_item = p.locator("[data-newtype=doc]")
            check(f"{w} documents menu: Document item target",
                  doc_item.is_visible()
                  and doc_item.evaluate(
                      "e=>Math.round(e.getBoundingClientRect().height)")
                  >= floor, f"focus={focus(p)}")
            doc_item.click(); p.wait_for_timeout(3000)
            check(f"{w} document created: title focused",
                  focus(p)[1] == "ceTitle", f"focus={focus(p)}")
            title = f"Journey notes {w}"
            p.locator("#ceTitle").fill(title)
            p.locator("#ceContent").fill("# Journey notes\n\nZebra body text.")
            p.wait_for_timeout(700)
            check(f"{w} document edit: Save enabled, target",
                  p.locator("#ceSave").is_enabled()
                  and box(p, "#ceSave")[1] >= floor,
                  f"save={box(p, '#ceSave')}")
            p.locator("#ceSave").click(); p.wait_for_timeout(2500)
            check(f"{w} document saved: Save off again, focus kept",
                  not p.locator("#ceSave").is_enabled()
                  and focus(p)[0] != "BODY", f"focus={focus(p)}")
            p.locator("#ceExport").click(); p.wait_for_timeout(700)
            md = p.locator("[data-export=md]")
            check(f"{w} export menu: Markdown target",
                  md.is_visible() and md.evaluate(
                      "e=>Math.round(e.getBoundingClientRect().height)")
                  >= floor, f"focus={focus(p)}")
            with p.expect_download(timeout=20000) as dl:
                md.click()
            saved = f"/tmp/s127h/doc-{w}.md"; dl.value.save_as(saved)
            p.wait_for_timeout(1200)
            check(f"{w} export md: named file, content, focus kept",
                  title.replace(" ", "_") in dl.value.suggested_filename
                  and "Zebra body text" in Path(saved).read_text()
                  and focus(p)[1] == "ceExport",
                  f"file={dl.value.suggested_filename} focus={focus(p)}")
            p.locator("#ceBack").click(); p.wait_for_timeout(1200)
            check(f"{w} document back: list, focus not lost, overflow 0",
                  p.locator("#createNewBtn").is_visible()
                  and focus(p)[1] == "createNewBtn" and overflow(p) == 0,
                  f"focus={focus(p)}")

            # --- Devices QR state via Settings search ---
            palette_open(p, "Settings")
            p.locator("#spSearchInput").fill("Devices")
            p.wait_for_timeout(1800)
            first = p.evaluate(
                "()=>{const rows=[...document.querySelectorAll("
                "'#spList .sp-setting-row')].filter(e=>e.checkVisibility());"
                "return rows.length?rows[0].innerText.replace(/\\s+/g,' ')"
                ".slice(0,64):''}")
            check(f"{w} settings search Devices: Devices place first",
                  "Devices" in first, f"first={first!r}")
            p.locator("#spSearchInput").focus()
            p.keyboard.press("ArrowDown"); p.wait_for_timeout(500)
            p.keyboard.press("Enter"); p.wait_for_timeout(3500)
            body = vt(p)
            state_words = [s for s in ("QR code", "Pair a new device",
                                       "Turn it on", "same Wi-Fi",
                                       "No pairings waiting")
                           if s in body]
            check(f"{w} devices: QR state in plain words, overflow 0",
                  "Devices & LAN access" in body and len(state_words) >= 2
                  and overflow(p) == 0,
                  f"state={state_words} focus={focus(p)}")
            ctx.close()

            # --- Phone /pair screen states (fresh, pre-auth) ---
            ctx2 = browser.new_context(
                viewport={"width": w, "height": h}, has_touch=mob,
                is_mobile=mob, service_workers="block")
            ctx2.add_init_script(
                f"localStorage.setItem('sangam-api-base',"
                f"{json.dumps(burl + '/api')});")
            index_html = (Path(__file__).resolve().parents[2]
                          / "mainfiles/frontend/index.html").read_text()
            ctx2.route("**/pair", lambda r: r.fulfill(
                status=200, content_type="text/html", body=index_html))
            def _api_route(route):
                from urllib.parse import urlparse
                u = urlparse(route.request.url)
                route.fulfill(response=route.fetch(
                    url=burl + u.path + ("?" + u.query if u.query else "")))
            ctx2.route("**/api/**", _api_route)
            q = ctx2.new_page(); q.set_default_timeout(25000)
            q.on("pageerror", lambda e: errors.append(str(e)))
            q.goto(furl + "/pair", wait_until="domcontentloaded")
            q.locator("[data-pair-connect]").wait_for(
                state="visible", timeout=20000)
            q.wait_for_timeout(800)
            check(f"{w} pair: plain heading, fields, targets, overflow 0",
                  "Connect to your Sangam" in vt(q)
                  and box(q, "#pairDeviceName")[1] >= 44
                  and box(q, "#pairCode")[1] >= 44
                  and box(q, "[data-pair-connect]")[1] >= 44
                  and overflow(q) == 0
                  and focus(q)[1] == ("pairCode" if not mob else ""),
                  f"focus={focus(q)} name={box(q, '#pairDeviceName')} "
                  f"code={box(q, '#pairCode')}")
            q.locator("[data-pair-connect]").click(); q.wait_for_timeout(1200)
            err = vt(q, "[data-pair-error]")
            check(f"{w} pair empty: plain error, focus to first missing",
                  err != "" and focus(q)[1] == "pairCode"
                  and q.evaluate("()=>document.querySelector('#pairCode')"
                                 ".getAttribute('aria-invalid')") == "true",
                  f"err={err!r} focus={focus(q)}")
            q.locator("#pairDeviceName").fill("Journey phone")
            q.locator("#pairCode").fill("000000")
            q.locator("[data-pair-connect]").click(); q.wait_for_timeout(3500)
            err = vt(q, "[data-pair-error]")
            check(f"{w} pair wrong code: plain error, retry possible",
                  err != "" and q.locator("[data-pair-connect]").is_enabled()
                  and focus(q)[0] != "BODY",
                  f"err={err!r} focus={focus(q)}")
            ctx2.close()
        browser.close()
    fe = Path(__file__).resolve().parents[2] / "mainfiles/frontend"
    rx = re.compile(r"(?:^|\n)\s*import\s+(?:[^'\"]*?\sfrom\s*)?['\"](\.[^'\"]+)['\"]"
                    r"|export\s+[^'\"]*?\sfrom\s*['\"](\.[^'\"]+)['\"]")
    seen, stack = set(), [fe / "js/app.js"]
    while stack:
        cur = stack.pop()
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        for mo in rx.finditer(cur.read_text(errors="ignore", encoding="utf-8")):
            stack.append((cur.parent / (mo.group(1) or mo.group(2))).resolve())
    files = list(seen) + [fe / r for r in (
        "index.html", "css/style.css", "assets/fonts/fonts.css",
        "assets/fontawesome/css-subset.min.css", "js/vendor/marked.min.js",
        "js/vendor/purify.min.js", "js/vendor/highlight/github-dark.min.css",
        "manifest.json")]
    total = sum(len(gzip.compress(f.read_bytes(), compresslevel=9, mtime=0))
                for f in files)
    check("first-load gzip <=455000", total <= 455000,
          f"first_load_gz={total} headroom={455000-total}")
    check("no page errors", not errors, "; ".join(errors[:3]))
    failed = [n for n, ok in CHECKS if not ok]
    print(f"RESULT {len(CHECKS)-len(failed)}/{len(CHECKS)} pass", flush=True)
    if failed:
        raise SystemExit(1)

if __name__ == "__main__":
    harness.run = run
    harness.main()
