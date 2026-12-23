"""P51B70-E: Pushwoosh/Batch/Pusher/WonderPush/Pushpad POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://cp.pushwoosh.com/json/1.3/createMessage",
              "https://api.batch.com/1.1/key/transactional/send",
              "https://abc.pushnotifications.pusher.com/publish_api/v1/instances/x/publishes",
              "https://api.wonderpush.com/v1/deliveries",
              "https://api.pushpad.xyz/v1/projects/x/notifications"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
