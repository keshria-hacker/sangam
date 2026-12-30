"""
learn/slides.py — generated slide decks (P3-61).

OpenMAIC turns a topic into slides. Sangam's teacher does the same:
it emits a structured deck as JSON, which the Learn UI renders as a
navigable deck (prev/next + keyboard). Slides are markdown-derived
and rendered by Sangam's existing markdown machinery — no new
renderer, and no new diagram renderer: ``figure_note`` is text only
in this batch (a diagram is a future batch — it must not silently
render a wrong diagram).

D-P61-5: deck shape ``{title, slides: [{heading, bullets: [≤5],
figure_note?}]}``, capped at 10 slides, produced by the teacher as
JSON and parsed strictly — a malformed deck is an honest error, never
a hallucinated render.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import backend.learn.classroom as classroom_mod
from backend.learn.classroom import LearnError

MAX_SLIDES = 10
MAX_BULLETS = 5

SLIDES_PROMPT = """You are a skilled teacher turning a lesson into a slide deck.

Return ONLY a JSON object, no other text, in exactly this shape:

{"title": "Deck title",
 "slides": [{"heading": "Slide heading",
             "bullets": ["one short bullet", "another bullet"],
             "figure_note": "optional one-line note describing a figure that would help here"}]}

Rules:
- 3 to 10 slides. Each slide: a short heading and 1–5 bullets.
- Bullets are short phrases, not paragraphs — at most ~15 words each.
- "figure_note" is optional and is TEXT ONLY: describe the figure, do
  not invent data for it.
- Cover the lesson's big idea, the mechanism, the misconception, and
  the check question, in that order where it fits."""


@dataclass
class Slide:
    heading: str
    bullets: list[str] = field(default_factory=list)
    figure_note: str | None = None

    def as_dict(self) -> dict:
        out: dict = {"heading": self.heading, "bullets": list(self.bullets)}
        if self.figure_note:
            out["figure_note"] = self.figure_note
        return out


@dataclass
class Deck:
    title: str
    slides: list[Slide] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"title": self.title, "slides": [slide.as_dict() for slide in self.slides]}


def _extract_json_object(raw: str) -> object:
    """Extract the first JSON object from a model reply, strictly."""
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if not match:
        raise LearnError("The teacher's reply could not be read as a slide deck. "
                         "Try again — a stronger model usually fixes this.")
    try:
        return json.loads(match.group(0))
    except json.JSONDecodeError as exc:
        raise LearnError("The teacher's reply could not be read as a slide deck. "
                         "Try again — a stronger model usually fixes this.") from exc


def validate_deck(data: object) -> Deck:
    """Validate a decoded deck object; raises ``LearnError`` on any flaw."""
    if not isinstance(data, dict):
        raise LearnError("A slide deck must be a JSON object.")
    title = (data.get("title") or "").strip() if isinstance(data.get("title"), str) else ""
    if not title:
        raise LearnError("A slide deck needs a title.")
    raw_slides = data.get("slides")
    if not isinstance(raw_slides, list) or not raw_slides:
        raise LearnError("A slide deck needs at least one slide.")
    if len(raw_slides) > MAX_SLIDES:
        raise LearnError(f"A slide deck has at most {MAX_SLIDES} slides.")
    slides: list[Slide] = []
    for index, raw_slide in enumerate(raw_slides, start=1):
        if not isinstance(raw_slide, dict):
            raise LearnError(f"Slide {index} is not an object.")
        heading = raw_slide.get("heading")
        if not isinstance(heading, str) or not heading.strip():
            raise LearnError(f"Slide {index} needs a heading.")
        bullets = raw_slide.get("bullets")
        if not isinstance(bullets, list) or not bullets:
            raise LearnError(f"Slide {index} needs at least one bullet.")
        if len(bullets) > MAX_BULLETS:
            raise LearnError(f"Slide {index} has more than {MAX_BULLETS} bullets.")
        clean_bullets = []
        for bullet in bullets:
            if not isinstance(bullet, str) or not bullet.strip():
                raise LearnError(f"Slide {index} has an empty bullet.")
            clean_bullets.append(bullet.strip())
        figure_note = raw_slide.get("figure_note")
        if figure_note is not None and (
            not isinstance(figure_note, str) or not figure_note.strip()
        ):
            raise LearnError(f"Slide {index} has an empty figure_note.")
        slides.append(
            Slide(
                heading=heading.strip(),
                bullets=clean_bullets,
                figure_note=figure_note.strip() if isinstance(figure_note, str) else None,
            )
        )
    return Deck(title=title, slides=slides)


def parse_deck_json(raw: str) -> Deck:
    """Parse + validate a teacher reply into a :class:`Deck`."""
    return validate_deck(_extract_json_object(raw or ""))


async def generate_slides(topic: str, lesson: str, model_id: str, db) -> Deck:
    """Teacher agent produces a slide deck from a lesson (or a topic)."""
    if not (topic or "").strip():
        raise LearnError("Empty topic.")
    user_content = f"Topic: {topic.strip()}"
    if (lesson or "").strip():
        user_content += f"\n\nLesson to turn into slides:\n{lesson.strip()[:8000]}"
    raw = await classroom_mod._complete(
        model_id,
        [
            {"role": "system", "content": SLIDES_PROMPT},
            {"role": "user", "content": user_content},
        ],
        db,
        temperature=0.6,
    )
    if not raw:
        raise LearnError("The teacher produced an empty slide deck.")
    return parse_deck_json(raw)


__all__ = [
    "MAX_BULLETS",
    "MAX_SLIDES",
    "Deck",
    "Slide",
    "generate_slides",
    "parse_deck_json",
    "validate_deck",
]
