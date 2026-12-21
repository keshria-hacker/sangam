"""P51B83-A J04 chip robustness: time reply-done -> chip visible,
follow-up-suggestions response latency, reply length, chip click.
Real qwen2.5:0.5b via Ollama 127.0.0.1:11499.
Run: TMPDIR=/dev/shm/b83a ~/workspace/sangam/.venv-linux/bin/python -u tests/e2e/probe_p51b83_a.py
"""
import functools, json, sys, tempfile, threading, time
from contextlib import suppress
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
import probe_fix8_customer as f8
import probe_fix9_e2e as f9
from playwright.sync_api import sync_playwright

CHECKS=[]; SCRATCH=Path("/dev/shm/b83a")
def check(name, ok, detail=""):
    CHECKS.append({"name":name,"ok":bool(ok),"detail":str(detail)[:3000]})
    print(f"{'PASS' if ok else 'FAIL'} {name} {str(detail)[:700]}", flush=True)
    SCRATCH.mkdir(parents=True, exist_ok=True)
    (SCRATCH/"h.json").write_text(json.dumps(CHECKS,indent=1),encoding="utf-8")
    return ok

def generating(page):
    return page.evaluate("""() => [...document.querySelectorAll('#stopBtn,.chat-stop-btn')]
      .some(e => e.offsetParent !== null && !e.classList.contains('hidden'))""")

def main():
    with tempfile.TemporaryDirectory(prefix="sangam-b83a-") as tmp:
        snap=f9.snapshot(tmp)
        frontend=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(f8.Quiet,directory=str(snap/"mainfiles/frontend")))
        threading.Thread(target=frontend.serve_forever,daemon=True).start()
        furl=f"http://127.0.0.1:{frontend.server_port}"
        env={"ALLOWED_ORIGINS":json.dumps([furl]),"OLLAMA_BASE_URL":"http://127.0.0.1:11499","OLLAMA_AUTO_START":"false"}
        be=f8.Backend(snap,tmp,"b83a",env); be.start()
        check("C01 backend healthy", "Traceback" not in be.log_text(), f"{be.start_seconds}s")
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            ctx,page=f8.new_page(browser,furl,be.url,1280)
            chip_resp=[]
            page.on("response", lambda r: chip_resp.append((time.monotonic(),r.status)) if "follow-up-suggestions" in r.url else None)
            f8.sign_in_ui(page,furl,create=True); page.wait_for_timeout(2500)
            box=page.locator("#messageInput").first
            box.click(); box.fill("Explain why the sky is blue in 3 sentences for a school student.")
            page.wait_for_timeout(400); t_send=time.monotonic(); page.keyboard.press("Enter")
            # wait reply done (stable, not generating)
            t_done=None; last=""; stable=0
            while time.monotonic()-t_send<240:
                page.wait_for_timeout(700)
                n=page.locator(".msg.assistant").count()
                txt=page.evaluate("""()=>{const e=document.querySelectorAll('.msg.assistant');return e.length?e[e.length-1].innerText:''}""")
                if n>=1 and not generating(page) and len(txt.strip())>20:
                    if txt==last:
                        stable+=1
                        if stable>=2: t_done=time.monotonic(); break
                    else: stable,last=0,txt
                else: stable,last=0,txt
            reply=last
            check("C02 reply done", t_done is not None, f"reply_secs={round((t_done or time.monotonic())-t_send,1)} reply_len={len(reply.strip())} reply={reply[:160]!r}")
            # chip wait up to 90s from done
            chip_text=""; t_chip=None
            while t_done and time.monotonic()-t_done<90:
                chips=page.locator(".chat-followup-chip")
                if chips.count() and chips.first.is_visible():
                    chip_text=chips.first.inner_text().strip(); t_chip=time.monotonic(); break
                page.wait_for_timeout(500)
            check("C03 chip within 20s of reply done", bool(chip_text) and (t_chip-t_done)<=20,
                  f"chip={chip_text!r} chip_wait_secs={round(t_chip-t_done,1) if t_chip and t_done else None} chip_responses={[(round(t-t_send,1),s) for t,s in chip_resp]}")
            if chip_text:
                before=page.locator(".msg.user").count()
                page.locator(".chat-followup-chip").first.click()
                ok=False; t0=time.monotonic()
                while time.monotonic()-t0<180:
                    page.wait_for_timeout(800)
                    if page.locator(".msg.user").count()==before+1 and not generating(page) and page.locator(".msg.assistant").count()>=2:
                        ok=True; break
                check("C04 chip click sends + reply", ok, f"users={page.locator('.msg.user').count()} secs={round(time.monotonic()-t0,1)}")
                # second chip round (new reply)
                t_done2=time.monotonic(); chip2=""; t_chip2=None
                while time.monotonic()-t_done2<90:
                    chips=page.locator(".chat-followup-chip")
                    if chips.count() and chips.first.is_visible():
                        chip2=chips.first.inner_text().strip(); t_chip2=time.monotonic(); break
                    page.wait_for_timeout(500)
                check("C05 second chip within 20s", bool(chip2) and (t_chip2-t_done2)<=20,
                      f"chip2={chip2!r} wait={round(t_chip2-t_done2,1) if t_chip2 else None}")
            check("C06 no page errors / no Traceback", not page._errs and "Traceback" not in be.log_text(), f"errs={page._errs[:3]}")
            browser.close()
    print(f"TOTAL {sum(c['ok'] for c in CHECKS)}/{len(CHECKS)}")
    return 0 if all(c["ok"] for c in CHECKS) else 1
if __name__=="__main__":
    raise SystemExit(main())
