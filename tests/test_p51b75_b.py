"""P51B75-B: plain access-key words, API-token jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/account_security_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "API token not found" not in P
    assert P.count("That access key could not be found.")==1
