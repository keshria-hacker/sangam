"""P51B52-B: plain durable-task words — raw status repr gone."""
import ast
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SRC=(ROOT/"mainfiles/backend/api_routes/durable_tasks_routes.py").read_text(encoding="utf-8")
def test_plain_task_words():
    ast.parse(SRC)
    assert "task in status" not in SRC
    assert "This task cannot be cancelled now." in SRC
    assert "This task cannot be retried now." in SRC
