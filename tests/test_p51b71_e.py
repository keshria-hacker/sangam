"""P51B71-E: PushEngage/iZooto/SendPulse/Kumulos/Notificare POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.pushengage.com/apiv1/notifications",
              "https://api.izooto.com/v1/send",
              "https://api.sendpulse.com/push/tasks",
              "https://api.kumulos.com/v1/notifications",
              "https://api.notificare.com/notification"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
