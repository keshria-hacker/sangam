"""P51B62-E: Graph/Gmail/Calendar/Zoom POSTs ask (probed
allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://graph.microsoft.com/v1.0/me/sendMail",
              "https://graph.microsoft.com/v1.0/me/messages",
              "https://graph.microsoft.com/v1.0/me/events",
              "https://gmail.googleapis.com/gmail/v1/users/me/messages/send",
              "https://www.googleapis.com/calendar/v3/calendars/primary/events",
              "https://api.zoom.us/v2/users/me/meetings"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
