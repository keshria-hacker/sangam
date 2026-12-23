"""P51B74-E: PushAssist/Pushnami/PushOwl/FoxPush/Pushly
POSTs ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.pushassist.com/v1/push/send",
              "https://api.pushnami.com/v1/push",
              "https://pushowl.com/api/v1/campaigns",
              "https://api.foxpush.com/push",
              "https://api.pushly.com/v1/push"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
