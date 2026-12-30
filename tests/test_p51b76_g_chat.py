"""P51B76-G: fence info strings (```c#, ```python title="x").

Probed before fix: an unclosed ```c# block read as closed
(no Continue, suggestion chips shown, prose continuation),
and a closed ```c# block read as still open (chips hidden,
spurious incomplete notice). All fence mirrors must agree.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHAT = (ROOT / "mainfiles/frontend/js/features/chat/chat.js").read_text(encoding="utf-8") + (ROOT / "mainfiles/frontend/js/features/chat/continuation_join.js").read_text(encoding="utf-8")  # Suite Y1: fence mirror moved
VIEW = (ROOT / "mainfiles/frontend/js/features/chat/message_view.js"
        ).read_text(encoding="utf-8")
DEPTH = (ROOT / "mainfiles/backend/chat_depth.py").read_text(
    encoding="utf-8")

UNCLOSED = [
    "```c#\nclass P { static void Main() {",
    "```f#\nlet x =",
    '```python title="snake.py"\nimport turtle',
    "```python {linenos=true}\nx = 1",
    "```js {1,2}\nconst x =",
    "```{python}\nx =",
    "~~~c#\nclass P {",
    "```python\nx =",  # control
]
CLOSED = [
    "```c#\nclass P {}\n```\nDone.",
    '```python title="snake.py"\nx = 1\n```\nDone.',
    "```python\nx = 1\n```\nDone.",  # control
    "````markdown\n```python\nx = 1\n```\n````\nDone.",
    "Use ```code``` inline here, no block at all.",
]


def test_unclosed_info_string_fences_are_open():
    from backend.continuation import continuation_instruction, unclosed_fence_language

    for text in UNCLOSED:
        assert unclosed_fence_language(text) is not None, text
        assert "inside a code block" in continuation_instruction(text)
    assert unclosed_fence_language(UNCLOSED[0]) == "c#"
    assert unclosed_fence_language(UNCLOSED[2]) == "python"
    assert unclosed_fence_language(UNCLOSED[5]) == "python"


def test_closed_info_string_fences_are_closed():
    from backend.continuation import unclosed_fence_language

    for text in CLOSED:
        assert unclosed_fence_language(text) is None, text


def test_chips_follow_fence_state():
    from backend.chat_depth import heuristic_followups

    long_tail = " This reply explains the finished code fully."
    assert heuristic_followups("write code", UNCLOSED[0]) == []
    assert heuristic_followups(
        "write code", CLOSED[0] + long_tail) != []


def test_join_drops_reopened_info_fence():
    from backend.continuation import join_continuation

    joined = join_continuation(
        "```c#\nclass P {\n  static void Main() {",
        "```c#\n    Console.WriteLine(1);\n  }\n}\n```")
    assert joined.count("```c#") == 1
    assert "Main() {\n    Console" in joined


def test_frontend_mirrors_use_info_string():
    for src in (CHAT, VIEW, DEPTH):
        assert "[A-Za-z0-9_+.-]*" not in src
        assert "P51B76-G" in src
    assert CHAT.count(r"(`{3,}|~{3,})\s*(.*?)\s*$") == 2
