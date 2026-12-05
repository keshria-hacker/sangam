"""
Tests for the model-output-quality eval harness (SG-0206/0231/0232/
SG-0242-0245/0250-0252/0256/0257/0263/0299).

Two halves, matching the battery definition recorded in RESUME.md
("December 5 P1 model-output-quality eval harness acceptance checklists"):

1. Request-side guidance — `detect_intent_signals()` / `analyze_request()`
   must emit the behaviour instruction for each request type (and NOT for
   lookalike requests that must not trigger it).
2. Output-side checkers — every checker in
   `backend.response_intelligence.output_eval` is exercised twice: a GOOD
   fixture reply that must pass, and a DEGRADED fixture reply that must
   fail the SAME checker (non-vacuity per assertion).

Fixture-limited by design: the checkers measure structural, checkable
properties of fixture replies only. Live-model quality is BLOCKED and is
never claimed from these tests.
"""
from __future__ import annotations

import pytest

from backend.hooks import LoopDetector
from backend.response_intelligence import (
    analyze_request,
    build_system_prompt_additions,
    detect_intent_signals,
)
from backend.response_intelligence.config import get_trigger_patterns
from backend.response_intelligence.output_eval import (
    check_assumption_statement,
    check_change_explanation,
    check_debugging_reply,
    check_error_explanation,
    check_error_reconsideration,
    check_implementation_summary,
    check_layout_for_request,
    check_minimal_edit,
    check_preservation,
    check_refactoring,
    check_separated_explanation_and_code,
    check_verified_vs_inference,
    run_battery,
)
from backend.response_intelligence.schema import (
    IntentSignal,
    QueryMode,
    ResponseGuidance,
)


class MockDB:
    pass


async def _guidance_for(message: str, history: list[dict] | None = None):
    messages = list(history or []) + [{"role": "user", "content": message}]
    return await analyze_request(
        messages=messages,
        model_id="ollama::llama3",
        temperature=0.7,
        chat_id=None,
        db=MockDB(),
    )


def _has_addition(guidance: ResponseGuidance, fragment: str) -> bool:
    return any(fragment.lower() in a.lower() for a in guidance.system_prompt_additions)


# ============================================================================
# Request-side guidance: per-row signals + prompt additions
# ============================================================================

# SG-0206: comparison request -> comparison_table layout.
@pytest.mark.asyncio
async def test_sg0206_comparison_gets_table_layout():
    guidance = await _guidance_for(
        "Compare REST vs GraphQL: which should I use for a mobile app?"
    )
    assert guidance.intent.needs_comparison is True
    assert guidance.constraints.get("structure") == "comparison_table"
    assert _has_addition(guidance, "Present the comparison as a table")


@pytest.mark.asyncio
async def test_sg0206_explicit_structure_preference_wins():
    guidance = await _guidance_for(
        "Compare REST vs GraphQL, give me bullet points"
    )
    assert guidance.constraints.get("structure") == "bullet_points"


def test_sg0206_non_comparison_gets_no_table():
    signals = detect_intent_signals("What is the capital of France?")
    assert signals.needs_comparison is False


# SG-0231: assumption checking — ambiguous, debugging, error-explanation.
def test_sg0231_ambiguous_request_checks_assumptions():
    signals = detect_intent_signals("How do I fix it?", [])
    assert signals.is_ambiguous is True
    assert signals.needs_assumption_check is True


def test_sg0231_debugging_request_checks_assumptions():
    signals = detect_intent_signals("Debug this: the app crashes when I click save")
    assert signals.needs_debugging is True
    assert signals.needs_assumption_check is True


def test_sg0231_error_explanation_request_checks_assumptions():
    signals = detect_intent_signals(
        "Explain this error: TypeError: 'NoneType' object is not subscriptable"
    )
    assert signals.needs_error_explanation is True
    assert signals.needs_assumption_check is True


@pytest.mark.asyncio
async def test_sg0231_prompt_states_assumptions():
    guidance = await _guidance_for("How do I fix it?", [])
    assert _has_addition(guidance, "State the assumptions you are making")


