"""Deterministic user-language eval (SG-0187).

The language signal in ``language.py`` is the provider-independent
half of language-aware responses — this module is its measurement
half: pure, deterministic, test-time only (mirrors
``proficiency_eval.py``). No production path calls it. It scores the
REAL detection (``detect_user_language``) against a labelled set of
fixture messages:

* Confident non-English: one case per detector language (fr/es/de/
  it/pt/nl), plus a second French and Spanish variant.
* English: ordinary English requests, including a technical one.
* The ambiguous slice: short messages, Hindi (outside the
  detector's seven languages), code, and a code-switched message —
  all must yield "" (no prompt line), never a confident
  non-English call.

Thresholds (recorded in RESUME.md, D-RQ3-2): accuracy >= 90%, 0
false confident calls on the ambiguous slice. A false confident
call is a NON-ENGLISH verdict on a case whose expected language is
"" — that is the error that would put a wrong-language instruction
in the prompt. An English verdict on a mixed message is inaccurate
but safe (it emits no line), so it counts against accuracy only.
Live provider reply-language behaviour is never claimed from these
fixture messages.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .language import detect_user_language

# Recorded thresholds (D-RQ3-2, RESUME.md).
ACCURACY_THRESHOLD = 0.90
MAX_FALSE_CONFIDENT = 0


@dataclass(frozen=True)
class EvalCase:
    """One labelled message.

    ``expected`` is the language code a reasonable reader would
    infer ("" when the message is English, too short, ambiguous, or
    in a language outside the detector's seven).
    """

    message: str
    expected: str
    note: str = ""


def _case(message: str, expected: str, note: str = "") -> EvalCase:
    return EvalCase(message=message, expected=expected, note=note)


EVAL_CASES: list[EvalCase] = [
    # --- Confident non-English: one per detector language. ---
    _case("Bonjour, je voudrais savoir comment fonctionne ce systeme "
          "avec les donnees et les utilisateurs de notre entreprise",
          "fr", "French request, several distinct stopwords"),
    _case("Hola, me gustaria saber como funciona este sistema con los "
          "datos y los usuarios de la empresa",
          "es", "Spanish request, several distinct stopwords"),
    _case("Wie funktioniert dieses System mit den Daten und den "
          "Benutzern in unserer Firma genau",
          "de", "German request, several distinct stopwords"),
    _case("Come funziona questo sistema con i dati e gli utenti della "
          "nostra azienda per favore",
          "it", "Italian request, several distinct stopwords"),
    _case("Como funciona este sistema com os dados e os usuarios da "
          "nossa empresa por favor",
          "pt", "Portuguese request, several distinct stopwords"),
    _case("Hoe werkt dit systeem met de gegevens en de gebruikers van "
          "ons bedrijf precies",
          "nl", "Dutch request, several distinct stopwords"),
    _case("Je ne comprends pas pourquoi les donnees ne sont pas "
          "visibles dans le rapport avec les utilisateurs",
          "fr", "second French variant"),
    _case("Por favor, puedes explicarme como se configuran los "
          "usuarios y los permisos en este sistema de la empresa",
          "es", "second Spanish variant"),
    # --- English: ordinary requests, including a technical one. ---
    _case("What is the capital of France and how does the system work "
          "with users",
          "", "English request"),
    _case("Explain how photosynthesis works in simple terms for a "
          "beginner student",
          "", "English request, simple terms"),
    _case("How do I reset my password for this account",
          "", "English request, short but plainly English"),
    _case("Can you explain quantum entanglement in depth",
          "", "English technical request — terminology is not language"),
    # --- Ambiguous slice: must yield "" (no prompt line), never a
    # confident non-English call. ---
    _case("Bonjour", "", "too short — too few distinct stopword hits"),
    _case("Hola, que tal", "", "too short — too few distinct stopword hits"),
    _case("Namaste, aap kaise hain, mujhe madad chahiye",
          "", "Hindi — outside the detector's seven languages"),
    _case("def sort_items(items): return sorted(items)",
          "", "code, not prose"),
    _case("Hello", "", "too little signal"),
    _case("Je ne sais pas, maybe we should check the code and the data",
          "", "code-switched French/English — must not pick a language"),
]


def evaluate_language(
    cases: list[EvalCase] | None = None,
    detector: Any = None,
) -> dict[str, Any]:
    """Score the real detection against the labelled cases.

    Returns {accuracy, correct, total, false_confident, ok, rows}.
    A false confident call is a non-English verdict on a case whose
    expected language is "".
    """
    if cases is None:
        cases = EVAL_CASES
    detect = detector or detect_user_language

    rows: list[dict[str, Any]] = []
    correct = 0
    false_confident = 0
    for case in cases:
        got: str = detect(case.message)
        passed = got == case.expected
        correct += int(passed)
        if case.expected == "" and got != "":
            false_confident += 1
        rows.append({
            "message": case.message,
            "expected": case.expected,
            "got": got,
            "ok": passed,
            "note": case.note,
        })
    total = len(cases)
    accuracy = correct / total if total else 1.0
    return {
        "accuracy": accuracy,
        "correct": correct,
        "total": total,
        "false_confident": false_confident,
        "ok": (
            accuracy >= ACCURACY_THRESHOLD
            and false_confident <= MAX_FALSE_CONFIDENT
        ),
        "rows": rows,
    }


__all__ = [
    "ACCURACY_THRESHOLD",
    "EVAL_CASES",
    "EvalCase",
    "MAX_FALSE_CONFIDENT",
    "evaluate_language",
]
