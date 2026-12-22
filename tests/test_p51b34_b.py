"""P51B34-B: hunt-execute / team-import / eval-judge errors
said developer words ("(execute: true)", "preview_token",
"judge egress") beside b33 plain tick-confirm words. Plain
now; API fields/docstrings untouched. Parse all three
(b32 seam lesson)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = {n: (ROOT / "mainfiles/backend/api_routes" / n).read_text(encoding="utf-8")
       for n in ("hunt_campaign_routes.py",
                 "agent_templates_routes.py",
                 "eval_suites_routes.py")}


def test_plain_confirm_words():
    assert "Tick confirm first — running this plan" in \
        SRC["hunt_campaign_routes.py"]
    assert "Preview this team first, then import" in \
        SRC["agent_templates_routes.py"]
    assert "sends your test" in SRC["eval_suites_routes.py"]
    assert "(execute: true)" not in SRC["hunt_campaign_routes.py"]
    assert "pass its preview_token" not in \
        SRC["agent_templates_routes.py"]
    assert "judge egress to use" not in SRC["eval_suites_routes.py"]
    for src in SRC.values():
        ast.parse(src)
