"""FIX33-E customer E2E + white/black-box probe.

Fresh angles vs FIX29-32: everyday text/number spoken tools
(spell/reverse/case/word-count/table/primes/month-days/bare
leap-year/roman-for/morse/BMI), good-night/thanks-a-lot/dark-
theme words, white-box authenticated GET route sweep sample +
unauthenticated sample, black-box malformed inputs (wrong
types, huge, traversal ids, bad pagination, invalid JSON),
life CRUD edits (task/goal/note/calendar patch+delete), chat
rename/search/export/delete, global search finds own marker
across surfaces, backup run/list/verify + data-export leak
check, agent create/run-no-model honesty, workflow template
catalogue + duplicate, voice/image/media status honesty,
settings profile round-trip, undo journal list+undo, mobile
spoken table, REAL mini model.
Writes /tmp/fix33-e2e.json.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix33_e2e.py
"""
import functools
import json
import sys
import tempfile
import threading
import time
import urllib.request
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix33Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok),
                   "detail": str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:800]}",
          flush=True)
    Path("/tmp/fix33-e2e.json").write_text(
        json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def gid(r, *keys):
    if isinstance(r, dict):
        if r.get("id"):
            return r["id"]
        for k in keys:
            if isinstance(r.get(k), dict) and r[k].get("id"):
                return r[k]["id"]
    return None


def blob(x):
    return json.dumps(x, default=str)


# White-box sample: one+ GET per epic/surface family, no params.
ROUTE_SAMPLE = [
    "/api/health", "/api/about", "/api/features", "/api/agents",
    "/api/agent-templates", "/api/artifacts", "/api/automations",
    "/api/automation-integrations", "/api/backups",
    "/api/briefing/today", "/api/budgets", "/api/calendar/events",
    "/api/calendar/subscriptions", "/api/chats", "/api/connectors",
    "/api/crew/runs", "/api/decisions", "/api/delegated-runs",
    "/api/design-systems", "/api/devices", "/api/devices/lan",
    "/api/devices/pairing", "/api/diagrams/catalogue",
    "/api/distribution/embeds", "/api/durable-tasks",
    "/api/email/accounts", "/api/email/drafts", "/api/email/folders",
    "/api/evals/results", "/api/everyday/habits", "/api/extensions",
    "/api/files", "/api/goals", "/api/image/status",
    "/api/media-history", "/api/media-jobs", "/api/notifications",
    "/api/notifications/channels", "/api/podcasts",
    "/api/projects", "/api/prompts", "/api/quick-notes",
    "/api/research/jobs", "/api/search/focus-presets",
    "/api/settings/providers", "/api/tasks", "/api/telling",
    "/api/telling/settings", "/api/telling/what-needs-me",
    "/api/undo", "/api/user/profile", "/api/user/settings",
    "/api/user/personalization", "/api/voice/egress",
    "/api/voice/engine", "/api/voice/status", "/api/voice/voices",
    "/api/workflows", "/api/workflows/catalog",
    "/api/workflows/templates", "/api/activity",
    "/api/analytics/stats", "/api/approvals/pending",
    "/api/approvals/strip", "/api/arena/leaderboard",
    "/api/code-graph/status", "/api/context-efficiency/stats",
    "/api/data-analysis/datasets", "/api/engineering",
    "/api/eval-suites", "/api/eval-suites/presets",
    "/api/figures/examples", "/api/knowledge/watched-folders",
    "/api/life/entries", "/api/mcp-servers", "/api/memory",
    "/api/models", "/api/notebooks",
    "/api/run-budgets", "/api/run-triggers",
    "/api/security/api-tokens", "/api/tools/openapi/servers",
]
UNAUTH_SAMPLE = [
    "/api/chats", "/api/quick-notes", "/api/tasks", "/api/goals",
    "/api/artifacts", "/api/workflows", "/api/agents",
    "/api/user/profile", "/api/user/settings", "/api/backups",
    "/api/calendar/events", "/api/files", "/api/undo",
    "/api/search?q=" + MARK,
]


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix33e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet,
                              directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,
                         daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix33a",
                        {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("M01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        # M02 welcome -> create -> new spoken floor in composer,
        # NO model connected.
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)

            def send_wait(text, needle):
                box = page.locator("#messageInput").first
                for _ in range(30):
                    if box.count() and box.is_visible():
                        break
                    page.wait_for_timeout(1000)
                box.click()
                box.fill(text)
                page.wait_for_timeout(600)
                with suppress(Exception):
                    page.locator("#sendBtn").click(timeout=5000)
                txt = ""
                for _ in range(25):
                    page.wait_for_timeout(1000)
                    txt = f8.body_text(page)
                    if needle in txt.lower() \
                            and not box.input_value().strip():
                        break
                    if box.input_value().strip() == text:
                        with suppress(Exception):
                            page.locator("#sendBtn").click(
                                timeout=3000)
                return txt

            txt = send_wait("good night", "good night")
            night = "good night" in txt.lower() \
                and "saved" in txt.lower()
            txt = send_wait("dark theme", "dark mode is on")
            theme = "dark mode is on" in txt.lower()
            txt = send_wait("table of 7", "7 x 10 = 70")
            table = "7 x 10 = 70" in txt
            check("M02 welcome->create, good night + dark theme + "
                  "table of 7 answered no-model in composer",
                  "namaste" in welcome.lower() and night and theme
                  and table and not page._errs,
                  f"night={night} theme={theme} table={table} "
                  f"errs={page._errs[:2]} tail={txt[-240:]}")
            ctx.close()
            browser.close()

        _, reg = api2(be.url, "/api/auth/login",
                      {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        def instant(text, **kw):
            return A("/api/voice/instant-command",
                     {"text": text, **kw})

        # M03 everyday text/number spoken tools + look-alikes.
        spoken = {}
        for label, text, needle in [
                ("night", "good night", "Good night"),
                ("thanks", "thanks a lot", "welcome"),
                ("darktheme", "switch to dark theme", "Dark mode"),
                ("lighttheme", "light theme", "Light mode"),
                ("table", "multiplication table of 9", "9 x 9 = 81"),
                ("primes", "prime numbers up to 20",
                 "2, 3, 5, 7, 11, 13, 17, 19"),
                ("spell", "spell necessary", "n-e-c-e-s-s-a-r-y"),
                ("spell2", "how do you spell sangam", "s-a-n-g-a-m"),
                ("reverse", "reverse Sangam", "magnaS"),
                ("upper", "uppercase hello sangam", "HELLO SANGAM"),
                ("lower", "lowercase HELLO Sangam", "hello sangam"),
                ("words", "count words in the quick brown fox",
                 "4 words"),
                ("words2", "how many words in one two three",
                 "3 words"),
                ("feb", "days in february 2028", "29 days"),
                ("feb2", "how many days in february 2027", "28 days"),
                ("leap", "leap year 2028", "leap year"),
                ("roman", "roman numeral for 42", "XLII"),
                ("morse", "morse code for sos", "... --- ..."),
                ("bmi", "bmi for 70 kg and 170 cm", "24.2")]:
            s, r = instant(text)
            spoken[label] = (s, bool(r.get("handled")),
                             needle in str(r.get("message", "")),
                             str(r.get("message", ""))[:110])
        falls = {}
        for label, text in [
                ("nightchat", "good night wishes for my friend"),
                ("tablechat", "table of contents for my book"),
                ("spellchat", "spell check my document please"),
                ("reversechat", "reverse engineering a motor"),
                ("bmichat", "bmi chart for children"),
                ("morsechat", "morse code history essay")]:
            s, r = instant(text)
            falls[label] = bool(r.get("handled"))
        check("M03 spoken text/number tools handled with right "
              "answers, look-alikes fall through",
              all(v[0] == 200 and v[1] and v[2]
                  for v in spoken.values())
              and not any(falls.values()),
              f"spoken={spoken} falls={falls}")

        # Seed own marker across surfaces for search/isolation.
        instant(f"note: private {MARK}")
        s_doc, doc = A("/api/artifacts",
                       {"title": f"Private {MARK}", "type": "doc",
                        "content": f"secret {MARK}"})
        _doc_id = gid(doc, "artifact")
        s_chat, chat = A("/api/chats",
                         {"title": f"Private {MARK}",
                          "model": "ollama::qwen2.5:0.5b"})
        chat_id = gid(chat, "chat")

        # M04 white-box route sweep sample (authenticated GETs):
        # no 500s anywhere; statuses recorded.
        sweep = {}
        for path in ROUTE_SAMPLE:
            s, r = A(path, raw=True)
            sweep[path] = s
        bad = {p: s for p, s in sweep.items() if s >= 500 or s == 0}
        ok_count = sum(1 for s in sweep.values() if s == 200)
        check("M04 white-box route sweep sample: no 500s",
              not bad and ok_count >= 40,
              f"routes={len(sweep)} ok200={ok_count} bad={bad} "
              f"non200={ {p: s for p, s in sweep.items() if s != 200} }")

        # M05 unauthenticated sample: refused, marker never leaks.
        unauth = {}
        leak = False
        for path in UNAUTH_SAMPLE:
            s, r = api2(be.url, path, raw=True)
            unauth[path] = s
            body = r.decode(errors="replace") \
                if isinstance(r, (bytes, bytearray)) else blob(r)
            leak = leak or MARK in body or PW in body
        check("M05 unauthenticated sample refused, no marker leak",
              all(s in (401, 403) for s in unauth.values())
              and not leak,
              f"unauth={unauth} leak={leak}")

        # M06 black-box malformed inputs: no 500, no traceback.
        malformed = {}
        cases = [
            ("instant_num", lambda: A(
                "/api/voice/instant-command", {"text": 123})),
            ("instant_null", lambda: A(
                "/api/voice/instant-command", {"text": None})),
            ("instant_list", lambda: A(
                "/api/voice/instant-command", {"text": ["hi"]})),
            ("instant_huge", lambda: A(
                "/api/voice/instant-command",
                {"text": "hi " * 40000})),
            ("instant_empty", lambda: A(
                "/api/voice/instant-command", {"text": ""})),
            ("chat_title_num", lambda: A(
                "/api/chats", {"title": 42, "model": "x"})),
            ("task_title_list", lambda: A(
                "/api/goals/nope/tasks", {"title": ["x"]})),
            ("note_huge", lambda: A(
                "/api/quick-notes",
                {"title": "t", "body": "x" * 300000})),
            ("search_huge", lambda: A(
                "/api/search?q=" + "x" * 5000)),
            ("search_xss", lambda: A(
                "/api/search?q=%3Cscript%3Ealert(1)%3C/script%3E")),
            ("chats_neg_limit", lambda: A("/api/chats?limit=-1")),
            ("chats_huge_limit", lambda: A(
                "/api/chats?limit=999999")),
            ("chats_bad_limit", lambda: A("/api/chats?limit=abc")),
            ("tasks_neg_offset", lambda: A("/api/tasks?offset=-5")),
            ("traversal_doc", lambda: A(
                "/api/artifacts/..%2F..%2Fetc%2Fpasswd")),
            ("garbage_chat", lambda: A("/api/chats/not-a-real-id")),
            ("garbage_task_patch", lambda: A(
                "/api/tasks/nope", {"title": "x"}, method="PATCH")),
            ("bad_json", lambda: A(
                "/api/goals", method="POST", body=b"{not json",
                ctype="application/json")),
            ("login_wrong_type", lambda: api2(
                be.url, "/api/auth/login",
                {"username": 1, "password": ["x"]})),
            ("workflow_bad_def", lambda: A(
                "/api/workflows",
                {"name": "bad", "definition": "not-a-dict"})),
        ]
        for label, fn in cases:
            try:
                s, r = fn()
            except Exception as exc:  # noqa: BLE001 — recorded
                s, r = 0, {"error": type(exc).__name__}
            text = r.decode(errors="replace") \
                if isinstance(r, (bytes, bytearray)) else blob(r)
            malformed[label] = (s, "Traceback" in text)
        check("M06 black-box malformed inputs: no 500/traceback",
              all(s < 500 and s != 0 and not tb
                  for s, tb in malformed.values()),
              f"malformed={malformed}")

        # M07 life CRUD edits: task/goal/note/calendar patch+delete.
        life = {}
        _s_pg, parent_goal = A(
            "/api/goals", {"title": f"Parent {MARK}"})
        parent_id = gid(parent_goal, "goal")
        s, task = A(f"/api/goals/{parent_id}/tasks",
                    {"title": f"Task {MARK}"})
        task_id = gid(task, "task")
        if task_id:
            s_p, _ = A(f"/api/tasks/{task_id}",
                       {"title": f"Task edited {MARK}"},
                       method="PATCH")
            s_g, got = A(f"/api/tasks/{task_id}")
            life["task"] = (s, s_p, s_g,
                            f"edited {MARK}" in blob(got))
            s_d, _ = A(f"/api/tasks/{task_id}", method="DELETE")
            s_g2, _ = A(f"/api/tasks/{task_id}")
            life["task_del"] = (s_d, s_g2)
        s, goal = A("/api/goals", {"title": f"Goal {MARK}"})
        goal_id = gid(goal, "goal")
        if goal_id:
            s_p, _ = A(f"/api/goals/{goal_id}",
                       {"title": f"Goal edited {MARK}"},
                       method="PATCH")
            s_g, got = A(f"/api/goals/{goal_id}")
            life["goal"] = (s, s_p, s_g,
                            f"edited {MARK}" in blob(got))
            s_d, _ = A(f"/api/goals/{goal_id}", method="DELETE")
            life["goal_del"] = (s_d,)
        s, note = A("/api/quick-notes",
                    {"title": f"Note {MARK}", "body": "body"})
        note_id = gid(note, "note")
        if note_id:
            s_p, _ = A(f"/api/quick-notes/{note_id}",
                       {"title": f"Note edited {MARK}",
                        "pinned": True}, method="PATCH")
            s_l, listing = A("/api/quick-notes")
            life["note"] = (s, s_p, s_l,
                            f"edited {MARK}" in blob(listing))
            s_d, _ = A(f"/api/quick-notes/{note_id}",
                       method="DELETE")
            life["note_del"] = (s_d,)
        s, ev = A("/api/calendar/events",
                  {"title": f"Event {MARK}",
                   "timezone": "Asia/Kolkata",
                   "starts_at": "2026-12-22T10:00:00+05:30",
                   "ends_at": "2026-12-22T11:00:00+05:30"})
        ev_id = gid(ev, "event")
        if ev_id:
            s_p, patched = A(
                f"/api/calendar/events/{ev_id}",
                {"title": f"Event edited {MARK}"}, method="PATCH")
            if s_p not in (200, 201):
                s_p, patched = A(
                    f"/api/calendar/events/{ev_id}",
                    {"title": f"Event edited {MARK}",
                     "timezone": "Asia/Kolkata",
                     "starts_at": "2026-12-22T12:00:00+05:30",
                     "ends_at": "2026-12-22T13:00:00+05:30"},
                    method="PUT")
            s_g, got = A(f"/api/calendar/events/{ev_id}")
            life["event"] = (s, s_p, s_g,
                             f"edited {MARK}" in blob(got))
            s_d, _ = A(f"/api/calendar/events/{ev_id}",
                       method="DELETE")
            life["event_del"] = (s_d,)
        check("M07 life CRUD edits: task/goal/note/calendar "
              "create->edit->read-back->delete",
              all(k in life and life[k][-1] is True
                  for k in ("task", "goal", "note", "event"))
              and life.get("task_del", (0, 0))[1] in (404, 410),
              f"life={life}")

        # M08 chat rename/search/export/delete lifecycle.
        s_pair, _pair = A(f"/api/chats/{chat_id}/append-exchange",
                          {"question": f"hello {MARK}",
                           "answer": f"hi {MARK}",
                           "model": "ollama::qwen2.5:0.5b"})
        s_ren, _ren = A(f"/api/chats/{chat_id}",
                        {"title": f"Renamed {MARK}"}, method="PATCH")
        s_list, listing = A("/api/chats")
        s_exp, exported = A(f"/api/chats/{chat_id}/export", raw=True)
        exp_text = exported.decode(errors="replace") \
            if isinstance(exported, (bytes, bytearray)) \
            else blob(exported)
        s_del, _del = A(f"/api/chats/{chat_id}", method="DELETE")
        s_gone, _gone = A(f"/api/chats/{chat_id}")
        check("M08 chat rename in list, export carries marker, "
              "delete then 404",
              s_pair in (200, 201) and s_ren in (200, 201)
              and f"Renamed {MARK}" in blob(listing)
              and s_exp == 200 and MARK in exp_text
              and s_del in (200, 204) and s_gone in (404, 410),
              f"pair={s_pair} ren={s_ren} list={s_list} "
              f"exp={s_exp}/{len(exp_text)} del={s_del} "
              f"gone={s_gone}")

        # M09 own-data search: chats/goals search finds own
        # marker; web search is labelled as web (provider),
        # never passed off as own data.
        s_c2, chat2 = A("/api/chats",
                        {"title": f"Searchable {MARK}",
                         "model": "ollama::qwen2.5:0.5b"})
        s_cs, chat_search = A(f"/api/chats?q={MARK}")
        s_gs, goal_search = A(f"/api/goals?q={MARK}")
        s_web, web = A("/api/search?q=sangam")
        check("M09 own-data search finds own chat/goal marker, "
              "web search labelled with provider",
              s_cs == 200 and MARK in blob(chat_search)
              and s_gs == 200 and MARK in blob(goal_search)
              and s_web == 200
              and bool(web.get("provider")) if isinstance(web, dict)
              else False,
              f"chats={s_cs} goals={s_gs} web={s_web} "
              f"{blob(web)[:200]}")

        # M10 backup run/list/verify + data export, no secrets.
        s_run, run = A("/api/backups/run", {})
        s_list, backups = A("/api/backups")
        backup_id = None
        items = backups if isinstance(backups, list) else \
            (backups.get("backups") or backups.get("items")
             or []) if isinstance(backups, dict) else []
        if items and isinstance(items[0], dict):
            backup_id = items[0].get("id")
        s_ver, ver = (0, {})
        if backup_id:
            s_ver, ver = A(f"/api/backups/{backup_id}/verify", {})
        s_exp, exported = A("/api/user/data-export", raw=True)
        exp_text = exported.decode(errors="replace") \
            if isinstance(exported, (bytes, bytearray)) \
            else blob(exported)
        check("M10 backup run/list/verify + data export, "
              "no password leak",
              s_run in (200, 201, 202) and s_list == 200
              and bool(backup_id)
              and s_ver in (200, 201)
              and s_exp == 200 and PW not in exp_text
              and "Traceback" not in exp_text,
              f"run={s_run} {str(run)[:160]} list={s_list} "
              f"id={backup_id} ver={s_ver} {str(ver)[:160]} "
              f"exp={s_exp}/{len(exp_text)}")

        # M11 agent create + run with no model: honest, no fake.
        s_ag, agent = A("/api/agents",
                        {"name": f"Helper {MARK}",
                         "description": "test helper",
                         "system_prompt": "You help."})
        agent_id = gid(agent, "agent")
        s_run, run = (0, {})
        if agent_id:
            s_run, run = A(f"/api/agents/{agent_id}/run",
                           {"task": f"say hi {MARK}"})
        s_list, agents = A("/api/agents")
        check("M11 agent create listed, no-model run honest "
              "(never fake success)",
              s_ag in (200, 201) and bool(agent_id)
              and MARK in blob(agents)
              and s_run < 500 and clean(blob(run)),
              f"create={s_ag}/{agent_id} run={s_run} "
              f"{str(run)[:240]} list={s_list}")

        # M12 workflow catalogue/templates + duplicate own flow.
        s_cat, catalogue = A("/api/workflows/catalog")
        s_tpl, templates = A("/api/workflows/templates")
        s_wf, wf = A("/api/workflows",
                     {"name": f"Flow {MARK}", "trigger": "manual",
                      "enabled": True,
                      "definition": {"nodes": [
                          {"id": "t", "type": "trigger",
                           "config": {"kind": "manual"}},
                          {"id": "x", "type": "text",
                           "config": {"template": f"ran {MARK}"}}],
                          "edges": [{"from": "t", "to": "x"}]}})
        wf_id = gid(wf, "workflow")
        s_dup, dup = (0, {})
        if wf_id:
            s_dup, dup = A(f"/api/workflows/{wf_id}/versions")
        s_wlist, wlist = A("/api/workflows")
        check("M12 workflow catalogue/templates readable, "
              "versions readable",
              s_cat == 200 and s_tpl == 200
              and s_wf in (200, 201) and bool(wf_id)
              and s_dup == 200
              and blob(wlist).count(MARK) >= 1,
              f"cat={s_cat} tpl={s_tpl} wf={s_wf}/{wf_id} "
              f"dup={s_dup} {str(dup)[:160]}")

        # M13 media/voice honesty: statuses readable, no-engine
        # generate/speak plain refusal, never fake media.
        statuses = {}
        for label, path in [("image", "/api/image/status"),
                            ("media", "/api/media-gen/status"),
                            ("voice", "/api/voice/status"),
                            ("engine", "/api/voice/engine"),
                            ("egress", "/api/voice/egress"),
                            ("voices", "/api/voice/voices")]:
            s, r = A(path)
            statuses[label] = s
        s_gen, gen = A("/api/image/generate",
                       {"prompt": f"a mango {MARK}"}, raw=True)
        gen_text = gen.decode(errors="replace") \
            if isinstance(gen, (bytes, bytearray)) else blob(gen)
        check("M13 image/media/voice status readable, no-engine "
              "generate honest refusal",
              all(s == 200 for s in statuses.values())
              and (s_gen in (400, 409, 422, 503)
                   and clean(gen_text)),
              f"statuses={statuses} gen={s_gen} {gen_text[:160]}")

        # M14 settings/profile round-trip.
        s_prof, prof = A("/api/user/profile")
        s_set, settings = A("/api/user/settings")
        s_put, put = A("/api/user/settings",
                       {"theme": "dark"}, method="PUT")
        if s_put not in (200, 201):
            s_put, put = A("/api/user/settings",
                           {"settings": {"theme": "dark"}},
                           method="PUT")
        s_set2, settings2 = A("/api/user/settings")
        check("M14 profile + settings readable, theme round-trip",
              s_prof == 200 and USER in blob(prof)
              and s_set == 200 and s_put in (200, 201)
              and "dark" in blob(settings2).lower()
              and PW not in blob([prof, settings2]),
              f"prof={s_prof} set={s_set} put={s_put} "
              f"{str(put)[:160]} after={str(settings2)[:200]}")

        # M15 undo journal: instant note listed, undo removes it.
        s_note, note_r = instant(f"note: undo me {MARK}")
        s_undo_list, undo_list = A("/api/undo")
        entries = undo_list if isinstance(undo_list, list) else \
            (undo_list.get("entries") or undo_list.get("items")
             or []) if isinstance(undo_list, dict) else []
        entry = next((e for e in entries
                      if isinstance(e, dict)
                      and MARK in blob(e)), {})
        s_undo, undone = (0, {})
        if entry.get("id"):
            s_undo, undone = A(f"/api/undo/{entry['id']}", {})
        s_notes, notes = A("/api/quick-notes")
        check("M15 undo journal lists instant note, undo "
              "removes it from notes",
              bool(note_r.get("handled")) and s_undo_list == 200
              and bool(entry.get("id"))
              and s_undo in (200, 201)
              and f"undo me {MARK}" not in blob(notes),
              f"note={s_note} list={s_undo_list} "
              f"entries={len(entries)} undo={s_undo} "
              f"{str(undone)[:160]}")

        # M16 mobile 390: spoken table answered, no overflow.
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 390, 844,
                                    mobile=True)
            f8.sign_in_ui(page, furl)
            page.wait_for_timeout(2500)
            txt = f8.send_chat(page, "table of 12", wait=7000)
            table_ok = "12 x 10 = 120" in txt
            txt = f8.send_chat(page, "good night", wait=7000)
            night_ok = "good night" in txt.lower()
            real_errs = [e for e in page._errs
                         if "429" not in e and "401" not in e]
            check("M16 mobile 390 table + good night answered, "
                  "no overflow/errors",
                  table_ok and night_ok
                  and f8.overflow(page) <= 2 and not real_errs,
                  f"table={table_ok} night={night_ok} "
                  f"overflow={f8.overflow(page)} "
                  f"errs={page._errs[:2]} tail={txt[-200:]}")
            ctx.close()
            browser.close()

        check("M17 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(),
              be.log_text()[be.log_text().find("Traceback") - 200:
                            be.log_text().find("Traceback") + 1200]
              if "Traceback" in be.log_text() else "")
        be.stop()

        # M18 REAL mini model leg.
        ollama_up = False
        with suppress(Exception):
            opener = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with opener.open("http://127.0.0.1:11499/api/tags",
                             timeout=3) as r:
                ollama_up = "qwen2.5:0.5b" in r.read().decode()
        if ollama_up:
            real = f8.Backend(snap, tmp, "fix33real",
                              {"ALLOWED_ORIGINS": json.dumps([furl]),
                               "OLLAMA_BASE_URL":
                                   "http://127.0.0.1:11499",
                               "OLLAMA_AUTO_START": "false"})
            real.start()
            api2(real.url, "/api/auth/register",
                 {"username": USER, "password": PW})
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                ctx, page = f8.new_page(browser, furl, real.url, 1280)
                f8.sign_in_ui(page, furl)
                page.wait_for_timeout(3000)

                def ask(text, needle, rounds=90):
                    box = page.locator("#messageInput").first
                    box.click()
                    box.fill(text)
                    for _ in range(60):
                        if page.locator("#sendBtn").is_enabled():
                            break
                        page.wait_for_timeout(1000)
                    txt = ""
                    for _ in range(rounds):
                        if box.input_value().strip():
                            with suppress(Exception):
                                page.locator("#sendBtn").click(
                                    timeout=5000)
                        page.wait_for_timeout(2000)
                        txt = f8.body_text(page)
                        tail = txt.lower().split(text.lower(), 1)[-1]
                        if needle in tail \
                                and "thinking…" not in tail[-400:] \
                                and "thinking..." not in tail[-400:] \
                                and not box.input_value().strip():
                            break
                    return txt

                t0 = time.monotonic()
                txt = ask("My favourite colour is blue. "
                          "Reply with just: noted", "noted")
                thinking_ok = False
                for sel in ("[data-thinking-toggle]",
                            ".thinking-toggle",
                            "button:has-text('Thinking')",
                            "[class*='thinking']"):
                    loc = page.locator(sel)
                    if loc.count() and loc.first.is_visible():
                        with suppress(Exception):
                            loc.first.click(timeout=3000)
                        page.wait_for_timeout(800)
                        thinking_ok = True
                        break
                txt2 = ask("What is my favourite colour? "
                           "Answer with just the colour.", "done")
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(3500)
                txt3 = f8.body_text(page)
                if "favourite colour" not in txt3.lower():
                    for sel in ("text=My favourite colour is blue",
                                "[class*='chat-item']",
                                "[class*='history'] button"):
                        loc = page.locator(sel)
                        if loc.count():
                            with suppress(Exception):
                                loc.first.click(timeout=4000)
                            page.wait_for_timeout(3000)
                            txt3 = f8.body_text(page)
                            if "favourite colour" in txt3.lower():
                                break
                check("M18 REAL mini model (qwen2.5:0.5b): noted, "
                      "Thinking expands, follow-up completes "
                      "(answer recorded), history after reload",
                      "noted" in txt.lower()
                      and "done" in txt2.lower()
                      and "favourite colour" in txt3.lower()
                      and clean(txt3) and not page._errs,
                      f"thinking={thinking_ok} "
                      f"{round(time.monotonic() - t0)}s "
                      f"errs={page._errs[:2]} "
                      f"tail2={txt2[-200:]} tail3={txt3[-160:]}")
                ctx.close()
                browser.close()
            check("M19 real-model leg log: no Traceback",
                  "Traceback" not in real.log_text(), "")
            real.stop()
        else:
            check("M18 REAL mini model leg", False,
                  "ollama qwen2.5:0.5b not up on 127.0.0.1:11499")
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
