"""Draft a skill from a program's own --help text (Phase 16 P16-REF).

Adapted idea-level from HKUDS/CLI-Anything (Apache-2.0; no code
copied, no name in product): a program already installed on the
user's machine becomes something the agent can use, described by a
skill. Sangam's safe version of that idea:

* the user pastes (or the agent reads) the program's ``--help``
  output — Sangam never runs an unknown program to discover it;
* parsing is pure text: commands and flags become a DRAFT skill body
  through the existing skill-creator path;
* a draft does nothing until the existing evaluate + publish gate
  passes, and the draft itself instructs the agent to ask before
  running anything that changes files or spends money. Approval and
  undo stay with the normal tool tiers — this adds no execution path.
"""
from __future__ import annotations

import re

_COMMAND_RE = re.compile(r"^ {2,}([a-z][a-z0-9_-]{0,40})\s{2,}(\S.*)$")
_FLAG_RE = re.compile(r"^ {2,}(-{1,2}[a-zA-Z][\w-]*)(?:[ =][A-Z<][\w<>-]*)?\s{2,}(\S.*)$")
_SECTION_RE = re.compile(r"^(commands|options|flags|arguments):?\s*$", re.I)


def parse_cli_help(help_text: str) -> dict:
    """Extract {commands, flags, usage} from --help text. Pure."""
    commands, flags, usage = [], [], ""
    section = ""
    for line in (help_text or "").splitlines():
        stripped = line.strip()
        if stripped.lower().startswith("usage:"):
            usage = stripped[len("usage:"):].strip()
            continue
        if _SECTION_RE.match(stripped):
            section = stripped.rstrip(":").lower()
            continue
        flag = _FLAG_RE.match(line)
        if flag and flag.group(1) not in ("--help", "-h"):
            flags.append({"flag": flag.group(1),
                          "help": flag.group(2).strip()[:160]})
            continue
        command = _COMMAND_RE.match(line)
        if command and section in ("commands", "") and not line.strip().startswith("-"):
            name = command.group(1)
            if name not in ("usage", "options") and all(
                    c["name"] != name for c in commands):
                commands.append({"name": name,
                                 "help": command.group(2).strip()[:160]})
    return {"commands": commands[:40], "flags": flags[:40], "usage": usage[:200]}


def body_from_cli_help(program: str, help_text: str) -> str:
    """Draft SKILL.md body describing the program, approval-first."""
    parsed = parse_cli_help(help_text)
    lines = [
        f"# Using {program}",
        "",
        f"`{program}` is a program on this machine. This skill was drafted "
        "from its own help text and reviewed before publishing.",
        "",
        "## Safety rules",
        f"- Never run `{program}` without telling the user the exact command "
        "first when it would change files, send anything, or spend money; "
        "read-only commands (list, show, status, --help) may run directly.",
        "- Show the command and its output; if it fails, report the error "
        "as-is instead of guessing a fix and retrying silently.",
        "- Prefer a dry-run / preview flag when one exists.",
    ]
    if parsed["usage"]:
        lines += ["", "## Usage", "", f"`{parsed['usage']}`"]
    if parsed["commands"]:
        lines += ["", "## Commands", ""]
        lines += [f"- `{program} {c['name']}` — {c['help']}"
                  for c in parsed["commands"]]
    if parsed["flags"]:
        lines += ["", "## Options", ""]
        lines += [f"- `{f['flag']}` — {f['help']}" for f in parsed["flags"]]
    if not parsed["commands"] and not parsed["flags"]:
        lines += ["", "The help text had no commands or options Sangam could "
                      "read; describe how to use the program here before "
                      "publishing."]
    return "\n".join(lines) + "\n"
