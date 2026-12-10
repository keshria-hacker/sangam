---
id: scientific-brainstorming
name: Scientific Brainstorming
category: knowledge
invocation: both
description: "Scientific brainstorming — generate research directions divergently, then prune them against evidence, feasibility, and what is already known. Use when looking for the next research direction or experiment."
parameters:
  - name: topic
    type: string
    description: The research area or question to brainstorm around
    required: true
tags: [brainstorming, ideation]
triggers: ["brainstorm research ideas", "scientific brainstorming"]
---

# Scientific Brainstorming

## Process
1. **Diverge first, judge later** — generate at least ten candidate
   directions before any pruning. Early judgement kills the idea
   that would have worked after one twist.
2. **Vary the angle** — for each direction, try its opposite, its
   cheaper version, its cross-field cousin, and its "what if the
   standard assumption is wrong" version. Same-angle ideas are one
   idea, not four.
3. **Constrain against evidence** — every surviving direction names
   the evidence or gap that motivates it. A direction with no
   evidence behind it is a wish.
4. **Check what is already known** — a direction that reinvents a
   published result is not a direction; check before committing.
5. **Name the riskiest assumption** — for each direction, what is
   the one belief it stands on, and what is the cheapest test of
   that belief? A direction whose risk cannot be tested cheaply is
   a direction for later.
6. **Commit to one next step** — the session ends with a single
   committed action, not a list of maybes.

Topic: {{topic}}

## Rules
- Quantity before quality in the diverge phase; quality before
  commitment in the prune phase. Mixing the phases produces few
  ideas and no decisions.
- Never prune on novelty alone — a boring direction with strong
  evidence beats a novel one with none.
- Record the pruned ideas with their reason; a direction pruned
  for lack of evidence today may be the right one when the evidence
  arrives.

## Validation checklist
- [ ] At least ten candidate directions were generated before any pruning.
- [ ] Every surviving direction names the evidence or gap that motivates it.
- [ ] Ideas were checked against what is already known (no re-invention).
- [ ] Each direction states its riskiest assumption and how to test it cheaply.
- [ ] The session ends with one committed next step, not a list of maybes.
