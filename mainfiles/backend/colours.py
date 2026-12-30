"""colours.py — plain colour words -> hex (P51B20-B).

A person (or a small local model acting for them) writes "red",
"sky blue" or "#f00"; several surfaces only accepted "#ff0000"
and refused the rest with hex/regex jargon. One leaf table so
calendar, diagram brands and the everyday colour tool agree.
Unknown words return None — never a guessed colour.
"""
from __future__ import annotations

import re

NAMED_COLOURS = {
    "black": "#000000", "white": "#ffffff", "red": "#ff0000",
    "green": "#008000", "blue": "#0000ff", "yellow": "#ffff00",
    "orange": "#ffa500", "purple": "#800080", "pink": "#ffc0cb",
    "brown": "#a52a2a", "grey": "#808080", "gray": "#808080",
    "silver": "#c0c0c0", "gold": "#ffd700", "maroon": "#800000",
    "navy": "#000080", "teal": "#008080", "turquoise": "#40e0d0",
    "violet": "#ee82ee", "indigo": "#4b0082", "lavender": "#e6e6fa",
    "beige": "#f5f5dc", "ivory": "#fffff0", "coral": "#ff7f50",
    "salmon": "#fa8072", "khaki": "#f0e68c", "olive": "#808000",
    "lime": "#00ff00", "mint": "#98ff98", "sky blue": "#87ceeb",
    "dark blue": "#00008b", "light blue": "#add8e6",
    "dark green": "#006400", "light green": "#90ee90",
    "dark red": "#8b0000", "light pink": "#ffb6c1",
    "hot pink": "#ff69b4", "magenta": "#ff00ff", "cyan": "#00ffff",
    "aqua": "#00ffff", "saffron": "#f4c430", "cream": "#fffdd0",
    "peach": "#ffe5b4", "rose": "#ff007f", "amber": "#ffbf00",
    "emerald": "#50c878", "ruby": "#e0115f", "sapphire": "#0f52ba",
    "charcoal": "#36454f", "chocolate": "#d2691e",
    "crimson": "#dc143c", "scarlet": "#ff2400",
}


def normalise_colour(raw: object) -> str | None:
    """'red' / 'sky-blue' / '#f00' / 'FF0000' -> '#ff0000', else None."""
    if not isinstance(raw, str):
        return None
    value = " ".join(raw.strip().lower().replace("-", " ")
                     .replace("_", " ").split())
    if not value:
        return None
    if value in NAMED_COLOURS:
        return NAMED_COLOURS[value]
    match = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{6})", value)
    if not match:
        return None
    hexpart = match.group(1)
    if len(hexpart) == 3:
        hexpart = "".join(c * 2 for c in hexpart)
    return "#" + hexpart


def colour_rgb(raw: object) -> tuple[int, int, int] | None:
    hexvalue = normalise_colour(raw)
    if hexvalue is None:
        return None
    return tuple(int(hexvalue[i:i + 2], 16)  # type: ignore[return-value]
                 for i in (1, 3, 5))
