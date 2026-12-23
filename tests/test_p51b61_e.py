"""P51B61-E: Google Drive/Sheets/Dropbox/Box POSTs ask
(probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://www.googleapis.com/drive/v3/files",
              "https://www.googleapis.com/upload/drive/v3/files",
              "https://sheets.googleapis.com/v4/spreadsheets",
              "https://api.dropboxapi.com/2/files/upload",
              "https://content.dropboxapi.com/2/files/upload",
              "https://api.box.com/2.0/files",
              "https://upload.box.com/api/2.0/files/content"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
