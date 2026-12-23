"""P51B63-E: Miro/Figma/Canva/Typeform/Calendly POSTs ask
(probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.miro.com/v2/boards",
              "https://api.figma.com/v1/files/abc/comments",
              "https://api.canva.com/rest/v1/designs",
              "https://api.typeform.com/forms",
              "https://api.calendly.com/scheduling_links"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