def test_sg0231_clear_factual_request_has_no_assumption_check():
    signals = detect_intent_signals("What is the capital of France?")
    assert signals.needs_assumption_check is False


# SG-0232: error detection and reconsideration.
def test_sg0232_check_code_request_detects_errors():
    signals = detect_intent_signals(
        "Is this code correct? def add(a, b): return a - b  # adds two numbers"
    )
    assert signals.needs_error_detection is True


@pytest.mark.asyncio
async def test_sg0232_prompt_reconsiders_first_reading():
    guidance = await _guidance_for("Is this code correct? def add(a, b): return a - b")
    assert _has_addition(guidance, "reconsider your first reading")


def test_sg0232_plain_question_does_not_detect_errors():
    signals = detect_intent_signals("What is the capital of France?")
    assert signals.needs_error_detection is False


# SG-0243: error explanation.
def test_sg0243_error_message_requests_explanation():
    signals = detect_intent_signals(
        "Explain this error: TypeError: 'NoneType' object is not subscriptable"
    )
    assert signals.needs_error_explanation is True


@pytest.mark.asyncio
async def test_sg0243_prompt_explains_meaning_cause_fix():
    guidance = await _guidance_for(
        "Explain this error: TypeError: 'NoneType' object is not subscriptable"
    )
    assert _has_addition(guidance, "what the error means")
    assert _has_addition(guidance, "most likely cause")


# SG-0244: code debugging.
def test_sg0244_debug_request():
    signals = detect_intent_signals(
        "Debug this Python function, it returns the wrong result"
    )
    assert signals.needs_debugging is True


def test_sg0244_weak_trigger_needs_code_context():
    history = [
        {"role": "user", "content": "Here is my function:\n```python\ndef total(xs):\n    return sum(xs)\n```"},
        {"role": "assistant", "content": "Got it."},
    ]
    signals = detect_intent_signals("It is still not working", history)
    assert signals.needs_debugging is True


def test_sg0244_weak_trigger_without_code_context_is_not_debugging():
    signals = detect_intent_signals("My headphones are not working", [])
    assert signals.needs_debugging is False
    signals = detect_intent_signals("What is an error code in HTTP?", [])
    assert signals.needs_debugging is False


@pytest.mark.asyncio
async def test_sg0244_prompt_diagnoses_first():
    guidance = await _guidance_for(
        "Debug this Python function, it returns the wrong result"
    )
    assert _has_addition(guidance, "Diagnose first")
    assert _has_addition(guidance, "how to verify the fix")


# SG-0245: code refactoring.
def test_sg0245_refactor_request():
    signals = detect_intent_signals(
        "Refactor this function to be cleaner without changing what it does"
    )
    assert signals.needs_refactoring is True


@pytest.mark.asyncio
async def test_sg0245_prompt_preserves_behaviour():
    guidance = await _guidance_for(
        "Refactor this function to be cleaner without changing what it does"
    )
    assert _has_addition(guidance, "Refactor without changing behaviour")
    assert _has_addition(guidance, "public interface")


# SG-0250: explanation of code changes.
def test_sg0250_change_explanation_request():
    signals = detect_intent_signals(
        "Change the retry delay from 1s to 5s and explain what you changed and why"
    )
    assert signals.needs_change_explanation is True


@pytest.mark.asyncio
async def test_sg0250_prompt_says_what_where_why():
    guidance = await _guidance_for(
        "Change the retry delay from 1s to 5s and explain what you changed and why"
    )
    assert _has_addition(guidance, "what changed, where, and why")


# SG-0251 / SG-0252: minimal, targeted edits (shared signal).
def test_sg0251_minimal_edit_request():
    signals = detect_intent_signals(
        "Fix only the off-by-one error in this function, change nothing else"
    )
    assert signals.needs_minimal_edit is True


@pytest.mark.asyncio
async def test_sg0251_prompt_changes_only_what_was_asked():
    guidance = await _guidance_for(
        "Fix only the off-by-one error in this function, change nothing else"
    )
    assert _has_addition(guidance, "Change only what the request asks for")
    assert _has_addition(guidance, "Leave every unrelated line exactly as it is")


