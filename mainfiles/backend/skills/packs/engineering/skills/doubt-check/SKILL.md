---
id: doubt-check
name: Doubt Check
category: engineering
invocation: both
description: "Attack your own plan before building it: list the assumptions, try to break each one, and keep only what survives. Use when the work is risky, irreversible, or expensive work, or whenever the first plan arrived too easily."
tags: [doubt, assumptions, risk]
triggers: ["doubt check", "attack this plan", "what could go wrong"]
parameters:
  - name: plan
    type: string
    description: The plan or decision to attack, in plain words
    required: true
---
# Doubt Check

Plan under attack: {{plan}}

## Rules
1. List every assumption the plan rests on — about the data, the user,
   the environment, and the tools. Unstated assumptions count double.
2. For each assumption, write the cheapest way it could be false and
   what breaks if it is. Check the ones that are cheap to check now.
3. Argue the opposite decision honestly for one paragraph. If the
   opposite is stronger, change the plan and say why.
4. Name the irreversible step (delete, send, spend, publish) and put a
   human approval or an undo path in front of it.
5. End with what survived, what changed, and what remains a stated risk
   the owner accepts — no silent risks.
