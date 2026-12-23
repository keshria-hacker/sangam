"""P51B46-D: garbage log-tail bounds/unique-tmp/splash-root and
NaN/inf elapsed raised (probed). Calm defaults; normal unchanged."""
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"desktop"))
import shell  # noqa: E402


def test_garbage_cannot_break(tmp_path):
    log=tmp_path/"x.log"
    log.write_text("a\nb\nc\n", encoding="utf-8")
    assert shell._backend_log_tail(log,max_lines="x")
    assert shell._backend_log_tail(log,max_bytes=-5)
    assert shell._backend_log_tail(log,max_chars=None)
    assert shell._backend_log_tail(log,max_lines=2)=="b\nc"
    assert shell._unique_tmp("x.json").name.startswith("x.json.")
    assert shell._splash_html("nope") and shell._splash_html(None)
    assert "(0s)" in shell._slow_start_message(float("nan"),"")
    assert "(0s)" in shell._slow_start_message(float("inf"),"")
    assert "(95s)" in shell._slow_start_message(95.7,"tail")
