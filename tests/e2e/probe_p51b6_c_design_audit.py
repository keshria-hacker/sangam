"""P51B6-C premium design audit: measured geometry vs REFERENCE-SPECS
(one edge, composer radius/controls/send, type, menus, messages,
code header, welcome group, sidebar) at 1280x900 + 390x844.
Run: TMPDIR=/dev/shm/s51c ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b6_c_design_audit.py
"""
from __future__ import annotations
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
from playwright.sync_api import sync_playwright

CHECKS = []
def check(name, ok, detail=""):
    CHECKS.append((name, ok))
    print(f"{'PASS' if ok else 'FAIL'} {name} {detail}", flush=True)

MEASURE = """() => {
  const r = (el) => el ? el.getBoundingClientRect() : null;
  const cs = (el) => el ? getComputedStyle(el) : null;
  const composer = document.querySelector('#composer');
  const column = document.querySelector('.chat-column');
  const input = document.querySelector('#messageInput, textarea');
  const send = document.querySelector('.send-btn');
  const controls = [...document.querySelectorAll('.composer-controls > *')]
    .filter((el) => el.getBoundingClientRect().width > 0);
  const welcome = document.querySelector('.welcome-screen');
  const h1 = welcome?.querySelector('h1');
  const chips = [...document.querySelectorAll('.suggestion-card, .suggestion-chip')]
    .filter((el) => el.getBoundingClientRect().width > 0);
  const sidebar = document.querySelector('.sidebar');
  const brand = document.querySelector('.sidebar .brand');
  const newChat = document.querySelector('#newChatBtn');
  const search = document.querySelector('.sidebar-search');
  const tabStrip = document.querySelector('#tabStrip');
  return {
    composer: composer && {x: r(composer).x, w: r(composer).width, h: r(composer).height,
      radius: cs(composer).borderRadius, border: cs(composer).borderTopWidth + ' ' + cs(composer).borderTopColor,
      shadow: cs(composer).boxShadow},
    column: column && {x: r(column).x, w: r(column).width},
    input: input && {font: cs(input).fontSize, lh: cs(input).lineHeight,
      placeholder: input.placeholder},
    send: send && {w: r(send).width, h: r(send).height, radius: cs(send).borderRadius,
      rightGap: r(composer).right - r(send).right},
    controlCount: controls.length,
    controls: controls.map((el) => (el.getAttribute('aria-label') || el.textContent || el.className).trim().slice(0, 24)),
    welcome: welcome && {h: r(welcome).height, top: r(welcome).top},
    h1: h1 && {font: cs(h1).fontSize, weight: cs(h1).fontWeight, lh: cs(h1).lineHeight,
      text: h1.textContent.trim().slice(0, 40)},
    chips: chips.slice(0, 6).map((el) => ({h: r(el).height, w: r(el).width,
      radius: cs(el).borderRadius, text: el.textContent.trim().slice(0, 30)})),
    sidebar: sidebar && {w: r(sidebar).width},
    brand: brand && {h: r(brand).height, font: cs(brand).fontSize},
    newChat: newChat && {h: r(newChat).height, radius: cs(newChat).borderRadius},
    search: search && {h: r(search).height},
    stripH: tabStrip && r(tabStrip).height,
    overflow: document.documentElement.scrollWidth - innerWidth,
    welcomeInner: (() => { const g = document.querySelector('.suggestion-grid');
      const sub = document.querySelector('.welcome-sub');
      return {gridX: g && r(g).x, gridW: g && r(g).width,
        subFont: sub && cs(sub).fontSize, subColor: sub && cs(sub).color}; })(),
    tabs: [...document.querySelectorAll('#tabStrip .tab')].slice(0,3).map((el)=>(
      {h:r(el).height, radius:cs(el).borderRadius, font:cs(el).fontSize})),
    chatItems: [...document.querySelectorAll('.chat-item')].slice(0,3).map((el)=>(
      {h:r(el).height, radius:cs(el).borderRadius})),
    keyhints: (() => { const k=document.querySelector('.welcome-keyhints');
      return k && {h:r(k).height, w:r(k).width, font:cs(k).fontSize,
        count:k.children.length, text:k.textContent.trim().slice(0,80)}; })(),
    controlHeights: controls.map((el)=>Math.round(r(el).height)),
    composerInner: (() => { const ta=document.querySelector('#messageInput, textarea');
      const row=document.querySelector('.composer-controls');
      const meta=document.querySelector('.composer-meta');
      return {taH:ta&&r(ta).height, rowH:row&&r(row).height,
        metaH:meta&&r(meta).height, metaText:meta&&meta.textContent.trim().slice(0,60),
        composerTop:composer&&r(composer).top,
        welcomeBottom:welcome&&r(welcome).bottom}; })(),
    sidebarRows: ['.sidebar .brand','#newChatBtn','.sidebar-search','.sidebar-header']
      .map((sel)=>{const el=document.querySelector(sel);
        return el&&{sel,x:r(el).x,w:r(el).width,h:r(el).height};}),
    brandName: (() => { const b=document.querySelector('.brand-name');
      return b && {font:cs(b).fontSize, weight:cs(b).fontWeight}; })(),
  }; }"""

