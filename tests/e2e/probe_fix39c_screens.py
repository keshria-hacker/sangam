"""FIX39-C probe C: seeded duplicate/long records, dup-name census."""
from __future__ import annotations
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix11_chatbox as harness
import probe_fix29_screens as f29
import probe_fix8_uiux as base
import probe_fix39_screens as f39
from playwright.sync_api import sync_playwright
login, open_tool, TOOLS = f29.login, f29.open_tool, f29.TOOLS
AUDIT = f39.AUDIT

def run(furl, burl):
    st, reg = base.api(burl, "/api/auth/register",
                       {"username": "fix39seed", "password": "Probe-Test-Password-123"})
    token = reg.get("token") if isinstance(reg, dict) else None
    if not token:
        st, reg = base.api(burl, "/api/auth/login",
                           {"username": "fix39seed", "password": "Probe-Test-Password-123"})
        token = reg.get("token") if isinstance(reg, dict) else None
    print("auth", st, bool(token), list(reg)[:8] if isinstance(reg, dict) else reg, flush=True)
    if not token and isinstance(reg, dict):
        token = reg.get("access_token") or reg.get("session_token")
    LONG = "Quarterly planning notes for the whole family and the shop today"
    seeds = []
    for i in range(2):
        seeds += [
            ("/api/prompts", {"title": LONG, "body": "Hello {{name}}", "category": "general"}),
            ("/api/projects", {"name": LONG, "instructions": LONG}),
            ("/api/automations", {"name": LONG, "trigger": "schedule", "action": "notify",
                                  "config": {"cron": "0 9 * * *", "message": "Hi"}, "enabled": False}),
            ("/api/agents", {"name": LONG, "instructions": "Help."}),
            ("/api/documents", {"title": LONG, "content": "Body text."}),
            ("/api/workflows", {"name": LONG}),
            ("/api/notes", {"title": LONG, "content": "Note body."}),
            ("/api/calendar/events", {"title": LONG, "starts_at": "2026-12-20T10:00:00",
                                      "ends_at": "2026-12-20T11:00:00"}),
        ]
    for path, data in seeds:
        st, r = base.api(burl, path, data, token=token or None)
        print("seed", path, st, str(r)[:80], flush=True)
    widths = [int(w) for w in os.environ.get("F39_W", "320,768").split(",")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--no-sandbox"])
        for w in widths:
            c = browser.new_context(viewport={"width": w, "height": 844},
                                    has_touch=w < 500, is_mobile=w < 500,
                                    service_workers="block")
            c.add_init_script(
                f"localStorage.setItem('sangam-api-base',{json.dumps(burl+'/api')});")
            p = c.new_page(); p.set_default_timeout(9000)
            login(p, furl, user="fix39seed")
            print(f"\n### SEED W={w} chat {json.dumps(p.evaluate(AUDIT))}")
            for tool in TOOLS:
                try:
                    if open_tool(p, tool):
                        p.wait_for_timeout(500)
                        r = p.evaluate(AUDIT)
                        keep = {k: v for k, v in r.items() if v}
                        if keep:
                            print(f"== SEED {w} {tool} {json.dumps(keep)}")
                except Exception as e:
                    print("err", w, tool, str(e)[:140])
            c.close()
        browser.close()

if __name__ == "__main__":
    harness.run = run; harness.main()
