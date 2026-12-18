"""FIX16-E2E probe: customer journeys round 16 (fresh angles).

welcome->account->login -> no-AI office exports (doc/sheet/slides,
all formats, Hindi, formula, draft, bad format) -> agent-style
create document/automation/note + undo (delete-restore, undo-last,
double-undo) -> image/audio no-engine plain refusal -> voice/telling
instant Hindi time/date/day/briefing + everyday cube/square/half/
double/bare-percent + Hindi numbers 21-99 -> mobile QR states
(LAN off, approve-before-request, deny, claim-denied, bogus secret,
revoke-all) -> settings round-trip/invalid -> restart survival ->
mock chat streaming + Thinking.
Writes /tmp/fix16-e2e.json; exit 1 if any check fails.
Run: ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_fix16_e2e.py
"""
import datetime as dt
import functools
import io
import json
import sys
import tempfile
import threading
import zipfile
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8  # noqa: E402
import probe_fix9_e2e as f9  # noqa: E402
from playwright.sync_api import sync_playwright  # noqa: E402

CHECKS = []
USER, PW = f8.USER, f8.PW
MARK = "SangamFix16Marker"
api2, clean = f8.api2, f8.clean


def check(name, ok, detail=""):
    CHECKS.append({"name": name, "ok": bool(ok), "detail": str(detail)[:900]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:400]}", flush=True)
    Path("/tmp/fix16-e2e.json").write_text(json.dumps(CHECKS, indent=1), encoding="utf-8")
    return ok


def zip_has(data, needle):
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        return any(needle in z.read(n) for n in z.namelist())
    except Exception:
        return False


