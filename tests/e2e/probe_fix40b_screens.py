"""FIX40-C probe B: seeded records + opened create/add forms + settings
sections + auth screens, same AUDIT as probe_fix40_screens."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix40_screens as f40
from playwright.sync_api import sync_playwright
login, open_tool, TOOLS = f29.login, f29.open_tool, f29.TOOLS
AUDIT = f40.AUDIT

def show(label, r):
    keep = {k: v for k, v in r.items() if v and k not in ("title", "landmarks")}
    if keep:
        print(f"== {label} {json.dumps(keep)}", flush=True)

def run(furl, burl):
    st, reg = base.api(burl, "/api/auth/register",
                       {"username": "fix40seed", "password": "Probe-Test-Password-123"})
    token = reg.get("token") or reg.get("access_token") if isinstance(reg, dict) else None
    if not token:
        st, reg = base.api(burl, "/api/auth/login",
                           {"username": "fix40seed", "password": "Probe-Test-Password-123"})
        token = reg.get("token") or reg.get("access_token") if isinstance(reg, dict) else None
    print("auth", st, bool(token), flush=True)
    seeds = [
        ("/api/prompts", {"title": "Weekly report", "body": "Hello {{name}}", "category": "general"}),
        ("/api/projects", {"name": "Shop accounts", "instructions": "Keep it simple."}),
        ("/api/automations", {"name": "Morning note", "trigger": "schedule", "action": "notify",
                              "config": {"cron": "0 9 * * *", "message": "Hi"}, "enabled": False}),
        ("/api/agents", {"name": "Helper", "instructions": "Help."}),
        ("/api/documents", {"title": "Meeting notes", "content": "Body text."}),
        ("/api/workflows", {"name": "Invoice flow"}),
        ("/api/notes", {"title": "Shopping list", "content": "Milk"}),
        ("/api/calendar/events", {"title": "Dentist", "starts_at": "2026-12-20T10:00:00",
                                  "ends_at": "2026-12-20T11:00:00"}),
        ("/api/tasks", {"title": "Pay rent", "priority": "high"}),
        ("/api/goals", {"title": "Learn English"}),
    ]
    for path, data in seeds:
        st, r = base.api(burl, path, data, token=token or None)
        print("seed", path, st, flush=True)
    widths = [int(w) for w in os.environ.get("F40_W", "390,1440").split(",")]
    only = os.environ.get("F40_ONLY", "")
    tools = [t for t in TOOLS if not only or t in only.split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 900},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            # auth screens before login
            p.goto(furl, wait_until="domcontentloaded", timeout=60000)
            p.wait_for_timeout(1500)
            show(f"{w} welcome", p.evaluate(AUDIT))
            try:
                p.get_by_role("button", name="Begin").click(); p.wait_for_timeout(600)
                show(f"{w} login", p.evaluate(AUDIT))
            except Exception as e:
                print("begin err", str(e)[:100])
            login(p, furl, user="fix40seed")
            show(f"{w} chat-seeded", p.evaluate(AUDIT))
            for tool in tools:
                try:
                    if not open_tool(p, tool):
                        continue
                    p.wait_for_timeout(600)
                    show(f"{w} {tool} seeded", p.evaluate(AUDIT))
                    # open first create/add/connect form-ish buttons
                    labels = p.evaluate("""() => {
                      const root=document.querySelector('#toolViewBody');
                      if(!root) return [];
                      const out=[];
                      for(const b of root.querySelectorAll('button')){
                        const r=b.getBoundingClientRect();
                        if(r.width===0||b.disabled) continue;
                        const t=(b.innerText||b.getAttribute('aria-label')||'').trim();
                        if(/^(\\+\\s*)?(add|new|create|connect|import|upload|link|set up|setup)\\b/i.test(t)
                           && !out.includes(t)) out.push(t);
                        if(out.length>=3) break;
                      }
                      return out;}""")
                    for lab in labels:
                        try:
                            p.evaluate("""(t) => {
                              const root=document.querySelector('#toolViewBody');
                              const b=[...root.querySelectorAll('button')].find(
                                x=>(x.innerText||x.getAttribute('aria-label')||'').trim()===t);
                              b?.click();}""", lab)
                            p.wait_for_timeout(800)
                            show(f"{w} {tool} after '{lab[:34]}'", p.evaluate(AUDIT))
                            p.keyboard.press("Escape"); p.wait_for_timeout(350)
                        except Exception as e:
                            print("click err", w, tool, lab[:30], str(e)[:100])
                except Exception as e:
                    print("err", w, tool, str(e)[:140])
            # settings page sections
            try:
                if open_tool(p, "settings.models"):
                    p.wait_for_timeout(800)
                    secs = p.evaluate("""() => [...document.querySelectorAll(
                      '#toolViewBody [data-settings-section]')].map(e=>e.dataset.settingsSection)""")
                    print(w, "settings sections", secs, flush=True)
                    show(f"{w} settings all", p.evaluate(AUDIT))
            except Exception as e:
                print("settings err", str(e)[:120])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
