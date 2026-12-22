---
id: publication-figures
name: Publication Figures
category: engineering
invocation: both
description: "Publication-quality figures — one message per figure, honest axes, colourblind-safe palettes, and vector output with the data behind it. Use when making a figure for a paper, report, or presentation."
tags: [figures, visualization, plotting]
triggers: ["publication-quality figure", "figure for publication"]
---

# Publication Figures

## Process
1. **One message per figure** — write the message as a sentence
   before plotting. If the figure needs two sentences, it is two
   figures.
2. **Choose the encoding from the data** — bars for counts, lines
   for trends over an ordered axis, points for relationships, never
   a pie chart for more than three slices. The encoding must not
   flatter the result.
3. **Make the axes honest** — bar charts start at zero; any axis
   truncation is labelled on the figure itself, not in a footnote.
   Units and n go on the axes, not in the caption alone.
4. **Colour for everyone** — a colourblind-safe palette, and the
   figure must still read in greyscale (shape or label, not colour
   alone, carries the distinction).
5. **Export and keep the data** — vector output (SVG/PDF) with fonts
   embedded, sized for its final placement; the data and the script
   that made the figure are kept next to it so the figure can be
   remade exactly.

## Rules
- Never hand-draw a value: every plotted point traces to the
  underlying data.
- Never crop, stretch, or re-scale a figure to make an effect look
  bigger; the aspect ratio is chosen before seeing the result.
- The caption states what the figure shows and what to conclude
  from it — a caption that only names the axes is unfinished.

## Validation checklist
- [ ] Each figure carries exactly one message, stated in its caption.
- [ ] Axes start at zero for bar charts; any truncation is labelled on the figure.
- [ ] Colours are colourblind-safe and the figure still reads in greyscale.
- [ ] Every plotted point traces to the underlying data (no hand-drawn values).
- [ ] Exported as vector (SVG/PDF) with fonts embedded and sized for its final placement.
