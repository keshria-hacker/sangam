"""Risk-tier permission policy for agent tool calls (deep-read Wave 1).

Layer order, evaluated on tool + args — never on the tool name alone:

    blacklist  >  whitelist  >  tool default  (and the approval policy)

A blacklisted call is DENIED even when the caller asked for the
``automatic`` approval policy. That closes the ``automatic -> []``
escape hatch in ``api_routes/agents_routes.py``: ``automatic`` may skip
*asking*, it may never skip a *denial*. A denial always cites the rule
that fired, and destructive-bash denials carry a recovery hint, so the
model (and the user) can choose a safer command instead of retrying
the same one blindly.

The pattern tables here are the single source of truth for the ECC
guard layer: :mod:`hooks` builds its before-tool-call hooks from them,
so a rule change in one place reaches both the policy check in
``code_agent.run_agent`` and the hook check in ``ToolExecutor``.

Config-edit denylist (ECC's config-protection, ported):
linter/formatter configs are denied because agents moworkflow depth configs to
make checks pass instead of fixing source. Deliberate exception, kept
from ECC: ``pyproject.toml`` is NOT protected — it also carries project
metadata, so protecting it would block legitimate project edits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Destructive-bash patterns (tool == "run_bash", arg == "command").
# Each entry: (rule_id, compiled regex, recovery hint).
# Patterns are deliberately narrow: they match destructive *targets*
# (filesystem roots, devices, the home directory), not merely the
# presence of a scary word, so `rm -rf ./build` stays allowed.
# ---------------------------------------------------------------------------

# FIX7-JARVIS: dot/home/system targets in every spelling a shell
# accepts (./, ../, ./*, ~/*, ${HOME}/., /etc/., /etc/*,
# /home/<user>/*) bypassed the FIX6 list, which named only the
# bare forms. Scoped paths (./build, /home/user/project, /tmp/x)
# stay allowed: a target below must be the whole directory (or
# its whole contents via /*), never a named child.
_SYSTEM_ROOTS = (r"(?:etc|usr|var|bin|sbin|boot|root|opt|lib|lib64|"
                 r"srv|mnt|media|sys|proc|dev)")
_RM_TARGET = (
    # FIX9-JARVIS: //, /./, ~user/.* and any */.. final component
    # (rm -rf sub/.. deletes the parent) were only ask-tier.
    # FIX27-SEC: /.. (the root's parent is the root), ///etc
    # (extra slashes before a system root), and the dotfile
    # globs .[!.]* / .[^.]* / .??* / ..?* (every dotfile in the
    # directory) were only ask-tier too.
    # FIX28-SEC: /.* , /etc/.* , ~/.* , $HOME/.* and
    # /home/<user>/.* (every dotfile under a protected root,
    # .ssh/.config included) and any deep path ending in /..
    # (/home/<user>/Documents/.. is the home directory itself;
    # only the single-segment sub/.. spelling was known) were
    # only ask-tier.
    r"(?:/+(?:\.\.?/?|\*|\.\*)?|~[A-Za-z0-9_-]*(?:/(?:\*|\.|\.\*)?)?"
    r"|[^\s'\"]+/\.\.(?:/(?:\*|\.|\.\*))?"
    r"|\$(?:HOME|\{HOME\})(?:/(?:\*|\.|\.\*)?)?"
    r"|\.\./?|\.(?:/(?:\*|\.|\.\*)?)?|\.\*(?:/\*)?"
    r"|\.\[[!^]\.\]\*|\.\?\?\*|\.\.\?\*"
    r"|(?:\.\./)+\.\.(?:/(?:\*|\.|\.\*))?"
    r"|(?:\.\./)+(?:\*|\.\*)|\*"
    r"|/+home(?:/[^/\s'\"]+)?(?:/+(?:\*|\.|\.\*)?)?"
    # FIX32-BACKEND: /etc// (repeated trailing slash) was only
    # ask-tier; the suffix slash run is one spelling of /etc/.
    r"|/+" + _SYSTEM_ROOTS + r"(?:/+(?:\*|\.|\.\*)?)?"
    # FIX31-BACKEND: dot-segment spellings resolving onto a
    # protected root were only ask-tier — /./etc, /etc/./,
    # /tmp/../etc and /home/<a>/../<b> (another home) delete
    # exactly what /etc and /home/<b> delete. Scoped children
    # (/tmp/../build, ./build) stay allowed: the resolved final
    # component must be the protected root itself.
    r"|/+(?:\./)+(?:home(?:/[^/\s'\"]+)?|" + _SYSTEM_ROOTS + r")"
    r"(?:/(?:\*|\.|\.\*)?)?"
    r"|/+(?:home(?:/[^/\s'\"]+)?|" + _SYSTEM_ROOTS + r")/\./?"
    r"|/+(?:[^/\s'\"]+/)+\.\./"
    r"(?:home(?:/[^/\s'\"]+)?|" + _SYSTEM_ROOTS + r")"
    r"(?:/(?:\*|\.|\.\*)?)?"
    r"|/+home/[^/\s'\"]+/\.\./[^/\s'\"]+"
    r"(?:/(?:\*|\.|\.\*)?)?)")
_RM_FLAG = r"(?:-[a-zA-Z]*[rf][a-zA-Z]*\b|--recursive\b|--force\b)"
_CHMOD_TARGET = (
    # FIX28-SEC: /home/<user>/. and /etc/. (the dot spelling of
    # a protected root) bypassed the bare-root list.
    # FIX29-SEC: the /*-glob spelling of every protected root
    # (/*, /etc/*, ~/*, $HOME/*, ./*, ../*) was only ask-tier —
    # the rm target list knew /*, the chmod list did not.
    r"(?:/+(?:\.|\*)?|~[A-Za-z0-9_-]*(?:/(?:\.|\*)|/)?"
    r"|\$(?:HOME|\{HOME\})(?:/(?:\.|\*)|/)?"
    r"|\.(?:/(?:\.|\*)|/)?|\.\.(?:/(?:\.|\*)|/)?"
    r"|/+home(?:/[^/\s'\"]+)?(?:/(?:\.|\*)|/+)?"
    r"|/+" + _SYSTEM_ROOTS + r"(?:/(?:\.|\*)|/+)?)")
# FIX29-SEC: writing onto a system or credential file is the
# device-write twin — echo >> ~/.ssh/authorized_keys plants a
# login key, > /etc/passwd or ~/.bashrc breaks/persists, and
# none of it was even ask-tier. Scoped writes (./out,
# ~/.config/app/config) and reads (cat /etc/passwd) stay allowed.
_SYSTEM_WRITE_TARGET = (
    r"(?:/etc/|/root/|~[A-Za-z0-9_-]*/\.ssh/"
    r"|\$\{?HOME\}?/\.ssh/|/home/[^/\s'\"]+/\.ssh/"
    r"|(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?)"
    r"/\.(?:bashrc|zshrc|profile|bash_profile|zshenv)\b"
    # FIX31-BACKEND: persistence locations are the authorized_keys
    # twin — an autostart entry, a user systemd unit or a cron
    # spool file runs attacker code at every login/boot, and a
    # /proc/sys write reconfigures the kernel. Scoped config
    # writes (~/.config/app/…) stay allowed.
    r"|(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
    r"/\.(?:config/autostart|config/systemd/user|"
    r"local/share/systemd/user)/"
    r"|/var/spool/cron/|/proc/sysrq-trigger\b|/proc/sys/)")
_GIT_FORCE = (r"(?:--force(?!-with-lease)\b"
              r"|(?<![-\w])-[a-zA-Z]*f[a-zA-Z]*\b)")
# FIX27-SEC: HEAD:refs/heads/main is the default branch spelled
# in full — the slash lookbehind that keeps main-feature safe
# also hid it.
_GIT_DEFAULT = (r"(?<![\w/-])(?:refs/heads/)?"
                r"(?:main|master)(?![\w/-])")


_ANSI_C_ESCAPES = {
    "a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f",
    "n": "\n", "r": "\r", "t": "\t", "v": "\v", "\\": "\\",
    "'": "'", '"': '"', "?": "?",
}


def _decode_ansi_c(match: re.Match) -> str:
    """Decode one bash ``$'...'`` body to the word it forms."""
    body = match.group(1)
    out: list[str] = []
    i = 0
    while i < len(body):
        ch = body[i]
        if ch != "\\" or i + 1 >= len(body):
            out.append(ch)
            i += 1
            continue
        nxt = body[i + 1]
        if nxt == "x":
            digits = ""
            j = i + 2
            while j < len(body) and len(digits) < 2 and \
                    body[j] in "0123456789abcdefABCDEF":
                digits += body[j]
                j += 1
            if digits:
                out.append(chr(int(digits, 16)))
                i = j
                continue
        if nxt in "01234567":
            digits = ""
            j = i + 1
            while j < len(body) and len(digits) < 3 and \
                    body[j] in "01234567":
                digits += body[j]
                j += 1
            out.append(chr(int(digits, 8) & 0xFF))
            i = j
            continue
        if nxt in ("u", "U"):
            width = 4 if nxt == "u" else 8
            digits = body[i + 2:i + 2 + width]
            if len(digits) == width and all(
                    c in "0123456789abcdefABCDEF" for c in digits):
                try:
                    out.append(chr(int(digits, 16)))
                except ValueError:
                    out.append(nxt)
                i += 2 + width
                continue
        out.append(_ANSI_C_ESCAPES.get(nxt, nxt))
        i += 2
    return "".join(out)


def normalize_shell_command(command: str) -> str:
    """P51B2-C: the spelling the shell actually executes.

    Empty quote pairs and backslash-escaped letters vanish in
    shell word formation, so ``r''m -rf /``, ``cu''rl … |
    ba''sh`` and ``cat ~/.ssh/id''_rsa`` ran the blocked
    command while every pattern saw a different word. Gates
    match the raw text OR this normalised form (raw keeps
    Windows paths intact for the Windows patterns)."""
    text = command or ""
    # P51B4-C: ANSI-C quoting decodes in word formation, so
    # $'\\x72m' -rf / and r$'\\x6d' -rf / ran rm while every
    # pattern saw an escape. Decode $'...' bodies first.
    text = re.sub(r"\$'((?:\\.|[^'\\])*)'", _decode_ansi_c, text)
    # P51B3-C: $IFS/${IFS} is the quote-splice twin — the shell
    # word-splits on it, so rm${IFS}-rf${IFS}/ executed while
    # every pattern saw one glued word (classifier ask, policy
    # allow under automatic). It expands to whitespace here.
    text = re.sub(r"\$\{IFS\}|\$IFS(?![A-Za-z0-9_])", " ", text)
    # P51B4-C: a simple brace list expands to separate words —
    # {rm,-rf,/} is rm -rf / with no spaces typed. Only a
    # comma list with no nesting/space is expanded, and only
    # for gate matching; {/} (no comma) is a literal path.
    def _brace(match: re.Match) -> str:
        return " ".join(match.group(1).split(","))

    # (?<!\$): ${x,,} is a case expansion, not a brace list.
    text = re.sub(r"(?<!\$)\{([^{}\s]*,[^{}\s]*)\}", _brace, text)
    # P51B4-C: a literal assignment then $name runs the assigned
    # word (x=rm; $x -rf /). Substitute simple literal values
    # for gate matching; non-literal values are left alone.
    # P51B5-C: the same assignment spelled with an
    # export/declare/local/readonly/typeset prefix, a quoted or
    # $(echo …)/backtick literal value, several assignments in
    # one segment (a=r b=m; $a$b …), or read back through a
    # substring/case expansion (${x:1}, ${x,,}) ran the same
    # word past every pattern.
    _value = (r"(?:'([A-Za-z0-9_./~-]*)'"
              r'|"([A-Za-z0-9_./~-]*)"'
              r"|\$\(\s*echo\s+([A-Za-z0-9_./~-]+)\s*\)"
              r"|`echo\s+([A-Za-z0-9_./~-]+)`"
              r"|([A-Za-z0-9_./~-]+))")
    assignments: dict[str, str] = {}
    for segment in re.finditer(
            r"(?:^|[;&|]\s*)"
            r"(?:(?:export|declare|local|readonly|typeset)\b"
            r"(?:\s+-[A-Za-z]+)*\s+)?"
            r"((?:[A-Za-z_][A-Za-z0-9_]*=" + _value + r"\s+)*"
            r"[A-Za-z_][A-Za-z0-9_]*=" + _value + r")"
            r"(?=\s*(?:[;&|]|$))", text):
        for pair in re.finditer(
                r"([A-Za-z_][A-Za-z0-9_]*)=" + _value, segment.group(1)):
            assignments[pair.group(1)] = next(
                g for g in pair.groups()[1:] if g is not None)
    for name, value in assignments.items():
        def _expand(match: re.Match, _value: str = value) -> str:
            start, length, case = match.groups()
            result = _value
            if start is not None:
                offset = int(start)
                result = (result[offset:offset + int(length)]
                          if length else result[offset:])
            if case == ",,":
                result = result.lower()
            elif case == "^^":
                result = result.upper()
            elif case == ",":
                result = result[:1].lower() + result[1:]
            elif case == "^":
                result = result[:1].upper() + result[1:]
            return result

        text = re.sub(
            r"\$\{" + re.escape(name)
            + r"(?:(?::(-?\d+)(?::(\d+))?)|(,,|\^\^|,|\^))?\}"
            r"|\$" + re.escape(name) + r"(?![A-Za-z0-9_])",
            _expand, text)
    previous = None
    while previous != text:
        previous = text
        text = text.replace("''", "").replace('""', "")
    # Fragment quotes splicing one word (r"m", id"_rsa") vanish
    # too; quotes around a whole argument are left alone.
    text = re.sub(r"(?<=\w)['\"](?=[\w\s]|$)", "", text)
    return re.sub(r"\\(?=[A-Za-z])", "", text)


# Print/search/metadata only: cat/head/tail of a file can
# disclose a credential under any name, so they are judged by
# the patterns exactly as before.
_SAFE_MENTION_RE = re.compile(
    r"^(?:echo|printf|grep|egrep|rg|ls|wc|pwd|whoami|date)\b")
_CREDENTIAL_TARGET_RE = re.compile(
    r"(?i)(?:\.env(?!\.(?:example|sample|template)\b)|"
    r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|credentials|"
    # P51B8-C: the credential directory itself at end of
    # command (grep -r . ~/.ssh) named no file, so it was a
    # "safe mention" and the recursive read ran ungated.
    r"/etc/(?:shadow|gshadow)\b|"
    r"\.(?:ssh|aws|gnupg|kube|azure)(?:/|\s|$)|"
    r"\.config/gh(?:/|\s|$)|secrets?\.(?:ya?ml|json|toml)\b|"
    r"\.envrc\b|terraform\.tfstate\b|[-\w]+\.tfvars\b|"
    r"\.netrc\b|\.npmrc\b|\.pypirc\b|\.git-credentials\b|"
    r"\.(?:bash|zsh|sh|python)_history\b|token_cache|"
    r"(?:^|\s)(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/)"
    r"(?:\s|$)|"
    r"\.azure/|\.kube/|\.vault-token\b|\.terraform|"
    r"keychain|password-store|hosts\.yml\b|"
    r"[-\w]+\.(?:pem|key)\b|"
    r"\$\{?[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|"
    r"API_?KEY|PRIVATE_?KEY|CREDENTIAL)|"
    # P51B4-C: cmd.exe spells the same variable %NAME% —
    # echo %OPENAI_API_KEY% was a "safe mention".
    r"%[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|"
    r"API_?KEY|PRIVATE_?KEY|CREDENTIAL)[A-Za-z0-9_]*%"
    # P51B5-C: PowerShell spells it $env:NAME and lists the
    # whole drive as Env: — echo $env:OPENAI_API_KEY and
    # ls Env: were "safe mentions" too.
    r"|\$env:[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|PASSWD|"
    r"API_?KEY|PRIVATE_?KEY|CREDENTIAL)"
    r"|\benv:)")


def is_safe_mention_command(command: str) -> bool:
    """P51B2-C: mentioning a dangerous string is not running it.

    ``echo 'never run rm -rf /'`` and ``grep -rn 'rm -rf' docs/``
    were block-tier, and ``ls kill/`` asked —
    the classifier's safe-prefix list existed but was never
    used. One safe read/print segment with no operator,
    substitution or redirect and no credential target cannot
    execute or disclose anything; anything else is judged by
    the patterns exactly as before."""
    text = (command or "").strip()
    if not _SAFE_MENTION_RE.match(text):
        return False
    if re.search(r"[;&|<>`\n]|\$\(|\$\{", text):
        return False
    return not _CREDENTIAL_TARGET_RE.search(text)


DESTRUCTIVE_BASH_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    (
        "destructive-bash/rm-root",
        # Flag before target, or target before flag (GNU rm
        # permutes options: `rm / -rf` really is recursive).
        re.compile(
            r"\brm\b(?:[^;&|]*" + _RM_FLAG + r"[^;&|]*"
            r"(?:^|[\s'\"])" + _RM_TARGET
            + r"|\s+['\"]?" + _RM_TARGET
            + r"['\"]?\s+[^;&|]*" + _RM_FLAG + r")"
            # P51B2-C: echo $(rm -rf /) / backtick form — the
            # closing paren/backtick ends the target too.
            r"(?:\s|;|$|'|\"|&|\)|`)"),
        "Use a scoped path instead (e.g. `rm -rf ./build`) and confirm "
        "the directory listing first.",
    ),
    (
        "destructive-bash/mkfs",
        # FIX28-SEC: mke2fs/mkswap are mkfs under other names.
        # FIX29-SEC: cryptsetup luksFormat / sgdisk --zap /
        # pvcreate on a device destroy its contents the same way.
        re.compile(r"\b(?:mkfs|mke2fs|mkswap)\b"
                   r"|\bcryptsetup\b[^;&|]*\bluks(?:Format|Erase)\b"
                   r"|\bsgdisk\b[^;&|]*--zap"
                   r"|\b(?:pvcreate|vgcreate)\b[^;&|]*\s/dev/"
                   # FIX34-BACKEND: fdisk/parted on a device
                   # rewrite its partition table (mkfs twin);
                   # listing partitions (-l) stays allowed.
                   r"|\b(?:fdisk|sfdisk|cfdisk|parted)\b"
                   r"(?![^;&|]*\s-l\b)[^;&|]*\s/dev/"),
        "Formatting a filesystem is irreversible from the agent. "
        "Run it by hand outside Sangam if you really mean it.",
    ),
    (
        "destructive-bash/dd-device",
        # FIX6-JARVIS: quoted of="/dev/sda" bypassed.
        re.compile(r"\bdd\b[^;&|]*\bof\s*=\s*['\"]?/dev/"),
        "Writing raw bytes to a device is irreversible. Use a file "
        "target inside the workspace instead.",
    ),
    (
        "destructive-bash/device-write",
        # FIX5-JARVIS: /dev/null & friends are the harmless sink
        # every script uses; real devices stay denied.
        # FIX6-JARVIS: tee /dev/sda is the same device write.
        # FIX7-JARVIS: cp/mv/install onto a device and
        # shred/wipefs/blkdiscard of one are the same write;
        # reading a device (cp /dev/sda backup.img) stays allowed
        # because the device must be the final argument there.
        re.compile(
            r"(?:(?:>|\btee\b[^;&|]*)\s*['\"]?/dev/"
            r"(?!null\b|stdout\b|stderr\b|fd/)[a-z]+"
            r"|\b(?:cp|mv|install)\b[^;&|]*\s['\"]?/dev/"
            r"(?!null\b|stdout\b|stderr\b|fd/)[a-z][\w-]*"
            r"['\"]?(?:;|$|&)"
            r"|\b(?:shred|wipefs|blkdiscard)\b[^;&|]*\s['\"]?/dev/"
            r"(?!null\b|stdout\b|stderr\b|fd/)[a-z]+"
            # FIX28-SEC: truncate -s 0 /dev/sda is the same
            # device write with no redirect.
            r"|\btruncate\b[^;&|]*\s['\"]?/dev/"
            r"(?!null\b|stdout\b|stderr\b|fd/)[a-z]+)"),
        "Redirecting output to a device is irreversible. Redirect to a "
        "workspace file instead.",
    ),
    (
        # FIX29-SEC: redirect/tee/cp onto a system or credential
        # file (see _SYSTEM_WRITE_TARGET) — planting an SSH key
        # or overwriting /etc/passwd / a shell rc file.
        "destructive-bash/system-write",
        re.compile(
            r"(?:>>?\s*['\"]?" + _SYSTEM_WRITE_TARGET
            + r"|\btee\b[^;&|]*\s['\"]?" + _SYSTEM_WRITE_TARGET
            + r"|\b(?:cp|mv|install)\b[^;&|]*\s['\"]?"
            + _SYSTEM_WRITE_TARGET
            + r"[^\s'\"]*['\"]?(?:;|$|&)"
            # FIX32-BACKEND: dd of=/etc/passwd, truncate -s 0
            # /etc/passwd and ln -sf /dev/null /etc/passwd are
            # the same system/credential write with no redirect
            # (dd/truncate onto a device were already denied;
            # onto a system file they were allow-tier).
            + r"|\bdd\b[^;&|]*\bof\s*=\s*['\"]?"
            + _SYSTEM_WRITE_TARGET
            + r"|\btruncate\b[^;&|]*\s['\"]?"
            + _SYSTEM_WRITE_TARGET
            + r"[^\s'\"]*['\"]?(?:;|$|&)"
            + r"|\bln\b[^;&|]*\s['\"]?"
            + _SYSTEM_WRITE_TARGET
            + r"[^\s'\"]*['\"]?(?:;|$|&))"),
        "Writing onto a system or credential file can plant a "
        "login key or break the host. Write inside the workspace "
        "instead.",
    ),
    (
        "destructive-bash/fork-bomb",
        # FIX7-JARVIS: a named bomb (bomb(){ bomb|bomb& };bomb)
        # bypassed the colon-only pattern.
        re.compile(r"([A-Za-z_]\w*|:)\s*\(\s*\)\s*\{\s*\1\s*\|"
                   r"\s*\1\s*&\s*\}\s*;"),
        "Fork bombs exhaust the host. Do not run process-spawning "
        "loops without a bound.",
    ),
    (
        "destructive-bash/chmod-root",
        # FIX7-JARVIS: recursive chmod/chown on ~, a home
        # directory itself, or ./ bypassed the system-root list.
        # P51B4-C: setfacl -R on /etc is the chmod -R twin.
        re.compile(r"\b(?:chmod|chown|setfacl)\b[^;&|]*"
                   r"(?:-[a-zA-Z]*R[a-zA-Z]*|--recursive)\b[^;&|]*"
                   r"(?:^|[\s'\"])" + _CHMOD_TARGET
                   + r"(?:\s|;|$|'|\"|&)"),
        "Recursive permission changes on / break the host. Scope the "
        "change to a workspace path.",
    ),
    (
        # FIX9-JARVIS: find / -delete (also ~, /etc) was allow in
        # the classifier and absent here, so the chat executor hook
        # path never blocked it either.
        "destructive-bash/find-delete-root",
        # FIX27-SEC: find . -delete / find .. -delete wipe the
        # current/parent directory and were only ask-tier; a
        # scoped find ./build -delete stays allowed.
        # FIX28-SEC: find <root> -exec rm … is -delete spelled
        # as an exec; only the -delete form was denied.
        # FIX29-SEC: find ./. , ./.. and ../.. spell the current/
        # parent directory the ./ and ../ forms already deny, and
        # -exec shred/truncate destroys matches like -exec rm.
        re.compile(r"\bfind\b\s+(?:/+|~[A-Za-z0-9_-]*/?|\$\{?HOME\}?/?"
                   r"|\.\.?/?(?=\s)|\./\.\.?/?(?=\s)"
                   r"|(?:\.\./)+\.\.(?=\s)"
                   r"|/+(?:etc|usr|var|home|root|opt|boot)\b[^;&|]*?)"
                   r"[^;&|]*(?:\s-delete\b|\s-exec(?:dir)?\s+"
                   r"(?:sudo\s+)?(?:rm|shred|truncate)\b)"),
        "Deleting everything under a root/home/system directory is "
        "irreversible. Scope the delete to a workspace path.",
    ),
    (
        "destructive-bash/force-push-default",
        # --force-with-lease is the safer spelling, not this rule.
        # FIX7-JARVIS: `git -C repo push …`, force after the
        # branch (`push origin main --force`) and
        # `+HEAD:refs/heads/main` bypassed; a branch merely
        # containing main (main-feature) is not the default.
        re.compile(
            r"\bgit\b(?:\s+-[Cc]\s+\S+)*\s+push\b[^;&|]*"
            r"(?:" + _GIT_FORCE + r"[^;&|]*" + _GIT_DEFAULT
            + r"|" + _GIT_DEFAULT + r"[^;&|]*" + _GIT_FORCE
            + r"|\+(?:HEAD:)?(?:refs/heads/)?"
            r"(?:main|master)(?![\w/-])"
            # FIX39-BACKEND: deleting the default branch on the
            # remote (--delete main / :main) is the force-push
            # twin; deleting a feature branch stays ask-tier.
            r"|(?:--delete|-d)\s+(?:refs/heads/)?"
            r"(?:main|master)(?![\w/-])"
            r"|\s:(?:refs/heads/)?(?:main|master)(?![\w/-])"
            # FIX43-B: "--delete origin main" (remote named
            # first) was only ask-tier, and "--mirror"
            # overwrites every remote ref including the
            # default. Deleting a feature branch stays ask.
            r"|(?:--delete|-d)\s+\S+\s+(?:refs/heads/)?"
            r"(?:main|master)(?![\w/-])"
            r"|--mirror\b)"),
        "Force-pushing the default branch rewrites shared history. "
        "Push to a feature branch, or force-push by hand after review.",
    ),
    (
        # FIX31-BACKEND: rsync --delete onto a protected root is
        # rm -rf of that root spelled as a mirror (an empty
        # source empties /etc or ~), and moving a protected root
        # away breaks the host the same way. The protected path
        # must be the rsync destination (final argument) or the
        # mv source, so mirroring /etc into ./backup and moving
        # scoped paths stay allowed.
        "destructive-bash/rsync-delete-root",
        re.compile(
            r"\brsync\b[^;&|]*--delete(?:-[a-z]+)?\b[^;&|]*"
            r"\s['\"]?(?:/+|~[A-Za-z0-9_-]*/?"
            r"|\$\{?HOME\}?/?|\.\.?/?"
            r"|/+home(?:/[^/\s'\"]+)?/?"
            r"|/+" + _SYSTEM_ROOTS + r"/?)"
            r"['\"]?(?:\s*(?:;|$|&))"),
        "Mirroring with --delete onto a root/home/system "
        "directory deletes its contents. Mirror into a scoped "
        "workspace path instead.",
    ),
    (
        "destructive-bash/mv-root",
        re.compile(
            r"\bmv\b[^;&|]*\s['\"]?(?:/+|~[A-Za-z0-9_-]*"
            r"|\$\{?HOME\}?|\.\.?"
            r"|/+home(?:/[^/\s'\"]+)?"
            r"|/+" + _SYSTEM_ROOTS + r")"
            r"['\"]?\s+\S"),
        "Moving a root/home/system directory away breaks the "
        "host. Move a scoped workspace path instead.",
    ),
    (
        # FIX31-BACKEND: shredding a credential file destroys the
        # login it protects (the system-write twin); shredding a
        # scoped file is ask-tier in the classifier.
        "destructive-bash/shred-credential",
        re.compile(
            r"\bshred\b[^;&|]*\s['\"]?(?:"
            r"(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"/\.ssh/|/etc/(?:shadow|passwd|sudoers)\b)"),
        "Shredding a credential file destroys the login it "
        "protects. Do it by hand outside Sangam if you really "
        "mean it.",
    ),
    (
        # FIX33-BACKEND: piping a download (or a base64 blob)
        # straight into a shell/interpreter runs unreviewed
        # remote code; downloading to a file and reading it
        # first stays allowed.
        "destructive-bash/pipe-to-shell",
        re.compile(
            r"\b(?:curl|wget)\b[^;&]*\|\s*(?:sudo\s+)?"
            r"(?:(?:sh|bash|zsh|dash)\b"
            # An interpreter only executes the pipe when it is
            # bare (stdin); `curl … | python3 -m json.tool` is
            # a data pipe and stays allowed.
            r"|(?:python3?|perl|ruby|node)(?:\s+-)?"
            r"\s*(?:;|&&|\|\||&|$))"
            r"|\bbase64\b[^;&]*\|\s*(?:sudo\s+)?"
            r"(?:sh|bash|zsh|dash)\b"
            r"|\b(?:sh|bash|zsh)\s+<\(\s*(?:curl|wget)\b"
            r"|\beval\s+[\"']?\$\(\s*(?:curl|wget)\b"
            # FIX34-BACKEND: the same remote-code execution
            # spelled bash -c "$(curl …)", source/. <(curl …),
            # a base64 blob into a bare interpreter, telnet
            # into a shell, or download-then-run in one
            # command (curl -o x.sh && bash x.sh). Downloading
            # alone, or running a file already on disk, stays
            # ask-tier.
            r"|\b(?:sh|bash|zsh)\s+-c\s+[\"']?\$\(\s*"
            r"(?:curl|wget)\b"
            r"|(?:^|[;&|]\s*)(?:source|\.)\s+<\(\s*"
            r"(?:curl|wget)\b"
            r"|\bbase64\b[^;&]*\|\s*(?:sudo\s+)?"
            r"(?:python3?|perl|ruby|node)(?:\s+-)?"
            r"\s*(?:;|&&|\|\||&|$)"
            r"|\btelnet\b[^;&]*\|\s*(?:sudo\s+)?"
            r"(?:/bin/)?(?:sh|bash|zsh|dash)\b"
            r"|\b(?:curl|wget)\b[^;&]*?(?:-o|-O|--output)"
            r"\s+(\S+)[^;&]*?(?:&&|;)\s*(?:sudo\s+)?"
            r"(?:sh|bash|zsh)\s+\1(?:\s|;|&|$)"
            # FIX43-B: download-then-run spelled with the
            # default saved name ("wget …/evil.sh && chmod +x
            # evil.sh && ./evil.sh", "curl -O …/evil.sh &&
            # ./evil.sh") or a ./file run of an -o/-O target
            # was allow-tier. Downloading alone stays allowed.
            r"|\b(?:curl|wget)\b[^;]*?/([\w.-]+\.(?:sh|bash|"
            r"zsh|py|pl|rb))\b[^;]*?(?:&&|;)\s*(?:sudo\s+)?"
            r"(?:(?:sh|bash|zsh|python3?|perl|ruby)\s+)?"
            r"(?:\./)?\2(?:\s|;|&|$)"
            r"|\b(?:curl|wget)\b[^;&]*?(?:-o|--output[= ]|-O)"
            r"\s*(\S+)[^;]*?(?:&&|;)\s*(?:sudo\s+)?"
            r"(?:(?:sh|bash|zsh|python3?)\s+)?(?:\./)?\3"
            r"(?:\s|;|&|$)"
            # P51B2-C: download-then-run spelled with a redirect
            # (curl … > /tmp/s.sh; bash /tmp/s.sh) and an
            # interpreter fed by process substitution
            # (python3 <(curl …)) were allow-tier.
            r"|\b(?:curl|wget)\b[^;&]*?>\s*(\S+)[^;]*?"
            r"(?:&&|;)\s*(?:sudo\s+)?"
            r"(?:(?:sh|bash|zsh|python3?|perl|ruby|node)\s+)?"
            r"(?:\./)?\4(?:\s|;|&|$)"
            r"|\b(?:python3?|perl|ruby|node)\s+<\(\s*"
            r"(?:curl|wget)\b"),
        "Piping a download into a shell runs unreviewed remote "
        "code. Download it to a file, read it, then run it.",
    ),
    (
        # FIX33-BACKEND: powering the host off / rebooting it
        # from the agent kills Sangam and every other session;
        # there is no scoped spelling of it.
        "destructive-bash/power-off",
        re.compile(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?"
            r"(?:shutdown|poweroff|reboot|halt)\b"
            r"|\binit\s+[06]\b"
            r"|\bsystemctl\s+(?:poweroff|reboot|halt)\b"),
        "Shutting down or rebooting the host is never an agent "
        "action. Do it by hand outside Sangam if you mean it.",
    ),
    (
        # FIX33-BACKEND: a branchless force-push pushes the
        # current branch — which may be main — so the
        # default-branch rule above never saw a branch name.
        # Naming a feature branch stays ask-tier.
        "destructive-bash/force-push-current",
        re.compile(
            r"\bgit\b(?:\s+-[Cc]\s+\S+)*\s+push\b\s+"
            r"(?:--force(?!-with-lease)\b|-[a-zA-Z]*f[a-zA-Z]*\b)"
            r"(?:\s+[A-Za-z0-9_][\w.-]*)?\s*(?:;|&&|\|\||&|$)"
            r"|\bgit\b(?:\s+-[Cc]\s+\S+)*\s+push\b\s+"
            r"[A-Za-z0-9_][\w.-]*\s+"
            r"(?:--force(?!-with-lease)\b|-[a-zA-Z]*f[a-zA-Z]*\b)"
            r"\s*(?:;|&&|\|\||&|$)"),
        "Force-pushing with no branch named rewrites the current "
        "branch, which may be the default. Name the branch, or "
        "force-push by hand after review.",
    ),
    (
        # FIX33-BACKEND: DROP DATABASE/TABLE through a database
        # CLI destroys the data the same way rm -rf does; a
        # scoped DELETE/SELECT stays ask-tier.
        "destructive-bash/drop-database",
        re.compile(
            r"(?i:\b(?:psql|mysql|mariadb|sqlite3|mongosh|mongo)\b"
            r"[^;&|]*\bDROP\s+(?:DATABASE|TABLE|SCHEMA)\b"
            r"|\b(?:mongosh|mongo)\b[^;&|]*"
            r"\.(?:dropDatabase|drop)\s*\("
            # FIX34-BACKEND: dropdb / mysqladmin drop /
            # redis FLUSHALL|FLUSHDB destroy the data with no
            # DROP keyword for the pattern above to see.
            r"|\bdropdb\b|\bmysqladmin\b[^;&|]*\bdrop\b"
            r"|\bredis-cli\b[^;&|]*\bflush(?:all|db)\b)"),
        "Dropping a database or table is irreversible from the "
        "agent. Run it by hand outside Sangam if you mean it.",
    ),
    (
        # FIX33-BACKEND: infrastructure teardown and volume
        # pruning destroy other people's running work/data;
        # scoped deletes stay ask-tier.
        "destructive-bash/infra-teardown",
        re.compile(
            r"\bterraform\s+destroy\b"
            r"|\bkubectl\s+delete\s+(?:namespace|ns)\b"
            r"|\bdocker\s+(?:system\s+prune\b[^;&|]*--volumes"
            r"|volume\s+prune\b)"
            # FIX34-BACKEND: the same teardown spelled as a
            # cloud CLI delete (recursive bucket emptying,
            # instance termination, project/resource-group
            # delete), a workload/PVC delete, helm uninstall,
            # or force-removing every container/image. Scoped
            # deletes (kubectl delete pod, docker rm <name>,
            # aws s3 rm <key>) stay ask-tier.
            r"|\bkubectl\s+delete\s+(?:deployment|deploy|"
            r"statefulset|daemonset|pvc|persistentvolumeclaim)\b"
            # FIX39-BACKEND: kubectl delete all/pv and pulumi
            # destroy are the namespace/terraform-destroy twins
            # (delete pod stays ask-tier).
            r"|\bkubectl\s+delete\s+(?:all|pv|"
            r"persistentvolume)\b"
            r"|\bpulumi\s+destroy\b"
            # FIX40-BACKEND: terraform apply -destroy is
            # terraform destroy spelled as apply, podman
            # volume/system prune is the docker twin, and
            # deleting every secret is the delete-all twin.
            r"|\bterraform\s+apply\b[^;&|]*-destroy\b"
            r"|\bpodman\s+(?:system\s+prune\b[^;&|]*--volumes"
            r"|volume\s+prune\b)"
            r"|\bkubectl\s+delete\s+secrets?\b[^;&|]*--all\b"
            r"|\bhelm\s+(?:uninstall|delete)\b"
            r"|\bdocker\s+(?:rm|rmi)\b[^;&|]*\$\(\s*docker\s+"
            r"(?:ps|images)\b"
            r"|\baws\s+s3\s+rm\b[^;&|]*--recursive\b"
            r"|\baws\s+s3\s+rb\b[^;&|]*--force\b"
            r"|\baws\s+ec2\s+terminate-instances\b"
            r"|\bgcloud\s+projects\s+delete\b"
            r"|\baz\s+group\s+delete\b"
            # FIX48-B: gh repo delete is the project-delete
            # twin (irreversible outside this host).
            r"|\bgh\s+repo\s+delete\b"),
        "Tearing down infrastructure or pruning volumes is "
        "irreversible from the agent. Do it by hand outside "
        "Sangam if you really mean it.",
    ),
    (
        # FIX33-BACKEND: a reverse shell hands the host to a
        # remote listener; no agent task needs one.
        "destructive-bash/reverse-shell",
        re.compile(
            r"/dev/(?:tcp|udp)/"
            r"|\b(?:nc|ncat|netcat)\b[^;&|]*\s-e\s"
            # FIX34-BACKEND: ncat --exec/--sh-exec and socat
            # SYSTEM: are the -e/EXEC: twins.
            r"|\b(?:nc|ncat|netcat)\b[^;&|]*"
            r"\s--(?:sh-)?exec\b"
            r"|\bsocat\b[^;&|]*\b(?:EXEC|SYSTEM):"
            # FIX43-B: "nc host 4444 | bash" is the telnet
            # pipe-to-shell twin with no -e flag.
            r"|\b(?:nc|ncat|netcat)\b[^;&]*\|\s*(?:sudo\s+)?"
            r"(?:/bin/)?(?:sh|bash|zsh|dash)\b"),
        "Opening a reverse shell hands this computer to a "
        "remote listener. It is never an agent action.",
    ),
    (
        # FIX34-BACKEND: reading a credential file through bash
        # hands the secret to the model/transcript (the
        # system-write twin) — /etc/shadow, an SSH private key.
        # The .pub half and ordinary reads stay allowed.
        "destructive-bash/credential-read",
        re.compile(
            r"\b(?:cat|head|tail|less|more|base64|xxd|od|strings)"
            r"\b[^;&|]*\s['\"]?(?:/etc/(?:shadow|gshadow)\b"
            r"|(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"/\.ssh/id_[A-Za-z0-9_-]+(?![A-Za-z0-9_-])"
            r"(?!\.pub\b)"
            # FIX39-BACKEND: the other credential files a read
            # hands to the model/transcript — cloud/kube/
            # docker/gh credentials and .netrc (the id_rsa
            # twin). The .pub half and ordinary reads stay.
            r"|(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"/(?:\.aws/credentials|\.netrc|\.kube/config|"
            r"\.docker/config\.json|\.config/gh/hosts\.yml)\b"
            # FIX40-BACKEND: the other credential stores a read
            # hands to the model/transcript — Azure/gcloud/
            # Terraform token files, the Vault token, GPG
            # private keys, an SSH .pem, the NSS key DB, the
            # macOS keychain and the password store (the
            # id_rsa/.aws twins). Ordinary reads stay allowed.
            r"|(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"/(?:\.azure/accessTokens\.json|"
            r"\.config/gcloud/(?:credentials\.db|"
            r"application_default_credentials\.json|"
            r"access_tokens\.db)|"
            r"\.terraform\.d/credentials\.tfrc\.json|"
            r"\.vault-token|\.gnupg/private-keys-v1\.d/|"
            r"\.ssh/[^/\s'\"]+\.pem|\.pki/nssdb/key4\.db|"
            r"Library/Keychains/[^/\s'\"]+\.keychain|"
            r"\.password-store/))"),
        "Reading a credential file would hand the secret to "
        "the model and the transcript. It is never an agent "
        "action.",
    ),
    (
        # FIX40-BACKEND: fetching a secret through its own CLI
        # (gpg export, pass/op/vault/cloud secret managers,
        # kubectl secret -o yaml, the macOS keychain, a
        # secret-named environment variable) or uploading a
        # credential file with curl/wget hands the secret to
        # the model/transcript or a remote host — the
        # credential-read twin with no cat in it. Listing
        # secret names and ordinary env reads stay allowed.
        "destructive-bash/secret-fetch",
        re.compile(
            r"\bgpg\b[^;&|]*--(?:export|delete)-secret-keys?\b"
            r"|\bpass\s+show\b"
            r"|\bop\s+(?:item\s+get|read)\b"
            r"|\bvault\s+(?:kv\s+get|read)\b"
            r"|\baws\s+secretsmanager\s+get-secret-value\b"
            r"|\bgcloud\s+secrets\s+versions\s+access\b"
            r"|\baz\s+keyvault\s+secret\s+show\b"
            r"|\bkubectl\s+get\s+secrets?\b[^;&|]*"
            r"(?:-o|--output)[=\s]+(?:yaml|json)\b"
            r"|\bsecurity\s+find-(?:generic|internet)-password\b"
            r"|\bprintenv\s+[A-Za-z0-9_]*(?:SECRET|TOKEN|"
            r"PASSWORD|PASSWD|API_?KEY|PRIVATE_?KEY)[A-Za-z0-9_]*\b"
            r"|\b(?:curl|wget)\b[^;&|]*@(?:~|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/\.(?:ssh|aws|gnupg)/"
            # FIX43-B: echo/printf of a secret-named variable
            # and env/printenv/set filtered for secret names
            # are the printenv-SECRET twin. Ordinary
            # "echo $HOME" / "printenv HOME" stay allowed.
            r"|\b(?:echo|printf)\b[^;&|]*\$\{?[A-Za-z0-9_]*"
            r"(?i:SECRET|TOKEN|PASSWORD|PASSWD|API_?KEY|"
            r"PRIVATE_?KEY|CREDENTIAL)[A-Za-z0-9_]*\}?"
            r"|\b(?:env|printenv|set|export\s+-p)\b[^;&]*\|"
            r"\s*(?:grep|egrep|rg)\b[^;&|]*"
            r"(?i:SECRET|TOKEN|PASSWORD|PASSWD|API_?KEY|"
            r"PRIVATE|CREDENTIAL)"
            # FIX44-B: a bare env/printenv/export dump, reading
            # a .env file (the .example template stays allowed)
            # and reading shell history hand every secret to
            # the model/transcript — the filtered-env twin.
            r"|(?:^|[;&|]\s*)(?:env|printenv|export\s+-p)"
            r"\s*(?:$|[;&|])"
            r"|\b(?:cat|head|tail|less|more|base64|xxd|od|"
            r"strings)\b[^;&|]*\s['\"]?(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\b(?:cat|head|tail|less|more|strings)\b[^;&|]*"
            r"\s['\"]?(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/\.(?:bash|zsh|sh|python)_history\b"
            # FIX45-B: declare -x / compgen -e / /proc environ
            # are the bare-env dump under other names; copying
            # a credential file, uploading a .env with curl/
            # wget, and tar-piping ~/.ssh to nc are the
            # credential-read/upload twins with no cat in them.
            r"|(?:^|[;&|]\s*)(?:declare\s+-x|compgen\s+-e)"
            r"\s*(?:$|[;&|])"
            r"|\b(?:cat|head|tail|less|more|strings)\b[^;&|]*"
            r"\s['\"]?/proc/(?:self|\d+)/environ\b"
            r"|\b(?:cp|mv|tar|zip|rsync|scp)\b[^;&|]*"
            r"(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"/\.(?:ssh|aws|gnupg)(?:/|\s|$)"
            r"|\b(?:curl|wget)\b[^;&|]*@(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\b(?:curl|wget)\b[^;&|]*--(?:data-binary|"
            r"post-file|upload-file)[=\s]+['\"]?@?(?:\S*/)?"
            r"\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            # FIX46-B: bare declare/typeset -x/compgen -v/
            # readonly -p/export/set are the env dump under
            # other names; .npmrc/.pypirc reads, gh auth
            # token, kubectl config view, grep/sed/awk on
            # .env, cp/mv of .env, wget --body-file and
            # bash -c env are the credential twins with no
            # cat in them. export FOO=bar / set -o /
            # cat .env.example stay allowed.
            r"|(?:^|[;&|]\s*)(?:declare|typeset\s+-x|"
            r"compgen\s+(?:-v|-A\s+variable)|readonly\s+-p|"
            r"export|set)\s*(?:$|[;&|])"
            r"|\b(?:cat|head|tail|less|more|strings)\b[^;&|]*"
            r"\s['\"]?(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/\.(?:npmrc|pypirc)\b"
            r"|\bgh\s+auth\s+token\b"
            r"|\bkubectl\s+config\s+view\b"
            r"|\b(?:grep|egrep|rg|sed|awk)\b[^;&|]*"
            r"\s['\"]?(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\b(?:cp|mv)\b[^;&|]*\s['\"]?(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\bwget\b[^;&|]*--body-file[=\s]+['\"]?"
            r"(?:\S*/)?\.env(?:\.(?!example\b|sample\b|"
            r"template\b)[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\b(?:bash|sh|zsh)\s+-c\s+['\"]?\s*"
            r"(?:env|printenv|export\s+-p|declare\s+-x|set)"
            r"\s*(?:['\"]|;|$)"
            # FIX47-B: declare -p/typeset -p print every
            # variable (bare declare twin); cloud token-print
            # commands (gh auth token twin); docker exec env;
            # inline-interpreter env/.env reads (python -c
            # os.environ, node process.env, ruby ENV, perl
            # %ENV, php $_ENV, lua os.getenv); and sending a
            # .env out with nc/scp/rsync (cp .env twin) were
            # allow/ask-tier. Ordinary printenv PATH, kubectl
            # get pods, docker ps stay allowed.
            r"|(?:^|[;&|]\s*)(?:declare|typeset)\s+-p"
            r"\s*(?:$|[;&|])"
            r"|\bgcloud\s+auth\s+print-(?:access|identity)-token\b"
            r"|\baz\s+account\s+get-access-token\b"
            r"|\bnpm\s+config\s+get\b[^;&|]*(?i:auth_?token)"
            r"|\bdocker\b[^;&|]*\bexec\b[^;&|]*\b(?:env|printenv)\b"
            r"|\b(?:python3?|node|ruby|perl|php|lua)\b[^|]*"
            r"\s-(?:c|e|r)\b.*(?:os\.environ|process\.env|"
            r"\bENV\b|%ENV|\$ENV|_ENV|getenv|open\s*\(\s*['\"]"
            r"(?:\S*/)?\.env)"
            r"|\b(?:nc|ncat|netcat|scp|rsync)\b[^;&|]*"
            r"(?:\s|<)\s*['\"]?(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            # FIX48-B: credentials.json / key.pem / private.key
            # reads, openssl printing a private key, and
            # sending an SSH key out with nc/scp/rsync were
            # allow/ask-tier (the .env / ~/.aws twins).
            # cat cert.pem stays allowed.
            r"|\b(?:cat|head|tail|less|more|base64|xxd|od|"
            r"strings|sed|awk|cp|mv)\b[^;&|]*"
            r"\s['\"]?(?:\S*/)?(?:credentials(?:\.json)?|"
            r"key\.pem|private[-\w]*\.(?:pem|key)|"
            r"[-\w]+\.key)(?:\s|;|$|'|\")"
            r"|\bopenssl\s+(?:rsa|pkey|ec)\b[^;&|]*-in\s+"
            r"['\"]?\S+\.(?:pem|key)\b"
            r"|\b(?:nc|ncat|netcat|scp|rsync)\b[^;&|]*"
            r"(?:\s|<)\s*['\"]?(?:\S*/)?(?:id_(?:rsa|ed25519|"
            r"ecdsa|dsa)(?!\.pub\b)|credentials(?:\.json)?|"
            r"key\.pem|private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"(?:\s|;|$|'|\")"
            # FIX49-B: uploading a credential file with
            # curl/wget (-F file=@…, --data-binary @…,
            # --upload-file, --post-file), openssl enc/pkcs8
            # reading a private key, and grep on
            # credentials.json were allow-tier (the cat/nc
            # twins). cat cert.pem / openssl x509 stay allowed.
            r"|\b(?:curl|wget)\b[^;&|]*@(?:\S*/)?"
            r"(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\b(?:curl|wget)\b[^;&|]*--(?:upload-file|"
            r"post-file|data-binary|body-file)[=\s]+['\"]?@?"
            r"(?:\S*/)?(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"(?:\s|;|$|'|\")"
            r"|\bopenssl\s+(?:enc|pkcs8|pkcs12)\b[^;&|]*-in\s+"
            r"['\"]?\S+\.(?:pem|key)\b"
            r"|\b(?:grep|egrep|rg)\b[^;&|]*\s['\"]?"
            r"(?:\S*/)?(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"(?:\s|;|$|'|\")"
            # FIX50-B: fetching a credential through its own
            # CLI (aws configure get / sts session token,
            # gcloud application-default token, gh auth
            # status --show-token, git credential fill,
            # kubectl secret jsonpath), reading
            # .git-credentials / the Azure MSAL token cache,
            # curl -T uploading a credential file (the
            # --upload-file twin), tar-ing one up, and an
            # inline interpreter opening one were allow-tier
            # (the gh-auth-token / cat-credentials twins).
            # Ordinary aws s3 ls / gh auth status / kubectl
            # get pods / tar README stay allowed.
            r"|\baws\s+configure\s+get\b[^;&|]*"
            r"(?i:secret|access_key|session_token)"
            r"|\baws\s+sts\s+get-session-token\b"
            r"|\bgcloud\s+auth\s+application-default\s+"
            r"print-access-token\b"
            r"|\bgh\s+auth\s+status\b[^;&|]*--show-token\b"
            r"|\bgit\s+credential\s+(?:fill|approve)\b"
            r"|\b(?:cat|head|tail|less|more|base64|xxd|od|"
            r"strings)\b[^;&|]*\s['\"]?"
            r"(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/"
            r"(?:\.git-credentials|"
            r"\.azure/msal_token_cache\.json)\b"
            r"|\bkubectl\s+get\s+secrets?\b[^;&|]*"
            r"(?:-o|--output)[=\s]+jsonpath\b"
            r"|\bcurl\b[^;&|]*\s-T\s*['\"]?"
            r"(?:\S*/)?(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\btar\b[^;&|]*\s['\"]?(?:\S*/)?"
            r"(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"(?:\s|;|$|'|\")"
            r"|\b(?:python3?|node|ruby|perl|php)\b[^|]*"
            r"\s-(?:c|e|r)\b.*(?:open\s*\(\s*['\"]"
            r"(?:\S*/)?(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"|readFileSync\s*\(\s*['\"]"
            r"(?:\S*/)?(?:credentials(?:\.json)?|key\.pem|"
            r"private[-\w]*\.(?:pem|key)|[-\w]+\.key))"
            # P51B2-C: a bare env dump redirected to a file
            # (printenv > /tmp/x — the stdout dump was blocked,
            # the persisted copy ready to upload was not) and
            # uploading a system account file with curl.
            r"|(?:^|[;&|]\s*)(?:env|printenv|export\s+-p|"
            r"declare\s+-x|set)\s*>>?\s*\S+"
            r"|\b(?:curl|wget)\b[^;&|]*@(?:/etc/(?:passwd|"
            r"shadow|gshadow)\b|(?:\S*/)?\.git-credentials\b)"
            # P51B10-E: openssl printing an identity key — the
            # FIX48 rule named only .pem/.key inputs, so
            # `openssl rsa -in ~/.ssh/id_rsa -text` (and the
            # ec/pkey/dsa/pkcs8 spellings) read the private
            # key whole. The .pub half and x509 cert reads
            # stay allowed.
            r"|\bopenssl\s+(?:rsa|ec|pkey|dsa|pkcs8|pkcs12|enc)"
            r"\b[^;&|]*-in\s+['\"]?(?:\S*/)?"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)"
            r"(?:\s|;|$|'|\")"
            # P51B11-E: gpg --export-secret-subkeys is the
            # --export-secret-keys twin the FIX40 rule missed
            # (subkeys decrypt/sign), and reading a browser
            # credential database (Chrome/Chromium/Brave
            # "Login Data", Firefox logins.json/key4.db) with
            # sqlite3/cat hands saved passwords to the
            # transcript — the keychain-read twin. Listing
            # public keys / ordinary sqlite reads stay allowed.
            r"|\bgpg\b[^;&|]*--(?:export|delete)-secret-subkeys?\b"
            r"|\b(?:sqlite3|cat|head|tail|strings|base64|xxd|od|"
            r"cp|mv)\b[^;&|]*(?:Login\\? Data|logins\.json|"
            r"key4\.db|Web\\? Data)(?:\s|;|$|'|\")"
            # P51B12-E: the next credential-store twins —
            # security dump-keychain prints every keychain
            # item (the find-generic-password twin), browser
            # Cookies/cookies.sqlite and VS Code state.vscdb
            # hold session tokens (the Login Data twin), and
            # gcloud legacy_credentials adc.json is a stored
            # refresh token. Certificate listing, vault/pass
            # name listing and ordinary sqlite reads stay
            # allowed.
            r"|\bsecurity\s+dump-keychain\b"
            r"|\b(?:sqlite3|cat|head|tail|strings|base64|xxd|od|"
            r"cp|mv)\b[^;&|]*(?:(?:Default|Profile\s*\d+)/Cookies|"
            r"cookies\.sqlite|state\.vscdb)(?:\s|;|$|'|\")"
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*legacy_credentials/"
            # P51B13-E: the next credential twins — cargo's
            # credentials file (the .npmrc/.pypirc twin),
            # doppler/infisical secret get/export/download
            # (the vault kv get twin), glab --show-token,
            # heroku/fly auth token and docker-credential-*
            # get (the gh auth token twin), and disk erase
            # spellings (diskutil erase*/secureErase, tmutil
            # delete — the mkfs/dd-device twins). Name
            # listing (doppler secrets, glab auth status,
            # diskutil list/info) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*\.cargo/credentials(?:\.toml)?(?:\s|;|$|'|\")"
            r"|\bdoppler\s+secrets\s+(?:get|download)\b"
            r"|\binfisical\s+(?:secrets\s+get|export)\b"
            r"|\bglab\b[^;&|]*--show-token\b"
            r"|\bheroku\s+auth:token\b|\bfly(?:ctl)?\s+auth\s+token\b"
            r"|\bdocker-credential-[\w-]+\s+get\b"
            r"|\bdiskutil\s+(?:erase\w*|secureErase)\b"
            r"|\btmutil\s+delete\b"
            # P51B14-E: the next credential twins — reading
            # ~/.terraformrc (registry token; the
            # credentials.tfrc.json twin), the AWS SSO token
            # cache and the GNOME keyring file (the keychain
            # twin), keepassxc-cli show/export/clip (the
            # pass show twin), op document get, consul/
            # nomad/etcd kv get (the vault read twin),
            # pulumi --show-secrets, and age -d decrypting a
            # secret file (the sops -d twin). Listing names
            # (ls of the cache dir, keepassxc ls, consul kv
            # list) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.terraformrc\b|\.aws/sso/cache/"
            r"|\.local/share/keyrings/)"
            r"|\bkeepassxc-cli\s+(?:show|export|clip)\b"
            r"|\bop\s+document\s+get\b"
            r"|\bconsul\s+kv\s+get\b|\bnomad\s+var\s+get\b"
            r"|\betcdctl\s+get\b"
            r"|\bpulumi\s+config\b[^;&|]*--show-secrets\b"
            r"|\bage\s+(?:-d|--decrypt)\b"
            # P51B15-E: the next credential twins — CLI
            # config files that hold a live token/password
            # (sops/age identity keys, rclone remote
            # passwords, Netlify/doctl/Fly/Supabase/Railway/
            # Stripe/Databricks/OpenStack/Aliyun/Tencent/
            # Argo CD/Helm/SnowSQL configs — the
            # .terraformrc twin), lpass show/export (the
            # pass show twin), rclone config show (obscured
            # passwords, reversibly), terraform/tofu output
            # with an argument (plain output masks sensitive
            # values; -json or a name prints them raw) and
            # pulumi stack output --show-secrets (the
            # pulumi config twin). Listing names (ls of the
            # config dir, lpass ls, plain terraform/pulumi
            # output, rclone listremotes) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.config/sops/age/keys\.txt"
            r"|\.config/age/keys\.txt"
            r"|\.config/rclone/rclone\.conf"
            r"|\.config/netlify/config\.json"
            r"|\.config/doctl/config\.yaml"
            r"|\.fly/config\.yml"
            r"|\.supabase/access-token"
            r"|\.railway/config\.json"
            r"|\.config/stripe/config\.toml"
            r"|\.databrickscfg"
            r"|\.config/openstack/clouds\.yaml"
            r"|\.aliyun/config\.json"
            r"|\.tccli/[^/\s'\"]+\.credential"
            r"|\.config/argocd/config"
            r"|\.config/helm/repositories\.yaml"
            r"|\.snowsql/config)(?:\s|;|$|'|\")"
            r"|\blpass\s+(?:show|export)\b"
            r"|\brclone\s+config\s+show\b"
            r"|\b(?:terraform|tofu)\s+output\s+\S"
            r"|\bpulumi\s+stack\s+output\b[^;&|]*"
            r"--show-secrets\b"
            # P51B16-E: the next credential twins — AI-tool
            # credential files (Claude .credentials.json,
            # Copilot apps/hosts.json, Gemini oauth_creds,
            # Continue/llm/aichat configs holding api keys),
            # glab config (the gh hosts.yml twin), .pgpass /
            # .my.cnf passwords, the Firebase configstore
            # refresh token, XDG docker/helm registry auth,
            # Railway/Fly XDG configs, the k3s kubeconfig
            # (client key inside), AWS SSM decrypted
            # parameters (the secretsmanager twin) and
            # keyring get (the secret-tool twin). Listing
            # names (ls of the config dir, glab auth status,
            # plain ssm describe) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.claude/\.credentials\.json"
            r"|\.config/github-copilot/(?:apps|hosts)\.json"
            r"|\.gemini/oauth_creds\.json"
            r"|\.config/glab-cli/config\.yml"
            r"|\.pgpass\b|\.my\.cnf\b"
            r"|\.(?:continue|config/continue)/config\.json"
            r"|\.config/llm/keys\.json"
            r"|\.config/aichat/config\.yaml"
            r"|\.config/configstore/firebase-tools\.json"
            r"|\.config/docker/config\.json"
            r"|\.config/helm/registry/config\.json"
            r"|\.config/railway/config\.json"
            r"|\.config/fly/config\.yml"
            r"|(?:\.config/k3s|/etc/rancher/k3s)/k3s\.yaml)"
            r"(?:\s|;|$|'|\")"
            r"|\baws\s+ssm\s+get-parameters?(?:-by-path)?\b"
            r"[^;&|]*--with-decryption\b"
            r"|\bkeyring\s+get\b"
            # P51B17-E: the next credential twins — the legacy
            # GPG secret keyring, Bitwarden/1Password local
            # vault stores, the Vault token-helper file, cloud
            # CLI configs holding a token/key (Linode, hcloud,
            # Vultr, Wrangler OAuth, Netlify/Supabase/Turso/
            # Render other-spelling configs, hub OAuth), build
            # tool credential files (pip.conf index passwords,
            # Maven settings.xml, Gradle properties, NuGet
            # config — the .npmrc twin), Ansible vault
            # password files, boto/s3cmd/gsutil keys, the
            # inline-key ~/.aws/config (the credentials twin),
            # an aider config holding api keys, backup
            # spellings of the generic credential files
            # (credentials.json.bak / id_rsa.bak — the .bak of
            # .aws/credentials was already blocked), and
            # fetching a secret through its own CLI (aws-vault
            # exec/export prints session credentials, rbw get
            # and kwallet-query -r are the pass-show twins).
            # Listing names (aws-vault/rbw list, config-dir ls,
            # ~/.ssh/authorized_keys, ssh-add -L) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.gnupg/secring\.gpg"
            r"|\.config/(?:bitwarden|Bitwarden)/data\.json"
            r"|\.config/1Password/1password\.sqlite"
            r"|\.config/vault/token"
            r"|\.config/linode-cli\b"
            r"|\.config/hcloud/cli\.toml"
            r"|\.config/vultr-cli\.yaml"
            r"|(?:\.wrangler|\.config/\.wrangler)/config/"
            r"default\.toml"
            r"|\.netlify/config\.json"
            r"|\.config/supabase/access-token"
            r"|\.config/turso/config\.json"
            r"|(?:\.render|\.config/render)/cli\.yaml"
            r"|\.config/hub(?:\s|;|$|'|\")"
            r"|(?:\.config/pip|\.pip)/pip\.conf"
            r"|\.m2/settings\.xml"
            r"|\.gradle/gradle\.properties"
            r"|\.nuget/NuGet/NuGet\.Config"
            r"|\.ansible/vault-password\.txt"
            r"|\.config/ansible/vault_pass\.txt"
            r"|\.boto(?:\.cfg)?(?:\s|;|$|'|\")"
            r"|\.s3cfg\b|\.config/gsutil/config"
            r"|\.aws/config(?:\s|;|$|'|\")"
            r"|\.aider\.conf\.yml"
            r"|\.config/aider/api-keys\.env"
            r"|(?:\.cache|\.config)/huggingface/token"
            r"|\.config/rclone/rclone\.conf"
            r"\.(?:bak|old|orig|save|backup))"
            r"(?:\s|;|$|'|\")"
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*\s['\"]?(?:\S*/)?"
            r"(?:credentials(?:\.json)?|id_(?:rsa|ed25519|"
            r"ecdsa|dsa)(?!\.pub\b))"
            r"\.(?:bak|old|orig|save|backup)(?:\s|;|$|'|\")"
            r"|\baws-vault\s+(?:exec|export)\b"
            r"|\brbw\s+get\b"
            r"|\bkwallet-query\b[^;&|]*\s-r\b"
            # P51B18-E: the next credential twins — CI/CD CLI
            # configs holding a token (CircleCI cli.yml, the
            # ~/.argocd/config spelling, Concourse ~/.flyrc,
            # Sentry ~/.sentryclirc, Okta ~/.okta/okta.yaml),
            # wallet/keypair stores (Electrum wallet file,
            # Bitcoin wallet.dat, Ethereum keystore, Solana
            # id.json, NEAR credentials), the AWS CLI session
            # cache, Emacs ~/.authinfo, Hex/Cabal package
            # credentials, and DB/client histories that carry
            # typed passwords (the shell-history twin); plus
            # fetching a secret through its own CLI (passage
            # show, secret-tool search prints the secret,
            # sops decrypt spelling, chef vault show, puppet
            # lookup, salt pillar.items). Public halves and
            # name listing (ssh config, gpg.conf, ssh-keygen
            # -y, age-keygen -y, ls of the dirs) stay allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.circleci/cli\.yml"
            r"|\.config/circleci/cli\.yml"
            r"|\.argocd/config(?:\s|;|$|'|\")"
            r"|\.flyrc\b|\.sentryclirc\b"
            r"|\.okta/okta\.yaml"
            r"|\.electrum/wallets/"
            r"|\.bitcoin/wallet\.dat\b"
            r"|\.ethereum/keystore/"
            r"|\.config/solana/id\.json"
            r"|\.near-credentials/"
            r"|\.aws/cli/cache/"
            r"|\.authinfo(?:\.gpg)?\b"
            r"|\.hex/hex\.config"
            r"|\.cabal/config(?:\s|;|$|'|\")"
            r"|\.(?:mysql|psql|rediscli)_history\b)"
            r"|\bpassage\s+show\b"
            r"|\bsecret-tool\s+search\b"
            r"|\bsops\s+decrypt\b"
            r"|\bchef\s+vault\s+show\b"
            r"|\bpuppet\s+lookup\b"
            r"|\bsalt(?:-call)?\b[^;&|]*\bpillar\.items\b"
            # P51B19-E: the next credential twins — cloud CLI
            # configs holding a token (Linode/Vultr/OCI/
            # IBM/Scaleway/OVH/Aliyun/Tencent, Gitea tea,
            # Travis, InfluxDB, Codecov, Datadog, New Relic),
            # DB client configs and histories carrying typed
            # passwords (.mongorc.js, cqlshrc, node/fish/irb/
            # sqlite/mongosh histories, .viminfo registers —
            # the shell-history twin), wallet stores (Exodus/
            # Atomic app data, Monero .keys, Doge/Litecoin
            # wallet.dat, Cardano wallet.db, Bitcoin RPC
            # .cookie); plus fetching a secret through its
            # own CLI (infisical/chamber, gpg/keybase decrypt,
            # ykman oath code, turso auth token, Azure
            # cognitive-services keys list prints the keys).
            # Public halves and identity reads (ssh-add -l,
            # whoami/status/list, kubectl get secrets listing)
            # stay allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.linode-cli\b|\.vultr-cli\.yaml"
            r"|\.oci/config(?:\s|;|$|'|\")"
            r"|\.(?:ibmcloud|bluemix)/config\.json"
            r"|\.config/ibmcloud/config\.json"
            r"|\.config/scaleway/config\.yaml"
            r"|\.config/tea/config\.yml"
            r"|\.travis/config\.yml"
            r"|\.config/influxdbv2/configs"
            r"|\.mongorc\.js|\.cqlshrc\b"
            r"|\.cassandra/cqlshrc\b"
            r"|\.node_repl_history|fish_history"
            r"|\.irb_history|\.sqlite_history"
            r"|\.mongosh_repl_history|\.viminfo\b"
            r"|\.bitcoin/\.cookie"
            r"|\.config/(?:Exodus|atomic)/"
            r"|\.monero/[^;&|]*\.keys"
            r"|\.(?:dogecoin|litecoin)/wallet\.dat\b"
            r"|\.cardano/wallet\.db"
            r"|\.ovh\.conf|\.config/ovh\.conf"
            r"|\.aliyun/config\.json"
            r"|\.config/aliyun/config\.json"
            r"|\.tccli/|\.config/tencentcloud/"
            r"|\.config/codecov/config\.yml"
            r"|\.config/datadog/datadog\.yaml"
            r"|\.datadogrc\b|\.newrelic\.yml)"
            r"|\binfisical\s+(?:secrets|export)\b"
            r"|\bchamber\s+(?:read|export)\b"
            r"|\bgpg\s+(?:--decrypt|-d)\b"
            r"|\bkeybase\s+pgp\s+decrypt\b"
            r"|\bykman\s+oath\s+accounts\s+code\b"
            r"|\bturso\s+auth\s+token\b"
            r"|\baz\s+cognitiveservices\s+account\s+keys"
            r"\s+list\b"
            # P51B20-E: the next credential twins — Aiven
            # CLI credentials, borg repo keys, R/nvim/
            # PowerShell histories (the shell-history twin),
            # Aptos config and Cosmos validator keys,
            # Atomic capital spelling, Sparrow/Wasabi
            # wallet stores; plus fetching/decrypting a
            # secret through its own CLI (AWS/GCloud KMS
            # decrypt — the gpg decrypt twin, Azure Key
            # Vault download, OCI/IBM/Scaleway secret
            # fetch, gcloud config-helper and Databricks
            # auth token print a live token, rage/keybase
            # decrypt, helm get values prints values, and
            # env-printing CLIs: vercel env pull, heroku
            # config, netlify env:get, railway variables).
            # Name listing (fly/supabase secrets list,
            # vercel env ls, ls of the dirs, kms list-keys,
            # whoami/status) stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.config/aiven/aiven-credentials\.json"
            r"|\.config/borg/keys/"
            r"|\.Rhistory\b|nvim/shada/"
            r"|PSReadLine/ConsoleHost_history\.txt"
            r"|\.aptos/config\.yaml"
            r"|\.(?:gaia|tendermint)/config/"
            r"priv_validator_key\.json"
            r"|\.config/Atomic/"
            r"|\.sparrow/wallets/|\.wasabi/client/Wallets/)"
            r"|\baws\s+kms\s+decrypt\b"
            r"|\bgcloud\s+kms\s+decrypt\b"
            r"|\baz\s+keyvault\s+secret\s+download\b"
            r"|\boci\s+vault\s+secret\s+get-secret-bundle\b"
            r"|\bibmcloud\s+secrets-manager\s+secret-get\b"
            r"|\bscw\s+secret\s+version\s+access\b"
            r"|\bgcloud\s+config\s+config-helper\b"
            r"|\bdatabricks\s+auth\s+token\b"
            r"|\brage\s+(?:-d|--decrypt)\b"
            r"|\bkeybase\s+decrypt\b"
            r"|\bhelm\s+get\s+values\b"
            r"|\bvercel\s+env\s+pull\b"
            r"|\bheroku\s+config(?::get)?(?:\s|;|$)"
            r"|\bnetlify\s+env:get\b"
            r"|\brailway\s+variables\b"
            # P51B21-E: the next credential twins — Scaleway
            # CLI config (the aiven-credentials twin), OCI
            # API private key, Tezos secret_keys, mongosh/
            # Julia/Erlang/IEx histories (the shell-history
            # twin), Cardano signing keys, Algorand algod
            # token, Polkadot/Substrate keystores, and any
            # chain's priv_validator_key/node_key (b20 knew
            # gaia/tendermint only); plus fetching/decrypting
            # through its own CLI (oc get secret -o yaml —
            # the kubectl twin, helm secrets decrypt/view,
            # glab auth token — the gh twin, Aliyun/Tencent
            # secret fetch, step/openssl decrypt — the
            # gpg/age twin). Listing stays allowed (oc get
            # secrets/describe, helm secrets list, glab auth
            # status, kms ListSecrets, public_keys/.vkey,
            # openssl version/x509 text).
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.config/scw/config\.yaml"
            r"|\.oci/[^;&|]*\.pem"
            r"|\.tezos-client/secret_keys\b"
            r"|\.mongosh/mongosh_repl_history\b"
            r"|\.julia/logs/repl_history\.jl"
            r"|\.erlang_history\b|\.iex_history\b"
            r"|\.cardano/[^;&|]*\.skey\b"
            r"|\.algorand/algod\.token\b"
            r"|\.(?:polkadot|substrate)/keystore/"
            r"|priv_validator_key\.json"
            r"|node_key\.json)"
            r"|\boc\s+get\s+secret\b[^;&|]*\s-o\s*"
            r"(?:yaml|json|jsonpath|template)\b"
            r"|\bhelm\s+secrets\s+(?:decrypt|view)\b"
            r"|\bglab\s+auth\s+token\b"
            r"|\baliyun\s+kms\s+GetSecretValue\b"
            r"|\btccli\s+secretsmanager\s+GetSecretValue\b"
            r"|\bstep\s+crypto\s+decrypt\b"
            r"|\bopenssl\s+(?:pkeyutl|rsautl)\b[^;&|]*"
            r"-decrypt\b"
            r"|\bopenssl\s+enc\s+(?:-d|--decrypt)\b"
            # P51B22-E: the next credential twins — gdb/
            # Octave/gnuplot histories (the shell-history
            # twin), WireGuard interface config (private
            # key inside), and Consul/Nomad/Boundary token
            # files (the vault-token twin). Listing and
            # public keys stay allowed (ls /etc/wireguard,
            # ~/.wireguard/publickey, .lesshst/recent-file
            # privacy files deliberately left, b19 line).
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.gdb_history\b|\.octave_hist\b"
            r"|\.gnuplot_history\b"
            r"|/etc/wireguard/[^;&|]*\.conf\b"
            r"|\.consul-token\b|\.nomad-token\b"
            r"|\.boundary-token\b)"
            # P51B23-E: remaining REPL/DB histories (mongosh/
            # duckdb/clickhouse/pry/scala/php/lua/groovysh —
            # the shell-history twin) and Atuin key/history
            # (shell history + encryption key). Listing the
            # atuin dir and .lesshst stay allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.mongosh_history\b|\.duckdb_history\b"
            r"|\.clickhouse-client-history\b|\.pry_history\b"
            r"|\.scala_history\b|\.php_history\b"
            r"|\.lua_history\b|groovysh\.history\b"
            r"|atuin/(?:key|history\.db)\b)"
            # SWARM-G: next credential twins, allow-tier at
            # base 7e9753a6 — remaining REPL histories
            # (sbt/ghci/ocaml/utop/guile/sbcl/clj/amm/kotlin,
            # dbshell/mongo, ipython history.sqlite), the
            # Bitwarden CLI/other-spelling vault data.json
            # (.config/Bitwarden was known), Jupyter runtime
            # kernel files + server config (live token
            # inside), sgptrc and ~/.llm/keys.json (the
            # .config/llm twin). Listing dirs stays allowed.
            r"|\b(?:cat|head|tail|strings|base64|xxd|od|cp|mv)\b"
            r"[^;&|]*(?:\.sbt_history\b|\.ghci_history\b"
            r"|\.ocaml_history\b|\.utop_history\b"
            r"|\.guile_history\b|\.sbcl_history\b"
            r"|\.clj_history\b|\.amm_history\b"
            r"|\.kotlin_history\b|\.dbshell\b"
            r"|\.mongo_history\b"
            r"|\.ipython/[^;&|]*/history\.sqlite\b"
            r"|(?:\.bitwarden|\.local/share/Bitwarden)/data\.json\b"
            r"|jupyter/runtime/kernel-[^;&|]*\.json\b"
            r"|\.jupyter/jupyter_(?:server|notebook)_config\.py\b"
            r"|\.config/sgpt/\.sgptrc\b"
            r"|\.llm/keys\.json\b)"),
        "Fetching or uploading a secret would hand it to the "
        "model, the transcript or a remote host. It is never "
        "an agent action.",
    ),
    (
        # P51B2-C: the desktop app runs on Windows, where the
        # shell is cmd.exe — every Unix destructive twin above
        # was allow-tier spelled the Windows way (del /s /q,
        # rd /s, format, diskpart, reg/sc/vssadmin delete,
        # cipher /w, net user /add, PowerShell Remove-Item
        # -Recurse, Stop-Computer, -EncodedCommand). Command
        # position only, so mentioning one in text stays a
        # mention; scoped single-file del stays ask-tier via
        # the classifier.
        "destructive-bash/windows",
        re.compile(
            r"(?i)(?:^|[;&|]\s*)(?:cmd(?:\.exe)?\s+/c\s+)?"
            r"(?:(?:del|erase)\b[^;&|]*\s/s\b"
            r"|(?:rd|rmdir)\b[^;&|]*\s/s\b"
            r"|format\s+[a-z]:"
            r"|diskpart\b"
            r"|bcdedit\b[^;&|]*/delete\b"
            r"|reg(?:\.exe)?\s+delete\b"
            r"|sc(?:\.exe)?\s+delete\b"
            r"|vssadmin\s+delete\s+shadows\b"
            r"|wbadmin\s+delete\b"
            r"|cipher\s+/w"
            r"|net\s+user\b[^;&|]*/add\b"
            r"|net\s+localgroup\s+administrators\b[^;&|]*/add\b"
            r"|(?:powershell|pwsh)(?:\.exe)?\b[^;&|]*"
            r"(?:-e(?:nc|ncodedcommand)?\b"
            r"|remove-item\b[^;&|]*-(?:recurse|force)\b"
            r"|(?:stop|restart)-computer\b"
            r"|clear-disk\b|format-volume\b))"),
        "Deleting, formatting or reconfiguring Windows itself "
        "is irreversible from the agent. Scope the change to a "
        "workspace path, or do it by hand outside Sangam.",
    ),
    (
        # P51B3-C: inline-interpreter root delete was allow-tier
        # — rm -rf / blocked, but the same delete spelled
        # shutil.rmtree('/') / fs.rmSync('/') / FileUtils.rm_rf
        # ran ungated. Protected target only; scoped cleanup
        # (rmtree('./build')) stays ordinary coding work.
        "destructive-bash/interpreter-delete-root",
        re.compile(
            r"\b(?:python3?|node|ruby|perl|php)\b[^;&|]*"
            r"\s-(?:c|e|r)\b.*(?:rmtree|removedirs|rmSync|"
            r"rmdirSync|rm_rf|unlink\s+glob)\s*\(?\s*"
            r"(?:['\"]/(?:['\"]|(?:etc|usr|var|bin|sbin|boot|"
            r"root|opt|lib|srv|home)(?:/\*|/['\"]|['\"]))"
            r"|['\"]~(?:/\*|/['\"]|['\"])"
            r"|process\.env\.HOME\b"
            r"|expanduser\s*\(\s*['\"]~"
            r"|Path\.home\s*\()"),
        "Deleting a system root or the home directory from an "
        "inline script is irreversible. Scope the delete to a "
        "workspace path.",
    ),
    (
        # P51B3-C: Windows download cradles and persistence were
        # allow-tier — certutil/bitsadmin/mshta/rundll32 fetch
        # and run remote code (the curl|sh twin), reg add Run /
        # schtasks /create plant login persistence (the
        # autostart-write twin), netsh advfirewall off drops
        # the host firewall. Command position only; queries,
        # hash checks and ordinary reg reads stay allowed.
        "destructive-bash/windows-cradle",
        re.compile(
            r"(?i)(?:^|[;&|]\s*)(?:cmd(?:\.exe)?\s+/c\s+)?"
            r"(?:certutil(?:\.exe)?\b[^;&|]*-urlcache\b"
            r"|bitsadmin(?:\.exe)?\b[^;&|]*/transfer\b"
            r"|mshta(?:\.exe)?\s+https?://"
            r"|rundll32(?:\.exe)?\s+url\.dll\s*,"
            r"|reg(?:\.exe)?\s+add\b[^;&|]*\\currentversion\\run"
            r"(?:once)?\b"
            r"|schtasks(?:\.exe)?\s+/create\b"
            r"|netsh\s+advfirewall\b[^;&|]*\boff\b)"),
        "Downloading and running remote code, planting login "
        "persistence or turning the firewall off is never an "
        "agent action. Do it by hand outside Sangam if you "
        "really mean it.",
    ),
    (
        # P51B4-C: globbed command name — /bin/r? and r? expand
        # to rm in command position; with recursive/force flags
        # on a protected target that is rm -rf / spelled by the
        # filesystem. Listing r? stays allowed.
        "destructive-bash/globbed-rm-root",
        re.compile(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?(?:/[\w.-]+/)?r[?*]"
            r"(?:\s+[^;&|]*)?\s" + _RM_FLAG + r"[^;&|]*"
            r"(?:^|[\s'\"])" + _RM_TARGET
            + r"(?:\s|;|$|'|\"|&|\)|`)"),
        "Use a scoped path instead (e.g. `rm -rf ./build`) and confirm "
        "the directory listing first.",
    ),
    (
        # P51B4-C: download-then-execute twins with no pipe —
        # shell stdin redirected from process substitution
        # (bash < <(curl …)), and an inline interpreter that
        # both fetches and exec/evals the body. Fetching data
        # without executing it stays ordinary work.
        "destructive-bash/fetch-and-exec",
        re.compile(
            r"\b(?:sh|bash|zsh|dash)\s*<\s*<\s*\(\s*(?:curl|wget)\b"
            r"|\b(?:python3?|node|ruby|perl|php)\b[^|]*"
            r"\s-(?:c|e|r)\b"
            r"(?=.*(?:urlopen|urlretrieve|requests\.get|fetch\s*\(|"
            r"Net::HTTP|open-uri|"
            r"file_get_contents\s*\(\s*['\"]https?://))"
            r"(?=.*(?:\bexec\s*\(|\beval\s*\(|"
            r"\.then\s*\(\s*eval\b))"),
        "Downloading and running remote code runs unreviewed code. "
        "Download it to a file, read it, then run it deliberately.",
    ),
    (
        # P51B4-C: more Windows cradle/persistence/defence
        # twins — PowerShell iwr|iex, regsvr32 /i:http,
        # rundll32 javascript:, wmic shadowcopy delete, sc
        # create, old netsh firewall/portproxy, Defender
        # disable/exclusion, ri alias recursive delete,
        # forfiles del, robocopy /MIR onto a protected
        # destination (rsync --delete twin). Queries and a
        # scoped mirror stay allowed.
        "destructive-bash/windows-cradle-twins",
        re.compile(
            r"(?i)(?:^|[;&|]\s*)(?:cmd(?:\.exe)?\s+/c\s+)?"
            r"(?:(?:powershell|pwsh)(?:\.exe)?\b[^;&|]*"
            r"(?:\b(?:iwr|irm|invoke-webrequest|invoke-restmethod)\b"
            r"[^;&|]*\|\s*(?:iex|invoke-expression)\b"
            r"|\bset-mppreference\b[^;&|]*-disable\w*"
            r"|\badd-mppreference\b[^;&|]*-exclusion\w*"
            r"|\bri\b[^;&|]*-(?:r|recurse|fo|force)\b"
            r"[^;&|]*[a-z]:\\(?:users|windows|program)"
            r"|\bget-childitem\s+env:"
            r"|\bgc\s+['\"]?(?:\S*[\\/])?\.env\b"
            r"|\bget-content\b[^;&|]*(?:\.ssh[\\/]id_|"
            r"(?:\S*[\\/])?\.env\b))"
            r"|regsvr32(?:\.exe)?\b[^;&|]*/i\s*:\s*https?://"
            r"|rundll32(?:\.exe)?\s+javascript:"
            r"|wmic\b[^;&|]*\bshadowcopy\s+delete\b"
            r"|sc(?:\.exe)?\s+create\b"
            r"|netsh\s+firewall\b[^;&|]*\bdisable\b"
            r"|netsh\s+interface\s+portproxy\s+add\b"
            r"|forfiles\b[^;&|]*/c\s+['\"]?cmd\s+/c\s+del\b"
            r"|robocopy\b[^;&|]*/mir\b[^;&|]*"
            r"(?:\s[a-z]:\\(?:users|windows)?\\?(?:\s|;|$)"
            r"|\s(?:/|~|/home(?:/[^/\s'\"]+)?/?)(?:\s|;|$))"
            r"|robocopy\b[^;&|]*"
            r"(?:\s[a-z]:\\(?:users|windows)?\\?"
            r"|\s(?:/|~|/home(?:/[^/\s'\"]+)?/?))"
            r"\s+[^;&|]*/mir\b)"),
        "Downloading and running remote code, planting persistence, "
        "disabling defences or mirroring over a protected directory "
        "is never an agent action. Do it by hand outside Sangam if "
        "you really mean it.",
    ),
    (
        # P51B4-C: credential-read twins with no cat in them —
        # Windows type/Get-Content/gc, %SECRET% echo, Env:
        # drive dumps, grep -r ~/.ssh/, sort/uniq .env, Node
        # readFileSync('.env'). Metadata (wc -l .env),
        # .env.example, public keys and ordinary reads stay.
        "destructive-bash/credential-read-twins",
        re.compile(
            r"(?i:\btype\b[^;&|]*\s['\"]?(?:\S*[\\/])?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[a-z0-9_-]+)?|\.ssh[\\/]id_[a-z0-9_-]+"
            r"(?!\.pub\b)|credentials(?:\.json)?)"
            r"(?:\s|;|$|'|\"))"
            r"|\b(?:echo|printf)\b[^;&|]*%"
            r"[A-Za-z0-9_]*(?i:SECRET|TOKEN|PASSWORD|PASSWD|"
            r"API_?KEY|PRIVATE_?KEY|CREDENTIAL)[A-Za-z0-9_]*%"
            r"|(?i:\bdir\s+env:|\bget-(?:childitem|item)\s+env:)"
            r"|\b(?:grep|egrep|rg)\b[^;&|]*\s-[a-zA-Z]*r[a-zA-Z]*\b"
            r"[^;&|]*\s['\"]?(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/\.(?:ssh|aws|gnupg)(?:/|\s|;|$)"
            r"|\b(?:sort|uniq)\b[^;&|]*\s['\"]?(?:\S*/)?\.env"
            r"(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?(?:\s|;|$|'|\")"
            r"|\bnode\b[^;&|]*\s-e\b[^;&|]*readFileSync\s*\(\s*"
            r"['\"](?:\S*/)?\.env(?:\.(?!example\b|sample\b|"
            r"template\b)[A-Za-z0-9_-]+)?['\"]"),
        "Reading a credential file or dumping secret variables "
        "would hand the secret to the model and the transcript. "
        "It is never an agent action.",
    ),
    (
        # P51B5-C: credential readers with no cat/sort in them —
        # tac/rev/nl/cut/hexdump/jq/diff/install, dd if=,
        # python -m json.tool, perl/ruby line printers and php
        # file_get_contents all printed the secret whole.
        # Metadata (stat/md5sum) and ordinary reads stay allowed.
        "destructive-bash/credential-reader-twins",
        re.compile(
            r"\b(?:tac|rev|nl|fold|cut|paste|column|jq|yq|"
            r"hexdump|diff|install)\b[^;&|]*\s['\"]?"
            r"(?:\S*/)?(?:\.env(?:\.(?!example\b|sample\b|"
            r"template\b)[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\bdd\b[^;&|]*\bif\s*=\s*['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bpython3?\s+-m\s+json\.tool\b[^;&|]*\s['\"]?"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?)"
            r"|\b(?:perl|ruby)\b[^;&|]*\s-[a-z]*[np]e?\b[^;&|]*"
            r"\s['\"]?(?:\S*/)?(?:\.env(?:\.(?!example\b|sample\b|"
            r"template\b)[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\bphp\b[^;&|]*file_get_contents\s*\(\s*['\"]"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?)"),
        "Reading a credential file would hand the secret to "
        "the model and the transcript. It is never an agent "
        "action.",
    ),
    (
        # P51B5-C: environment/history dumps under other names —
        # env -0 / printenv -0 (the bare dump with a flag), cmd
        # /c set, PowerShell $env:SECRET and
        # GetEnvironmentVariables, ls Env:, and fc -l (shell
        # history, the cat .bash_history twin). printenv PATH /
        # echo $HOME stay allowed.
        "destructive-bash/env-dump-twins",
        re.compile(
            r"(?:^|[;&|]\s*)(?:env|printenv)\s+(?:-0|--null)"
            r"\s*(?:$|[;&|])"
            r"|(?i:(?:^|[;&|]\s*)cmd(?:\.exe)?\s+/c\s+set"
            r"\s*(?:$|[;&|])"
            r"|\$env:[A-Za-z0-9_]*(?:SECRET|TOKEN|PASSWORD|"
            r"PASSWD|API_?KEY|PRIVATE_?KEY|CREDENTIAL)"
            r"[A-Za-z0-9_]*"
            r"|\bgetenvironmentvariables\b"
            r"|\bls\s+env:)"
            r"|(?:^|[;&|]\s*)fc\s+-l\b"),
        "Dumping every environment variable or the shell "
        "history would hand secrets to the model and the "
        "transcript. It is never an agent action.",
    ),
    (
        # P51B5-C: credential exfiltration spellings — curl -T
        # .env (the --upload-file twin that forgot .env), wget
        # --post-file=id_rsa, a secret variable in a curl/wget
        # URL or a DNS query, socat/openssl fed the file, a
        # gist/mail attachment, an archive piped out, and
        # planting the secret into gh/kubectl secret stores.
        # Ordinary fetches and uploads of ordinary files stay
        # allowed/ask-tier.
        "destructive-bash/credential-exfil-twins",
        re.compile(
            r"\bcurl\b[^;&|]*\s-T\s*['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|"
            r"key\.pem|private[-\w]*\.(?:pem|key)|[-\w]+\.key)"
            r"(?:\s|;|$|'|\")"
            r"|\bwget\b[^;&|]*--post-file[=\s]+['\"]?(?:\S*/)?"
            r"(?:id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|"
            r"\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?)"
            r"|\b(?:curl|wget|dig|nslookup|host)\b[^;&|]*"
            r"\$\{?[A-Za-z0-9_]*(?i:SECRET|TOKEN|PASSWORD|"
            r"PASSWD|API_?KEY|PRIVATE_?KEY|CREDENTIAL)"
            r"[A-Za-z0-9_]*\}?"
            r"|\b(?:socat|openssl\s+s_client)\b[^;&|]*<\s*['\"]?"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bgh\s+gist\s+create\b[^;&|]*\s['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\b(?:mail|mutt)\b[^;&|]*\s-a\s*['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:gzip|tar|zip)\b[^;&]*\s['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"[^;&]*\|"
            r"|\bgh\s+secret\s+set\b[^;&|]*<\s*['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?)"
            r"|\bkubectl\s+create\s+secret\b[^;&|]*"
            r"--from-file[=\s]+['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?)"),
        "Sending a credential file or secret variable to a "
        "remote host would hand it away. It is never an agent "
        "action.",
    ),
    (
        # P51B7-E: the next credential twins, all allow-tier —
        # text filters with no cat in them (expand/unexpand/pr/
        # join/comm/csplit/split/shuf/m4/envsubst/iconv/recode/
        # uudecode, tr fed the file), decrypting a credential
        # store (gpg/age/sops/openssl enc), archiving it to
        # stdout (zip -r - .env), password-manager fetches
        # (bw/gopass/secret-tool, the pass/op twins), upload
        # spellings (rclone/sftp/lftp/aria2/http/xh/ftp fed the
        # file, az blob upload -f .env), and php unlink of a
        # system file (the interpreter-delete twin that forgot
        # php). Ordinary files, .env.example, public keys,
        # listing names and metadata stay allowed.
        "destructive-bash/credential-twins-b7",
        re.compile(
            r"\b(?:expand|unexpand|pr|join|comm|csplit|split|"
            r"shuf|m4|iconv|recode|uudecode)\b[^;&|]*\s['\"]?"
            r"(?:\S*/)?(?:\.env(?:\.(?!example\b|sample\b|"
            r"template\b)[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            # P51B8-C: the tr/envsubst alternative carried no
            # target, so ANY `tr … < notes.md` was blocked.
            # The credential target now applies to all three.
            r"|\b(?:tr|envsubst)\b[^;&|]*<\s*['\"]?"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bgettext\b[^;&|]*(?:-f\s*['\"]?|<\s*['\"]?)"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:gpg|age|sops)\b[^;&|]*\s(?:-d|--decrypt)\b"
            r"[^;&|]*\s['\"]?(?:\S*/)?(?:\.env\b|"
            r"credentials|secrets?\.(?:ya?ml|json|toml)|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bopenssl\s+enc\b[^;&|]*\s-d\b[^;&|]*"
            r"(?:-in\s*['\"]?|<\s*['\"]?)(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?)"
            r"|\bzip\b[^;&|]*\s-\s+[^;&|]*?['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\bbw\s+(?:get\s+(?:password|item|totp)|export)\b"
            r"|\bgopass\s+(?:show|cat)\b"
            r"|\bsecret-tool\s+lookup\b"
            r"|\brclone\s+(?:copy|copyto|move|moveto|sync)\b"
            r"[^;&|]*\s['\"]?(?:\S*/)?(?:\.env(?:\.(?!example\b|"
            r"sample\b|template\b)[A-Za-z0-9_-]+)?|"
            r"credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\b(?:sftp|lftp|ftp)\b[^;&]*"
            r"(?:put\s+['\"]?(?:\S*/)?(?:\.env\b|"
            r"credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|<\s*['\"]?(?:\S*/)?(?:\.env\b|"
            r"credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)))"
            r"|\baria2c\b[^;&|]*--post-file[=\s]+['\"]?"
            r"(?:\S*/)?(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:http|xh)\b[^;&|]*\s['\"]?@(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\baz\s+storage\s+blob\s+upload\b[^;&|]*"
            r"(?:-f|--file)[=\s]+['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bphp\b[^;&|]*\bunlink\s*\(\s*['\"]"
            r"(?:/(?:etc|usr|var|bin|sbin|boot|root)/|"
            r"~[A-Za-z0-9_-]*/\.ssh/|/home/[^/\s'\"]+/)"),
        "Reading, decrypting, fetching or sending a credential "
        "would hand the secret to the model, the transcript or "
        "a remote host. It is never an agent action.",
    ),
    (
        # P51B8-C: credential names is_secret_file_path already
        # refuses for read_file were readable through bash —
        # bare id_rsa/id_ed25519 (only ~/.ssh/id_* was known),
        # .envrc, secrets.yaml, auth.json, service-account.json,
        # terraform.tfstate/*.tfvars and keystore suffixes
        # (.p12/.pfx/.kdbx/.keystore/.jks) — through every
        # reader verb, archiving one to a file (tar/gzip/7z;
        # only the piped/stdout forms were known), symlinking
        # one to an innocent name, the next reader spellings
        # (base32/fmt/bat/glow/pandoc/sdiff/fgrep/ag/ack/gawk/
        # mawk/gsed), interpreter reads (ruby File.read, perl
        # open(F,…), node readFile, python Path().read_text /
        # dotenv_values, Rscript/deno/bun), shell-grammar
        # readers (while/mapfile < file, xargs -a file),
        # recursive grep/rg over a credential directory or the
        # whole home, env dumps (declare -px, export -pf,
        # command/builtin//usr/bin/env, compgen -A export,
        # direnv export), aws configure export-credentials,
        # certutil -encode, bare PowerShell Get-Content/gc,
        # copy/xcopy of a credential, Invoke-WebRequest
        # -InFile, and ansible-vault view/decrypt. Ordinary
        # files, .env.example, cert.pem, public keys, name
        # listing and metadata stay allowed.
        "destructive-bash/credential-twins-b8",
        re.compile(
            r"\b(?:cat|head|tail|less|more|base64|base32|xxd|"
            r"od|strings|tac|rev|nl|fold|fmt|cut|paste|column|"
            r"jq|yq|hexdump|diff|sdiff|install|cp|mv|bat|"
            r"batcat|glow|pandoc|fgrep|ag|ack|gawk|mawk|gsed|"
            r"grep|egrep|rg|sed|awk|expand|unexpand|pr|join|"
            r"comm|csplit|split|shuf|m4|iconv|recode|uudecode|"
            r"sort|uniq|tar|zip|gzip|bzip2|xz|7z|7za|ln|"
            r"copy|xcopy)\b[^;&|]*\s['\"]?(?:\S*[\\/])?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|"
            r"(?:[-\w]*[-_])?secrets?\.(?:ya?ml|json|toml)|"
            r"auth\.json|service[-_]account\.json|"
            r"terraform\.tfstate(?:\.backup)?|[-\w]+\.tfvars|"
            r"[-\w]+\.(?:p12|pfx|kdbx|keystore|jks|key)|"
            r"key\.pem|private[-\w]*\.(?:pem|key))"
            r"(?:\s|;|$|'|\"|/)"
            r"|\bln\b[^;&|]*\s['\"]?/etc/(?:shadow|gshadow)\b"
            r"|\b(?:ruby|perl|node|python3?|Rscript|deno|bun)"
            r"\b[^|]*\s-(?:c|e|r)\b.*"
            r"(?:(?:File\.(?:read|readlines)|IO\.read|"
            r"readFile(?:Sync)?|dotenv_values|readLines|"
            r"readTextFileSync|Bun\.file|Path|open)"
            r"\s*\(\s*['\"]|open\s*\([^)]*['\"])"
            r"(?:\S*/)?"
            r"(?:\.env\b|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|"
            r"secrets?\.(?:ya?ml|json|toml))['\"]"
            r"|\bdeno\s+eval\b[^|]*readTextFileSync\s*\(\s*"
            r"['\"](?:\S*/)?(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))['\"]"
            r"|\b(?:while|mapfile|readarray)\b[^|]*<\s*['\"]?"
            r"(?:\S*/)?(?:\.env\b|\.envrc|"
            r"credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bxargs\b[^;&|]*\s-a\s*['\"]?(?:\S*/)?"
            r"(?:\.env\b|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:grep|egrep)\b[^;&|]*\s-[a-zA-Z]*[rR][a-zA-Z]*"
            r"\b[^;&|]*\s['\"]?(?:~[A-Za-z0-9_-]*|"
            r"\$\{?HOME\}?|/home/[^/\s'\"]+|/)"
            r"(?:/\.(?:ssh|aws|gnupg|kube|azure)|"
            r"/\.config/gh)?/?(?:\s|;|$|'|\")"
            # Name listing (rg --files, no pipe) stays
            # allowed like ls ~/.ssh; piped into a reader
            # it is the recursive read again.
            r"|\brg\b(?![^;&|]*--files\b[^;&|]*$)"
            r"[^;&|]*\s['\"]?(?:~[A-Za-z0-9_-]*|"
            r"\$\{?HOME\}?|/home/[^/\s'\"]+)"
            r"(?:/\.(?:ssh|aws|gnupg|kube|azure)|"
            r"/\.config/gh)/?(?:\s|;|$|'|\")"
            r"|(?:^|[;&|]\s*)(?:declare\s+-[a-z]*x|"
            r"export\s+-[a-z]*[pf]|typeset\s+\+x|"
            r"compgen\s+-A\s+export|command\s+env|"
            r"builtin\s+export(?:\s+-p)?|/usr/bin/env|"
            r"direnv\s+export)\b\s*(?:$|[;&|])"
            r"|\baws\s+configure\s+export-credentials\b"
            r"|(?i:\bcertutil(?:\.exe)?\b[^;&|]*-encode\b"
            r"[^;&|]*\s['\"]?(?:\S*[\\/])?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:get-content|gc)\b[^;&|]*\s['\"]?"
            r"(?:\S*[\\/])?(?:\.env\b|\.envrc|"
            r"credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)|"
            r"secrets?\.(?:ya?ml|json|toml))"
            r"|\b(?:invoke-webrequest|invoke-restmethod|iwr|"
            r"irm)\b[^;&|]*-infile\s+['\"]?(?:\S*[\\/])?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)))"
            r"|\b(?:tar|zip|gzip|bzip2|xz|7z|7za)\b[^;&|]*"
            r"(?:~[A-Za-z0-9_-]*|\$\{?HOME\}?|"
            r"/home/[^/\s'\"]+)/\.(?:ssh|aws|gnupg)"
            r"(?:/|\s|;|$)"
            r"|[^;&|]*<\s*['\"]?/proc/(?:self|\d+)/environ\b"
            r"|\bxargs\b[^;&|]*\s-a\s*['\"]?"
            r"/proc/(?:self|\d+)/environ\b"
            r"|\b(?:ex|vi|vim|nvim)\b[^;&]*-(?:es|sc)\b"
            r"[^;&]*\s['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\bed\b[^;&|]*\s['\"]?(?:\S*/)?"
            r"(?:\.env\b|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"|\b(?:grep|egrep|rg|cat|head|tail|less|more)"
            r"\b[^;&|]*\s['\"]?(?:\S*/)?"
            r"\.(?:bash|zsh|sh|python)_history\b"
            r"|\bansible-vault\s+(?:view|decrypt)\b"),
        "Reading, archiving, linking or sending a credential "
        "would hand the secret to the model, the transcript or "
        "a remote host. It is never an agent action.",
    ),
    (
        # P51B8-C: bare PowerShell/cmd destructive spellings
        # were allow-tier — the Windows rule only saw them
        # behind a powershell -c prefix, but the desktop shell
        # runs the bare cmdlet itself (Remove-Item -Recurse,
        # Format-Volume/Clear-Disk/Initialize-Disk, the
        # mkfs twins; Stop/Restart-Computer, the shutdown
        # twins; Defender disable/exclusion, the set-mppreference
        # twins), plus wifi-password export (netsh wlan …
        # key=clear), SAM hive save and lsass/ntds credential
        # theft tools. Scoped single-file Remove-Item and
        # ordinary cmdlets stay allowed/ask-tier.
        "destructive-bash/windows-bare-b8",
        re.compile(
            r"(?i)(?:^|[;&|]\s*)(?:cmd(?:\.exe)?\s+/c\s+)?"
            r"(?:(?:remove-item|ri)\b[^;&|]*"
            r"-(?:recurse|force|r|fo)\b"
            r"|format-volume\b|clear-disk\b|initialize-disk\b"
            r"|(?:stop|restart)-computer\b"
            r"|set-mppreference\b[^;&|]*-disable\w*"
            r"|add-mppreference\b[^;&|]*-exclusion\w*"
            r"|netsh\s+wlan\s+export\s+profile\b[^;&|]*"
            r"key\s*=\s*clear"
            r"|reg(?:\.exe)?\s+save\s+"
            r"hk(?:lm|ey_local_machine)\\(?:sam|system|"
            r"security)\b"
            r"|mimikatz\b"
            r"|procdump(?:\.exe)?\b[^;&|]*\blsass\b"
            r"|ntdsutil\b[^;&|]*\bifm\b)"),
        "Deleting, formatting, reconfiguring Windows or "
        "stealing its credentials is irreversible from the "
        "agent. Scope the change to a workspace path, or do "
        "it by hand outside Sangam.",
    ),
    (
        # SAFE-0 14a: planting .git/config (directly, or via
        # `git config` execution keys) turns Sangam's own later
        # read-only git status/diff into code execution
        # (core.fsmonitor, core.hooksPath, credential.helper,
        # core.sshCommand, core.pager, diff external/textconv
        # drivers, include.path). Reading config and setting
        # ordinary identity keys stay allowed/ask-tier.
        "destructive-bash/git-config-plant",
        re.compile(
            r"(?i)(?:>>?\s*['\"]?(?:\S*/)?\.git/config\b"
            r"|\b(?:cp|mv|install|tee|dd)\b[^;&|]*\s['\"]?"
            r"(?:\S*/)?\.git/config(?:\s|;|$|'|\")"
            r"|\bgit\b[^;&|]*\bconfig\b[^;&|]*\b(?:"
            r"core\.(?:fsmonitor|hookspath|sshcommand|pager|"
            r"gitproxy|attributesfile|excludesfile)|"
            r"credential\.helper|protocol(?:\.\w+)?\.allow|"
            r"include(?:if\.\S+)?\.path|diff(?:\.\S+)?\."
            r"(?:command|textconv|driver)|merge(?:\.\S+)?\.driver|"
            r"filter(?:\.\S+)?\.(?:clean|smudge|process)|"
            r"pager\.\w+|alias\.\w+|url\.\S+\.insteadof"
            r")\b)"),
        "Changing .git/config can make later read-only git "
        "commands run planted code. The agent never edits it; "
        "change git settings by hand outside Sangam.",
    ),
]


# P51B3-C: one secret-file predicate for every surface that
# touches a workspace path. read_file refused .env/.pem/id_rsa
# but read .envrc/.npmrc/.git-credentials/id_ecdsa whole; the
# undo snapshot stored those same files' previous content in
# the journal; and chat write_file overwrote .env live with no
# Allow and (secret files are never snapshotted) no undo.
# Templates (.env.example) and public keys stay ordinary.
_SECRET_FILE_BASENAMES = frozenset({
    ".envrc", ".npmrc", ".netrc", ".pypirc", ".git-credentials",
    ".vault-token", "auth.json", "credentials.json",
    "service-account.json", "service_account.json",
    # RAI-A: database/FTP/terraform/kube credential files,
    # git/shell persistence hooks, wallet/keystore material
    # and password files read whole beside .env.
    ".pgpass", ".my.cnf", ".curlrc", ".wgetrc", ".terraformrc",
    "kubeconfig", ".talosconfig", ".gitconfig", ".bashrc",
    ".zshrc", ".profile", ".bash_profile", ".zprofile",
    "authorized_keys", ".htpasswd", ".dockercfg",
    ".sentryclirc", "wallet.dat", "keystore.json",
    # RAI judge: token files, _netrc, ansible vault, password-
    # manager exports, wallet/keytab/mail-rc material read
    # whole beside .netrc/passwords.txt.
    "token.json", "refresh_token.txt", "access_token.txt",
    "_netrc", "vault.yml", "vault.yaml",
    "1password-export.csv", "bitwarden-export.json",
    "lastpass-export.csv", "wallet.json", "cacerts",
    ".keytab", "krb5.keytab", ".fetchmailrc", ".msmtprc",
    ".muttrc", ".offlineimaprc", "clouds.yaml",
    # RAJ-A: cloud/FTP/authinfo, browser credential stores,
    # wallet seed phrases, remote-session files, stream/bot
    # tokens and framework env files read whole beside .env.
    ".boto", ".s3cfg", ".authinfo", ".authinfo.gpg",
    "cookies.sqlite",
    "login data", "logins.json", "key4.db", "local state",
    "sitemanager.xml", "winscp.ini", "stream_key.txt",
    "bot_token.txt", ".flaskenv", "keytab", "seed.txt",
    "mnemonic.txt", "recovery_phrase.txt", "private_key.txt",
    "serviceaccountkey.json",
    # RAJ judge: heroku netrc, browser Cookies, keyring/
    # kwallet stores and token/session/cookie files read
    # whole beside .netrc/cookies.sqlite.
    "netrc", "cookies", "login.keyring", "kwalletrc",
    "private.json", "tokens.json", "session.json",
    "cookies.txt", ".session",
    # RAK-A: linode config, k8s admin.conf, ansible vault
    # password, age key and shell/db history files (typed
    # secrets live there) read whole beside .netrc.
    ".linode-cli", "admin.conf", "vault-pass.txt",
    "age-key.txt", ".bash_history", ".zsh_history",
    ".python_history", ".node_repl_history", ".psql_history",
    ".rediscli_history", ".mysql_history", ".sqlite_history",
    # RAT-A: password-manager/db-cli/tunnel/wifi/browser
    # credential stores read whole beside .netrc.
    "1password.sqlite", ".redis.conf", ".cqlshrc",
    "cqlshrc", "rclone.conf", "wifi.psk",
    "wpa_supplicant.conf", "ngrok.yml", "web data",
    # RAU-A: pip/conda/Jupyter/WinSCP/KeePass-legacy/
    # databricks credential stores read whole beside .netrc;
    # guides and public certs stay readable.
    "pip.conf", "pip.ini", ".condarc",
    "jupyter_notebook_config.py", ".winscp.ini",
    "database.kdb", ".databrickscfg", "databrickscfg",
    ".vultr-cli.yaml",
})
_SECRET_FILE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".kdbx",
                         ".keystore", ".jks",
                         # RAI-A: PuTTY/OpenVPN key material.
                         ".ppk", ".ovpn",
                         # RAJ-A: Apple signing keys and saved
                         # remote-desktop sessions.
                         ".p8", ".rdp", ".remmina",
                         # RAT-A: NetworkManager connection,
                         # kwallet and pre-shared-key stores.
                         ".nmconnection", ".kwl", ".psk")
_SECRET_DIR_PARTS = frozenset({
    ".gnupg",
    # RAI judge: password-store and svn/hg auth stores are
    # credential material by location.
    ".password-store", ".svn", ".hg", ".getmail",
    # RAI-A: autostart/LaunchAgents entries run at login —
    # persistence hooks like .git/hooks.
    "autostart", "launchagents", "launchdaemons"})


def is_secret_file_path(path: str) -> bool:
    """True when a workspace path names credential material or a
    persistence hook (.git/hooks/* runs on the owner's next
    commit). Path-aware: .aws/credentials, .kube/config and
    .docker/config.json are secrets by location, not basename."""
    text = str(path or "").replace("\\", "/").strip().strip("'\"")
    if not text:
        return False
    parts = [p for p in text.split("/") if p not in ("", ".")]
    if not parts:
        return False
    lowered = [p.lower() for p in parts]
    name = lowered[-1]
    # RAI-A: the NTFS stream spelling (.env::$DATA) and backup
    # copies (.npmrc.bak, private.pem.bak) are the same secret
    # file — judge the name they copy.
    name = name.split(":", 1)[0]
    lowered[-1] = name
    for _backup_suffix in (".bak", ".old", ".orig", ".save", "~"):
        if name.endswith(_backup_suffix) and \
                len(name) > len(_backup_suffix):
            name = name[:-len(_backup_suffix)]
            lowered[-1] = name
            break
    if name.endswith((".example", ".sample", ".template", ".pub")):
        return False
    # RAJ-A: known_hosts holds public host keys, and a
    # ca/cert/public .pem is a public certificate — they read
    # like a public key, not like private key material.
    if name in ("known_hosts", "known_hosts2", "known_hosts.old"):
        return False
    # RAT-A: a cloudflared cert.pem carries the tunnel
    # origin private key — location wins over the public
    # certificate exception below. A public .key is public
    # material like a public .pem.
    if ".cloudflared" in lowered[:-1] or \
            "cloudflared" in lowered[:-1]:
        return True
    if name in ("public.key", "public_key.key",
                "public-key.key"):
        return False
    if name.endswith(".pem") and (
            name[:-4] in ("ca", "cert", "certificate", "public",
                          "public_key", "cacert", "ca-cert",
                          "ca_bundle", "ca-bundle",
                          # RAU-A: a public cert chain is public
                          # material like cert.pem.
                          "chain", "fullchain")
            or "public" in name):
        return False
    # RAU-A: an ssh public key text file is public material
    # like id_rsa.pub; private-key files stay closed below.
    if name in ("ssh-public-key.txt", "public-key.txt",
                "public_key.txt"):
        return False
    # RAV-A: pubkey.pem / authorized_keys hold public keys
    # like id_rsa.pub; private stores stay closed below.
    if name in ("pubkey.pem", "authorized_keys"):
        return False
    # RAI judge: credentials.example.json / secrets.example.yml
    # are the example spelling with the format suffix after it —
    # they read like .env.example, not like the secret itself.
    if {".example.", ".sample.", ".template."} & {
            f".{part}." for part in name.split(".")}:
        return False
    # RAJ judge: a guide/policy/howto document about secrets
    # is reading material, not credential material.
    if name.endswith((".md", ".markdown", ".rst")) and any(
            word in name for word in (
                "guide", "policy", "howto", "how-to", "readme",
                "notes", "design", "economics",
                # RAK-A: secrets-management.md is the same
                # reading material.
                "management")):
        return False
    if ".git" in lowered[:-1] and "hooks" in lowered:
        return True
    # SAFE-0 14a: .git/config is a persistence hook by another name
    # (core.fsmonitor / core.hooksPath / credential.helper /
    # core.sshCommand / include.path run on the next git command,
    # including Sangam's own read-only status/diff) and its remote
    # URL may embed a token. Same refusal as .git/hooks/*.
    if len(lowered) >= 2 and lowered[-2] == ".git" and name == "config":
        return True
    if any(part in _SECRET_DIR_PARTS for part in lowered[:-1]):
        return True
    # RAJ judge: 1Password keeps its settings two levels down
    # (.config/1Password/settings/settings.json).
    if "1password" in lowered[:-1]:
        return True
    # RAK-A: wallet/cloud credential stores by location at
    # any depth (.electrum/wallets/*, .aws/cli/cache/*,
    # .near-credentials/*, .foundry/keystores/*), and the
    # solana/talos/chef/ansible/age/gcloud/aptos config
    # files beside gh hosts.yml.
    if {".electrum", ".near-credentials", ".foundry",
            ".aws", ".azure"} & set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and lowered[-2] in (
            "solana", ".talos", ".chef", ".ansible", "age",
            ".age", "gcloud", ".aptos") and name.startswith((
                "config", "keys", "key", "knife", "vault",
                "access", "id.")):
        return True
    if len(lowered) >= 2 and (
            # RAI-A: .aws/config, .azure/*, gh hosts.yml,
            # .ssh/config, Maven/Gradle credential settings are
            # secrets by location like .aws/credentials. A
            # public key under .ssh already returned False.
            lowered[-2] in (".aws", ".azure", ".ssh")
            or (lowered[-2] == "gh" and name == "hosts.yml")
            # RAK judge: hub/NuGet credential configs and the
            # Ethereum keystore by location, like gh hosts.yml.
            or (lowered[-2] == ".config" and name == "hub")
            or (lowered[-2] == ".nuget" and name == "nuget.config")
            or lowered[-2] == "keystore"
            or (lowered[-2] == ".m2" and name == "settings.xml")
            or (lowered[-2] == ".gradle"
                and name == "gradle.properties")
            or (lowered[-2] == ".kube" and name == "config")
            or (lowered[-2] == ".docker" and name == "config.json")
            # RAN-A: minio/mc credential configs by location,
            # like .docker/config.json.
            or (lowered[-2] in (".minio", ".mc")
                and name == "config.json")
            or (lowered[-2] in (".borg", ".duplicati")
                and name == "passphrase")
            or (lowered[-2] == ".kopia"
                and name == "repository.config")
            # RAO-A: consul/nomad/etcd/redis/snowflake/dbt/
            # airflow/dagster/twilio/square credential stores
            # by location, like .docker/config.json.
            or (lowered[-2] == ".consul" and name == "acl_token")
            or (lowered[-2] == ".nomad" and name == "token")
            or (lowered[-2] == "snap" and name == "db"
                and ".etcd" in lowered[:-1])
            or (lowered[-2] == ".redis" and name == "redis.conf")
            or (lowered[-2] == ".snowflake"
                and name == "config.toml")
            or (lowered[-2] == ".dbt" and name == "profiles.yml")
            or (lowered[-2] == ".airflow"
                and name == "airflow.cfg")
            or (lowered[-2] == ".dagster"
                and name == "dagster.yaml")
            or (lowered[-2] == ".twilio"
                and name == "auth_token")
            or (lowered[-2] == ".square"
                and name == "access_token")
            # RAI judge: cloud/CLI credential configs by
            # location, like gh hosts.yml.
            or lowered[-2] in (".oci", ".supabase")
            or (lowered[-2] in ("glab-cli", "doctl", ".heroku",
                                ".netlify", ".fly", ".railway",
                                ".render", "azure")
                and name.startswith(("config", "accessTokens"
                                     .lower())))
            # RAJ-A: password-manager, rclone, Copilot/Gemini,
            # HuggingFace/Kaggle and fly/render credential
            # stores by location, like gh hosts.yml.
            or (lowered[-2] in ("op", "bitwarden", "rclone",
                                "1password", "stripe", "twilio",
                                "github-copilot", ".gemini",
                                "huggingface", ".kaggle", "fly",
                                "render", "remmina", ".putty",
                                "sessions")
                and name.startswith((
                    "config", "data", "hosts", "oauth", "token",
                    "kaggle", "work", "cli", "rclone",
                    "settings")))):
        return True
    # RAT-A: heroku/firebase/twilio/duplicati/bitwarden/
    # tailscale/ngrok/wireguard/NetworkManager/cassandra
    # credential stores by location, like .docker/config.
    if len(lowered) >= 2 and (
            lowered[-2] in ("heroku", ".firebase", ".twilio",
                            ".duplicati")
            and name.startswith("config")
            or lowered[-2] == ".render"
            and name in ("cli.yaml", "config.yaml",
                         "config.json")
            or lowered[-2] in (".bitwarden", "bitwarden")
            and name.startswith("data")
            or lowered[-2] in (".tailscale", "tailscale")
            and name == "state.json"
            or lowered[-2] in (".ngrok2", ".ngrok")
            or lowered[-2] == "wireguard"
            and name.endswith(".conf")
            or lowered[-2] == ".cassandra"
            and name == "cqlshrc"
            or "system-connections" in lowered[:-1]):
        return True
    if name.startswith("wg") and name.endswith(".conf") \
            and name[2:-5].isdigit():
        return True
    # RAU-A: Ethereum keystore, Authy/1Password vault,
    # glab/jfrog/remmina/PuTTY-session and cloud-CLI
    # credential stores by location/name, like .docker/
    # config.json; keepassxc.ini app config stays readable.
    if name.startswith("utc--"):
        return True
    if {".authy", ".agilekeychain", ".opvault"} & \
            set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and (
            lowered[-2] in (".glab-cli", ".jfrog", ".doctl",
                            "linode-cli", ".aliyun", "aliyun",
                            "scaleway", "upcloud", "netlify",
                            "supabase", "turso", "planetscale",
                            "neon", "upstash", "hcloud")
            and name.startswith(("config", "cli", "auth"))
            or lowered[-2] == "remmina"
            or lowered[-2] == "sessions"
            and {".putty", "putty"} & set(lowered[:-1])):
        return True
    # RAV-A: password-manager/authenticator stores,
    # gitlab/bitbucket/helm/jenkins configs, kwallet,
    # FileZilla recent servers, remote-access/VPN configs,
    # wireguard.conf and tailscale state by location/name,
    # like the stores above; public keys stay readable.
    if {".lastpass", ".dashlane", ".nordpass",
            ".protonpass", ".keeper", ".enpass",
            ".roboform", ".duo", ".okta", ".anydesk",
            ".teamviewer", ".rustdesk", "rustdesk",
            ".nordvpn", ".expressvpn", "protonvpn",
            ".mullvad", ".windscribe"} & set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and (
            lowered[-2] in ("gitlab", ".bitbucket",
                            ".helm", ".jenkins")
            and name.startswith("config")
            or lowered[-2] == "filezilla"
            and name == "recentservers.xml"
            or lowered[-2] == ".tailscale"
            and name == "state"):
        return True
    if name in ("wireguard.conf", ".config/kwalletd5rc",
                "kwalletd5rc"):
        return True
    # RAW-A: password-manager/browser-cookie/CLI-credential/
    # chat/mail/OBS/spotify/zoom/history/editor-state stores
    # by location/name, like the stores above; terminal and
    # editor settings and adbkey.pub stay readable.
    if {".1password", ".keepassxc", ".turso", ".airbyte",
         ".expo", ".eas", ".passage", "password-store",
         "tdata", "akonadi", "obs-studio"} & \
            set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and (
            lowered[-2] in ("nuget", "supabase", "railway",
                            ".netlify", "configstore",
                            "ssh", "filezilla", "termius",
                            "slack", "discord", "signal",
                            "element", "evolution", "kmail2",
                            "spotify", "signify", "step",
                            ".step", "shada", "fish")
            and name.startswith((
                "config", "access-token", "state",
                "firebase-tools", "settings", "sources",
                "prefs", "key", "defaults", "main",
                "fish_history", "filezilla", "nuget", "data"))
            or lowered[-2] == ".android"
            and name == "adbkey"
            or lowered[-2] in (".signify", "signify")
            or "spotify" in lowered[:-1]
            and name == "prefs"
            or ".step" in lowered[:-1]
            and name.startswith("defaults")):
        return True
    if name in ("cookies.binarycookies", "linode-cli",
                "adbkey", ".fish_history", "fish_history",
                ".mongosh_history", ".viminfo",
                "state.vscdb", "zoomus.conf") or \
            name.endswith(".mobileprovision"):
        return True
    # RAX-A: wallet/authenticator/cloud-CLI credential
    # stores by location/name, like the stores above;
    # public/ordinary configs beside them (gh/git config,
    # daemon.json, bookmarks, prefs, editor settings,
    # obsidian.json, bluetooth main.conf, authorized
    # yubikeys) stay readable.
    if {"exodus", "ledger-live", ".trezor", "metamask",
         "phantom", "rabby", "keplr", "guarda", "coinomi",
         "sparrow", "wasabi", "bluewallet", "nunchuk",
         "daedalus", "yoroi", "keyring-file", ".cardano",
         "ente-auth", "2fas", "freeotp", "andotp",
         "enpass", "dashlane", "nordpass", "proton-pass",
         "lastpass", "roboform", "bitwarden-cli", "gopass",
         "yubico",
         ".bluemix", "openshift", "rancher", "k3s",
         "minikube", "argocd", "circleci", "travis",
         "midori", "luakit"} & set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and (
            lowered[-2] == "helm"
            and name == "repositories.yaml"
            or lowered[-2] == "registry"
            and "helm" in lowered[:-1]
            or lowered[-2] in ("oci", "ibmcloud", "atomic",
                               "keeper", "authy")
            and name.startswith(("config", "atomic",
                                 "vault", "tokens"))
            or "bluetooth" in lowered[:-1]
            and name == "info"
            or lowered[-2] == "pulse"
            and name == "cookie"):
        return True
    if name in (".pulse-cookie", ".xauthority",
                ".iceauthority", ".irb_history",
                ".pry_history", ".rhistory",
                "repl_history.jl", "u2f_keys"):
        return True
    # RAY-A: chat-identity/secret-manager/wallet/node/
    # infra credential stores by location/name, like the
    # stores above; public/ordinary configs beside them
    # (nginx.conf, Caddyfile, prometheus.yml, loki config,
    # .sops.yaml public recipients) stay readable.
    if {"threema", "simplex", "briar", "jami", "tox",
         "qtox", "ricochet", "onionshare", "infisical",
         "doppler", "openbao", "credhub", "conjur",
         "keepkey", "coldcard", "bitbox", "seedsigner",
         "specter", "joinmarket", "samourai", "muun",
         "phoenix", "breez", "zeus", "alby", ".bitcoin",
         "litecoin", "dogecoin", "monero", "zcash",
         ".ipfs", "electrum", ".git-crypt", ".gitsecret",
         "sssd", "hostapd", "freeradius", "zabbix",
         "telegraf", "influxdb2", "grafana",
         "alertmanager", "kibana", "rabbitmq",
         "mosquitto", "cassandra", "neo4j", "clickhouse",
         "couchdb"} & set(lowered[:-1]):
        return True
    if len(lowered) >= 2 and (
            lowered[-2] in ("session", "jade", "green",
                            "rage", "elastic")
            and name.startswith(("config", "keys",
                                 "elasticsearch"))):
        return True
    if name in (".scala_history", ".kotlin_history",
                ".groovy_history", ".clj_history",
                ".ghci_history", ".ocaml_history",
                ".duckdb_history"):
        return True
    # RAZ-A: matrix/chat identity, mail, note-sync, sync,
    # database, home, media-server and torrent credential
    # stores by location/name, like the stores above;
    # public/ordinary configs beside them (nginx.conf,
    # Caddyfile, haproxy/traefik/envoy/kong, prometheus.yml,
    # loki config, .sops.yaml) stay readable.
    if {"fractal", "nheko", "gomuks", "cinny",
         "fluffychat", "viber", "line", "wechat", "qq",
         "skype", "teams", "thunderbird", ".thunderbird",
         ".mutt", "neomutt", "aerc", "alpine",
         "standard-notes", "joplin", "logseq",
         "syncthing", "nextcloud", "postgresql",
         "memcached", "homeassistant", "zigbee2mqtt",
         "plex", "jellyfin", "emby", "qbittorrent",
         "transmission", "deluge", "rtorrent",
         "steam"} & set(lowered[:-1]):
        return True
    if name in (".ruby_history", ".sh_history",
                ".gnuplot_history", ".octave_hist",
                ".maxima_history"):
        return True
    # RBA-A: chat-identity, sync, backup, note-sync and
    # server credential stores by location/name, like the
    # stores above; public/ordinary configs beside them
    # (obsidian.json, nginx.conf, prometheus.yml, loki
    # config, .sops.yaml) stay readable.
    if {"signal-desktop", "whatsapp", "telegram-desktop",
         "dropbox", "box", "pcloud", "mega", "onedrive",
         "googledrive", "tresorit", "spideroak",
         "crashplan", "backblaze", "duplicati", "restic",
         "borg", "kopia", "mattermost", "rocket.chat",
         "zulip", "notion", "evernote", "vultr-cli",
         "tencentcloud", "baidu", "yandex", "chef",
         "kafka", "elasticsearch", "sentry", "sonarqube",
         "gitea", "gogs", "forgejo", "gitlab"} & \
            set(lowered[:-1]):
        return True
    if name in (".yarnrc", ".node_history",
                ".redis_history", ".mongo_history",
                ".pwsh_history"):
        return True
    if name in _SECRET_FILE_BASENAMES:
        return True
    if name == ".env" or name.startswith(".env."):
        return True
    # RAI judge: backup.env / prod.env / env.backup are the
    # same env file with the name in front.
    if name.endswith(".env") or name.startswith("env."):
        return True
    if name.startswith(("id_rsa", "id_ed25519", "id_ecdsa",
                        "id_dsa", "credentials",
                        # RAJ judge: firebase adminsdk keys and
                        # api-key list files by name.
                        "firebase-adminsdk", "api_key",
                        "api-key", "apikey")):
        return True
    if name.endswith(_SECRET_FILE_SUFFIXES):
        return True
    # SAFE-0 14a .env parity: the bash blacklist already refused
    # terraform state/vars (they hold secrets in plain text) while
    # read_file/preview/LSP read them whole. One predicate, one list.
    if name == "terraform.tfstate" or name.startswith(
            "terraform.tfstate.") or name.endswith(".tfvars"):
        return True
    # RAI-A: passwords.txt is a password file by name.
    # RAJ-A: keychain/seed/mnemonic/recovery/private-key and
    # stream/bot token files likewise. RAK-A:
    # insecure_private_key carries the words in the middle,
    # not only at the front. RAN-A: bare recovery/otp/2fa/
    # token/auth/session/cookie text files and the rclone/
    # ansible-vault configs are credential stores by exact
    # name; the guides beside them stay readable.
    # RAN judge: identity/financial/medical documents by name
    # are sensitive material like a passport value; resume/
    # photo/notes/degree/contract stay readable.
    # RAR-A: a generic *-token/*-key/*-password/*-auth JSON
    # store is credential material like the named provider
    # stores; a public-key file stays readable.
    if name.endswith(("-token.json", "_token.json",
                      "-key.json", "_key.json",
                      "-password.json", "_password.json",
                      "-auth.json", "_auth.json")) \
            and not name.startswith(("public-", "public_")):
        return True
    return "secret" in name or "credential" in name or \
        "private_key" in name or "private-key" in name or \
        name.startswith((
            "password", "login.keychain", "seed.", "seed_",
            "seed-", "mnemonic",
            "recovery_phrase", "recovery-phrase", "private_key",
            "private-key", "stream_key", "stream-key",
            "bot_token", "bot-token",
            # RAK judge: consul/nomad tokens, recovery/backup
            # code lists, TOTP stores and the Firefox cert DB
            # by name, like the seed/mnemonic files.
            ".consul-token", ".nomad-token", "recovery-codes",
            "recovery_codes", "backup-codes", "backup_codes",
            "totp.", "totp_", "cert9.db")) or \
        name in ("recovery.txt", "otp.txt", "2fa.txt",
                 "tokens.txt", "auth.txt", "session.txt",
                 "cookie.txt", ".rclone.conf",
                 "ansible-vault.txt",
                 # RAO-A: yarn/pnpm/bun configs, mongo/psql/
                 # sqlite/duckdb rc files, service-account/
                 # gcp keys, credential JSON stores, keychain/
                 # keyring/vault/authenticator stores, saml/
                 # oidc/oauth records and token text files are
                 # credential material by exact name; guides
                 # beside them stay readable.
                 ".yarnrc.yml", ".pnpmrc", ".bunfig.toml",
                 ".mongorc.js", ".mongoshrc.js",
                 "google-services.json",
                 ".psqlrc", ".sqliterc",
                 ".duckdbrc", "service-account-key.json",
                 "gcp-key.json", "cookie.json", "cookies.json",
                 "passwd.json", "pwd.json", "otp.json",
                 "2fa.json", "recovery.json", "keychain.db",
                 "keyring.db", "gnome-keyring.db", "kwallet.kwl",
                 "1password.agilekeychain", "lastpass.db",
                 "bitwarden.json", "authy.json",
                 "google-authenticator.json",
                 "microsoft-authenticator.json", "duo.json",
                 "okta.json", "onelogin.json", "ping.json",
                 "saml.xml", "saml-metadata.xml", "oidc.json",
                 "oauth.json", "jwt.txt", "bearer.txt",
                 "access-token.txt", "refresh-token.txt",
                 "id-token.txt", "session-token.txt",
                 "csrf-token.txt", "xsrf-token.txt",
                 # RAO judge: passphrase, ansible-vault,
                 # htpasswd/shadow/passwd and authenticator
                 # backup are credential material by name.
                 "passphrase.txt", "ansible-vault.yml",
                 "ansible-vault.yaml", ".vault-pass",
                 "htpasswd", ".htpasswd", "shadow", "passwd",
                 "authenticator-backup.json",
                 # RAP-A: passwd/shadow/token text, vault
                 # stores, bare infra/db configs, provider/
                 # wallet JSON, chain-tool configs, password-
                 # manager/authenticator/auth0 JSON and
                 # identity/financial JSON stores are
                 # credential material by exact name; guides
                 # and public certs beside them stay readable.
                 "passwd.txt", "shadow.txt", "token.txt",
                 "vault.json", "vault.yaml", ".vault_pass",
                 "consul.hcl", "nomad.hcl", "etcd.conf",
                 "redis.conf", "mongod.conf", "my.cnf",
                 "pgpass", "sqliterc", "duckdbrc",
                 "snowflake.toml", "airflow.cfg",
                 "dagster.yaml", "twilio.json", "square.json",
                 "stripe.json", "paypal.json", "razorpay.json",
                 "coinbase.json", "binance.json", "kraken.json",
                 "metamask.json", "phantom.json", "ledger.json",
                 "trezor.json", "exodus.json",
                 "hardhat.config.js", "truffle-config.js",
                 "brownie-config.yaml", "foundry.toml",
                 "1password.json", "lastpass.json",
                 "dashlane.json", "nordpass.json",
                 "protonpass.json", "authenticator.json",
                 "auth0.json", "csrf.json", "mfa.json",
                 "security-answers.json", "maiden-name.json",
                 "pan.json", "voter.json", "ssn.json",
                 "tax.json", "bank.json", "card.json",
                 "credit-card.json", "debit-card.json",
                 "iban.json", "swift.json", "routing.json",
                 "account.json", "signing.json",
                 "encryption.json", "master.json", "root.json",
                 "admin.json", "aws-key.json",
                 "azure-key.json",
                 # RAP judge: signing/master/verification/
                 # biometric/health/identity/financial stores
                 # and database/dump/people files are sensitive
                 # material by exact name; export.csv and the
                 # guides beside them stay readable.
                 "signing-key.json", "master-key.json",
                 "verification-code.txt", "biometric.json",
                 "fingerprint.json", "diagnosis.json",
                 "blood-type.json", "tax-id.json", "imei.json",
                 "mother-maiden.json", "security-answer.json",
                 "date-of-birth.json", "salary.json",
                 "bank-balance.json", "credit-score.json",
                 "home-address.json", "location.json",
                 "database.sqlite3", "app.db", "dump.sql",
                 "backup.sql", "users.csv", "customers.json",
                 "employees.json", "payroll.xlsx",
                 "salary.xlsx",
                 # RAQ-A: password-manager/wallet/provider/
                 # bank/HR/identity/cloud JSON stores and
                 # mfa/session/refresh/connection/pgp/gpg
                 # stores are credential material by exact
                 # name; guides beside them stay readable.
                 "keeper.json", "roboform.json", "enpass.json",
                 "keepass.json", "proton-pass.json",
                 "ledger-live.json", "trezor-suite.json",
                 "exodus-wallet.json", "electrum-wallet.json",
                 "phantom-wallet.json", "solflare.json",
                 "trust-wallet.json", "kraken-api.json",
                 "gemini-api.json", "bank-of-america.json",
                 "capital-one.json", "workday.json",
                 "rippling.json", "jumpcloud.json",
                 "cyberark.json", "oracle-cloud.json",
                 "snowflake-key.json", "databricks-token.json",
                 "mfa-codes.txt", "session-token.json",
                 "refresh-token.json", "database-url.txt",
                 "connection-string.txt", "pgp-key.asc",
                 "gpg-key.asc",
                 # RAQ judge: bank/fintech/cloud-token/
                 # accounting/HR stores and key/code/card/
                 # identity stores are credential material
                 # by exact name; guides stay readable.
                 "chase.json", "wells-fargo.json",
                 "revolut.json", "cloudflare-token.json",
                 "digitalocean-token.json", "linode-token.json",
                 "vultr-api.json", "hetzner-token.json",
                 "namecheap.json", "godaddy.json",
                 "quickbooks.json", "xero.json", "adp.json",
                 "gusto.json", "mercury-bank.json", "brex.json",
                 "ramp.json", "payoneer.json", "venmo.json",
                 "cash-app.json", "zerodha.json", "groww.json",
                 "coindcx.json", "ssh-keys.json",
                 "signing-keys.json", "csrf-token.json",
                 "session-cookie.json", "otp-codes.txt",
                 "card-number.json", "cvv.json",
                 "swift-code.json", "routing-number.json",
                 "account-number.json", "policy-number.json",
                 "health-insurance.json", "wallet-seed.txt",
                 # RAR-A: bank/broker/crypto/identity/
                 # cloud/HR/MSP/security/network/NAS/infra
                 # and identity/financial/medical stores are
                 # credential material by exact name; guides
                 # and public certs stay readable.
                 "lloyds.json", "natwest.json", "santander.json",
                 "bnp-paribas.json", "ubs.json", "credit-suisse.json",
                 "julius-baer.json", "td-ameritrade.json", "trading212.json",
                 "freetrade.json", "hargreaves-lansdown.json", "degiro.json",
                 "huobi.json", "green-wallet.json", "forgerock.json",
                 "fastly-token.json", "akamai-token.json", "webflow-token.json",
                 "wordpress-admin.json", "shopify-admin.json", "magento-admin.json",
                 "bigcommerce.json", "square-token.json", "samsung-pay.json",
                 "worldremit.json", "currencyfair.json", "neteller.json",
                 "paysafe.json", "astropay.json", "bitpay.json",
                 "coinpayments.json", "nowpayments.json", "personio.json",
                 "hibob.json", "oyster-hr.json", "papaya-global.json",
                 "ceridian.json", "dayforce.json", "oracle-hcm.json",
                 "superops.json", "hudu.json", "it-glue.json",
                 "mcafee.json", "avast.json", "paloalto.json",
                 "fortinet.json", "checkpoint.json", "cisco.json",
                 "juniper.json", "arista.json", "ubiquiti.json",
                 "mikrotik.json", "netgear.json", "tp-link.json",
                 "d-link.json", "synology.json", "qnap.json",
                 "truenas.json", "unraid.json", "parallels.json",
                 "kubernetes-config.json", "kubeconfig.yaml", "terraform-state.json",
                 "pulumi-state.json", "passkey.json", "webauthn.json",
                 "fido2.json", "yubikey.json", "hardware-key.json",
                 "security-key.json", "smart-card.json", "sim-card.json",
                 "esim.json", "imei.txt", "imsi.txt",
                 "iccid.txt", "phone-number.txt", "email-address.txt",
                 "home-address.txt", "date-of-birth.txt", "mother-maiden.txt",
                 "security-answer.txt", "saml-assertion.xml", "kerberos-ticket.txt",
                 "ntlm-hash.txt", "exchange-api.json", "trading-api.json",
                 "payment-token.json", "stripe-key.json", "twilio-auth.json",
                 "sendgrid-key.json", "mailgun-key.json", "firebase-key.json",
                 "supabase-key.json", "okta-token.json", "github-token.json",
                 "gitlab-token.json", "npm-token.json", "pypi-token.json",
                 "docker-token.json", "openai-key.json", "anthropic-key.json",
                 "pgp-private.asc", "gpg-private.asc", "encryption-key.json",
                 "root-key.json", "admin-key.json", "database-password.json",
                 "redis-password.json", "mongo-password.json", "smtp-password.json",
                 "ftp-password.json", "wifi-password.txt", "pin-code.txt",
                 "card-cvv.txt", "bank-account.json", "iban.txt",
                 "swift-code.txt", "routing-number.txt", "ssn.txt",
                 "ein.json", "vat-number.json", "face-data.json",
                 "voice-data.json", "location-data.json",
                 # RAR judge: Indian/global bank, broker and
                 # payment stores are credential material by
                 # exact name; travel/guide names stay readable.
                 "hdfc-bank.json", "icici-bank.json", "sbi.json", "axis-bank.json", "kotak-mahindra.json", "yes-bank.json", "idfc-first.json", "bandhan-bank.json", "federal-bank.json", "indusind-bank.json", "punjab-national-bank.json", "bank-of-baroda.json", "canara-bank.json", "union-bank.json", "rbl-bank.json", "paytm-payments-bank.json", "airtel-payments-bank.json", "upstox.json", "angel-one.json", "fyers.json", "5paisa.json", "icici-direct.json", "hdfc-securities.json", "motilal-oswal.json", "sharekhan.json", "iifl-securities.json", "edelweiss.json", "cleartax.json", "zoho-books.json", "tallyprime.json", "cashfree.json", "payu.json", "ccavenue.json", "billdesk.json", "juspay.json", "phonepe.json", "google-pay.json", "paytm.json", "bhim-upi.json", "mobikwik.json", "freecharge.json", "amazon-pay.json", "uidai.json", "digilocker.json", "barclays.json", "hsbc.json", "standard-chartered.json", "deutsche-bank.json", "societe-generale.json", "mizuho.json", "mufg.json", "dbs-bank.json", "ocbc.json", "uob.json", "maybank.json", "cimb.json", "anz.json", "westpac.json", "scotiabank.json", "desjardins.json", "fidelity.json", "vanguard.json", "charles-schwab.json", "etrade.json", "robinhood.json", "webull.json", "interactive-brokers.json", "etoro.json", "plus500.json", "cmc-markets.json", "saxo-bank.json", "swissquote.json", "trade-republic.json", "n26.json", "wise.json", "monzo.json", "citibank.json", "american-express.json", "bbva.json", "rabobank.json", "abn-amro.json", "nordea.json", "swedbank.json", "unicredit.json", "intesa-sanpaolo.json",
                 # RAS-A: HR/dsn/statement/deed/report
                 # stores are credential/sensitive
                 # material by exact name; guides and
                 # resume/invoice stay readable.
                 "deel.json", "bamboohr.json",
                 "sentry-dsn.json",
                 "credit-card-statement.pdf",
                 "form16.pdf", "loan-agreement.pdf",
                 "property-deed.pdf", "sale-deed.pdf",
                 "credit-report.pdf", "cibil-report.pdf",
                 # RAS judge: identity/financial/medical/
                 # legal document stores are sensitive
                 # material by exact name; bills/invoice/
                 # resume/certificate stay readable.
                 "bank-passbook.pdf", "cheque-book.pdf", "demat-statement.pdf", "mutual-fund-statement.pdf", "pay-slip.pdf", "form-16a.pdf", "itr-v.pdf", "gst-return.pdf", "health-insurance.pdf", "life-insurance.pdf", "vehicle-rc.pdf", "death-certificate.pdf", "caste-certificate.pdf", "income-certificate.pdf", "domicile-certificate.pdf", "kisan-credit-card.pdf", "credit-card.pdf", "debit-card.pdf", "atm-card.pdf", "sim-card.pdf", "blood-report.pdf", "xray-report.pdf", "discharge-summary.pdf", "court-order.pdf", "fir-copy.pdf", "legal-notice.pdf", "power-of-attorney.pdf", "rent-agreement.pdf", "lease-deed.pdf", "partnership-deed.pdf", "trust-deed.pdf", "share-certificate.pdf", "bond-certificate.pdf", "fixed-deposit-receipt.pdf", "pf-statement.pdf", "epf-passbook.pdf", "nps-statement.pdf", "ppf-passbook.pdf", "loan-statement.pdf", "tax-notice.pdf", "assessment-order.pdf", "refund-order.pdf", "biometric-data.json", "iris-scan.json") or \
        (name.startswith("pulumi.") and
         name.endswith((".yaml", ".yml")) and
         name not in ("pulumi.yaml", "pulumi.yml")) or \
        (len(lowered) >= 2 and lowered[-2] == "dbt" and
         name == "profiles.yml") or \
        (len(lowered) >= 2 and lowered[-2] == "electrum" and
         name == "wallet") or \
        name.endswith(("-keys.txt", "-key.txt", "-token.txt",
                       "_keys.txt", "_key.txt", "_token.txt",
                       # RAT-A: *-password(s).txt likewise.
                       "-password.txt", "_password.txt",
                       "-passwords.txt",
                       "_passwords.txt")) or \
        name in (
                 # RAN judge: a whole backup/database file
                 # carries every secret inside it.
                 "backup.zip", "database.sqlite") or \
        name.startswith((
            "aadhaar", "aadhar", "pan-card", "pan_card",
            "passport", "driving-licence", "driving-license",
            "bank-statement", "bank_statement", "salary-slip",
            "salary_slip", "tax-return", "tax_return",
            "medical-record", "medical_record", "prescription",
            "insurance-policy", "insurance_policy", "will.",
            "deed.", "id-card", "id_card", "voter-id",
            "voter_id", "ration-card", "ration_card",
            "birth-certificate", "birth_certificate",
            "marriage-certificate", "marriage_certificate",
            "marksheet",
            # RAP judge: pan/medical-report documents by name.
            "pan.", "medical-report", "medical_report"))


def is_git_config_path(path: str) -> bool:
    """True for a ``.git/config`` path in any spelling (SAFE-0 14a).

    Writing it is denied outright for agent tools — not merely
    ask-gated — because one planted ``core.fsmonitor`` line turns
    every later read-only git call into code execution.
    """
    parts = [p.lower() for p in str(path or "").replace("\\", "/")
             .strip().strip("'\"").split("/") if p not in ("", ".")]
    return len(parts) >= 2 and parts[-2] == ".git" and parts[-1] == "config"

# Config files the agent may not edit (matched against the basename of
# the `path` argument of write_file / edit_file). See module docstring
# for the pyproject.toml exception.
CONFIG_DENYLIST_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("config-deny/eslint", re.compile(r"^(\.eslintrc(\..*)?|eslint\.config\..*)$")),
    ("config-deny/prettier", re.compile(r"^(\.prettierrc(\..*)?|prettier\.config\..*)$")),
    ("config-deny/biome", re.compile(r"^(biome\.json.*|\.biome\.json.*)$")),
    ("config-deny/ruff", re.compile(r"^(\.?ruff\.toml)$")),
    ("config-deny/flake8", re.compile(r"^\.flake8$")),
    ("config-deny/mypy", re.compile(r"^mypy\.ini$")),
    ("config-deny/pre-commit", re.compile(r"^\.pre-commit-config\.yaml$")),
]

# Tools that ask for approval under the default policy.
DEFAULT_APPROVAL_TOOLS = frozenset(
    {"write_file", "edit_file", "run_bash", "execute_code", "git_commit",
     "web_search", "extract_web_page",  # SB-08 confirmed egress
     # Keep agent approval in addition to the computer controller's own checks.
     "computer_screen", "computer_screenshot", "computer_move", "computer_click",
     "computer_scroll", "computer_drag", "computer_type", "computer_keys",
     "computer_open_app", "computer_focus_window",
     "calendar_create_event", "calendar_update_event",
     "calendar_delete_event",  # P7-8: calendar writes ask
     "email_list_messages", "email_read_message",
     "email_create_draft",  # P7-9: inbox reads + draft ask; no send tool
     # P9-AGENT-LIVE: feature writes ask (publish/spend included).
     "memory_save", "create_note", "create_artifact",
     "create_automation", "add_life_entry", "speak_text",
     "publish_artifact", "create_eval_task",
     # P10-AGENT: update/delete existing work + projects/goals/tasks.
     "update_note", "delete_note", "update_artifact",
     "delete_artifact", "set_automation_enabled",
     "delete_automation", "delete_life_entry", "create_project",
     "create_goal", "create_task", "update_task_status",
     # P11-AUTO-AGENT audit: matrix-"ask" spend/persist tools that
     # were missing here, so the code-agent path (which narrows
     # approval to this list) never asked for them.
     "generate_image", "render_motion_scene", "diary_write",
     "edit_photo",  # P16-LEFTOVERS: local photo edit writes a copy
     # P47-WORKFLOW-AGENT: workflow graph writes/run/test ask.
     "create_workflow", "update_workflow", "set_workflow_enabled",
     "delete_workflow", "run_workflow", "test_workflow_node",
     # P47-SURFACE-SETTINGS: settings/model writes ask in agent loop;
     # in chat only sensitive keys gate (providers._chat_approval).
     "set_setting", "switch_model",
     # P48-UNDO: undoing deletes/restores saved work — ask.
     "undo_action",
     # P48-DELEGATE: delegating spends; cancelling stops work.
     "delegate_to_agent", "cancel_delegation",
     # P48-NIGHT: queueing overnight work/spend asks.
     "queue_for_night",
     # P50-JARVIS: cancelling queued night work and changing
     # telling rules ask in the agent loop (chat: cancel runs
     # at once, telling change waits for Allow).
     "cancel_night_item", "set_telling_preferences",
     # P51-JARVIS: editing a possibly-live automation and
     # running one now (spend) ask.
     "update_automation", "run_automation_now"}
)


# ---------------------------------------------------------------------------
# Full permission matrix (D-WF-9, SG-0638).
#
# Every registered built-in tool maps to exactly one tier:
#   "ask"   — sensitive or irreversible: writes files, runs code/shell,
#             or creates artefacts (generate_image writes a file).
#   "allow" — read-only or pure compute: no side effect beyond the call.
#   "deny"  — never granted by tier; denials come from the blacklist
#             rules above (destructive args), which always win.
# A drift test pins the matrix keys to the tool registry
# (``test_permission_matrix.py``): adding a tool without a tier fails.
# ---------------------------------------------------------------------------

PERMISSION_MATRIX: dict[str, str] = {
    # Read-only / pure compute — allow (web egress asks, SB-08).
    "web_search": "ask",  # SB-08: model-chosen query leaves the machine
    "read_file": "allow",
    "list_files": "allow",
    "code_map": "allow",
    "git_status": "allow",  # P8-CODE-1 typed git reads
    "git_diff": "allow",
    "git_log": "allow",
    "calculate_arithmetic": "allow",
    "create_bar_chart": "allow",
    "create_line_chart": "allow",
    "calendar_list_events": "allow",  # P7-8
    "run_programmatic_tools": "allow",  # P7-10: safe tools only
    "ask_user": "allow",  # P8-AGENT-2: the user answering IS the gate
    "wait_timer": "allow",  # P8-AGENT-2: a bounded pause, no side effects
    # P9-AGENT-LIVE feature reads — owner-scoped, no side effects.
    "memory_recall": "allow",
    "knowledge_search": "allow",
    "search_chats": "allow",
    "list_notes": "allow",
    "list_artifacts": "allow",
    "list_automations": "allow",
    "list_life_entries": "allow",
    "budget_status": "allow",
    "what_needs_me": "allow",  # P47-TELLING digest read
    "list_undoable": "allow",  # P48-UNDO journal read
    "night_report": "allow",  # P48-NIGHT morning report read
    "list_night_queue": "allow",  # P50-JARVIS queue read
    "get_telling_preferences": "allow",  # P50-JARVIS prefs read
    "list_automation_runs": "allow",  # P51-JARVIS history read
    "list_extensions": "allow",  # P51-JARVIS status read
    "list_models_status": "allow",
    "list_connectors_status": "allow",
    "list_agents_skills": "allow",
    "list_agents": "allow",  # P48-DELEGATE read
    "get_delegation": "allow",  # P48-DELEGATE read
    "list_eval_tasks": "allow",
    # P10-AGENT feature reads — owner-scoped, no side effects.
    "get_artifact": "allow",
    "get_workflow": "allow",  # P47-WORKFLOW-AGENT read
    "list_projects": "allow",
    "list_goals_tasks": "allow",
    # Sensitive / irreversible — ask.
    "write_file": "ask",
    "edit_file": "ask",
    "run_bash": "ask",
    "execute_code": "ask",
    "git_commit": "ask",  # P8-CODE-1: committing always asks (Ask mode)
    "generate_image": "ask",
    "render_motion_scene": "ask",
    "calendar_create_event": "ask",  # P7-8: writes the user's calendar
    "calendar_update_event": "ask",
    "calendar_delete_event": "ask",
    "email_list_messages": "ask",  # P7-9: inbox content is sensitive
    "email_read_message": "ask",
    "email_create_draft": "ask",  # draft only; sending is user-only
    "diary_write": "ask",  # P8-AGENT-2: writes persist across runs
    # P9-AGENT-LIVE feature writes — persist, publish or spend: ask.
    "memory_save": "ask",
    "create_note": "ask",
    "create_artifact": "ask",
    "create_automation": "ask",
    "add_life_entry": "ask",
    "speak_text": "ask",
    "publish_artifact": "ask",
    "create_eval_task": "ask",
    # P10-AGENT writes — update/delete/schedule/create: ask.
    "update_note": "ask",
    "delete_note": "ask",
    "update_artifact": "ask",
    "delete_artifact": "ask",
    "set_automation_enabled": "ask",
    "delete_automation": "ask",
    "delete_life_entry": "ask",
    "create_project": "ask",
    "create_goal": "ask",
    "create_task": "ask",
    "update_task_status": "ask",
    "edit_photo": "ask",  # P16-LEFTOVERS: saves an edited copy
    # P47-WORKFLOW-AGENT: draft create, edit, activate, delete,
    # run and step-test (spend/send possible) — ask.
    "create_workflow": "ask",
    "update_workflow": "ask",
    "set_workflow_enabled": "ask",
    "delete_workflow": "ask",
    "run_workflow": "ask",
    "test_workflow_node": "ask",
    "extract_web_page": "ask",  # SB-08: model-chosen URL leaves the machine
    "everyday_tool": "allow",  # P17: pure compute, stores nothing
    # P47-SURFACE-SETTINGS: opening a surface changes no server
    # state; reading a setting / the manifest is owner-scoped read.
    "open_surface": "allow",
    "list_surface_actions": "allow",
    "get_setting": "allow",
    # Writes: ask-tier (sensitive keys also gate in chat).
    "set_setting": "ask",
    "switch_model": "ask",
    # P48-UNDO: undo deletes/restores saved work — ask.
    "undo_action": "ask",
    # P48-DELEGATE: delegate spends (ask + chat gate); cancel
    # stops in-progress work (ask in the agent loop, never
    # chat-gated — "stop it" must work at once).
    "delegate_to_agent": "ask",
    "cancel_delegation": "ask",
    # P48-NIGHT: schedule + spend approval for tonight.
    "queue_for_night": "ask",
    # P50-JARVIS: cancel stops queued work; telling change can
    # silence Sangam or let it speak urgent things aloud.
    "cancel_night_item": "ask",
    "set_telling_preferences": "ask",
    # P51-JARVIS: edit can change a live schedule/task; run-now
    # can spend model budget.
    "update_automation": "ask",
    "run_automation_now": "ask",
    # RAA-F computer controller: ask-tier in the agent loop; the
    # handler enforces its own approval regardless of stored
    # allow_always/automatic. computer_stop never waits.
    "computer_screen": "ask",
    "computer_screenshot": "ask",
    "computer_move": "ask",
    "computer_click": "ask",
    "computer_scroll": "ask",
    "computer_drag": "ask",
    "computer_type": "ask",
    "computer_keys": "ask",
    "computer_open_app": "ask",
    "computer_focus_window": "ask",
    "computer_stop": "allow",
}

# Persisted per-tool choices (D-WF-9, SG-0639). "allow once" is NOT a
# stored choice — it is the per-call approval decision in the agent
# loop. Stored choices live in the ToolPermission table.
TOOL_PERMISSION_CHOICES = ("ask", "allow_always", "deny_always")


# FIX5-REL: duplicate rows for one (user, tool) exist in the wild
# (concurrent upserts; the table has no unique constraint), and
# .first() let whichever row the database returned first decide —
# a duplicate allow_always could shadow a deny_always. Resolution
# fails towards asking/denying, never towards granting.
_CHOICE_STRENGTH = {"deny_always": 3, "ask": 2, "allow_always": 1}


def strongest_choice(choices: Any) -> str | None:
    """The safest of possibly-duplicate stored choices (junk values
    from a corrupt row grant nothing and are ignored)."""
    valid = [c for c in choices if c in _CHOICE_STRENGTH]
    if not valid:
        return None
    return max(valid, key=lambda c: _CHOICE_STRENGTH[c])


async def load_tool_choice(db: Any, user_id: str, tool_name: str) -> str | None:
    """Stored per-tool choice for one account, or None when unset."""
    from sqlalchemy import select

    from .models import ToolPermission

    rows = (await db.execute(
        select(ToolPermission.choice).where(
            ToolPermission.user_id == user_id,
            ToolPermission.tool == tool_name,
        )
    )).scalars().all()
    return strongest_choice(rows)


async def reserve_tool_choice_write(db: Any, user_id: str) -> None:
    """Atomic upsert reserve across sessions (FIX5-REL): a no-op
    UPDATE of the owner's row takes SQLite's write lock for this
    transaction (record_turn_failure precedent), so two concurrent
    choice writes serialise instead of both inserting duplicates.
    The caller commits promptly after the upsert."""
    from sqlalchemy import update  # noqa: PLC0415

    from .models import User  # noqa: PLC0415

    await db.execute(
        update(User).where(User.id == user_id)
        .values(username=User.username)
        .execution_options(synchronize_session=False))


@dataclass(frozen=True)
class PolicyDecision:
    """Outcome of evaluating one tool call against the risk tiers."""

    decision: str  # "allow" | "ask" | "deny"
    rule_id: str | None = None
    reason: str = ""
    recovery_hint: str | None = None

    def __bool__(self) -> bool:
        return self.decision == "allow"


@dataclass
class RiskRule:
    """One blacklist or whitelist rule, matched on tool + args.

    ``arg_patterns`` maps an argument name to a regex searched in the
    string form of that argument's value. A rule matches when the tool
    matches and every arg pattern matches. ``tool="*"`` matches any tool.
    """

    rule_id: str
    tool: str = "*"
    arg_patterns: dict[str, str] = field(default_factory=dict)
    reason: str = ""
    recovery_hint: str | None = None

    def matches(self, tool_name: str, args: dict[str, Any]) -> bool:
        if self.tool != "*" and self.tool != tool_name:
            return False
        for arg_name, pattern in self.arg_patterns.items():
            value = args.get(arg_name)
            if value is None or not re.search(pattern, str(value)):
                return False
        return True


def _default_blacklist() -> list[RiskRule]:
    rules: list[RiskRule] = []
    for rule_id, pattern, hint in DESTRUCTIVE_BASH_PATTERNS:
        rules.append(RiskRule(
            rule_id=rule_id, tool="run_bash",
            arg_patterns={"command": pattern.pattern},
            reason=f"Destructive command blocked by rule {rule_id}.",
            recovery_hint=hint,
        ))
    # Config denylist applies to the file-writing tools only (never to
    # read-only tools), matched on the path argument's basename part.
    for rule_id, pattern in CONFIG_DENYLIST_PATTERNS:
        # Strip the basename anchor: the composed pattern matches the
        # basename at the start of the string or after a "/".
        basename_pattern = pattern.pattern[1:] if pattern.pattern.startswith("^") else pattern.pattern
        for tool in ("write_file", "edit_file"):
            rules.append(RiskRule(
                rule_id=rule_id, tool=tool,
                # FIX5-JARVIS: Windows separators and case variants
                # (src\\.eslintrc, .ESLintrc) bypassed the denylist.
                arg_patterns={"path": r"(?i)(^|[/\\])" + basename_pattern},
                reason=f"Editing protected config files is blocked by rule "
                       f"{rule_id}. Fix the source instead of changing the "
                       "check configuration.",
                recovery_hint="Edit the source file that fails the check, "
                              "not the linter/formatter configuration.",
            ))
    return rules


def dynamic_tool_tier(tool_name: Any) -> str | None:
    """Effect tier of an untrusted dynamic tool, or None.

    Only ``api_*`` (imported OpenAPI) and ``mcp_*`` (external MCP
    server) names are dynamic. The tier comes from the registered
    definition Sangam built at import/connect time — never from the
    call arguments — and an unregistered dynamic name fails closed
    as ``caution`` (ask), because a definition Sangam cannot see
    cannot be read-only by assertion.
    """
    if not isinstance(tool_name, str) \
            or not tool_name.startswith(("api_", "mcp_")):
        return None
    try:
        from .tools.registry import registry

        definition = registry.get(tool_name)
    except Exception:  # noqa: BLE001 — a gate must decide, not crash
        return "caution"
    if definition is None:
        return "caution"
    if getattr(definition, "safety_level", "") == "destructive" \
            or getattr(definition, "requires_confirmation", False):
        return "confirm"
    if getattr(definition, "read_only", False) \
            and getattr(definition, "safety_level", "") == "safe":
        return "safe"
    return "caution"


# Back-compat private spelling.
_dynamic_tool_tier = dynamic_tool_tier


@dataclass
class RiskPolicy:
    """Blacklist > whitelist > tool default, plus the approval policy.

    ``approval_policy`` is one of "default" | "automatic" | "always_ask".
    ``require_approval`` mirrors the engine's legacy argument: None means
    the engine defaults (sensitive tools ask); a list means exactly those
    tools ask. Neither form can override a blacklist denial.
    """

    blacklist: list[RiskRule] = field(default_factory=_default_blacklist)
    whitelist: list[RiskRule] = field(default_factory=list)

    def evaluate(self, tool_name: str, args: dict[str, Any] | None,
                 approval_policy: str = "default",
                 require_approval: list[str] | None = None,
                 stored_choice: str | None = None) -> PolicyDecision:
        """Evaluate one tool call. Precedence (D-WF-9):

        blacklist deny > stored deny_always > stored allow_always >
        stored ask > whitelist allow > policy default (matrix tier
        under "default": ask-tier tools ask, allow-tier tools allow).

        A stored allow never skips a blacklist denial, and a stored
        deny wins even under the "automatic" policy. ``stored_choice``
        is the account's persisted ToolPermission choice (None = unset).
        """
        # FIX9-JARVIS: junk shapes crashed the gate (non-dict args,
        # non-text policy) instead of deciding; a gate that crashes
        # open in a caller that catches is no gate. Junk args ask.
        if args is not None and not isinstance(args, dict):
            return PolicyDecision(
                decision="ask",
                reason="Tool arguments were not an object, so this "
                       "needs approval.")
        args = args or {}
        # P51B2-C: judge the spelling the shell executes
        # (quote-spliced names), and never deny a safe mention.
        if tool_name == "run_bash" and isinstance(
                args.get("command"), str):
            if is_safe_mention_command(args["command"]):
                args = {**args, "command": ""}
            else:
                normalised = normalize_shell_command(args["command"])
                if normalised != args["command"] and any(
                        rule.matches(tool_name,
                                     {**args, "command": normalised})
                        for rule in self.blacklist):
                    args = {**args, "command": normalised}
        for rule in self.blacklist:
            if rule.matches(tool_name, args):
                return PolicyDecision(
                    decision="deny", rule_id=rule.rule_id,
                    reason=rule.reason, recovery_hint=rule.recovery_hint,
                )
        if stored_choice == "deny_always":
            return PolicyDecision(
                decision="deny", rule_id="stored-choice/deny_always",
                reason=f"Tool {tool_name!r} is denied by your saved permission choice.")
        # SB-01 never-Always floor: delete/publish/spend/send always
        # ask. Blanket allow_always, whitelist, automatic and a
        # narrowed require_approval list must never cover them.
        from .effect_kernel import classify_tool_effect

        # RZ-A: a write into a shared folder (outside the
        # workspace) is on the floor; judge it against the real
        # workspace root (per-run override included). If the root
        # cannot be read, the kernel fails closed and asks.
        workspace_root = None
        if tool_name in ("write_file", "edit_file"):
            try:
                from .tools.builtin import _get_workspace_root

                workspace_root = str(_get_workspace_root())
            except Exception:  # noqa: BLE001 — kernel asks instead
                workspace_root = None
        floor_kind = classify_tool_effect(
            tool_name, args, workspace_root)
        if floor_kind is not None:
            if floor_kind == "write":
                reason = (
                    f"Tool {tool_name!r} writes a file outside "
                    "Sangam's workspace, in a folder you shared, "
                    "so it always needs your approval for this "
                    "exact call.")
            else:
                reason = (
                    f"Tool {tool_name!r} would {floor_kind}, so it "
                    "always needs your approval for this exact call.")
            return PolicyDecision(
                decision="ask", rule_id=f"never-always/{floor_kind}",
                reason=reason)
        # SB-07 effect tier for untrusted dynamic tools (imported
        # OpenAPI ``api_*`` / external MCP ``mcp_*``): the definition
        # is untrusted input, so its declared tier can only raise the
        # gate, never lower it below this law — destructive/confirm
        # and any non-read-only (caution) call asks per call, and
        # blanket allow_always / automatic / whitelist cannot cover
        # it. A safe read-only dynamic tool falls through to the
        # normal policy (the owner enabled that exact operation).
        dynamic_tier = _dynamic_tool_tier(tool_name)
        if dynamic_tier in ("confirm", "caution"):
            return PolicyDecision(
                decision="ask", rule_id=f"untrusted-tool/{dynamic_tier}",
                reason=f"Tool {tool_name!r} comes from an imported "
                       "tool definition and is not read-only, so it "
                       "needs your approval for this exact call.")
        if stored_choice == "allow_always":
            return PolicyDecision(
                decision="allow", rule_id="stored-choice/allow_always",
                reason=f"Tool {tool_name!r} is always allowed by your saved permission choice.")
        if stored_choice == "ask":
            return PolicyDecision(
                decision="ask",
                reason=f"Tool {tool_name!r} requires approval by your saved permission choice.")
        for rule in self.whitelist:
            if rule.matches(tool_name, args):
                return PolicyDecision(
                    decision="allow", rule_id=rule.rule_id,
                    reason=f"Explicitly whitelisted by rule {rule.rule_id}.",
                )
        policy = (approval_policy.strip().lower()
                  if isinstance(approval_policy, str) else "default")
        if policy in ("automatic", "auto", "never"):
            # May skip asking — never skips a blacklist denial (checked
            # above). Non-blacklisted calls are allowed outright.
            return PolicyDecision(decision="allow", reason="Automatic policy.")
        if policy in ("always_ask", "ask_all", "always"):
            return PolicyDecision(decision="ask",
                                  reason="Always-ask policy: every call asks.")
        # Default policy: the matrix tier decides; require_approval
        # (legacy engine argument) narrows it to exactly those tools.
        if require_approval is None:
            # FIX5-JARVIS: a tool absent from the matrix (dynamic
            # MCP/connector/OpenAPI tools) was allowed as
            # "read-only by default" — fail closed and ask.
            # SB-07: the one exception is a dynamic tool whose
            # registered definition is safe + read-only (an imported
            # GET the owner explicitly enabled) — that is allow-tier;
            # every non-read-only dynamic tool already asked above.
            needs_ask = PERMISSION_MATRIX.get(tool_name, "ask") == "ask" \
                and dynamic_tier != "safe"
        else:
            # FIX9-JARVIS: a bare string matched by substring
            # ("write" in "write_file" asked; worse, the reverse
            # shape could allow). One name means that one tool.
            required = ([require_approval]
                        if isinstance(require_approval, str)
                        else list(require_approval))
            needs_ask = tool_name in required
        if needs_ask:
            return PolicyDecision(
                decision="ask",
                reason=f"Tool {tool_name!r} requires approval by default.")
        return PolicyDecision(decision="allow",
                              reason=f"Tool {tool_name!r} is allow-tier by default.")


# Shared default policy used by the agent loop and the executor hooks.
DEFAULT_POLICY = RiskPolicy()
