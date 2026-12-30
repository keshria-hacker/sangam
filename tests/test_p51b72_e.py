"""P51B72-E: Webpushr/Gravitec/Aimtell/Truepush/PushCrew POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.webpushr.com/v1/notification/send/all",
              "https://api.gravitec.net/api/v2/push",
              "https://api.aimtell.com/v1/sites/1/push/send",
              "https://api.truepush.com/v1/send",
              "https://api.pushcrew.com/api/v1/send/segment"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