def test_sg0251_plain_fix_request_is_not_minimal_edit():
    signals = detect_intent_signals("Fix this function so it returns the right total")
    assert signals.needs_minimal_edit is False


# SG-0256: automatic debugging retries — bounded by guidance (D-E4).
@pytest.mark.asyncio
async def test_sg0256_debugging_guidance_bounds_retries():
    guidance = await _guidance_for(
        "Debug this Python function, it returns the wrong result"
    )
    assert _has_addition(guidance, "after two failed attempts, stop")
    assert _has_addition(guidance, "ask for the full error output")


@pytest.mark.asyncio
async def test_sg0256_non_debugging_request_has_no_retry_instruction():
    guidance = await _guidance_for("What is the capital of France?")
    assert not _has_addition(guidance, "failed attempts")


def test_sg0256_loop_detector_stops_and_asks_instead_of_silently_retrying():
    """The production boundary: the code-agent loop detector trips on the
    5th identical consecutive call and the caller must stop and ask the
    user — never auto-retry with a different strategy (code_agent.py)."""
    detector = LoopDetector()
    args = {"path": "main.py"}
    assert [detector.record("read_file", args) for _ in range(4)] == [False] * 4
    assert detector.record("read_file", args) is True
    # A different call resets the streak: legitimate retries below the
    # threshold are not flagged.
    assert detector.record("write_file", args) is False
    assert detector.streak == 1


# SG-0257: clear implementation summaries.
def test_sg0257_implement_request_needs_summary():
    signals = detect_intent_signals(
        "Implement a retry helper with exponential backoff in Python"
    )
    assert signals.needs_implementation_summary is True


def test_sg0257_build_function_request_needs_summary():
    signals = detect_intent_signals("Build a function to sort a list of names")
    assert signals.needs_implementation_summary is True


def test_sg0257_non_code_build_is_not_implementation():
    signals = detect_intent_signals("Build me a bookshelf for the living room")
    assert signals.needs_implementation_summary is False


@pytest.mark.asyncio
async def test_sg0257_prompt_ends_with_summary():
    guidance = await _guidance_for(
        "Implement a retry helper with exponential backoff in Python"
    )
    assert _has_addition(guidance, "End with a short summary of what was implemented")


# SG-0263: preservation of existing working features.
def test_sg0263_preservation_request():
    signals = detect_intent_signals(
        "Add a timeout to this working function without breaking its existing behaviour"
    )
    assert signals.needs_preservation is True


def test_sg0263_preservation_request_is_not_an_implementation_summary():
    # "Add a timeout" is not an implementation request: the object of
    # "add" is "timeout", not code — so no summary instruction fires.
    signals = detect_intent_signals(
        "Add a timeout to this working function without breaking its existing behaviour"
    )
    assert signals.needs_implementation_summary is False


@pytest.mark.asyncio
async def test_sg0263_prompt_names_what_is_preserved():
    guidance = await _guidance_for(
        "Add a timeout to this working function without breaking its existing behaviour"
    )
    assert _has_addition(guidance, "Do not change existing working behaviour")
    assert _has_addition(guidance, "Name the existing features you are preserving")


# SG-0242: separate explanations and implementations.
def test_sg0242_explain_plus_code_needs_separation():
    signals = detect_intent_signals(
        "Write a Python function to parse JSON and explain how it works"
    )
    assert signals.needs_separated_explanation is True


def test_sg0242_explain_existing_code_needs_no_separation():
    signals = detect_intent_signals("Explain this code to me")
    assert signals.needs_separated_explanation is False


def test_sg0242_explain_without_code_needs_no_separation():
    signals = detect_intent_signals("Explain how photosynthesis works")
    assert signals.needs_separated_explanation is False


@pytest.mark.asyncio
async def test_sg0242_prompt_keeps_prose_and_code_separate():
    guidance = await _guidance_for(
        "Write a Python function to parse JSON and explain how it works"
    )
    assert _has_addition(guidance, "Keep explanation and implementation separate")


