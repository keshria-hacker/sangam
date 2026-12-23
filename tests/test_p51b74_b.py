"""P51B74-B: plain connected-tool words, MCP jargon gone (probed)."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
P=(ROOT/"mainfiles/backend/api_routes/mcp_catalogue_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(P)
    assert "MCP server not found" not in P
    assert P.count("That connected tool server could not be found.")==1
