"""P51B60-B: plain durable-task words — raw tuple repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/durable_tasks_routes.py").read_text(encoding="utf-8")
def test_plain_words():
    ast.parse(SRC)
    assert "must be one of {TASK_" not in SRC
    assert "That task type is not supported." in SRC
    assert "That task status is not supported." in SRC
