"""P51B55-E: GitHub publish POSTs ask (probed allow before).
Reads allowed."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_github_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for ep in ("repos/a/b/issues","repos/a/b/issues/1/comments",
               "repos/a/b/pulls","repos/a/b/releases","gists","user/repos"):
        assert c(f"curl https://api.github.com/{ep} -d x=1").tier=="ask",ep
        assert c(f"curl -d x=1 https://api.github.com/{ep}").tier=="ask",ep
        assert c(f"curl https://api.github.com/{ep}").tier=="allow",ep