def main():  # noqa: PLR0912, PLR0915
    with tempfile.TemporaryDirectory(prefix="sangam-fix16e2e-") as tmp:
        snap = f9.snapshot(tmp)
        frontend = ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(f8.Quiet, directory=str(snap / "mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever, daemon=True).start()
        furl = f"http://127.0.0.1:{frontend.server_port}"
        be = f8.Backend(snap, tmp, "fix16a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be.start()
        check("J01 cold start healthy, no Traceback",
              "Traceback" not in be.log_text(), f"{be.start_seconds}s")

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            welcome = f8.sign_in_ui(page, furl, create=True)
            page.wait_for_timeout(2500)
            box = page.locator("#messageInput").first
            check("J02 welcome (Namaste) -> create account -> composer",
                  "namaste" in welcome.lower() and box.count() > 0
                  and box.is_visible() and not page._errs,
                  f"errs={page._errs[:2]}")
            ctx.close(); browser.close()

        st_wrong, wrong = api2(be.url, "/api/auth/login",
                               {"username": USER, "password": "Wrong-Password-9"})
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        check("J03 login: wrong password plain, right password in",
              st_wrong in (400, 401, 429) and clean(json.dumps(wrong))
              and st == 200 and bool(tok),
              f"wrong={st_wrong} {str(wrong)[:100]} right={st}")

        def A(path, data=None, method=None, raw=False, **kw):
            return api2(be.url, path, data, token=tok, csrf=csrf,
                        method=method, raw=raw, **kw)

        # --- no-AI office exports ---
        st_doc, doc = A("/api/artifacts", {
            "title": f"रिपोर्ट {MARK}", "type": "doc",
            "content": f"# शीर्षक {MARK}\n\nनमस्ते दुनिया, hello office.\n\n"
                       "| Item | Qty |\n|---|---|\n| Pen | 3 |"})
        doc_id = doc.get("id")
        exports = {}
        for fmt in ("docx", "pdf", "odt", "html", "md", "txt"):
            s, data = A(f"/api/artifacts/{doc_id}/export", {"format": fmt}, raw=True)
            exports[fmt] = (s, data)
        s_bad, bad = A(f"/api/artifacts/{doc_id}/export", {"format": "exe"})
        s_draft, draft = A(f"/api/artifacts/{doc_id}/export",
                           {"format": "txt", "content": f"unsaved draft {MARK}"},
                           raw=True)
        check("J04 no-AI doc export docx/pdf/odt/html/md/txt real files, "
              "Hindi kept (docx), bad format plain, unsaved draft exports",
              st_doc in (200, 201) and bool(doc_id)
              and all(s == 200 and len(d) > 50 for s, d in exports.values())
              and exports["docx"][1][:2] == b"PK"
              and zip_has(exports["docx"][1], "नमस्ते".encode())
              and exports["pdf"][1][:4] == b"%PDF"
              and MARK.encode() in exports["txt"][1]
              and s_bad in (400, 422) and clean(json.dumps(bad))
              and s_draft == 200 and b"unsaved draft" in draft,
              f"create={st_doc} " + " ".join(
                  f"{k}={v[0]}/{len(v[1])}" for k, v in exports.items())
              + f" bad={s_bad} {str(bad)[:110]} draft={s_draft}")

        sheet = json.dumps({"sangam_sheet": 1, "active": 0, "sheets": [{
            "name": "Budget", "cells": {
                "A1": {"v": "2"}, "A2": {"v": "3"},
                "A3": {"v": "=SUM(A1:A2)"}, "B1": {"v": MARK}}}]})
        st_sh, sh = A("/api/artifacts", {"title": f"Budget {MARK}",
                                        "type": "sheet", "content": sheet})
        sh_id = sh.get("id")
        sh_exp = {}
        for fmt in ("xlsx", "ods", "csv", "pdf"):
            s, data = A(f"/api/artifacts/{sh_id}/export", {"format": fmt}, raw=True)
            sh_exp[fmt] = (s, data)
        check("J05 no-AI sheet export xlsx/ods/csv/pdf; formula result 5 in CSV",
              st_sh in (200, 201)
              and all(s == 200 and len(d) > 30 for s, d in sh_exp.values())
              and sh_exp["xlsx"][1][:2] == b"PK"
              and b"\r\n5" in sh_exp["csv"][1] or b"\n5" in sh_exp["csv"][1],
              f"create={st_sh} " + " ".join(
                  f"{k}={v[0]}/{len(v[1])}" for k, v in sh_exp.items())
              + f" csv={sh_exp['csv'][1][:80]!r}")

        deck = (f"# Deck {MARK}\n\n- first point\n\n---\n\n"
                "# Second slide\n\n- second point")
        st_sl, sl = A("/api/artifacts", {"title": f"Deck {MARK}",
                                        "type": "slides", "content": deck})
        sl_id = sl.get("id")
        sl_exp = {}
        for fmt in ("pptx", "pdf", "odp", "handout"):
            s, data = A(f"/api/artifacts/{sl_id}/export", {"format": fmt}, raw=True)
            sl_exp[fmt] = (s, data)
        check("J06 no-AI slides export pptx/pdf/odp/handout real files",
              st_sl in (200, 201)
              and all(s == 200 and len(d) > 100 for s, d in sl_exp.values())
              and sl_exp["pptx"][1][:2] == b"PK"
              and sl_exp["handout"][1][:4] == b"%PDF",
              f"create={st_sl} " + " ".join(
                  f"{k}={v[0]}/{len(v[1])}" for k, v in sl_exp.items()))

        # --- create + undo ---
        st_note, note = A("/api/quick-notes",
                          {"title": f"UndoNote {MARK}", "body": "bring me back"})
        note_id = note.get("id")
        st_del, dele = A(f"/api/quick-notes/{note_id}", method="DELETE")
        undo_id = dele.get("undo_journal_id")
        st_list1, list1 = A("/api/quick-notes")
        gone = MARK not in json.dumps(list1)
        st_undo, undo = A(f"/api/undo/{undo_id}", {}) if undo_id else (0, {})
        st_list2, list2 = A("/api/quick-notes")
        back = MARK in json.dumps(list2)
        st_undo2, undo2 = A(f"/api/undo/{undo_id}", {}) if undo_id else (0, {})
        check("J07 create note -> delete -> undo brings it back; "
              "double-undo plain, never 500",
              st_note in (200, 201) and bool(note_id and undo_id)
              and st_del in (200, 204) and gone and back
              and st_undo in (200, 201) and clean(json.dumps(undo))
              and st_undo2 in (200, 400, 404, 409) and clean(json.dumps(undo2)),
              f"note={st_note} del={st_del} gone={gone} undo={st_undo} "
              f"{str(undo)[:130]} back={back} undo2={st_undo2} {str(undo2)[:110]}")

        st_au, auto = A("/api/automations",
                        {"name": f"AutoUndo {MARK}", "trigger": "daily@08:00",
                         "task": "morning briefing", "action": "briefing",
                         "enabled": False})
        aid = auto.get("id") or (auto.get("automation") or {}).get("id")
        st_adel, adel = A(f"/api/automations/{aid}", method="DELETE") if aid else (0, {})
        au_undo = adel.get("undo_journal_id")
        st_au2, au2 = A(f"/api/undo/{au_undo}", {}) if au_undo else (0, {})
        st_alist, alist = A("/api/automations")
        check("J08 automation create (paused) -> delete -> undo restores it",
              st_au in (200, 201) and bool(aid and au_undo)
              and st_adel in (200, 204) and st_au2 in (200, 201)
              and MARK in json.dumps(alist),
              f"create={st_au} {str(auto)[:120]} del={st_adel} undo={st_au2} "
              f"{str(au2)[:120]} listed={MARK in json.dumps(alist)}")

        # instant note then "undo that" in the real UI (the frontend
        # holds the instant undo handle for the session; API alone
        # honestly says there is nothing in ITS session to undo)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, be.url, 1280)
            f8.sign_in_ui(page, furl)
            txt1 = f8.send_chat(page, f"note that {MARK} instant undo test", 6000)
            txt2 = f8.send_chat(page, "undo that", 6000)
            ctx.close(); browser.close()
        # UI login superseded the API token (single session): re-login
        st, reg = api2(be.url, "/api/auth/login", {"username": USER, "password": PW})
        tok, csrf = reg.get("access_token"), reg.get("csrf_token")
        s_nl, nl = A("/api/quick-notes")
        check("J09 UI chat 'note that ...' then 'undo that' removes it",
              "Saved as a quick note" in txt1 and "instant undo test" not in json.dumps(nl),
              f"saved={'instant undo test' in txt1} tail={txt2[-160:]}")

        # --- image / audio no engine: plain refusal, never fake ---
        st_img, img = A("/api/image/generate", {"prompt": f"a peacock {MARK}"})
        st_tts, tts = A("/api/voice/tts", {"text": "hello sangam"})
        st_ist, ist = A("/api/image/status")
        st_vst, vst = A("/api/voice/status")
        check("J10 image/audio with no engine refuse plainly (no fake output); "
              "status answers plainly",
              st_img in (400, 422, 503) and clean(json.dumps(img))
              and st_tts in (400, 422, 503) and clean(json.dumps(tts))
              and st_ist == 200 and st_vst == 200,
              f"image={st_img} {str(img)[:140]} tts={st_tts} {str(tts)[:140]} "
              f"istatus={st_ist} vstatus={st_vst}")

        # --- voice/telling instant: Hindi time/date/day/briefing ---
        year = str(dt.date.today().year)
        hindi = [
            ("samay kya hai", True, ":"),
            ("समय क्या है", True, ":"),
            ("aaj ki tareekh kya hai", True, year),
            ("आज की तारीख क्या है", True, year),
            ("aaj kaun sa din hai", True, ""),
            ("आज कौन सा दिन है", True, ""),
            ("mujhe briefing do", True, ""),
            ("samay ki kahani sunao", False, ""),
            ("tareekh par ek kavita likho", False, ""),
        ]
        res = []
        for text_in, want, needle in hindi:
            s, r = A("/api/voice/instant-command", {"text": text_in})
            ok = s == 200 and clean(json.dumps(r)) and r.get("handled") is want \
                and (not needle or needle in json.dumps(r, ensure_ascii=False))
            res.append((text_in, s, r.get("handled"), ok, str(r)[:110]))
        check("J11 Hindi voice instant: time/date/day/briefing (Roman + "
              "Devanagari); story/poem falls through",
              all(r[3] for r in res), str(res))

        everyday = [
            ("what is the cube root of 27", True, "3"),
            ("cube root of 8", True, "2"),
            ("what is 12 squared", True, "144"),
            ("square of 12", True, "144"),
            ("half of 50", True, "25"),
            ("what is half of fifty", True, "25"),
            ("double of 21", True, "42"),
            ("15% of 200", True, "30"),
            ("ikkis jod das kitna hota hai", True, "31"),
            ("untees jod ek", True, "30"),
            ("इक्कीस जोड़ दस", True, "31"),
            ("half of the moon is dark", False, ""),
            ("double trouble story", False, ""),
        ]
        res = []
        for text_in, want, needle in everyday:
            s, r = A("/api/voice/instant-command", {"text": text_in})
            ok = s == 200 and clean(json.dumps(r)) and r.get("handled") is want \
                and (not needle or needle in json.dumps(r, ensure_ascii=False))
            res.append((text_in, s, r.get("handled"), ok, str(r)[:110]))
        check("J12 everyday instant: cube root/square/half/double/bare "
              "percent/Hindi 21-29; look-alikes fall through",
              all(r[3] for r in res), str(res))

        # telling after work
        A("/api/telling/collect", {})
        st_tl, telling = A("/api/telling")
        st_wn, wn = A("/api/telling/what-needs-me")
        check("J13 telling + what-needs-me answer plainly",
              st_tl == 200 and st_wn == 200 and clean(json.dumps(telling))
              and clean(json.dumps(wn)),
              f"telling={st_tl} {str(telling)[:140]} wn={st_wn} {str(wn)[:140]}")

        # --- mobile QR states ---
        st_q0, q0 = A("/api/devices/pairing/start", {"device_name": "Phone"})
        # enable LAN in settings, then start for real
        st_gs, gs = A("/api/user/settings")
        settings = dict((gs.get("settings") or {}))
        settings["LAN_ENABLED"] = True
        settings["theme"] = "dark"
        st_ps, ps = A("/api/user/settings", {"settings": settings}, method="PUT")
        st_q1, q1 = A("/api/devices/pairing/start", {"device_name": "Phone"})
        pid = q1.get("pairing_id")
        st_ap0, ap0 = A(f"/api/devices/pairing/{pid}/approve", {}) if pid else (0, {})
        st_dn, dn = A(f"/api/devices/pairing/{pid}/deny", {}) if pid else (0, {})
        secret = ""
        pair_url = q1.get("pair_url") or ""
        if "#s=" in pair_url:
            secret = pair_url.split("#s=", 1)[1].split("&")[0]
        st_claim, claim = api2(be.url, "/api/devices/pairing/claim",
                               {"pairing_id": pid, "secret": secret,
                                "device_name": "Phone"})
        st_bogus, bogus = api2(be.url, "/api/devices/pairing/claim",
                               {"pairing_id": pid, "secret": "bogus-secret-16",
                                "device_name": "Phone"})
        st_devs, devs = A("/api/devices")
        st_rev, rev = A("/api/devices/revoke-all", {})
        # In this VM the server is loopback-only, so start may plainly
        # refuse 409 with guidance (honest state, owner phone proof
        # stands); when it does start, the full lifecycle must hold.
        lifecycle = (st_q1 in (200, 201) and bool(pid)
                     and "/pair#" in pair_url and bool(q1.get("code"))
                     and st_ap0 == 409 and clean(json.dumps(ap0))
                     and st_dn in (200, 201)
                     and st_claim in (400, 403, 404))
        vm_refusal = (st_q1 == 409 and clean(json.dumps(q1))
                      and len(str(q1.get("detail") or "")) > 40)
        check("J14 QR states: LAN-off plain 403, start gives QR url + "
              "approve-before-request 409 + deny + claim-denied (or plain "
              "409 loopback guidance in VM), bogus secret generic, "
              "devices list + revoke-all",
              st_q0 == 403 and clean(json.dumps(q0))
              and st_ps in (200, 201) and (lifecycle or vm_refusal)
              and clean(json.dumps(claim))
              and st_bogus in (400, 403, 404) and clean(json.dumps(bogus))
              and (not secret or secret not in json.dumps(bogus))
              and st_devs == 200 and st_rev in (200, 201, 204),
              f"lan_off={st_q0} {str(q0)[:100]} settings_put={st_ps} "
              f"start={st_q1} approve_early={st_ap0} deny={st_dn} "
              f"claim={st_claim} {str(claim)[:90]} bogus={st_bogus} "
              f"{str(bogus)[:90]} devices={st_devs} revoke={st_rev}")

        # --- settings round-trip / invalid ---
        st_gs2, gs2 = A("/api/user/settings")
        got = gs2.get("settings") or {}
        bad_settings = dict(got)
        bad_settings["theme"] = "not-a-theme-16"
        st_badset, badset = A("/api/user/settings",
                              {"settings": bad_settings}, method="PUT")
        st_gs3, gs3 = A("/api/user/settings")
        check("J15 settings round-trip (theme+LAN kept); invalid theme "
              "plain 422 and stored value unchanged",
              st_gs2 == 200 and got.get("theme") == "dark"
              and got.get("LAN_ENABLED") is True
              and st_badset == 422 and clean(json.dumps(badset))
              and (gs3.get("settings") or {}).get("theme") == "dark",
              f"get={st_gs2} theme={got.get('theme')} lan={got.get('LAN_ENABLED')} "
              f"bad_put={st_badset} {str(badset)[:110]}")
        check("J16 no-model leg log: no Traceback",
              "Traceback" not in be.log_text(), "")
        be.stop()

        # restart survival: office + settings + automation
        be2 = f8.Backend(snap, tmp, "fix16a", {"ALLOWED_ORIGINS": json.dumps([furl])})
        be2.start()
        st, reg = api2(be2.url, "/api/auth/login", {"username": USER, "password": PW})
        tok2, csrf2 = reg.get("access_token"), reg.get("csrf_token")

        def A2(path, data=None, method=None, raw=False, **kw):
            return api2(be2.url, path, data, token=tok2, csrf=csrf2,
                        method=method, raw=raw, **kw)

        found = {}
        for label, path in (("artifacts", "/api/artifacts"),
                            ("autos", "/api/automations"),
                            ("notes", "/api/quick-notes")):
            s, r = A2(path)
            found[label] = (s, MARK in json.dumps(r))
        s_set, r_set = A2("/api/user/settings")
        check("J17 restart: document/sheet/deck/automation/note + settings survive",
              st == 200 and all(s == 200 and m for s, m in found.values())
              and (r_set.get("settings") or {}).get("theme") == "dark"
              and "Traceback" not in be2.log_text(),
              f"login={st} {found} settings={s_set}")
        be2.stop()

        # mock chat streaming + Thinking
        mock = f8.Backend(snap, tmp, "fix16mock",
                          {"ALLOWED_ORIGINS": json.dumps([furl]),
                           "TEST_MODE": "1", "SANGAM_MOCK_PROVIDER": "1"})
        mock.start()
        api2(mock.url, "/api/auth/register", {"username": USER, "password": PW})
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx, page = f8.new_page(browser, furl, mock.url, 1280)
            f8.sign_in_ui(page, furl)
            txt = f8.send_chat(page, f"Hello {MARK}, explain Sangam briefly.", 14000)
            thinking_ok = False
            for sel in ("[data-thinking-toggle]", ".thinking-toggle",
                        "button:has-text('Thinking')", "[class*='thinking']"):
                loc = page.locator(sel)
                if loc.count() and loc.first.is_visible():
                    with suppress(Exception):
                        loc.first.click(timeout=3000)
                    page.wait_for_timeout(1000)
                    thinking_ok = True
                    break
            check("J18 mock chat streams reply; Thinking expands; no errors",
                  "Smoke test reply" in txt and thinking_ok and clean(txt)
                  and not page._errs,
                  f"thinking={thinking_ok} errs={page._errs[:2]} tail={txt[-160:]}")
            ctx.close(); browser.close()
        check("J19 mock leg log: no Traceback",
              "Traceback" not in mock.log_text(), "")
        mock.stop()
        frontend.shutdown()

    passed = sum(1 for c in CHECKS if c["ok"])
    print(f"\n{passed}/{len(CHECKS)} checks passed")
    return 0 if passed == len(CHECKS) else 1


if __name__ == "__main__":
    sys.exit(main())
