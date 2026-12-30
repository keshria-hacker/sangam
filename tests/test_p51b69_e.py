"""P51B69-E: CleverTap/MoEngage/WebEngage/Leanplum/Appcues POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.clevertap.com/1/upload",
              "https://api-01.moengage.com/v2/transition/customers",
              "https://api.webengage.com/v1/accounts/x/users",
              "https://api.leanplum.com/api?action=track",
              "https://api.appcues.com/v2/accounts/x/users/y/events"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
