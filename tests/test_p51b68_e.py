"""P51B68-E: Customer.io/Iterable/Braze/Loops/Vero POSTs ask
(probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_messaging_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://track.customer.io/api/v1/customers/123",
              "https://api.customer.io/v1/api/track",
              "https://api.iterable.com/api/users/update",
              "https://api.iterable.com/api/track",
              "https://rest.iad-01.braze.com/users/track",
              "https://rest.iad-03.braze.com/campaigns/trigger/send",
              "https://api.loops.so/api/v1/contacts/create",
              "https://api.getvero.com/api/v2/users/track"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