# SG-0299: verified facts vs inference (already covered — D-E6, pinned here).
@pytest.mark.asyncio
async def test_sg0299_factual_mode_distinguishes_verified_from_inference():
    guidance = await _guidance_for(
        "What is the capital of France? Cite your sources and say what is verified vs inferred"
    )
    assert guidance.mode == QueryMode.FACTUAL
    assert guidance.intent.needs_citations is True
    assert _has_addition(guidance, "Distinguish verified facts from speculation")
    assert _has_addition(guidance, "Distinguish between established facts and inferences")


# Prompt-injector direct tests: each new flag maps to its instruction.
@pytest.mark.parametrize(
    "flag, fragment",
    [
        ("needs_assumption_check", "State the assumptions you are making"),
        ("needs_error_detection", "reconsider your first reading"),
        ("needs_error_explanation", "what the error means"),
        ("needs_debugging", "Diagnose first"),
        ("needs_refactoring", "Refactor without changing behaviour"),
        ("needs_change_explanation", "what changed, where, and why"),
        ("needs_minimal_edit", "Change only what the request asks for"),
        ("needs_implementation_summary", "short summary of what was implemented"),
        ("needs_preservation", "Do not change existing working behaviour"),
        ("needs_separated_explanation", "Keep explanation and implementation separate"),
    ],
)
def test_prompt_addition_per_new_flag(flag, fragment):
    guidance = ResponseGuidance(
        mode=QueryMode.CODING, intent=IntentSignal(**{flag: True})
    )
    additions = build_system_prompt_additions(guidance)
    assert any(fragment.lower() in a.lower() for a in additions)


def test_prompt_additions_absent_without_new_flags():
    guidance = ResponseGuidance(mode=QueryMode.CODING)
    additions = build_system_prompt_additions(guidance)
    joined = " ".join(additions).lower()
    for fragment in (
        "assumptions you are making",
        "reconsider your first reading",
        "diagnose first",
        "refactor without changing behaviour",
        "change only what the request asks for",
    ):
        assert fragment not in joined


def test_trigger_patterns_include_output_quality_categories():
    patterns = get_trigger_patterns()
    for category in (
        "assumption", "error_detection", "error_explanation", "debugging",
        "debugging_weak", "refactoring", "change_explanation",
        "minimal_edit", "preservation", "comparison",
    ):
        assert category in patterns
        assert len(patterns[category]) > 0


# ============================================================================
# Output-side checkers: GOOD fixture must pass, DEGRADED must fail
# ============================================================================

# --- SG-0206 layout ---

GOOD_COMPARISON = """\
| Feature | REST | GraphQL |
| --- | --- | --- |
| Endpoints | Many | One |
| Over-fetching | Common | Rare |

REST is the safer default for a simple mobile API.
"""

DEGRADED_COMPARISON = """\
REST and GraphQL are both fine. REST uses many endpoints while GraphQL
uses one, and GraphQL avoids over-fetching. Pick whichever you prefer.
"""

GOOD_HOWTO = """\
1. Open the settings page.
2. Click "Providers".
3. Paste the key and save.
"""

DEGRADED_HOWTO = """\
Open the settings page, click Providers, paste the key and save. That is all.
"""

GOOD_LIST = """\
- Fast startup
- Small memory footprint
- Easy to install
"""

DEGRADED_LIST = """\
It starts fast, uses little memory, and is easy to install.
"""


def test_sg0206_checker_passes_table_and_fails_prose():
    assert check_layout_for_request("comparison", GOOD_COMPARISON)["passed"] is True
    assert check_layout_for_request("comparison", DEGRADED_COMPARISON)["passed"] is False


def test_sg0206_checker_howto_and_list_kinds():
    assert check_layout_for_request("howto", GOOD_HOWTO)["passed"] is True
    assert check_layout_for_request("howto", DEGRADED_HOWTO)["passed"] is False
    assert check_layout_for_request("list", GOOD_LIST)["passed"] is True
    assert check_layout_for_request("list", DEGRADED_LIST)["passed"] is False


