"""
learn/classmates.py — classmates + teacher-moderated roundtable (P3-61).

OpenMAIC runs a classroom of AI teachers *and peers* that lecture,
discuss and debate. Sangam's Learn surface already has a Teacher +
Tutor (``classroom.py``); this module adds the peer side on top of the
same ``_complete`` / ``stream_completion`` path — no new provider code.

D-P61-3 (fixed, recorded before implementing): three classmates with
fixed stances, one turn each, teacher summarises. Turn order is
Teacher poses the question → Sceptic → Applier → Questioner → Teacher
summary. Max 3 rounds per session; each turn capped at ~120 words.
Roles are prompt text here, not user-configurable in this batch.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import backend.learn.classroom as classroom_mod
from backend.learn.classroom import LearnError

MAX_ROUNDS = 3
TURN_WORD_CAP = 120

CLASSMATES: tuple[dict[str, str], ...] = (
    {
        "key": "sceptic",
        "name": "Sceptic",
        "stance": (
            "You are the Sceptic classmate. Probe the weak point of the "
            "claim just made: the hidden assumption, the counterexample, "
            "the case where it breaks. Be fair, not contrarian for sport."
        ),
    },
    {
        "key": "applier",
        "name": "Applier",
        "stance": (
            "You are the Applier classmate. Give one concrete real-world "
            "application of the idea just discussed — a named situation, "
            "who does what, and what changes because of it."
        ),
    },
    {
        "key": "questioner",
        "name": "Questioner",
        "stance": (
            "You are the Questioner classmate. Ask the question a "
            "confused learner would ask at this point — the thing that "
            "still does not quite make sense — and say briefly why it "
            "is confusing."
        ),
    },
)

TEACHER_SUMMARY_PROMPT = """You are the teacher moderating a classroom roundtable.
The classmates have just discussed the topic below. Summarise the
discussion in under 120 words: the point the class now agrees on, the
one open disagreement or question that remains, and what the learner
should take away. Do not introduce new claims."""


@dataclass
class Turn:
    speaker: str  # "teacher" | classmate key
    name: str
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"speaker": self.speaker, "name": self.name, "text": self.text}


@dataclass
class Roundtable:
    topic: str
    question: str
    rounds: int
    turns: list[Turn] = field(default_factory=list)
    summary: str = ""

    def as_dict(self) -> dict:
        return {
            "topic": self.topic,
            "question": self.question,
            "rounds": self.rounds,
            "turns": [turn.as_dict() for turn in self.turns],
            "summary": self.summary,
        }


def default_question(topic: str) -> str:
    return (
        f"What is the most important thing to understand about {topic}, "
        "and what could go wrong if we get it wrong?"
    )


def _transcript(turns: list[Turn]) -> str:
    return "\n\n".join(f"{turn.name}: {turn.text}" for turn in turns)


async def run_roundtable(
    topic: str, question: str | None, model_id: str, db, *, rounds: int = 1
) -> Roundtable:
    """Run a teacher-moderated roundtable on *topic*.

    Order per round: Sceptic → Applier → Questioner (the teacher's
    question opens the session, the teacher's summary closes it).
    ``rounds`` is capped at :data:`MAX_ROUNDS` so a roundtable cannot
    run away. An empty turn from any agent is an honest error.
    """
    if not (topic or "").strip():
        raise LearnError("Empty topic.")
    if rounds < 1 or rounds > MAX_ROUNDS:
        raise LearnError(f"A roundtable runs 1–{MAX_ROUNDS} rounds.")
    topic = topic.strip()
    question = (question or "").strip() or default_question(topic)
    turns: list[Turn] = [Turn(speaker="teacher", name="Teacher", text=question)]
    for round_no in range(1, rounds + 1):
        for mate in CLASSMATES:
            context = (
                f"Topic: {topic}\nDiscussion question: {question}\n\n"
                f"Discussion so far (round {round_no} of {rounds}):\n"
                f"{_transcript(turns)}\n\n"
                "Your turn now. Keep it under "
                f"{TURN_WORD_CAP} words."
            )
            text = await classroom_mod._complete(
                model_id,
                [
                    {"role": "system", "content": mate["stance"]},
                    {"role": "user", "content": context},
                ],
                db,
                temperature=0.7,
            )
            if not text:
                raise LearnError(f"The {mate['name']} classmate produced an empty turn.")
            turns.append(Turn(speaker=mate["key"], name=mate["name"], text=text))
    summary = await classroom_mod._complete(
        model_id,
        [
            {"role": "system", "content": TEACHER_SUMMARY_PROMPT},
            {
                "role": "user",
                "content": (
                    f"Topic: {topic}\nDiscussion question: {question}\n\n"
                    f"Full discussion:\n{_transcript(turns)}"
                ),
            },
        ],
        db,
        temperature=0.6,
    )
    if not summary:
        raise LearnError("The teacher produced an empty roundtable summary.")
    return Roundtable(topic=topic, question=question, rounds=rounds, turns=turns, summary=summary)


__all__ = [
    "CLASSMATES",
    "MAX_ROUNDS",
    "TURN_WORD_CAP",
    "Roundtable",
    "Turn",
    "default_question",
    "run_roundtable",
]
