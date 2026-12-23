"""P51B73-E: PushAlert/Batch/PushBots/Pushpad/NotifyVisitors
POSTs ask (probed allow). Reads ok. (Pushwoosh/WonderPush/
Pusher Beams probed already ask, not duplicated.)"""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.pushalert.co/rest/v1/send",
              "https://api.batch.com/1.0/KEY/campaigns/send",
              "https://api.pushbots.com/push/all",
              "https://pushpad.xyz/projects/1/notifications",
              "https://api.notifyvisitors.com/api/v1/push"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
