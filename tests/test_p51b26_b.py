"""P51B26-B: blank life title / agent task / code-agent message
said validator jargon ("title is required") beside plain
neighbours ("Write the memory first."). Now plain words."""
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))


def test_blank_life_title_plain():
    from backend.life_data import validate_entry
    with pytest.raises(ValueError, match="Write a title first"):
        validate_entry("shopping", "   ", None, "")
    kind, title, amount, _ = validate_entry(
        "shopping", "  Buy  milk ", None, "")
    assert (kind, title, amount) == ("shopping", "Buy milk", None)


def test_blank_task_message_plain():
    for rel, plain in (
            ("mainfiles/backend/api_routes/life_routes.py",
             "Write a title first."),
            ("mainfiles/backend/api_routes/agents_routes.py",
             "Write the task first."),
            ("mainfiles/backend/api_routes/code_agent_routes.py",
             "Write the task first."),
            ("mainfiles/backend/api_routes/code_agent_routes.py",
             "Write a message first.")):
        src = (ROOT / rel).read_text(encoding="utf-8")
        assert plain in src, rel
        assert "is required" not in src.split(plain)[0][-80:], rel
