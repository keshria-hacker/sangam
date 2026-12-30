"""P51B66-E: Pipedrive/Insightly/Copper/Close/Smartsheet POSTs
ask (probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_crm_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.pipedrive.com/v1/persons",
              "https://api.insightly.com/v3.1/Contacts",
              "https://api.copper.com/developer_api/v1/people",
              "https://api.close.com/api/v1/lead/",
              "https://api.smartsheet.com/2.0/sheets"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
