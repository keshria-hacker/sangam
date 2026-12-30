"""P51B42-B: plain hunt words in step details a user reads."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("link(s) chained","no links supplied","stage recorded",
                 "canonical report rendered","finding(s) and","chain(s).",
                 "duplicate(s) of","reportable finding(s)",
                 "gated findings","recorded approach","campaign done"):
        assert gone not in SRC, gone
    for plain in ("Joined {len(links)} links.","No links given; step saved.","step saved",
                  "Final report made with","joined paths","repeats among",
                  "ready problems; ","held-back problems",
                  "Saved what was tried","hunt done"):
        assert plain in SRC, plain