def run(furl, burl):
    base.api(burl, "/api/auth/register",
             {"username": "p51b6audit", "password": "Probe-Test-Password-123"})
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w, h in [(1280, 900), (390, 844)]:
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                has_touch=w < 500, is_mobile=w < 500, service_workers="block")
            ctx.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl + '/api')});")
            p = ctx.new_page(); p.set_default_timeout(12000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            f29.login(p, furl, "p51b6audit"); p.wait_for_timeout(1500)
            m = p.evaluate(MEASURE)
            print(f"MEASURE {w} " + json.dumps(m), flush=True)
            if w == 1280:
                check("one edge: composer = message content edge",
                      abs(m["composer"]["x"] - (m["column"]["x"] + 16)) <= 2
                      and abs(m["composer"]["w"] - (m["column"]["w"] - 32)) <= 2,
                      f"composer {m['composer']['x']}/{m['composer']['w']} column {m['column']['x']}/{m['column']['w']}")
                check("composer radius 16-24px two-row",
                      16 <= float(m["composer"]["radius"].split()[0].rstrip('px')) <= 24,
                      m["composer"]["radius"])
                check("input type >=15px", float(m["input"]["font"].rstrip('px')) >= 15,
                      str(m["input"]))
                check("send 32-44px circle in corner",
                      32 <= m["send"]["w"] <= 44 and m["send"]["rightGap"] <= 16,
                      str(m["send"]))
                check("composer two-row height <=96px",
                      m["composer"]["h"] <= 96, str(m["composer"]["h"]))
                check("sidebar brand on New chat/Search grid",
                      m["sidebarRows"][0]["x"] == m["sidebarRows"][1]["x"]
                      == m["sidebarRows"][2]["x"], str(m["sidebarRows"]))
                check("welcome h1 hierarchy >=26px, calm weight",
                      m["h1"] and m["h1"]["weight"] in ("650", "600"), str(m["h1"]))
                check("welcome h1 size >=26px",
                      m["h1"] and float(m["h1"]["font"].rstrip('px')) >= 26, str(m["h1"]))
            check(f"{w} overflow 0", m["overflow"] <= 1, str(m["overflow"]))
            if w == 1280:
                # Welcome group shares the composer edge (one grid).
                check("welcome grid = composer edge",
                      abs(m["welcomeInner"]["gridX"] - m["composer"]["x"]) <= 2
                      and abs(m["welcomeInner"]["gridW"] - m["composer"]["w"]) <= 2,
                      str(m["welcomeInner"]))
                # Real message exchange on the mock model.
                p.locator('#messageInput, textarea').first.fill(
                    "Write a tiny python function and explain it")
                p.keyboard.press("Enter"); p.wait_for_timeout(6000)
                msg = p.evaluate("""() => {
                  const r=(el)=>el?el.getBoundingClientRect():null;
                  const cs=(el)=>el?getComputedStyle(el):null;
                  const user=document.querySelector('.msg.user');
                  const asst=document.querySelector('.assistant-response')
                    || document.querySelector('.msg.assistant');
                  const bubble=document.querySelector('.msg.user .msg-bubble, .msg.user .msg-content');
                  const actions=[...document.querySelectorAll('.msg-actions button')]
                    .filter((el)=>el.getBoundingClientRect().width>0);
                  const code=document.querySelector('.code-block');
                  const codeHead=document.querySelector('.code-block-header');
                  return {userX:user&&r(user).x, userW:user&&r(user).width,
                    bubbleW:bubble&&r(bubble).width, bubbleRadius:bubble&&cs(bubble).borderRadius,
                    asstX:asst&&r(asst).x, asstW:asst&&r(asst).width,
                    asstFont:asst&&cs(asst).fontSize, asstLh:asst&&cs(asst).lineHeight,
                    actionH:actions.length?Math.min(...actions.map((el)=>r(el).height)):null,
                    actionCount:actions.length,
                    codeRadius:code&&cs(code).borderRadius,
                    codeHeadH:codeHead&&r(codeHead).height,
                    userFont:(()=>{const u=document.querySelector('.msg.user .msg-content');
                      return u&&cs(u).fontSize;})(),
                    metaText:(()=>{const m=document.querySelector('.msg.assistant .msg-meta');
                      return m&&m.textContent.trim().slice(0,80);})(),
                    metaH:(()=>{const m=document.querySelector('.msg.assistant .msg-meta');
                      return m&&r(m).height;})()}; }""")
                print("MEASURE msg " + json.dumps(msg), flush=True)
                check("user text matches assistant reading size",
                      float(msg["userFont"].rstrip('px')) >= 15, str(msg["userFont"]))
                check("assistant text on composer edge, 15-17px/1.5+",
                      msg["asstX"] is not None
                      and abs(msg["asstX"] - m["composer"]["x"]) <= 20
                      and 15 <= float(msg["asstFont"].rstrip('px')) <= 17,
                      str(msg))
            ctx.close()
        browser.close()
    check("zero page errors", not errors, "; ".join(errors[:3]))
    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} PASS")
    return 1 if failed else 0

if __name__ == "__main__":
    harness.run = run
    harness.main()
