"""P51B41-B: plain hunt words in step details a user reads."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/hunt_campaign_routes.py").read_text(encoding="utf-8")
def test_plain_hunt_words():
    ast.parse(SRC)
    for gone in ("brain holds","endpoint(s)","added this stage",
                 "scope reviewed","surfaces ranked","static scan found",
                 "candidate(s)","new finding(s)","PoC review validated",
                 "unvalidated."):
        assert gone not in SRC, gone
    for plain in ("places to ","check saved","added in this step",
                  "allowed area looked over","code check found",
                  "possible problems","Proof check confirmed",
                  "unconfirmed."):
        assert plain in SRC, plain
