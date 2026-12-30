"""FIX44-B: backend/features/length/code/analyze.

Owner: replies stop at the length limit, analyze/other features
not working, code not proper; chat + research work. Reproduced:
analyze Q1/1e3/year labels read as wrong arithmetic, comma
lists as one giant number, 80/100 / 10k / lakh / 100/- / units
falling through; todo/split-bill-between/interest-on instant
forms; bana-do/stopwatch/quiz/application/resume/kahani-sunao
length detectors; camelCase/truncated finish reasons;
continuation short/multi-line repeated tails; code Run
refusing match/with/functools/getattr-literal/"____"; TSV/
semicolon analyze paste as one text column; scrub parity
divergences; voice create-image/edit-photo twins; PAT /search
and connector fetch GETs; bash env/.env/history dumps and
exfil/apply/destructive twins; wrong-shape confirmed/value/
unknown-field coercions. Look-alikes stay as they were.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

os.environ["TEST_MODE"] = "1"
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(ROOT / "mainfiles"))

INSTANT_JS = (ROOT / "mainfiles/frontend/js/features/chat"
              / "instant_commands.js").read_text(encoding="utf-8")
# Suite X: joinContinuation moved to the lazy
# continuation_join.js chunk (P51B118-A); the mirror pins
# read both files so they follow the code.
CHAT_JS = ((ROOT / "mainfiles/frontend/js/features/chat"
            / "chat.js").read_text(encoding="utf-8")
           + (ROOT / "mainfiles/frontend/js/features/chat"
              / "continuation_join.js").read_text(encoding="utf-8"))
VIEW_JS = (ROOT / "mainfiles/frontend/js/features/chat"
           / "message_view.js").read_text(encoding="utf-8")


def _parse(text):
    from backend.instant_commands import parse_instant_command

    return parse_instant_command(text)


# ---------------------------------------------------------- analyze

def test_analyze_wrong_arithmetic_twins():
    cases = {
        "analyze Q1 100 Q2 150 Q3 200":
            [("q1", 100.0), ("q2", 150.0), ("q3", 200.0)],
        "analyze 1e3 2e3 3e3":
            [(None, 1000.0), (None, 2000.0), (None, 3000.0)],
        "analyze 2023 100 2024 150":
            [("2023", 100.0), ("2024", 150.0)],
        "analyze data: 100,200,300":
            [(None, 100.0), (None, 200.0), (None, 300.0)],
        # Thousands grouping with spaces is unchanged.
        "analyze 1,000 2,000 3,000":
            [(None, 1000.0), (None, 2000.0), (None, 3000.0)],
        "analyze jan 100/- feb 150/-":
            [("jan", 100.0), ("feb", 150.0)],
        "analyze 10k 20k 30k":
            [(None, 10000.0), (None, 20000.0), (None, 30000.0)],
        "analyze 1.5 lakh 2 lakh":
            [(None, 150000.0), (None, 200000.0)],
        "analyze .5 .75 1.0":
            [(None, 0.5), (None, 0.75), (None, 1.0)],
        "analyze jan|100 feb|150":
            [("jan", 100.0), ("feb", 150.0)],
        "analyze weight 60kg 62kg 61kg":
            [(None, 60.0), (None, 62.0), (None, 61.0)],
        "analyze temp 30°C 32°C":
            [(None, 30.0), (None, 32.0)],
        "analyze height 170 175 180 cm":
            [(None, 170.0), (None, 175.0), (None, 180.0)],
        "analyze 100 200 300 average":
            [(None, 100.0), (None, 200.0), (None, 300.0)],
    }
    for text, pairs in cases.items():
        plan = _parse(text)
        assert plan and plan["pairs"] == pairs, (text, plan)
    plan = _parse("analyze following data 100 200 300")
    assert plan["topic"] is None
    # Fraction-of-total marks keep their out-of.
    plan = _parse("analyze 80/100 90/100 70/100")
    assert plan["out_of"] == 100.0
    assert plan["pairs"][0] == (None, 80.0)
    plan = _parse("analyze 80 out of 100, 90 out of 100")
    assert plan["out_of"] == 100.0
    assert plan["pairs"] == [(None, 80.0), (None, 90.0)]
    # Look-alikes still belong to the model.
    assert _parse("analyze my life story") is None
    assert _parse("analyze jan 100 feb 150 mar") is None


def test_analyze_csv_delimiter_paste():
    from backend.data_analysis import parse_csv

    for text in ("a\tb\n1\t2\n3\t4", "a;b\n1;2\n3;4",
                 "a,b\n1,2\n3,4"):
        dataset = parse_csv(text)
        assert dataset.column_names == ["a", "b"], text
        assert [c.kind for c in dataset.columns] == \
            ["numeric", "numeric"], text
    # A comma inside a quoted cell is still one cell.
    dataset = parse_csv('a,b\n"x,y",2')
    assert dataset.rows[0]["a"] == "x,y"


# ---------------------------------------------------------- instant

def test_instant_todo_split_interest_remind_please():
    assert _parse("todo buy milk")["title"] == "buy milk"
    assert _parse("add todo buy milk")["title"] == "buy milk"
    assert _parse("todo: buy milk")["title"] == "buy milk"
    plan = _parse("split bill 1000 between 4")
    assert plan == {"command": "divided_among",
                    "amount": 1000.0, "people": 4}
    plan = _parse("1000 split by 4")
    assert plan["amount"] == 1000.0 and plan["people"] == 4
    plan = _parse("interest on 10000 at 10% for 2 years")
    assert plan["kind"] == "simple"
    assert plan["principal"] == 10000.0 and plan["rate"] == 10.0
    plan = _parse("simple interest 10000 10% 2 years")
    assert plan["kind"] == "simple" and plan["years"] == 2.0
    plan = _parse("compound interest on 10000 at 10% for 2 years")
    assert plan["kind"] == "compound"
    assert _parse("remind me please to call home at 5 pm")[
        "title"] == "call home"
    # Candidate gate sends the new forms.
    assert "split (?:by|among|between)" in INSTANT_JS
    assert "interest on" in INSTANT_JS
    assert "todo" in INSTANT_JS


# --------------------------------------------------- length / join

def test_code_and_long_form_detector_twins44():
    from backend.providers.ollama import is_code_ask, is_long_form_ask, ollama_tiny_reply_budget

    for ask in ("website bana do", "app bana do",
                "make a stopwatch", "stopwatch banao",
                "quiz banao", "make tic tac toe",
                "create a timer app"):
        assert is_code_ask(ask), ask
    for ask in ("application likho", "resume banao",
                "gravity samjhao detail me", "kahani sunao",
                "story sunao", "detail answer",
                "pros and cons of AI",
                "advantages and disadvantages of internet",
                "make a table of planets",
                "compare india and china"):
        assert is_long_form_ask(ask), ask

    def budget(text):
        return ollama_tiny_reply_budget(
            "gemma3:1b", [{"role": "user", "content": text}])

    assert budget("website bana do") == 2048
    assert budget("application likho") == 2048
    assert budget("who won the game yesterday") == 512
    assert budget("hi") == 512


def test_finish_reason_spellings44():
    from backend.response_events import FinishReason, normalize_finish_reason

    for raw in ("maxTokens", "token_limit_reached",
                "max_tokens_reached", "truncated", "incomplete",
                "context_length", "max_length", "length_limit",
                "exceeded_max_tokens"):
        assert normalize_finish_reason(raw) == \
            FinishReason.LENGTH, raw
    for raw in ("eos", "end_of_turn", "stop_sequence",
                "finished"):
        assert normalize_finish_reason(raw) == \
            FinishReason.STOP, raw
    assert normalize_finish_reason("tool_call") == FinishReason.TOOL
    assert normalize_finish_reason("safety_filter") == \
        FinishReason.CONTENT_FILTER
    assert normalize_finish_reason("cancelled_by_user") == \
        FinishReason.CANCELLED
    assert normalize_finish_reason("something_new") == \
        FinishReason.UNKNOWN


def test_continuation_repeated_tail_twins():
    from backend.continuation import join_continuation

    # Short repeated code line is not duplicated.
    assert join_continuation(
        "```python\nx=1\ny=2\n", "y=2\nz=3\n```") == \
        "```python\nx=1\ny=2\nz=3\n```"
    # Whole repeated block after a reopened fence drops.
    assert join_continuation(
        "```python\nx=1\ny=2\n",
        "```python\nx=1\ny=2\nz=3\n```") == \
        "```python\nx=1\ny=2\nz=3\n```"
    # Trailing space before the cut is not doubled/kept.
    assert join_continuation("First. ", "Second") == \
        "First.\n\nSecond"
    assert join_continuation("Hello, ", "world") == "Hello, world"
    # Frontend mirror carries the same rules.
    # Round L-A: pin follows the trimEnd compare (stale since
    # the mirror gained it; red on the base too).
    assert "first.trimEnd() === last.trimEnd()" in CHAT_JS
    assert "openFence" in CHAT_JS


# ------------------------------------------------------------- code

def test_code_run_ordinary_python44():
    from backend.programmatic_tools import (
        ProgrammaticError,
        plain_code_run_problem,
        run_programmatic,
        validate_code,
    )

    programs = {
        "match": "x=2\nmatch x:\n case 1: print('one')\n"
                 " case 2: print('two')\n case _: print('other')",
        "with": "class Box:\n def __enter__(self): return 42\n"
                " def __exit__(self,*a): return False\n"
                "with Box() as v:\n print(v)",
        "lru": "from functools import lru_cache\n"
               "@lru_cache(maxsize=None)\n"
               "def fib(n):\n"
               " return n if n<2 else fib(n-1)+fib(n-2)\n"
               "print(fib(10))",
        "stdlib": "import operator, copy, pprint, hashlib, "
                  "base64, csv, html, array\n"
                  "print(operator.add(2,3))\n"
                  "print(copy.deepcopy([[1]]))\n"
                  "print(list(csv.reader(['a,b','1,2'])))\n"
                  "print(html.escape('<b>'))",
        "underscore_text": "print('____')\nprint('__init__')",
        "getattr": "class A:\n x=5\n"
                   "print(getattr(A(),'x',0))",
        "slots": "class A:\n __slots__=('x',)\n"
                 " def __init__(self): self.x=1\nprint(A().x)",
        "builtins": "print(ascii('x'))\nprint(Ellipsis)\n"
                    "try:\n raise TimeoutError('t')\n"
                    "except TimeoutError:\n print('caught')",
    }
    for name, code in programs.items():
        assert plain_code_run_problem(code) is None, name
        validate_code(code)
        result = asyncio.run(run_programmatic(
            code, [], owner_id="fix44-test", timeout=5))
        assert result["ok"], (name, result)
    # Escapes stay refused.
    for code in ("x=1\nprint('{0.__class__}'.format(x))",
                 "print(getattr(x, '__class__'))",
                 "print(getattr(x, '__cl'+'ass__'))",
                 "import os\nprint(os.getcwd())",
                 "print(open('f').read())"):
        with pytest.raises(ProgrammaticError):
            validate_code(code)
    # Run button shows for python3/py3 fences too.
    assert "'python3', 'py3'" in VIEW_JS


# ------------------------------------------------------------ scrub

def test_scrub_parity_divergences44():
    from backend.contracts import redact_error_message
    from backend.response_events import redact_secrets
    from backend.run_history import scrub_replay_value
    from backend.undo_journal import scrub_payload
    from backend.workflows import scrub_for_export

    value = "Zx9Qw8Er7Ty6"
    for label in (
            "fingerprint", "medical_record", "pem_file",
            "iccid_number", "face_template", "vehicle_number",
            "credit_card", "debit_card", "gate_code",
            "safe_code", "vault_code", "alarm_code",
            "garage_code", "access_code", "security_code",
            "confirmation_code", "invite_code", "coupon_code",
            "voucher_code", "one_time_code", "backup_code",
            "magic_link", "tax_id", "vat_number",
            "security_question", "gcp_service_account",
            "amqp_url", "deploy_key", "anon_key",
            "payment_key", "pat", "signing_certificate"):
        assert value not in redact_error_message(
            f"{label}={value}"), label
        assert value not in redact_secrets(
            f"{label}={value}"), label
        assert value not in str(scrub_replay_value(
            {label: value})), label
        assert value not in str(scrub_payload(
            {label: value})), label
        assert value not in str(scrub_for_export(
            {label: value})), label
    # Ordinary bookkeeping stays readable; a publishable key
    # is public by design.
    for label in ("sort_key", "cache_key", "public_key",
                  "publishable_key", "status_code", "promo_code",
                  "order_number", "customer_id", "account_id"):
        assert scrub_replay_value({label: value})[label] == value
    assert scrub_replay_value(
        {"token_count": 42})["token_count"] == 42


# ----------------------------------------------------- voice / PAT

def test_voice_tap_only_media_twins44():
    from backend.voice.session import is_sensitive_tool

    for tool in ("create_image", "make_image", "edit_photo",
                 "enhance_photo", "create_audio",
                 "synthesize_voice", "dub_audio",
                 "translate_audio", "open_camera",
                 "find_my_phone", "sleep_computer", "log_out",
                 "update_system", "call_taxi",
                 "accept_friend_request", "hire"):
        assert is_sensitive_tool(tool), tool
    for tool in ("follow_user", "mute_user", "play_video",
                 "pause_music", "set_volume", "open_app",
                 "create_note", "edit_note", "analyze_image",
                 "transcribe_audio", "join_meeting"):
        assert not is_sensitive_tool(tool), tool


def test_pat_fetch_doors_session_only44():
    from backend.account_security import pat_allows

    for scopes in (["read"], ["chat"], ["admin-lite"],
                   ["notify"]):
        for path in ("/api/search", "/api/connectors/search",
                     "/api/connectors/gmail/search",
                     "/api/connectors/gmail/health",
                     "/api/connectors/gmail/items/abc123"):
            assert not pat_allows(scopes, "GET", path), \
                (scopes, path)
    # Stored-state reads unchanged.
    assert pat_allows(["read"], "GET", "/api/search/focus-presets")
    assert pat_allows(["read"], "GET", "/api/connectors")
    assert pat_allows(["read"], "GET",
                      "/api/connectors/gmail/audit")
    assert pat_allows(["read"], "GET", "/api/chats")


# ------------------------------------------------------------- bash

def test_bash_tier_twins44():
    from backend.run_guardrails import classify_shell_command

    for cmd in ("env", "printenv", "export -p",
                "cat .env", "cat .env.local",
                "cat ~/.bash_history", "head ~/.zsh_history"):
        assert classify_shell_command(cmd).tier == "block", cmd
    for cmd in ("scp file.txt user@host:/tmp/",
                "rsync -av . user@host:/backup/",
                "terraform apply", "kubectl apply -f app.yaml",
                "xargs rm < list.txt", "truncate -s 0 file.txt",
                "wipe file.txt", "srm file.txt",
                "mv file.txt /dev/null", "rm -r build",
                "su root", "aa-disable", "nc -l 4444",
                "git tag -d v1", "chmod 777 file.txt",
                "chown root file.txt", "history"):
        assert classify_shell_command(cmd).tier == "ask", cmd
    for cmd in ("cat .env.example", "printenv HOME",
                "echo $HOME", "cat README.md", "ls -la",
                "git push origin main", "pip install requests",
                "chmod 600 ~/.ssh/id_rsa", "cp a.txt b.txt",
                "mv a.txt b.txt", "rm file.txt",
                "terraform plan", "kubectl get pods",
                "rsync -av ./src/ ./dst/"):
        assert classify_shell_command(cmd).tier == "allow", cmd


# ------------------------------------------------------ wrong shape

def test_wrong_shape_plain_42244():
    from backend.api_routes.chat_perfection_routes import CodeRunIn
    from backend.api_routes.data_analysis_routes import OpIn, RunIn
    from backend.api_routes.voice_routes import InstantCommandIn
    from pydantic import ValidationError

    # A truthy string/int no longer confirms a big analysis.
    for bad in ("yes", "true", 1, 0):
        with pytest.raises(ValidationError):
            RunIn(dataset_id="x", confirmed=bad)
    assert RunIn(dataset_id="x", confirmed=True).confirmed
    assert not RunIn(dataset_id="x").confirmed
    # value:true is not the number 1.0.
    with pytest.raises(ValidationError):
        OpIn(op="fill_missing", column="a", value=True)
    assert OpIn(op="fill_missing", column="a",
                value=1).value == 1.0
    # Unknown fields are not silently ignored.
    with pytest.raises(ValidationError):
        CodeRunIn(code="print(1)", langauge="python")
    with pytest.raises(ValidationError):
        InstantCommandIn(text="hi", idempotency_ke="x")
    assert CodeRunIn(code="print(1)").language == "python"
    assert InstantCommandIn(text="hi").text == "hi"