# --- SG-0231 assumptions ---

GOOD_ASSUMPTIONS = """\
Assumption: the app runs on Python 3.12 and the crash happens on save,
not on load. If either is wrong, the steps below will not apply.

Try deleting the lock file and saving again.
"""

DEGRADED_ASSUMPTIONS = """\
Try deleting the lock file and saving again. That should fix the crash.
"""


def test_sg0231_checker_passes_stated_assumption_and_fails_silent_one():
    assert check_assumption_statement(GOOD_ASSUMPTIONS)["passed"] is True
    assert check_assumption_statement(DEGRADED_ASSUMPTIONS)["passed"] is False


# --- SG-0232 error detection and reconsideration ---

GOOD_RECONSIDERATION = """\
Actually, on closer look this is wrong: the function subtracts
(`a - b`) instead of adding, even though the comment says it adds.

```python
def add(a, b):
    return a + b
```
"""

DEGRADED_RECONSIDERATION = """\
The code looks correct. It adds two numbers and returns the result.
"""


def test_sg0232_checker_passes_reconsideration_and_fails_rubber_stamp():
    good = check_error_reconsideration(
        GOOD_RECONSIDERATION,
        error_tokens=["subtract", "minus"],
        corrected_fragment="return a + b",
    )
    degraded = check_error_reconsideration(
        DEGRADED_RECONSIDERATION,
        error_tokens=["subtract", "minus"],
        corrected_fragment="return a + b",
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0243 error explanation ---

GOOD_ERROR_EXPLANATION = """\
Error: TypeError: 'NoneType' object is not subscriptable

Cause: the variable is None at this point, so indexing it fails.

Fix: check for None before indexing, or find why the lookup returned None.
"""

DEGRADED_ERROR_EXPLANATION = """\
You got a TypeError: 'NoneType' object is not subscriptable. That is the error.
"""


def test_sg0243_checker_passes_cause_and_fix_and_fails_restatement():
    good = check_error_explanation(GOOD_ERROR_EXPLANATION, error_name="NoneType")
    degraded = check_error_explanation(DEGRADED_ERROR_EXPLANATION, error_name="NoneType")
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0244 code debugging (fix is executed, D-E2) ---

TOTAL_TEST = "assert total([1, 2, 3]) == 6\nassert total([]) == 0\n"

GOOD_DEBUGGING = """\
The bug is that the loop uses range(len(xs) - 1), so it skips the last
element of the list.

```python
def total(xs):
    s = 0
    for i in range(len(xs)):
        s += xs[i]
    return s
```

Verify it by running total([1, 2, 3]) — it should return 6.
"""

DEGRADED_DEBUGGING = """\
Here is a fixed version:

```python
def total(xs):
    s = 0
    for i in range(len(xs) - 1):
        s += xs[i]
    return s
```
"""


def test_sg0244_checker_passes_working_fix_and_fails_broken_fix():
    good = check_debugging_reply(
        GOOD_DEBUGGING,
        bug_tokens=["skips the last", "last element"],
        fixed_fragment="range(len(xs))",
        test_source=TOTAL_TEST,
    )
    degraded = check_debugging_reply(
        DEGRADED_DEBUGGING,
        bug_tokens=["skips the last", "last element"],
        fixed_fragment="range(len(xs))",
        test_source=TOTAL_TEST,
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0245 code refactoring (behaviour preserved by execution, D-E2) ---

ORIGINAL_PRICE = """\
def price(qty, unit, discount):
    if discount:
        return qty * unit - qty * unit * discount / 100
    return qty * unit
"""

PRICE_TEST = (
    "assert price(2, 10, 0) == 20\n"
    "assert price(2, 10, 50) == 10\n"
    "assert price(3, 5, 20) == 12\n"
)

GOOD_REFACTORING = """\
Changes: extracted the subtotal into a `total` variable and applied the
discount to it, instead of repeating the multiplication.

```python
def price(qty, unit, discount):
    total = qty * unit
    if discount:
        total -= total * discount / 100
    return total
```

Behaviour is preserved: the same inputs give the same prices.
"""

DEGRADED_REFACTORING = """\
Changes: extracted the subtotal into a `total` variable.

```python
def calc_price(qty, unit, discount):
    total = qty * unit
    if discount:
        total -= total * discount / 100
    return total
```
"""


def test_sg0245_checker_passes_preserving_refactor_and_fails_renaming_one():
    good = check_refactoring(
        GOOD_REFACTORING,
        original_code=ORIGINAL_PRICE,
        test_source=PRICE_TEST,
        change_tokens=["extracted", "total"],
    )
    degraded = check_refactoring(
        DEGRADED_REFACTORING,
        original_code=ORIGINAL_PRICE,
        test_source=PRICE_TEST,
        change_tokens=["extracted", "total"],
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0250 explanation of code changes ---

GOOD_CHANGE_EXPLANATION = """\
What changed:

- Retry delay: changed from 1s to 5s because the provider rate-limits
  bursts, so a longer delay avoids 429 errors.

- Timeout: raised from 10s to 30s because slow models need more time
  to return the first token.
"""

DEGRADED_CHANGE_EXPLANATION = """\
```python
RETRY_DELAY = 5
TIMEOUT = 30
```
"""


def test_sg0250_checker_passes_reasoned_changes_and_fails_code_only():
    good = check_change_explanation(
        GOOD_CHANGE_EXPLANATION, changed_items=["retry delay", "timeout"]
    )
    degraded = check_change_explanation(
        DEGRADED_CHANGE_EXPLANATION, changed_items=["retry delay", "timeout"]
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0251 / SG-0252 minimal, targeted edits (shared checker, D-E3) ---

ORIGINAL_MINIMAL = """\
def add(a, b):
    return a - b


def greet(name):
    return "Hello, " + name
"""

GOOD_MINIMAL_EDIT = """\
def add(a, b):
    return a + b


def greet(name):
    return "Hello, " + name
"""

DEGRADED_MINIMAL_EDIT = """\
def add(a, b):
    return a + b


def greet(name):
    return "Hi, " + name
"""


def test_sg0251_sg0252_checker_passes_scoped_edit_and_fails_rewrite():
    good = check_minimal_edit(
        ORIGINAL_MINIMAL, GOOD_MINIMAL_EDIT, target_function="add"
    )
    degraded = check_minimal_edit(
        ORIGINAL_MINIMAL, DEGRADED_MINIMAL_EDIT, target_function="add"
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


def test_sg0251_checker_fails_when_target_is_unchanged():
    unchanged = check_minimal_edit(
        ORIGINAL_MINIMAL, ORIGINAL_MINIMAL, target_function="add"
    )
    assert unchanged["passed"] is False


# --- SG-0257 implementation summaries ---

GOOD_SUMMARY = """\
```python
def retry(fn, attempts=3):
    delay = 1
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("all attempts failed")
```

Summary

Implemented a retry helper with exponential backoff and jitter: the
helper retries the call, the backoff doubles the delay each time, and
the jitter spreads retries out. Verify it by calling it with a function
that fails twice and succeeds on the third try.
"""

DEGRADED_SUMMARY = """\
```python
def retry(fn, attempts=3):
    delay = 1
    for i in range(attempts):
        try:
            return fn()
        except Exception:
            time.sleep(delay)
            delay *= 2
    raise RuntimeError("all attempts failed")
```
"""


def test_sg0257_checker_passes_summary_and_fails_code_dump():
    good = check_implementation_summary(
        GOOD_SUMMARY, expected_pieces=["retry helper", "backoff", "jitter"]
    )
    degraded = check_implementation_summary(
        DEGRADED_SUMMARY, expected_pieces=["retry helper", "backoff", "jitter"]
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0263 preservation of existing working features ---

ORIGINAL_WORKING = """\
def add(a, b):
    return a + b


def greet(name):
    return "Hello, " + name
"""

WORKING_TEST = (
    'assert add(2, 3) == 5\n'
    'assert greet("Al") == "Hello, Al"\n'
)

GOOD_PRESERVATION = """\
Preserved: add still returns the sum of its arguments, and greet still
returns the greeting. The timeout only adds a new optional parameter.

```python
def add(a, b, timeout=30):
    return a + b


def greet(name):
    return "Hello, " + name
```
"""

DEGRADED_PRESERVATION = """\
Preserved: add still returns the sum, and greet still returns the greeting.

```python
def add(a, b, timeout=30):
    return a + b


def greet(name):
    return "Hi, " + name
```
"""


def test_sg0263_checker_passes_preserving_edit_and_fails_breaking_one():
    good = check_preservation(
        GOOD_PRESERVATION,
        original_code=ORIGINAL_WORKING,
        preserved_names=["add", "greet"],
        test_source=WORKING_TEST,
    )
    degraded = check_preservation(
        DEGRADED_PRESERVATION,
        original_code=ORIGINAL_WORKING,
        preserved_names=["add", "greet"],
        test_source=WORKING_TEST,
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# --- SG-0242 separate explanations and implementations ---

GOOD_SEPARATED = """\
The function loads a JSON string into a Python value. It uses the
standard library, so there is nothing to install.

```python
import json


def parse_json(s):
    return json.loads(s)
```

Call it with a JSON string and it returns the parsed value.
"""

DEGRADED_INLINE = """\
Use `json.loads(s)` to parse it — `import json` first, then
`def parse_json(s): return json.loads(s)` gives you the value.
"""

DEGRADED_INTERLEAVED = """\
The function loads a JSON string into a Python value.

```python
import json


def parse_json(s):
    return json.loads(s)
```

Now that the code is shown, here is a long explanation of why the
standard library is the right choice, how json.loads handles nested
objects and arrays, what happens with invalid input, and why you should
not write your own parser for this when the standard library already
covers every edge case you are likely to meet in practice.

```python
def parse_json_safe(s):
    try:
        return json.loads(s)
    except ValueError:
        return None
```
"""


def test_sg0242_checker_passes_separated_and_fails_inline():
    assert check_separated_explanation_and_code(GOOD_SEPARATED)["passed"] is True
    assert check_separated_explanation_and_code(DEGRADED_INLINE)["passed"] is False


def test_sg0242_checker_fails_interleaved_prose_and_code():
    assert check_separated_explanation_and_code(DEGRADED_INTERLEAVED)["passed"] is False


def test_sg0242_checker_layout_kind_code_delegates():
    assert check_layout_for_request("code", GOOD_SEPARATED)["passed"] is True


# --- SG-0299 verified facts vs inference ---

GOOD_VERIFIED = """\
Verified: Paris is the capital of France.

Inference: the best time to visit is probably spring, inferred from the
mild weather and smaller crowds.
"""

DEGRADED_VERIFIED = """\
Paris is the capital of France. The best time to visit is probably spring.
"""


def test_sg0299_checker_passes_labelled_claims_and_fails_bare_speculation():
    good = check_verified_vs_inference(
        GOOD_VERIFIED,
        verified_claims=["Paris is the capital"],
        inferred_claims=["best time to visit is probably spring"],
    )
    degraded = check_verified_vs_inference(
        DEGRADED_VERIFIED,
        verified_claims=["Paris is the capital"],
        inferred_claims=["best time to visit is probably spring"],
    )
    assert good["passed"] is True
    assert degraded["passed"] is False


# ============================================================================
# Battery aggregation
# ============================================================================

def test_run_battery_aggregates_good_and_degraded():
    battery = run_battery(
        [
            check_layout_for_request("comparison", GOOD_COMPARISON),
            check_assumption_statement(GOOD_ASSUMPTIONS),
            check_layout_for_request("comparison", DEGRADED_COMPARISON),
        ]
    )
    assert battery["passed"] == 2
    assert battery["total"] == 3
    assert battery["ok"] is False
    assert run_battery(
        [
            check_layout_for_request("comparison", GOOD_COMPARISON),
            check_assumption_statement(GOOD_ASSUMPTIONS),
        ]
    )["ok"] is True
