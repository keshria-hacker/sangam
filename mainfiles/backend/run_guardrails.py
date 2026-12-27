"""run_guardrails.py — P3-3: run guardrails, resumable runs, triggers.

Idea-level adaptations (no code copied, no names/branding in Sangam):
* #81 LibreChat — resumable/background runs: run state persisted so a
  run survives disconnect/reload and can be reviewed, cancelled,
  resumed or recovered.
* #21 munder-difflin — per-agent token caps + a circuit breaker for
  loops, error storms and runaway spend; an "Ask me" approval queue.
* #40 gstack — a pre-execution destructive-command guard with
  allow / ask / hard-block tiers in front of the agent loop.
* #44 paperclip — scheduled routines (cron/webhook/API triggers with
  concurrency + catch-up policies), per-agent/project budgets with
  warning thresholds and hard stops, approval gates.
* #63 invisible_dots — a permission ask-inbox that survives restart,
  and a persisted tool-call journal for exactly-once execution.

Explicitly NOT built here: persistence of the unsent composer prompt
(the pinned no-save contract is still undecided by Abhishek — this
module persists RUN state only, never the composer); #63's anti-bot
undetectability mechanism (Sangam's browser automation stays the
user's own contained browser, SG-0658).

Tables defined here (not in models.py — the hooks.AgentApproval
precedent) register on the shared Base metadata, so init_db's
``Base.metadata.create_all`` creates them once this module is
imported (code_agent and the guardrail routes import it).
"""
from __future__ import annotations

import hashlib
import inspect
import json
import logging
import re
import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from .jsonutil import dumps_bounded_value
from .permission_policy import DESTRUCTIVE_BASH_PATTERNS
from .token_hash import hash_token

logger = logging.getLogger("sangam.run_guardrails")

# ---------------------------------------------------------------------------
# (c) Destructive-command guard — allow / ask / block classification
# ---------------------------------------------------------------------------
# The block tier REUSES permission_policy.DESTRUCTIVE_BASH_PATTERNS
# (single source of truth — a rule change there reaches both the
# policy check and this classifier). The extra block patterns below
# are guard-specific additions for commands the policy table does
# not cover; the ask tier is new: risky-but-recoverable commands
# that must force an approval even under the "automatic" policy
# (today a non-blacklisted destructive command runs silently under
# "automatic" — this classifier closes that hole).

_EXTRA_BLOCK_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    (
        "shell-guard/chmod-root",
        re.compile(r"\bchmod\b[^;&|]*-R[^;&|]*"
                   r"(^|[\s'\"])(/|/\*)(\s|;|$|'|\")"),
        "Recursive permission changes on / break the host. Scope the "
        "change to a workspace path.",
    ),
    (
        "shell-guard/shutdown",
        # FIX31-BACKEND: init/telinit 0/6 is shutdown/reboot
        # under its other name.
        re.compile(r"\b(shutdown|reboot|poweroff|halt)\b"
                   r"|\b(?:init|telinit)\s+[06]\b"),
        "Shutting down or rebooting the host is irreversible from the "
        "agent. Do it by hand outside Sangam if you really mean it.",
    ),
    (
        "shell-guard/pipe-to-shell",
        # FIX9-JARVIS: curl … | sudo bash was only ask-tier.
        # FIX32-BACKEND: base64 -d | sh and curl | python3 are
        # the same unreviewed-code pipe (decode-then-run /
        # download-then-interpret); only curl|sh was known.
        re.compile(r"\b(curl|wget|base64|xxd|openssl)\b[^;&|]*\|\s*"
                   r"(?:sudo\s+|env\s+\S+\s+)?"
                   r"(sh|bash|zsh|python3?|perl|ruby|node)\b"),
        "Piping a download straight into a shell runs unreviewed code. "
        "Download the file first, read it, then run it deliberately.",
    ),
    (
        "shell-guard/rm-home-glob",
        re.compile(r"\brm\b[^;&|]*-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\b[^;&|]*"
                   r"(^|[\s'\"])(\$HOME|\~)(/\*)?(\s|;|$|'|\")"),
        "Recursive forced delete of the home directory is irreversible. "
        "Scope the delete to a workspace path.",
    ),
]

_ASK_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    (
        "shell-guard/find-delete",
        re.compile(r"\bfind\b[^;&|]*\s(?:-delete|-exec\s+rm)\b"),
        "find -delete removes every match — confirm the scope first.",
    ),
    (
        "shell-guard/chmod-system",
        # FIX9-JARVIS: chmod 777 /etc/passwd was allow-tier.
        # FIX47-B: "chown x /etc" (no trailing path) was
        # allow-tier while "chmod 777 /etc/passwd" asked.
        re.compile(r"\b(?:chmod|chown)\b[^;&|]*\s"
                   r"/(?:etc|usr|var|bin|sbin|boot|root|sys|proc)"
                   r"(?:/|\s|;|$)"),
        "Changing permissions on system files can break the host — "
        "confirm the target.",
    ),
    (
        "shell-guard/rm-scoped",
        re.compile(r"\brm\b[^;&|]*-[a-zA-Z]*r[a-zA-Z]*f[a-zA-Z]*\b"),
        "Recursive forced delete — confirm the path is the one you mean.",
    ),
    (
        "shell-guard/git-force-push",
        re.compile(r"\bgit\s+push\b[^;&|]*--force\b"),
        "Force-push rewrites shared history — confirm the branch and "
        "that nobody else's work is on it.",
    ),
    (
        "shell-guard/git-reset-hard",
        # FIX39-BACKEND: checkout/restore of the whole tree,
        # stash clear/drop, deleting a remote feature branch
        # and a mirror push discard work like reset --hard
        # (deleting the default branch is block-tier in the
        # policy table). A scoped checkout stays allowed.
        re.compile(r"\bgit\s+(?:reset\s+--hard"
                   r"|clean\s+-[a-z]*f[a-z]*"
                   r"|(?:checkout|restore)\s+(?:--\s+)?\.(?:\s|;|$)"
                   r"|stash\s+(?:clear|drop)\b"
                   r"|push\b[^;&|]*(?:--delete|-d)\s+\S+"
                   r"|push\b[^;&|]*\s:\S+"
                   r"|push\b[^;&|]*--mirror\b)"),
        "This discards uncommitted work — confirm there is nothing to keep.",
    ),
    (
        "shell-guard/git-clean",
        re.compile(r"\bgit\s+clean\b[^;&|]*-[a-z]*f[a-z]*"),
        "git clean deletes untracked files — confirm the list first.",
    ),
    (
        "shell-guard/chmod-recursive",
        re.compile(r"\bchmod\b[^;&|]*-R\b"),
        "Recursive permission changes are hard to undo — confirm the scope.",
    ),
    (
        "shell-guard/sudo",
        re.compile(r"(^|[\s;&|])sudo\b"),
        "Elevated privileges — confirm the command is the one you mean.",
    ),
    (
        "shell-guard/kill",
        re.compile(r"\b(kill|pkill|killall)\b"),
        "Killing processes can stop work in progress — confirm the target.",
    ),
    (
        "shell-guard/docker-destructive",
        # FIX9-JARVIS: docker volume prune was allow-tier.
        # FIX31-BACKEND: compose down -v/--volumes deletes the
        # volumes with the containers.
        re.compile(r"\bdocker\b[^;&|]*\b(rm|rmi|prune|volume\s+rm)\b"
                   r"|\bdocker(?:\s+compose|-compose)\b[^;&|]*"
                   r"\bdown\b[^;&|]*(?:\s-v\b|--volumes\b)"),
        "Removing containers, images or volumes is hard to undo — confirm.",
    ),
    (
        # FIX31-BACKEND: cloud/IaC destroy verbs were allow-tier
        # (kubectl delete, terraform destroy, recursive bucket
        # deletes, resource-group delete) — irreversible outside
        # this host, so they force approval like docker prune.
        "shell-guard/cloud-destroy",
        re.compile(
            r"\bkubectl\b[^;&|]*\bdelete\b"
            r"|\bterraform\b[^;&|]*\bdestroy\b"
            r"|\baws\b[^;&|]*\bs3\s+rm\b[^;&|]*--recursive\b"
            r"|\bgsutil\b[^;&|]*\brm\b[^;&|]*\s-[a-z]*r"
            r"|\baz\b[^;&|]*\bdelete\b"
            r"|\bgcloud\b[^;&|]*\bdelete\b"
            r"|\bhelm\b[^;&|]*\buninstall\b"),
        "Deleting cloud/IaC resources is irreversible — confirm "
        "the target and account first.",
    ),
    (
        # P51B3-C: an HTTP DELETE deletes a remote resource —
        # allow-tier while every other delete verb asked.
        # Reads (plain curl GET) stay allowed.
        # P51B4-C: the same delete/overwrite under gh api /
        # HTTPie, and PUT/PATCH overwrites, were allow-tier.
        "shell-guard/http-delete",
        re.compile(
            r"\bcurl\b[^;&|]*(?:-X\s*|--request[= ])\s*"
            r"(?:DELETE|PUT|PATCH)\b"
            r"|\bwget\b[^;&|]*--method[= ](?:DELETE|PUT|PATCH)\b"
            r"|\bgh\s+api\b[^;&|]*(?:-X\s*|--method[= ])\s*"
            r"(?:DELETE|PUT|PATCH)\b"
            r"|(?:^|[;&|]\s*)(?:https?)\s+(?:DELETE|PUT|PATCH)\s+"
            r"https?://"),
        "Deleting or overwriting a remote resource over HTTP "
        "is hard to undo — confirm the URL first.",
    ),
    (
        # FIX31-BACKEND: storage destroy verbs (LVM/ZFS/btrfs/
        # snapper) and shredding any file were allow-tier.
        "shell-guard/storage-destroy",
        re.compile(
            r"\b(?:lvremove|vgremove|pvremove)\b"
            r"|\bzpool\b[^;&|]*\bdestroy\b"
            r"|\bbtrfs\b[^;&|]*\bsubvolume\s+delete\b"
            r"|\bsnapper\b[^;&|]*\bdelete\b"
            r"|\bshred\b"),
        "Destroying storage or shredding a file is irreversible "
        "— confirm the target first.",
    ),
    (
        # FIX31-BACKEND: persistence/admin changes (crontab
        # install/remove, systemctl enable/disable/mask, user
        # deletion, firewall flush/disable, mount/umount) were
        # allow-tier.
        "shell-guard/system-admin",
        re.compile(
            r"\bcrontab\b(?:\s+-[re]\b|\s+(?!-)\S)"
            r"|\bsystemctl\b[^;&|]*\b(?:enable|disable|mask)\b"
            r"|\b(?:userdel|groupdel)\b"
            r"|\biptables\b[^;&|]*\s-F\b"
            r"|\bufw\b[^;&|]*\bdisable\b"
            r"|\b(?:mount|umount)\s+\S"
            # FIX32-BACKEND: account/firewall/service/kernel
            # admin verbs were allow-tier — useradd/usermod/
            # passwd/chpasswd/visudo (a new uid-0 account or a
            # reset root password), nft flush / firewall-cmd,
            # systemctl stop / service stop, modprobe/insmod/
            # rmmod and swapoff.
            # Command position only: cat /etc/passwd is a read.
            r"|(?:^|[;&|]\s*)(?:sudo\s+)?"
            r"(?:useradd|usermod|groupadd|passwd|chpasswd|"
            r"visudo|modprobe|insmod|rmmod|swapoff)\b"
            r"|\bnft\b[^;&|]*\bflush\b"
            r"|\bfirewall-cmd\b"
            r"|\bsystemctl\b[^;&|]*\bstop\b"
            r"|\bservice\b[^;&|]*\bstop\b"),
        "Changing persistence, users, firewall or mounts can "
        "break or expose the host — confirm first.",
    ),
    (
        # FIX32-BACKEND: a privileged container or the host root
        # mounted into one is host access spelled as docker run;
        # git branch -D deletes a branch outright; package
        # publish (npm/twine/cargo/gem) is a publish, and package
        # remove/purge (apt/dpkg/dnf/pacman/snap/flatpak/brew)
        # uninstalls host software — all were allow-tier.
        "shell-guard/host-escape-publish-remove",
        re.compile(
            r"\bdocker\b[^;&|]*\brun\b[^;&|]*"
            r"(?:--privileged\b|(?:-v|--volume)(?:=|\s+)['\"]?/\s*:)"
            r"|\bgit\b[^;&|]*\bbranch\b[^;&|]*\s-D\b"
            r"|\b(?:npm|yarn|pnpm)\b[^;&|]*\bpublish\b"
            r"|\btwine\b[^;&|]*\bupload\b"
            r"|\bcargo\b[^;&|]*\bpublish\b"
            r"|\bgem\b[^;&|]*\bpush\b"
            r"|\bapt(?:-get)?\b[^;&|]*\b(?:remove|purge)\b"
            r"|\bdpkg\b[^;&|]*(?:--purge|\s-r\b)"
            r"|\b(?:dnf|yum)\b[^;&|]*\bremove\b"
            r"|\bpacman\b[^;&|]*\s-R"
            r"|\bsnap\b[^;&|]*\bremove\b"
            r"|\bflatpak\b[^;&|]*\buninstall\b"
            r"|\bbrew\b[^;&|]*\buninstall\b"),
        "Host-escape containers, branch deletion, package "
        "publishing and package removal are hard to undo — "
        "confirm first.",
    ),
    (
        # FIX40-BACKEND: podman prune (docker twin, scoped
        # form), disabling SELinux, loosening an SSH private
        # key's permissions and installing packages from a
        # plain-http index were allow-tier.
        "shell-guard/podman-selinux-keyperm-http-index",
        re.compile(
            r"\bpodman\b[^;&|]*\b(?:rm|rmi|prune|"
            r"volume\s+rm)\b"
            r"|\bsetenforce\s+0\b"
            r"|\bchmod\b[^;&|]*\s(?:777|666|644)\s+[^;&|]*"
            r"\.ssh/id_[A-Za-z0-9_-]+(?!\.pub\b)"
            r"|\bpip3?\s+install\b[^;&|]*"
            r"--(?:index-url|extra-index-url)[=\s]+http://"),
        "Pruning containers, disabling SELinux, loosening a "
        "private key or installing from a plain-http index "
        "can expose the host — confirm first.",
    ),
    (
        # FIX43-B: kernel/firewall/persistence/install admin
        # twins were allow-tier — sysctl writes (read-only
        # sysctl key / -a stays allowed), ip6tables flush and
        # iptables policy change (iptables -F twin), chattr/
        # setcap, at/batch/systemd-run scheduling (crontab
        # twin) and installing a local .deb/.rpm file (runs
        # its maintainer scripts; ordinary pip/apt install
        # from a repository stays allowed).
        "shell-guard/kernel-firewall-persistence-local-install",
        re.compile(
            r"\bsysctl\b[^;&|]*(?:\s-w\b|\s[\w.]+\s*=)"
            r"|\bip6tables\b[^;&|]*\s-F\b"
            r"|\biptables\b[^;&|]*\s-P\b"
            r"|\bchattr\b[^;&|]*\s\+[a-zA-Z]"
            r"|\bsetcap\b"
            r"|(?:^|[;&|]\s*)(?:at\s+(?:now|\d|noon|midnight)"
            r"|batch\b|systemd-run\b)"
            r"|\bdpkg\b[^;&|]*(?:\s-i\b|--install\b)"
            r"|\brpm\b[^;&|]*\s-[a-zA-Z]*i[a-zA-Z]*\b"
            r"[^;&|]*\.rpm\b"),
        "Changing kernel/firewall settings, scheduling work "
        "or installing a local package can break or expose "
        "the host — confirm first.",
    ),
    (
        # FIX44-B: exfil/apply/destructive twins were
        # allow-tier — scp/rsync to a remote host (curl upload
        # twin), terraform/kubectl apply (destroy twin: it
        # changes live infrastructure), xargs rm / truncate
        # -s 0 / wipe / srm / mv to /dev/null (rm/shred twins),
        # recursive rm without -f, su (sudo twin), aa-disable
        # (setenforce 0 twin), nc -l listener, git tag -d
        # (branch -D twin), chmod 777/666 and chown root.
        # Ordinary local cp/mv, git push, pip install and
        # chmod 600 stay allowed.
        "shell-guard/exfil-apply-destructive-twins",
        re.compile(
            r"\b(?:scp|rsync)\b[^;&|]*\s\S+@\S+:"
            r"|\b(?:scp|rsync)\b[^;&|]*\s\S+:\S*\s*(?:$|;)"
            r"|\bterraform\b[^;&|]*\bapply\b"
            r"|\bkubectl\b[^;&|]*\bapply\b"
            r"|\bxargs\b[^;&|]*\brm\b"
            r"|\btruncate\b[^;&|]*-s\s*0\b"
            r"|\b(?:wipe|srm)\b"
            r"|\bmv\b[^;&|]*\s/dev/null\b"
            r"|\brm\b[^;&|]*-[a-zA-Z]*r[a-zA-Z]*\b"
            r"|(?:^|[;&|]\s*)(?:su\b|aa-disable\b|history\b)"
            r"|\b(?:nc|ncat|netcat)\b[^;&|]*\s-[a-zA-Z]*l"
            r"|\bgit\b[^;&|]*\btag\b[^;&|]*\s-d\b"
            r"|\bchmod\b[^;&|]*\s(?:777|666)\b"
            r"|\bchown\b[^;&|]*\sroot\b"),
        "Sending files to a remote host, applying live "
        "infrastructure changes or destroying data is hard "
        "to undo — confirm the target first.",
    ),
    (
        # FIX45-B: pip uninstall (apt-remove twin), service
        # restart (systemctl-stop twin), suspend/hibernate
        # (shutdown twin), journal vacuum (log destroy),
        # outbound nc/ssh/ftp/telnet to a remote host and
        # nmap scanning were allow-tier.
        "shell-guard/uninstall-service-power-remote",
        re.compile(
            r"\bpip3?\b[^;&|]*\buninstall\b"
            r"|\bservice\b[^;&|]*\b(?:restart|start)\b"
            r"|\bsystemctl\b[^;&|]*\brestart\b"
            r"|(?:^|[;&|]\s*)(?:suspend|hibernate|pm-suspend|"
            r"pm-hibernate)\b"
            r"|\bjournalctl\b[^;&|]*--vacuum"
            r"|\b(?:nc|ncat|netcat)\s+(?:-\S+\s+)*\S+\s+\d+"
            r"|(?:^|[;&|]\s*)(?:ssh|ftp|telnet)\s+\S+"
            r"|\bnmap\b"),
        "Removing packages, restarting services, sleeping the "
        "host or reaching a remote host is hard to undo — "
        "confirm the target first.",
    ),
    (
        # FIX46-B: inline-interpreter system/exec calls
        # (python3 -c os.system, node -e child_process,
        # perl/ruby/php -e system, awk system()) and
        # doas/pkexec (sudo twins) were allow-tier. A plain
        # python3 -c 'print(1)' stays allowed.
        "shell-guard/inline-exec-elevate",
        re.compile(
            r"\b(?:python3?|perl|ruby|node|php)\b[^|]*"
            r"\s-(?:c|e|r)\b.*"
            r"(?:os\.system|subprocess|child_process|"
            r"system\s*\(|exec\s*\(|popen|spawn|"
            r"shell_exec|passthru)"
            r"|\bawk\b[^;&|]*system\s*\("
            r"|(?:^|[\s;&|])(?:doas|pkexec)\b"),
        "Running a system command through an inline "
        "interpreter or elevating privileges can change the "
        "host — confirm the command first.",
    ),
    (
        # FIX47-B: chroot/nsenter/unshare (host-escape twins),
        # LD_PRELOAD injection, docker inspect (prints the
        # container's env) and pip config list (may print an
        # index URL with credentials) were allow-tier.
        "shell-guard/escape-preload-inspect",
        re.compile(
            r"(?:^|[;&|]\s*)(?:sudo\s+)?"
            r"(?:chroot|nsenter|unshare)\b"
            r"|(?:^|[\s;&|])LD_PRELOAD\s*="
            r"|\bdocker\b[^;&|]*\binspect\b"
            r"|\bpip3?\s+config\s+list\b"),
        "Escaping into another root/namespace, preloading a "
        "library or printing container/package config can "
        "expose the host — confirm first.",
    ),
    (
        # P51B2-C: Windows admin twins (taskkill /f, takeown,
        # icacls grant — the kill/chown twins), truncating a
        # file via cp/install /dev/null (truncate -s 0 twin),
        # vagrant destroy / gh release delete / kubectl drain
        # (infra-teardown twins) and serving the workspace on
        # all interfaces were allow-tier. Loopback servers and
        # ordinary cp stay allowed.
        "shell-guard/windows-admin-truncate-expose",
        re.compile(
            r"(?i)(?:^|[;&|]\s*)(?:taskkill\b[^;&|]*/f\b"
            r"|takeown\b|icacls\b[^;&|]*/grant\b)"
            r"|\b(?:cp|install)\b[^;&|]*\s/dev/null\s+\S+"
            r"|\bvagrant\b[^;&|]*\bdestroy\b"
            r"|\bgh\s+release\s+delete\b"
            r"|\bkubectl\b[^;&|]*\bdrain\b"
            r"|\b(?:python3?\s+-m\s+http\.server|php\s+-S|"
            r"uvicorn|flask\s+run|npx\s+serve)\b[^;&|]*"
            r"(?:--bind[= ]|--host[= ]|-l\s+)?0\.0\.0\.0\b"),
        "Killing processes, taking ownership, truncating a "
        "file, tearing down a VM/release/node or serving on "
        "all interfaces is hard to undo — confirm first.",
    ),
    (
        # P51B5-C: email never auto-sends, and publish/spend/
        # delete wait for Allow — but spelled through the shell
        # they were allow-tier: mail/sendmail/mutt and curl
        # smtp:// sends, docker push / gh release / poetry/uv
        # publish / nuget push / mvn deploy, cloud instance
        # creation and stripe charges (spend), npm unpublish
        # (delete), an ordinary-file upload (curl -T / -F
        # file=@), and deleting a credential file itself.
        # Reads, builds and scoped deletes stay allowed.
        "shell-guard/email-publish-spend-delete",
        re.compile(
            r"(?:^|[;&|]\s*)(?:sendmail|mail|mutt|msmtp|swaks)\b"
            r"[^;&|]*\S+@\S+"
            r"|\bcurl\b[^;&|]*\bsmtps?://"
            r"|\bdocker\b[^;&|]*\bpush\b"
            r"|\bgh\s+release\s+(?:create|upload)\b"
            r"|\b(?:poetry|uv|hatch|flit)\b[^;&|]*\bpublish\b"
            r"|\bdotnet\s+nuget\s+push\b"
            r"|\bmvn\b[^;&|]*\bdeploy\b"
            r"|\baws\s+ec2\s+run-instances\b"
            r"|\bgcloud\s+compute\s+instances\s+create\b"
            r"|\baz\s+vm\s+create\b"
            r"|\bstripe\s+(?:charges|payment_intents)\s+create\b"
            r"|\bnpm\b[^;&|]*\bunpublish\b"
            r"|\bcurl\b[^;&|]*(?:\s-T\s*\S+|\s-F\s*['\"]?\w+=@)"
            r"|\b(?:rm|unlink)\b[^;&|]*\s['\"]?(?:\S*/)?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"),
        "Sending email, publishing, spending, uploading a file "
        "or deleting a credential is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B7-E: deploy/publish/email/spend/delete twins that
        # were allow-tier — platform deploys (fly/vercel/
        # netlify/railway/render/heroku/eb/sam/serverless/
        # wrangler/firebase/gcloud app+run/az webapp), image
        # pushes (podman/buildah/nerdctl/crane/skopeo, the
        # docker-push twin), live infra applies (helm install/
        # upgrade, argocd sync, flux reconcile, pulumi up,
        # cdktf deploy, ansible-playbook without --check,
        # cap/make/npm/yarn/pnpm deploy), creating a remote
        # repo (gh/glab/tea), interpreter email sends
        # (smtplib/nodemailer/Mail.deliver/php mail/ssmtp/
        # exim — email never auto-sends), cloud instance
        # creation on other providers (spend) and cloud
        # bucket/droplet deletion. Status/list/preview/
        # template/--check/build reads stay allowed.
        "shell-guard/deploy-publish-email-spend-b7",
        re.compile(
            r"\b(?:fly|flyctl)\s+deploy\b"
            r"|\bvercel\b[^;&|]*(?:\s--prod\b|\sdeploy\b)"
            r"|\bnetlify\s+deploy\b"
            r"|\brailway\s+(?:up|deploy)\b"
            r"|\brender\s+deploy\b"
            r"|\bheroku\b[^;&|]*\bpush\b"
            r"|\beb\s+deploy\b"
            r"|\b(?:sam|serverless|sls|cdktf|cap)\b[^;&|]*"
            r"\bdeploy\b"
            r"|\bwrangler\s+(?:deploy|publish)\b"
            r"|\bfirebase\s+deploy\b"
            r"|\bgcloud\s+(?:app|run)\s+deploy\b"
            r"|\baz\s+webapp\s+up\b"
            r"|\b(?:podman|buildah|nerdctl)\b[^;&|]*\bpush\b"
            r"|\bcrane\s+push\b"
            r"|\bskopeo\s+copy\b[^;&|]*docker://"
            r"|\bhelm\s+(?:install|upgrade)\b"
            r"|\bargocd\s+app\s+sync\b"
            r"|\bflux\s+reconcile\b"
            r"|\bpulumi\s+up\b"
            r"|\bansible-playbook\b(?![^;&|]*--check\b)"
            r"|\bmake\s+(?:deploy|release|publish)\b"
            r"|\b(?:npm|yarn|pnpm)\s+(?:run\s+)?deploy\b"
            r"|\b(?:gh|glab)\s+repo\s+create\b"
            r"|\btea\s+repos?\s+create\b"
            r"|\bsmtplib\b[^|]*\.(?:sendmail|send_message)\s*\("
            r"|\.sendMail\s*\("
            r"|\bMail\.deliver\b"
            r"|\bphp\b[^;&|]*\bmail\s*\(\s*['\"]"
            r"|(?:^|[;&|]\s*)(?:ssmtp|exim)\b[^;&|]*\S+@\S+"
            r"|\b(?:postfix\s+flush|postqueue\s+-f)\b"
            r"|\bdoctl\s+compute\s+droplet\s+(?:create|delete)\b"
            r"|\blinode-cli\s+linodes\s+create\b"
            r"|\bhcloud\s+server\s+create\b"
            r"|\bvultr-cli\s+instance\s+create\b"
            r"|\bopenstack\s+server\s+create\b"
            r"|\baws\s+s3api\s+delete-bucket\b"),
        "Deploying, publishing, sending email, creating paid "
        "cloud resources or deleting cloud data is hard to "
        "undo — confirm the target first.",
    ),
    (
        # P51B8-C: the next email/publish/spend/delete twins,
        # all allow-tier — cloud email sends (aws ses/sesv2,
        # mailx/neomutt; email never auto-sends), package/app
        # publishing (surge/expo/eas/fastlane/deno/bun/gradle/
        # sbt/mix hex/dart pub/nuget/choco/snapcraft/helm push/
        # oras/goreleaser/semantic-release), paid creation
        # (rds/sql/k8s/volume/addon/domain registration,
        # stripe refunds/payouts), cloud/app deletion (doctl
        # databases, heroku/fly/vercel/netlify/railway destroy,
        # rds/lambda delete, gh secret/variable delete, repo
        # archive, cargo yank), framework database resets
        # (supabase/prisma/rails/django/alembic/knex/sequelize
        # — the DROP twin spelled as a reset) and unscoped
        # DELETE FROM through a DB CLI, global package removal
        # (yum erase, npm/gem/yarn/pnpm/cargo/pipx/uv), other
        # container prunes (nerdctl/buildah/crictl), PR/MR
        # merge, Windows admin (recycle-bin empty, net user
        # /delete, sdelete, driver delete, fsutil zeroing,
        # chkdsk /f, execution-policy bypass, optional-feature
        # disable, taskkill/net stop/sc stop+config, reg
        # add/import, schtasks /delete, wmic create/delete),
        # copying a tree to a network share (robocopy/xcopy
        # UNC — the scp/rsync-remote twin), and writing over
        # a credential file by redirect/tee/rename (the
        # write_file secret-path gate spelled in shell).
        # Reads, builds, scoped deletes, ordinary git push
        # and local copies stay allowed.
        "shell-guard/email-publish-spend-delete-b8",
        re.compile(
            r"\baws\s+sesv?\d?\s+send-(?:email|raw-email)\b"
            r"|(?:^|[;&|]\s*)(?:mailx|neomutt)\b[^;&|]*\S+@\S+"
            r"|\bsurge\b(?!\s+--(?:help|version)\b)"
            r"|\bexpo\s+publish\b|\beas\s+(?:submit|build)\b"
            r"|\bfastlane\s+(?:deliver|supply|pilot|match)\b"
            r"|\b(?:deno|bun)\s+publish\b"
            r"|\b(?:gradle|gradlew|sbt)\b[^;&|]*\bpublish\w*\b"
            r"|\bmix\s+hex\.publish\b"
            r"|\b(?:dart|flutter)\s+pub\s+publish\b"
            r"|\bnuget\s+push\b|\bchoco\s+push\b"
            r"|\bsnapcraft\s+(?:upload|push|release)\b"
            r"|\bhelm\s+push\b|\boras\s+push\b"
            r"|\bgoreleaser\s+release\b|\bsemantic-release\b"
            r"|\baws\s+rds\s+(?:create|delete)-db-instance\b"
            r"|\baws\s+lambda\s+delete-function\b"
            r"|\bgcloud\s+sql\s+instances\s+create\b"
            r"|\baz\s+sql\s+server\s+create\b"
            r"|\bdoctl\s+(?:kubernetes\s+cluster\s+create|"
            r"databases\s+delete)\b"
            r"|\bfly(?:ctl)?\s+(?:volumes\s+create|apps\s+"
            r"destroy)\b"
            r"|\bheroku\s+(?:addons:create|apps:destroy)\b"
            r"|\bvercel\s+(?:remove|rm)\b"
            r"|\bnetlify\s+sites:delete\b"
            r"|\brailway\s+(?:delete|down)\b"
            r"|\baws\s+route53domains\s+register-domain\b"
            r"|\bstripe\s+(?:refunds|payouts|transfers)\s+"
            r"create\b"
            r"|\bgh\s+(?:secret|variable)\s+delete\b"
            r"|\bgh\s+repo\s+archive\b"
            r"|\bcargo\s+yank\b"
            r"|\bsupabase\s+db\s+reset\b"
            r"|\bprisma\s+migrate\s+reset\b"
            r"|\brails\s+db:(?:drop|reset|seed:replant)\b"
            r"|\bmanage\.py\s+flush\b|\bdjango-admin\s+flush\b"
            r"|\balembic\s+downgrade\b"
            r"|\bknex\s+migrate:rollback\b"
            r"|\bsequelize\s+db:migrate:undo(?::all)?\b"
            r"|(?i:\b(?:psql|mysql|mariadb|sqlite3)\b[^;&|]*"
            r"\bDELETE\s+FROM\s+\w+\s*(?:['\"]|;|$))"
            r"|\byum\b[^;&|]*\berase\b"
            r"|\bnpm\s+(?:uninstall|remove|rm)\b[^;&|]*\s-g\b"
            r"|\bgem\s+uninstall\b"
            r"|\byarn\s+global\s+remove\b"
            r"|\bpnpm\s+(?:remove|rm)\b[^;&|]*\s-g\b"
            r"|\bcargo\s+uninstall\b"
            r"|\b(?:pipx|uv\s+tool)\s+uninstall\b"
            r"|\bnerdctl\b[^;&|]*\b(?:prune|rm|rmi)\b"
            r"|\bbuildah\s+rm\b[^;&|]*--all\b"
            r"|\bcrictl\s+rmi\b[^;&|]*--prune\b"
            r"|\bgh\s+pr\s+merge\b|\bglab\s+mr\s+merge\b"
            r"|\bgh\s+issue\s+delete\b"
            r"|(?i:(?:^|[;&|]\s*)(?:clear-recyclebin\b|"
            r"net\s+user\b[^;&|]*/delete\b|sdelete\b|"
            r"pnputil\b[^;&|]*/delete-driver\b|"
            r"fsutil\s+file\s+setzerodata\b|"
            r"chkdsk\b[^;&|]*/f\b|"
            r"set-executionpolicy\b[^;&|]*"
            r"\b(?:bypass|unrestricted)\b|"
            r"disable-windowsoptionalfeature\b|"
            r"taskkill\b|net\s+stop\b|"
            r"sc(?:\.exe)?\s+(?:stop|config)\b|"
            r"reg(?:\.exe)?\s+(?:add|import)\b|"
            r"schtasks(?:\.exe)?\s+/delete\b|"
            r"wmic\b[^;&|]*(?:call\s+create|delete)\b))"
            r"|\b(?:robocopy|xcopy)\b[^;&|]*\s\\\\\S+"
            r"|\b(?:robocopy|xcopy)\b[^;&|]*\s//\S+"
            r"|>>?\s*['\"]?(?:\S*[\\/])?"
            r"(?:\.env(?:\.(?!example\b|sample\b|template\b)"
            r"[A-Za-z0-9_-]+)?|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\btee\b[^;&|]*\s['\"]?(?:\S*[\\/])?"
            r"(?:\.env\b|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"
            r"|\brename\b[^;&|]*\s['\"]?(?:\S*[\\/])?"
            r"(?:\.env\b|\.envrc|credentials(?:\.json)?|"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b))"
            r"(?:\s|;|$|'|\")"),
        "Sending email, publishing, spending, deleting cloud "
        "or database data, changing Windows itself or writing "
        "over a credential is hard to undo — confirm the "
        "target first.",
    ),
    (
        # P51B9-E: the same email/publish/spend/delete acts
        # spelled as HTTPS API calls or the next cloud CLIs,
        # all allow-tier — transactional-email APIs (SendGrid
        # mail/send, Mailgun messages with form data; email
        # never auto-sends), payment APIs (Stripe charges/
        # subscriptions/refunds/payouts, PayPal orders with a
        # POST body), chat webhooks/bots (Slack/Discord
        # webhook, Telegram send*, Twilio message/call
        # create), GitHub release creation via API, cloud
        # teardown CLIs (CloudFormation/DynamoDB/IAM/EKS/ECS,
        # Firebase functions/firestore delete, wrangler
        # delete, Argo CD app delete, Vault/Consul/etcd
        # delete), npm owner/dist-tag removal, interpreter
        # recursive-delete calls (shutil.rmtree / fs.rmSync
        # recursive / FileUtils.rm_rf) and ssh-keygen writing
        # over an existing identity key. Reads stay allowed:
        # GET list endpoints, status/describe/list CLIs and
        # ordinary file writes are untouched.
        "shell-guard/api-email-spend-publish-delete-b9",
        re.compile(
            r"\b(?:curl|wget|http|https|httpie)\b[^;&|]*"
            r"api\.sendgrid\.com/v3/mail/send\b"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.mailgun\.net/[^;&|]*/messages\b[^;&|]*"
            r"(?:\s-F\s|\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-F\s|\s-d\s|--data\b|-X\s*POST\b)"
            r"[^;&|]*api\.mailgun\.net/[^;&|]*/messages\b"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.stripe\.com/v1/(?:charges|payment_intents|"
            r"refunds|payouts|transfers|subscriptions|invoices/[^/\s]+/pay)"
            r"|api-m\.paypal\.com/v2/checkout/orders)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b)[^;&|]*"
            r"(?:api\.stripe\.com/v1/(?:charges|payment_intents|"
            r"refunds|payouts|transfers|subscriptions)"
            r"|api-m\.paypal\.com/v2/checkout/orders)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:hooks\.slack\.com/(?:services|triggers)/"
            r"|discord(?:app)?\.com/api/webhooks/"
            r"|api\.telegram\.org/bot[^/\s]+/send\w+"
            r"|api\.twilio\.com/[^;&|]*/(?:Messages|Calls)(?:\.json)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b))"
            r"|\btwilio\b[^;&|]*:(?:messages|calls):create\b"
            r"|\bstripe\s+(?:subscriptions|payment_links|"
            r"checkout\s+sessions)\s+create\b"
            r"|\bstripe\s+invoices\s+pay\b"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:-X\s*POST\b|--request\s+POST\b)[^;&|]*"
            r"api\.github\.com/repos/[^;&|]*/releases\b"
            r"|\bgh\s+api\b[^;&|]*(?:-X\s*POST\b|--method\s+POST\b)"
            r"[^;&|]*/releases\b"
            r"|\baws\s+cloudformation\s+delete-stack\b"
            r"|\baws\s+dynamodb\s+delete-table\b"
            r"|\baws\s+iam\s+delete-(?:user|role|policy|"
            r"access-key|group)\b"
            r"|\baws\s+(?:eks|ecs)\s+delete-(?:cluster|service)\b"
            r"|\baws\s+elasticache\s+delete-cache-cluster\b"
            r"|\bfirebase\s+(?:functions:delete|firestore:delete)\b"
            r"|\bwrangler\s+delete\b"
            r"|\bargocd\s+app\s+delete\b"
            r"|\bvault\s+(?:kv\s+(?:delete|destroy|metadata\s+delete)"
            r"|secrets\s+disable)\b"
            r"|\bconsul\s+kv\s+delete\b"
            r"|\betcdctl\s+(?:del|delete)\b"
            r"|\bnpm\s+(?:owner\s+rm|dist-tag\s+rm|deprecate)\b"
            r"|\bshutil\.rmtree\s*\("
            r"|\b(?:rmSync|rmdirSync)\s*\([^)]*recursive\s*:\s*true"
            r"|\bFileUtils\.rm_rf\b"
            r"|\bssh-keygen\b(?![^;&|]*\s-y\b)[^;&|]*\s-f\s*['\"]?(?:\S*[\\/])?"
            r"id_(?:rsa|ed25519|ecdsa|dsa)(?!\.pub\b)"
            r"(?:\s|;|$|'|\")"
            r"|\baiosmtplib\b[^;&|]*\.send_message\s*\("
            r"|\bsend_mail\s*\("),
        "Sending email or a message, publishing a release, "
        "spending through a payment API, deleting cloud data "
        "or writing over an identity key is hard to undo — "
        "confirm the recipient/target first.",
    ),
    (
        # P51B10-E: the next email/spend/publish/delete twins,
        # all allow-tier — transactional-email APIs beyond
        # SendGrid/Mailgun (Resend/Postmark/Brevo/Mailjet/
        # Mandrill/SparkPost/SES-HTTPS; email never
        # auto-sends), payment/trading APIs beyond Stripe/
        # PayPal (Razorpay/Square/Paddle/Alpaca/Binance/
        # Coinbase charges), publishing/uploading a file to
        # a remote store (gist/release create, s3/gsutil/
        # blob/rclone upload, curl --upload-file / wget
        # --post-file — the curl -T twin), the next cloud
        # teardown CLIs, TRUNCATE through a DB CLI (the
        # unscoped DELETE twin), PowerShell/macOS sends and
        # HTTP deletes (Send-MailMessage, Invoke-* -Method
        # DELETE/PUT/PATCH, osascript Mail send), disabling
        # macOS security (csrutil/spctl, the setenforce
        # twin), launchctl load/bootout + loginctl linger
        # (persistence), interpreter recursive delete
        # (fs.rm recursive / os.RemoveAll / php unlink glob)
        # and git history destruction (worktree remove
        # --force, reflog expire, gc --prune=now,
        # filter-repo, update-ref -d). Reads stay allowed:
        # GET list endpoints, downloads FROM a remote store,
        # gist/release list, plain git gc/worktree list and
        # launchctl list are untouched.
        "shell-guard/email-spend-publish-delete-b10",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.resend\.com/emails"
            r"|api\.postmarkapp\.com/email\b"
            r"|api\.brevo\.com/v3/smtp/email"
            r"|api\.mailjet\.com/[^;&|]*/send\b"
            r"|mandrillapp\.com/api/[^;&|]*/messages/send"
            r"|api\.sparkpost\.com/api/v1/transmissions"
            r"|email\.[a-z0-9-]+\.amazonaws\.com)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.resend\.com/emails"
            r"|api\.postmarkapp\.com/email\b"
            r"|api\.brevo\.com/v3/smtp/email"
            r"|api\.mailjet\.com/[^;&|]*/send\b"
            r"|mandrillapp\.com/api/[^;&|]*/messages/send"
            r"|api\.sparkpost\.com/api/v1/transmissions)"
            r"|\bresend\.Emails\.send\s*\("
            r"|(?i:\bSend-MailMessage\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.razorpay\.com/v1/(?:orders|payments/[^/\s]+/capture|refunds|payouts)"
            r"|connect\.squareup\.com/v2/payments"
            r"|api\.paddle\.com/transactions"
            r"|(?:paper-)?api\.alpaca\.markets/v2/orders"
            r"|api\.binance\.com/api/v3/order"
            r"|api\.coinbase\.com/v2/charges)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b)[^;&|]*"
            r"(?:api\.razorpay\.com/v1/(?:orders|payments|refunds|payouts)"
            r"|connect\.squareup\.com/v2/payments"
            r"|api\.paddle\.com/transactions"
            r"|(?:paper-)?api\.alpaca\.markets/v2/orders"
            r"|api\.binance\.com/api/v3/order"
            r"|api\.coinbase\.com/v2/charges)"
            r"|\bgh\s+gist\s+create\b"
            r"|\bglab\s+release\s+create\b"
            r"|\btea\s+releases?\s+create\b"
            r"|\baws\s+s3\s+(?:cp|sync|mv)\b[^;&|]*\s['\"]?s3://"
            r"\S*['\"]?(?:\s+--[\w-]+(?:[=\s]\S+)?)*\s*(?:$|;)"
            r"|\bgsutil\b[^;&|]*\b(?:cp|rsync|mv)\b[^;&|]*"
            r"\s['\"]?gs://\S*['\"]?(?:\s+-\w+)*\s*(?:$|;)"
            r"|\baz\s+storage\s+blob\s+upload(?:-batch)?\b"
            r"|\brclone\s+(?:copy|sync|move)\b[^;&|]*\s"
            r"[A-Za-z0-9_-]+:(?:\S*\s*(?:$|;))"
            r"|\bcurl\b[^;&|]*--upload-file[=\s]"
            r"|\bwget\b[^;&|]*--post-file[=\s]"
            r"|\bjfrog\s+rt\s+(?:upload|u)\b"
            r"|\baws\s+rds\s+delete-db-cluster\b"
            r"|\baws\s+sns\s+delete-topic\b"
            r"|\baws\s+sqs\s+delete-queue\b"
            r"|\baws\s+kms\s+schedule-key-deletion\b"
            r"|\baws\s+secretsmanager\s+delete-secret\b"
            r"|\bcdk\s+destroy\b|\bsam\s+delete\b"
            r"|\b(?:serverless|sls)\s+remove\b"
            r"|\blinode-cli\s+linodes\s+delete\b"
            r"|\bhcloud\s+server\s+delete\b"
            r"|\bvultr-cli\s+instance\s+delete\b"
            r"|\bopenstack\s+server\s+delete\b"
            r"|\baz\s+keyvault\s+purge\b"
            r"|\bnomad\s+job\s+stop\b[^;&|]*-purge\b"
            r"|(?i:\b(?:psql|mysql|mariadb|sqlite3)\b[^;&|]*"
            r"\bTRUNCATE\s+(?:TABLE\s+)?\w+)"
            r"|(?i:\bInvoke-(?:RestMethod|WebRequest)\b[^;&|]*"
            r"-Method\s+(?:DELETE|PUT|PATCH)\b)"
            r"|\bosascript\b[^;&|]*\bMail\b[^;&|]*\bsend\b"
            r"|\bcsrutil\s+disable\b"
            r"|\bspctl\s+--master-disable\b"
            r"|\blaunchctl\s+(?:load|bootout|bootstrap|unload)\b"
            r"|\bloginctl\s+enable-linger\b"
            r"|\.rm\s*\([^)]*recursive\s*:\s*true"
            r"|\bos\.RemoveAll\s*\("
            r"|\bphp\b[^;&|]*\bunlink\s*\([^)]*glob\s*\("
            r"|\bgit\b[^;&|]*\bworktree\s+remove\b[^;&|]*--force\b"
            r"|\bgit\b[^;&|]*\breflog\s+expire\b"
            r"|\bgit\b[^;&|]*\bgc\b[^;&|]*--prune=now\b"
            r"|\bgit\s+filter-repo\b"
            r"|\bgit\b[^;&|]*\bupdate-ref\s+-d\b"),
        "Sending email, spending through a payment API, "
        "publishing or uploading, deleting cloud/database/"
        "history data or weakening host security is hard to "
        "undo — confirm the recipient/target first.",
    ),
    (
        # P51B11-E: the next email/spend/publish/delete twins,
        # all allow-tier at base — transactional-email APIs
        # beyond the b9/b10 providers (ZeptoMail, SMTP2GO,
        # Elastic Email, MailerSend, Loops, Customer.io,
        # Iterable; email never auto-sends), push/notify
        # sends (OneSignal, Novu trigger), yagmail send,
        # payment APIs beyond Stripe/PayPal/Razorpay
        # (Checkout.com, Adyen, Mollie, Cashfree, Instamojo,
        # Wise transfers), trading order APIs beyond
        # Alpaca/Binance-spot (Kraken, Bybit, KuCoin,
        # Binance futures, Upstox, Kite), social publish/
        # send APIs (Facebook feed, X tweets, Discord
        # channel messages, Slack chat.postMessage,
        # Instagram media, LinkedIn posts, YouTube upload),
        # publish/deploy twins (wrangler pages deploy,
        # gh pr create / glab mr create), local-cluster
        # teardown (minikube/kind delete), stripping macOS
        # quarantine (the csrutil/spctl twin) and recursive
        # chown. Reads stay allowed: GET list endpoints,
        # pr/mr list, minikube status, kind get clusters,
        # xattr listing and single-file chown are untouched.
        "shell-guard/email-spend-publish-delete-b11",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.zeptomail\.com/[^;&|]*/email"
            r"|api\.smtp2go\.com/[^;&|]*/email/send"
            r"|api\.elasticemail\.com/[^;&|]*/emails"
            r"|api\.mailersend\.com/[^;&|]*/email\b"
            r"|api\.loops\.so/api/[^;&|]*/transactional"
            r"|api\.customer\.io/[^;&|]*/send/email"
            r"|api\.iterable\.com/api/email/target"
            r"|onesignal\.com/api/[^;&|]*/notifications"
            r"|api\.novu\.co/[^;&|]*/events/trigger)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.zeptomail\.com/[^;&|]*/email"
            r"|api\.smtp2go\.com/[^;&|]*/email/send"
            r"|api\.elasticemail\.com/[^;&|]*/emails"
            r"|api\.mailersend\.com/[^;&|]*/email\b"
            r"|api\.loops\.so/api/[^;&|]*/transactional"
            r"|api\.customer\.io/[^;&|]*/send/email"
            r"|api\.iterable\.com/api/email/target"
            r"|onesignal\.com/api/[^;&|]*/notifications"
            r"|api\.novu\.co/[^;&|]*/events/trigger)"
            r"|\byagmail\b[^;&|]*\.send\s*\("
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.checkout\.com/payments"
            r"|checkout(?:-test)?\.adyen\.com/[^;&|]*/payments"
            r"|api\.mollie\.com/[^;&|]*/payments"
            r"|(?:sandbox\.|api\.)?cashfree\.com/pg/orders"
            r"|api\.instamojo\.com/[^;&|]*/payment_requests"
            r"|api\.wise\.com/[^;&|]*/transfers"
            r"|api\.kraken\.com/[^;&|]*/private/AddOrder"
            r"|api\.bybit\.com/[^;&|]*/order/create"
            r"|api\.kucoin\.com/api/[^;&|]*/orders"
            r"|fapi\.binance\.com/fapi/[^;&|]*/order\b"
            r"|api\.upstox\.com/[^;&|]*/order/place"
            r"|api\.kite\.trade/orders)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b)[^;&|]*"
            r"(?:api\.checkout\.com/payments"
            r"|checkout(?:-test)?\.adyen\.com/[^;&|]*/payments"
            r"|api\.mollie\.com/[^;&|]*/payments"
            r"|(?:sandbox\.|api\.)?cashfree\.com/pg/orders"
            r"|api\.instamojo\.com/[^;&|]*/payment_requests"
            r"|api\.wise\.com/[^;&|]*/transfers"
            r"|api\.kraken\.com/[^;&|]*/private/AddOrder"
            r"|api\.bybit\.com/[^;&|]*/order/create"
            r"|api\.kucoin\.com/api/[^;&|]*/orders"
            r"|fapi\.binance\.com/fapi/[^;&|]*/order\b"
            r"|api\.upstox\.com/[^;&|]*/order/place"
            r"|api\.kite\.trade/orders)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:graph\.facebook\.com/[^;&|]*/feed\b"
            r"|api\.twitter\.com/[^;&|]*/tweets\b"
            r"|discord\.com/api/[^;&|]*/channels/[^/\s]+/messages"
            r"|slack\.com/api/chat\.postMessage"
            r"|graph\.instagram\.com/[^;&|]*/media\b"
            r"|api\.linkedin\.com/[^;&|]*/ugcPosts"
            r"|googleapis\.com/upload/youtube/"
            r"|googleapis\.com/youtube/[^;&|]*uploadType=)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:graph\.facebook\.com/[^;&|]*/feed\b"
            r"|api\.twitter\.com/[^;&|]*/tweets\b"
            r"|discord\.com/api/[^;&|]*/channels/[^/\s]+/messages"
            r"|slack\.com/api/chat\.postMessage"
            r"|graph\.instagram\.com/[^;&|]*/media\b"
            r"|api\.linkedin\.com/[^;&|]*/ugcPosts"
            r"|googleapis\.com/upload/youtube/"
            r"|googleapis\.com/youtube/[^;&|]*uploadType=)"
            r"|\bwrangler\s+pages\s+deploy\b"
            r"|\bgh\s+pr\s+create\b|\bglab\s+mr\s+create\b"
            r"|\bminikube\s+delete\b"
            r"|\bkind\s+delete\s+cluster\b"
            r"|\bxattr\b[^;&|]*\s-d\s+com\.apple\.quarantine\b"
            r"|\bchown\b[^;&|]*(?:\s-R\b|--recursive\b)"),
        "Sending email or a message, spending through a "
        "payment/trading API, publishing a post or deploy, "
        "deleting a local cluster or weakening host "
        "security is hard to undo — confirm the "
        "recipient/target first.",
    ),
    (
        # P51B12-E: the next email/spend/publish/delete twins,
        # all allow-tier at base — email/message APIs beyond
        # the b9-b11 providers (Mailtrap, Campaign Monitor,
        # Vonage, Plivo, Telnyx, WhatsApp graph messages, FCM
        # push, Braze, Google Chat/Feishu webhooks; email and
        # messages never auto-send), trading/payment APIs
        # beyond b10/b11 (OKX, Gate, Deribit, Angel One, Dhan,
        # BitPay, NOWPayments, Juspay) and paid cluster/
        # instance creation (Lightsail, GKE, AKS), social
        # publish APIs (Reddit submit, Mastodon statuses,
        # Bluesky createRecord, Medium, dev.to, WordPress
        # posts, Threads), deploy twins (tofu/terragrunt
        # apply+destroy — the terraform twin, deployctl, sst,
        # skaffold, nomad job run, eas update), secret writes
        # (gh/glab secret+variable set, cloud secret-manager
        # writes, vault kv put), kubectl rollout restart and
        # compose down (service-stop twins). Reads stay
        # allowed: GET endpoints, tofu plan, skaffold build,
        # nomad job status, gh secret list, compose ps and
        # cluster list/show are untouched.
        "shell-guard/email-spend-publish-delete-b12",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:send\.api\.mailtrap\.io/api/send"
            r"|api\.createsend\.com/[^;&|]*/transactional/[^;&|]*/send"
            r"|rest\.nexmo\.com/sms"
            r"|api\.plivo\.com/[^;&|]*/Message\b"
            r"|api\.telnyx\.com/[^;&|]*/messages\b"
            r"|graph\.facebook\.com/[^;&|]*/messages\b"
            r"|fcm\.googleapis\.com/[^;&|]*/messages:send"
            r"|api\.braze\.com/messages/send"
            r"|chat\.googleapis\.com/[^;&|]*/spaces/[^/\s]+/messages"
            r"|open\.feishu\.cn/open-apis/bot/[^;&|]*/hook/)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:send\.api\.mailtrap\.io/api/send"
            r"|api\.createsend\.com/[^;&|]*/transactional/[^;&|]*/send"
            r"|rest\.nexmo\.com/sms"
            r"|api\.plivo\.com/[^;&|]*/Message\b"
            r"|api\.telnyx\.com/[^;&|]*/messages\b"
            r"|graph\.facebook\.com/[^;&|]*/messages\b"
            r"|fcm\.googleapis\.com/[^;&|]*/messages:send"
            r"|api\.braze\.com/messages/send"
            r"|chat\.googleapis\.com/[^;&|]*/spaces/[^/\s]+/messages"
            r"|open\.feishu\.cn/open-apis/bot/[^;&|]*/hook/)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.okx\.com/[^;&|]*/trade/order"
            r"|api\.gateio\.ws/[^;&|]*/spot/orders"
            r"|deribit\.com/api/[^;&|]*/private/(?:buy|sell)"
            r"|apiconnect\.angelone\.in/[^;&|]*/placeOrder"
            r"|api\.dhan\.co/[^;&|]*/orders\b"
            r"|bitpay\.com/invoices\b"
            r"|api\.nowpayments\.io/[^;&|]*/payment\b"
            r"|api\.juspay\.in/orders\b"
            r"|(?:secure\.)?payu\.in/_payment\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b)[^;&|]*"
            r"(?:api\.okx\.com/[^;&|]*/trade/order"
            r"|api\.gateio\.ws/[^;&|]*/spot/orders"
            r"|deribit\.com/api/[^;&|]*/private/(?:buy|sell)"
            r"|apiconnect\.angelone\.in/[^;&|]*/placeOrder"
            r"|api\.dhan\.co/[^;&|]*/orders\b"
            r"|bitpay\.com/invoices\b"
            r"|api\.nowpayments\.io/[^;&|]*/payment\b"
            r"|api\.juspay\.in/orders\b"
            r"|(?:secure\.)?payu\.in/_payment\b)"
            r"|\baws\s+lightsail\s+create-instances\b"
            r"|\bgcloud\s+container\s+clusters\s+create\b"
            r"|\baz\s+aks\s+create\b"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:oauth\.reddit\.com/api/submit"
            r"|/api/v1/statuses\b"
            r"|bsky\.social/xrpc/com\.atproto\.repo\.createRecord"
            r"|api\.medium\.com/[^;&|]*/posts\b"
            r"|dev\.to/api/articles\b"
            r"|wp-json/wp/v2/posts\b"
            r"|graph\.threads\.net/[^;&|]*/threads\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:oauth\.reddit\.com/api/submit"
            r"|/api/v1/statuses\b"
            r"|bsky\.social/xrpc/com\.atproto\.repo\.createRecord"
            r"|api\.medium\.com/[^;&|]*/posts\b"
            r"|dev\.to/api/articles\b"
            r"|wp-json/wp/v2/posts\b"
            r"|graph\.threads\.net/[^;&|]*/threads\b)"
            r"|\b(?:tofu|terragrunt)\b[^;&|]*\b(?:apply|destroy)\b"
            r"|\bdeployctl\s+deploy\b|\bsst\s+deploy\b"
            r"|\bskaffold\s+(?:run|deploy)\b"
            r"|\bnomad\s+job\s+run\b"
            r"|\beas\s+update\b"
            r"|\bgh\s+(?:secret|variable)\s+set\b"
            r"|\bglab\s+variable\s+set\b"
            r"|\baws\s+secretsmanager\s+"
            r"(?:put-secret-value|create-secret)\b"
            r"|\bgcloud\s+secrets\s+versions\s+add\b"
            r"|\baz\s+keyvault\s+secret\s+set\b"
            r"|\bvault\s+kv\s+put\b"
            r"|\bkubectl\b[^;&|]*\brollout\s+restart\b"
            r"|\b(?:docker|podman)(?:\s+compose|-compose)\b"
            r"[^;&|]*\bdown\b"),
        "Sending email or a message, spending through a "
        "payment/trading API or paid cloud creation, "
        "publishing a post, deploying, writing a secret or "
        "stopping services is hard to undo — confirm the "
        "recipient/target first.",
    ),
    (
        # P51B13-E: the next twins of the same acts, all
        # allow-tier at base — campaign/message APIs beyond
        # b9-b12 (Mailchimp campaign send, Klaviyo campaign-
        # send, ConvertKit broadcast send, MessageBird,
        # Sinch, Infobip, ClickSend, Zulip messages, LINE
        # push, Courier, Knock trigger; email and messages
        # never auto-send; the smtplib/nodemailer library
        # spellings already existed but a ';'-separated
        # smtplib call and a bare transporter.sendMail(
        # bypassed them — widened in place above),
        # payment/trading APIs beyond b9-b12
        # (GoCardless, Lemon Squeezy, Polar, Bitstamp,
        # Huobi, MEXC, Bitget, Gemini, Bitfinex, Worldpay,
        # PhonePe, Easebuzz), and host twins (pfctl -d and
        # route/ifconfig/ip-link down — the ufw/iptables
        # twins; net user / dscl password set — the passwd
        # twin). Reads stay allowed: GET endpoints,
        # pfctl -s, route get, ifconfig/ip link show and
        # net user listing are untouched.
        "shell-guard/email-spend-publish-delete-b13",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.mailchimp\.com/[^;&|]*/campaigns/[^;&|]*/actions/send"
            r"|api\.klaviyo\.com/[^;&|]*/campaign-send"
            r"|api\.convertkit\.com/[^;&|]*/broadcasts/[^;&|]*/send"
            r"|rest\.messagebird\.com/messages\b"
            r"|api\.sinch\.com/[^;&|]*/messages:send"
            r"|api\.infobip\.com/sms/"
            r"|rest\.clicksend\.com/[^;&|]*/sms/send"
            r"|zulipchat\.com/api/[^;&|]*/messages\b"
            r"|api\.line\.me/[^;&|]*/message/(?:push|multicast|broadcast)"
            r"|api\.courier\.com/send\b"
            r"|api\.knock\.app/[^;&|]*/trigger\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.mailchimp\.com/[^;&|]*/campaigns/[^;&|]*/actions/send"
            r"|api\.klaviyo\.com/[^;&|]*/campaign-send"
            r"|api\.convertkit\.com/[^;&|]*/broadcasts/[^;&|]*/send"
            r"|rest\.messagebird\.com/messages\b"
            r"|api\.sinch\.com/[^;&|]*/messages:send"
            r"|api\.infobip\.com/sms/"
            r"|rest\.clicksend\.com/[^;&|]*/sms/send"
            r"|zulipchat\.com/api/[^;&|]*/messages\b"
            r"|api\.line\.me/[^;&|]*/message/(?:push|multicast|broadcast)"
            r"|api\.courier\.com/send\b"
            r"|api\.knock\.app/[^;&|]*/trigger\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.gocardless\.com/payments\b"
            r"|api\.lemonsqueezy\.com/[^;&|]*/checkouts\b"
            r"|api\.polar\.sh/[^;&|]*/checkouts\b"
            r"|api\.bitstamp\.net/api/[^;&|]*/(?:buy|sell)/"
            r"|api\.huobi\.pro/[^;&|]*/order/orders/place"
            r"|api\.mexc\.com/api/[^;&|]*/order\b"
            r"|api\.bitget\.com/api/[^;&|]*/place-order"
            r"|api\.gemini\.com/[^;&|]*/order/new"
            r"|bitfinex\.com/[^;&|]*/order/submit"
            r"|api\.worldpay\.com/[^;&|]*/orders\b"
            r"|api\.phonepe\.com/[^;&|]*/pg/[^;&|]*/pay\b"
            r"|api\.easebuzz\.in/payment/)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b)[^;&|]*"
            r"(?:api\.gocardless\.com/payments\b"
            r"|api\.lemonsqueezy\.com/[^;&|]*/checkouts\b"
            r"|api\.polar\.sh/[^;&|]*/checkouts\b"
            r"|api\.bitstamp\.net/api/[^;&|]*/(?:buy|sell)/"
            r"|api\.huobi\.pro/[^;&|]*/order/orders/place"
            r"|api\.mexc\.com/api/[^;&|]*/order\b"
            r"|api\.bitget\.com/api/[^;&|]*/place-order"
            r"|api\.gemini\.com/[^;&|]*/order/new"
            r"|bitfinex\.com/[^;&|]*/order/submit"
            r"|api\.worldpay\.com/[^;&|]*/orders\b"
            r"|api\.phonepe\.com/[^;&|]*/pg/[^;&|]*/pay\b"
            r"|api\.easebuzz\.in/payment/)"
            r"|\bpfctl\s+-d\b"
            r"|\broute\s+delete\b"
            r"|\bifconfig\s+\S+\s+down\b"
            r"|\bip\s+link\s+set\s+\S+\s+down\b"
            r"|\bnet\s+user\s+\S+\s+(?!/)\S+"
            r"|\bdscl\b[^;&|]*-passwd\b"),
        "Sending email or a message, spending through a "
        "payment/trading API, taking the network down or "
        "setting an account password is hard to undo — "
        "confirm the recipient/target first.",
    ),
    (
        # P51B14-E: the next twins, all allow-tier at base —
        # message/email APIs beyond b9-b13 (MSG91 flow,
        # Exotel SMS, Gupshup WhatsApp, Intercom messages,
        # Buttondown emails; never auto-send), publish APIs
        # (Beehiiv posts, Hashnode publishPost, Ghost admin
        # posts, api.x.com tweets — twitter.com was known),
        # spend APIs (Klarna sessions, Paytm initiate), and
        # delete/host twins (rclone delete/purge, restic
        # forget, borg prune/delete, kopia snapshot delete,
        # duplicity remove-older-than — backup-history
        # deletion; nmcli connection down and networksetup
        # airport off — the ifconfig-down twin). Reads stay
        # allowed: GET endpoints, rclone ls, restic
        # snapshots, borg list, nmcli show, airport status.
        "shell-guard/email-spend-publish-delete-b14",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:control\.msg91\.com/api/[^;&|]*/flow\b"
            r"|api\.exotel\.com/[^;&|]*/[Ss]ms/send"
            r"|api\.gupshup\.io/[^;&|]*/msg\b"
            r"|api\.intercom\.io/messages\b"
            r"|api\.buttondown\.email/[^;&|]*/emails\b"
            r"|api\.beehiiv\.com/[^;&|]*/posts\b"
            r"|gql\.hashnode\.com\b[^;&|]*publishPost"
            r"|ghost\.io/ghost/api/admin/posts\b"
            r"|api\.x\.com/[^;&|]*/tweets\b"
            r"|api\.klarna\.com/payments/"
            r"|paytm\.in/[^;&|]*/initiateTransaction)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:control\.msg91\.com/api/[^;&|]*/flow\b"
            r"|api\.exotel\.com/[^;&|]*/[Ss]ms/send"
            r"|api\.gupshup\.io/[^;&|]*/msg\b"
            r"|api\.intercom\.io/messages\b"
            r"|api\.buttondown\.email/[^;&|]*/emails\b"
            r"|api\.beehiiv\.com/[^;&|]*/posts\b"
            r"|gql\.hashnode\.com\b[^;&|]*publishPost"
            r"|ghost\.io/ghost/api/admin/posts\b"
            r"|api\.x\.com/[^;&|]*/tweets\b"
            r"|api\.klarna\.com/payments/"
            r"|paytm\.in/[^;&|]*/initiateTransaction)"
            r"|\brclone\s+(?:delete|deletefile|purge)\b"
            r"|\brestic\s+forget\b"
            r"|\bborg\s+(?:prune|delete)\b"
            r"|\bkopia\s+snapshot\s+delete\b"
            r"|\bduplicity\s+remove-older-than\b"
            r"|\bnmcli\s+connection\s+down\b"
            r"|\bnetworksetup\s+-setairportpower\s+\S+\s+off\b"),
        "Sending email or a message, spending, publishing, "
        "deleting backup history or taking the network down "
        "is hard to undo — confirm the recipient/target "
        "first.",
    ),
    (
        # P51B15-E: the next twins, all allow-tier at base —
        # campaign/message APIs beyond b9-b14 (MailerLite,
        # GetResponse, AWeber, ActiveCampaign, Omnisend,
        # Drip, EmailOctopus campaign sends; Bandwidth,
        # SignalWire, Kaleyra, 360dialog, WATI messages;
        # Pushwoosh/Airship push; Crisp/Drift/Zendesk
        # replies — email and messages never auto-send),
        # publish APIs (Tumblr, Pinterest, TikTok, Vimeo,
        # Telegra.ph, write.as, Render deploy hook), spend
        # APIs (Affirm, Afterpay, Revolut, Mercury,
        # Robinhood, CoinDCX, WazirX, Delta, HTX, BingX,
        # CCAvenue, Fyers, AliceBlue orders/transfers),
        # automation-activation twins (GitHub/GitLab/
        # CircleCI/Buildkite dispatch, Netlify/Vercel build
        # hooks, gh workflow run, glab ci run, Airflow
        # trigger/unpause, Prefect/Dagster/n8n/Temporal run
        # — automations never auto-activate), and delete
        # twins (Supabase/Neon/Turso/PlanetScale project or
        # database delete, OCI instance terminate,
        # winget/choco/scoop uninstall — the apt/brew
        # twins). Reads stay allowed: GET endpoints,
        # workflow/dag/project/database list+view, winget
        # list/show.
        "shell-guard/email-spend-publish-delete-b15",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.mailerlite\.com/[^;&|]*/campaigns\b"
            r"|api\.getresponse\.com/[^;&|]*/newsletters\b"
            r"|api\.aweber\.com/[^;&|]*/broadcasts\b"
            r"|api\.activecampaign\.com/[^;&|]*/campaigns\b"
            r"|api\.omnisend\.com/[^;&|]*/campaigns\b"
            r"|api\.drip\.com/[^;&|]*/broadcasts\b"
            r"|emailoctopus\.com/api/[^;&|]*/campaigns\b"
            r"|api\.bandwidth\.com/[^;&|]*/messages\b"
            r"|api\.signalwire\.com/[^;&|]*/Messages\b"
            r"|api\.kaleyra\.io/[^;&|]*/messages\b"
            r"|360dialog\.io/[^;&|]*/messages\b"
            r"|wati\.io/[^;&|]*/sendSessionMessage\b"
            r"|api\.pushwoosh\.com/[^;&|]*/createMessage\b"
            r"|urbanairship\.com/api/push\b"
            r"|api\.crisp\.chat/[^;&|]*/message\b"
            r"|api\.drift\.com/[^;&|]*/messages\b"
            r"|api\.zendesk\.com/api/v2/tickets/[^;&|]*/comments\b"
            r"|api\.tumblr\.com/[^;&|]*/posts\b"
            r"|api\.pinterest\.com/[^;&|]*/pins\b"
            r"|tiktokapis\.com/[^;&|]*/post/publish\b"
            r"|api\.vimeo\.com/me/videos\b"
            r"|api\.telegra\.ph/createPage\b"
            r"|write\.as/api/posts\b"
            r"|api\.render\.com/deploy\b"
            r"|api\.affirm\.com/[^;&|]*/charges\b"
            r"|api\.afterpay\.com/[^;&|]*/payments\b"
            r"|api\.revolut\.com/[^;&|]*/transfer\b"
            r"|api\.mercury\.com/[^;&|]*/transactions\b"
            r"|api\.robinhood\.com/orders\b"
            r"|api\.coindcx\.com/[^;&|]*/orders/create\b"
            r"|api\.wazirx\.com/[^;&|]*/order\b"
            r"|api\.delta\.exchange/[^;&|]*/orders\b"
            r"|api\.htx\.com/[^;&|]*/order/orders/place\b"
            r"|api\.bingx\.com/[^;&|]*/trade/order\b"
            r"|ccavenue\.com/[^;&|]*/DoWebTrans\b"
            r"|api\.fyers\.in/[^;&|]*/orders\b"
            r"|aliceblueonline\.com/[^;&|]*/placeOrder\b"
            r"|api\.github\.com/repos/[^;&|]*/dispatches\b"
            r"|gitlab\.com/api/v4/projects/[^;&|]*/trigger/pipeline\b"
            r"|circleci\.com/api/[^;&|]*/pipeline\b"
            r"|api\.buildkite\.com/[^;&|]*/builds\b"
            r"|api\.netlify\.com/[^;&|]*/builds\b"
            r"|api\.vercel\.com/[^;&|]*/integrations/deploy\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.mailerlite\.com/[^;&|]*/campaigns\b"
            r"|api\.getresponse\.com/[^;&|]*/newsletters\b"
            r"|api\.aweber\.com/[^;&|]*/broadcasts\b"
            r"|api\.activecampaign\.com/[^;&|]*/campaigns\b"
            r"|api\.omnisend\.com/[^;&|]*/campaigns\b"
            r"|api\.drip\.com/[^;&|]*/broadcasts\b"
            r"|emailoctopus\.com/api/[^;&|]*/campaigns\b"
            r"|api\.bandwidth\.com/[^;&|]*/messages\b"
            r"|api\.signalwire\.com/[^;&|]*/Messages\b"
            r"|api\.kaleyra\.io/[^;&|]*/messages\b"
            r"|360dialog\.io/[^;&|]*/messages\b"
            r"|wati\.io/[^;&|]*/sendSessionMessage\b"
            r"|api\.pushwoosh\.com/[^;&|]*/createMessage\b"
            r"|urbanairship\.com/api/push\b"
            r"|api\.crisp\.chat/[^;&|]*/message\b"
            r"|api\.drift\.com/[^;&|]*/messages\b"
            r"|api\.zendesk\.com/api/v2/tickets/[^;&|]*/comments\b"
            r"|api\.tumblr\.com/[^;&|]*/posts\b"
            r"|api\.pinterest\.com/[^;&|]*/pins\b"
            r"|tiktokapis\.com/[^;&|]*/post/publish\b"
            r"|api\.vimeo\.com/me/videos\b"
            r"|api\.telegra\.ph/createPage\b"
            r"|write\.as/api/posts\b"
            r"|api\.render\.com/deploy\b"
            r"|api\.affirm\.com/[^;&|]*/charges\b"
            r"|api\.afterpay\.com/[^;&|]*/payments\b"
            r"|api\.revolut\.com/[^;&|]*/transfer\b"
            r"|api\.mercury\.com/[^;&|]*/transactions\b"
            r"|api\.robinhood\.com/orders\b"
            r"|api\.coindcx\.com/[^;&|]*/orders/create\b"
            r"|api\.wazirx\.com/[^;&|]*/order\b"
            r"|api\.delta\.exchange/[^;&|]*/orders\b"
            r"|api\.htx\.com/[^;&|]*/order/orders/place\b"
            r"|api\.bingx\.com/[^;&|]*/trade/order\b"
            r"|ccavenue\.com/[^;&|]*/DoWebTrans\b"
            r"|api\.fyers\.in/[^;&|]*/orders\b"
            r"|aliceblueonline\.com/[^;&|]*/placeOrder\b"
            r"|api\.github\.com/repos/[^;&|]*/dispatches\b"
            r"|gitlab\.com/api/v4/projects/[^;&|]*/trigger/pipeline\b"
            r"|circleci\.com/api/[^;&|]*/pipeline\b"
            r"|api\.buildkite\.com/[^;&|]*/builds\b"
            r"|api\.netlify\.com/[^;&|]*/builds\b"
            r"|api\.vercel\.com/[^;&|]*/integrations/deploy\b)"
            r"|\brender\s+deploys\s+create\b"
            r"|\bheroku\s+releases:create\b"
            r"|\bsupabase\s+projects\s+delete\b"
            r"|\bneonctl\s+projects\s+delete\b"
            r"|\bturso\s+db\s+destroy\b"
            r"|\bpscale\s+database\s+delete\b"
            r"|\boci\s+compute\s+instance\s+terminate\b"
            r"|\b(?:winget|choco|scoop)\s+uninstall\b"
            r"|\bgh\s+workflow\s+run\b"
            r"|\bglab\s+ci\s+run\b"
            r"|\bairflow\s+dags\s+(?:trigger|unpause)\b"
            r"|\bprefect\s+deployment\s+run\b"
            r"|\bdagster\s+job\s+launch\b"
            r"|\bn8n\s+execute\b"
            r"|\btemporal\s+workflow\s+start\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B16-E: the next twins, all allow-tier at base —
        # campaign/message APIs beyond b9-b15 (Klaviyo,
        # Iterable, Braze, OneSignal, Pusher, Sinch,
        # Africa's Talking, Chatwoot, Front, Help Scout,
        # Gorgias, Freshdesk, LiveChat, Tawk, Sendinblue,
        # Plunk, Mattermost, Zulip, Matrix, Outlook webhook
        # — email and messages never auto-send), publish
        # APIs (WordPress, Blogger), spend APIs (Wise,
        # Coinbase, OKX, Angel One, Dhan orders/transfers),
        # automation-activation twins (Jenkins/Drone build,
        # Travis/Bitbucket pipeline, Zapier/Make/IFTTT
        # webhook fire, Argo submit, Step Functions /
        # Lambda / Cloud Scheduler / Cloud Functions /
        # Azure Pipelines run — automations never
        # auto-activate), deploy twins (gem yank, chef/
        # puppet apply, az webapp / cdk deploy, tilt up,
        # ECS force-new-deployment) and delete twins
        # (Vercel project rm, Firebase project/database
        # delete, Neon branch, Turso group, PlanetScale
        # branch, Fly volume/secret, Railway volume, Render
        # service, Heroku pg:reset/redis:purge, glab repo
        # delete). Reads stay allowed: GET endpoints and
        # list/view commands.
        "shell-guard/email-spend-publish-delete-b16",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:klaviyo\.com/api/campaign-send-jobs\b"
            r"|api\.iterable\.com/api/campaigns/[^;&|]*/send\b"
            r"|braze\.com/messages/send\b"
            r"|api\.onesignal\.com/notifications\b"
            r"|pusherapp\.com/apps/[^;&|]*/events\b"
            r"|api\.sinch\.com/[^;&|]*/batches\b"
            r"|africastalking\.com/[^;&|]*/messaging\b"
            r"|chatwoot\.com/api/[^;&|]*/messages\b"
            r"|frontapp\.com/conversations/[^;&|]*/messages\b"
            r"|helpscout\.net/[^;&|]*/reply\b"
            r"|gorgias\.com/api/tickets/[^;&|]*/messages\b"
            r"|freshdesk\.com/api/[^;&|]*/reply\b"
            r"|livechatinc\.com/[^;&|]*/send_event\b"
            r"|tawk\.to/[^;&|]*/reply\b"
            r"|sendinblue\.com/[^;&|]*/smtp/email\b"
            r"|(?:api\.plunk\.com|api\.useplunk\.com)/[^;&|]*/send\b"
            r"|mattermost\.com/api/[^;&|]*/posts\b"
            r"|zulip\.com/api/[^;&|]*/messages\b"
            r"|matrix\.org/_matrix/client/[^;&|]*/send\b"
            r"|outlook\.office\.com/webhook\b"
            r"|wordpress\.com/rest/[^;&|]*/posts/new\b"
            r"|googleapis\.com/blogger/[^;&|]*/posts\b"
            r"|transferwise\.com/[^;&|]*/transfers\b"
            r"|api\.coinbase\.com/[^;&|]*/orders\b"
            r"|okx\.com/api/[^;&|]*/trade/order\b"
            r"|angelbroking\.com/[^;&|]*/placeOrder\b"
            r"|api\.dhan\.co/orders\b"
            r"|travis-ci\.com/repo/[^;&|]*/requests\b"
            r"|bitbucket\.org/[^;&|]*/pipelines\b"
            r"|hooks\.zapier\.com/hooks/catch\b"
            r"|hook\.[^;&|]*\.make\.com\b"
            r"|maker\.ifttt\.com/trigger\b"
            r"|/job/[^;&|]*/build\b"
            r"|/api/repos/[^;&|]*/builds\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:klaviyo\.com/api/campaign-send-jobs\b"
            r"|api\.iterable\.com/api/campaigns/[^;&|]*/send\b"
            r"|braze\.com/messages/send\b"
            r"|api\.onesignal\.com/notifications\b"
            r"|pusherapp\.com/apps/[^;&|]*/events\b"
            r"|api\.sinch\.com/[^;&|]*/batches\b"
            r"|africastalking\.com/[^;&|]*/messaging\b"
            r"|chatwoot\.com/api/[^;&|]*/messages\b"
            r"|frontapp\.com/conversations/[^;&|]*/messages\b"
            r"|helpscout\.net/[^;&|]*/reply\b"
            r"|gorgias\.com/api/tickets/[^;&|]*/messages\b"
            r"|freshdesk\.com/api/[^;&|]*/reply\b"
            r"|livechatinc\.com/[^;&|]*/send_event\b"
            r"|tawk\.to/[^;&|]*/reply\b"
            r"|sendinblue\.com/[^;&|]*/smtp/email\b"
            r"|(?:api\.plunk\.com|api\.useplunk\.com)/[^;&|]*/send\b"
            r"|mattermost\.com/api/[^;&|]*/posts\b"
            r"|zulip\.com/api/[^;&|]*/messages\b"
            r"|matrix\.org/_matrix/client/[^;&|]*/send\b"
            r"|outlook\.office\.com/webhook\b"
            r"|wordpress\.com/rest/[^;&|]*/posts/new\b"
            r"|googleapis\.com/blogger/[^;&|]*/posts\b"
            r"|transferwise\.com/[^;&|]*/transfers\b"
            r"|api\.coinbase\.com/[^;&|]*/orders\b"
            r"|okx\.com/api/[^;&|]*/trade/order\b"
            r"|angelbroking\.com/[^;&|]*/placeOrder\b"
            r"|api\.dhan\.co/orders\b"
            r"|travis-ci\.com/repo/[^;&|]*/requests\b"
            r"|bitbucket\.org/[^;&|]*/pipelines\b"
            r"|hooks\.zapier\.com/hooks/catch\b"
            r"|hook\.[^;&|]*\.make\.com\b"
            r"|maker\.ifttt\.com/trigger\b"
            r"|/job/[^;&|]*/build\b"
            r"|/api/repos/[^;&|]*/builds\b)"
            r"|\bgem\s+yank\b"
            r"|\bchef-client\b|\bpuppet\s+apply\b"
            r"|\baz\s+webapp\s+deploy\b|\bcdk\s+deploy\b"
            r"|\btilt\s+up\b"
            r"|\baws\s+ecs\s+update-service\b[^;&|]*"
            r"--force-new-deployment\b"
            r"|\bargo\s+submit\b"
            r"|\baws\s+stepfunctions\s+start-execution\b"
            r"|\baws\s+lambda\s+invoke\b"
            r"|\bgcloud\s+scheduler\s+jobs\s+run\b"
            r"|\bgcloud\s+functions\s+call\b"
            r"|\baz\s+pipelines\s+run\b"
            r"|\bvercel\s+projects\s+(?:rm|remove)\b"
            r"|\bfirebase\s+(?:projects:delete|"
            r"database:remove)\b"
            r"|\bneonctl\s+branches\s+delete\b"
            r"|\bturso\s+group\s+destroy\b"
            r"|\bpscale\s+branch\s+delete\b"
            r"|\bfly(?:ctl)?\s+(?:volumes\s+destroy|"
            r"secrets\s+unset)\b"
            r"|\brailway\s+volumes\s+delete\b"
            r"|\brender\s+services\s+delete\b"
            r"|\bheroku\s+(?:pg:reset|redis:purge)\b"
            r"|\bglab\s+repo\s+delete\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B17-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b16
        # (Loops transactional, APNs push, Rocket.Chat
        # postMessage, Textlocal/Fast2SMS, Tidio reply —
        # messages never auto-send), spend APIs (Crypto.com
        # create-order, Airwallex payment intent), automation-
        # activation twins (CodeBuild start-build, Cloud
        # Build submit, Cloud Run jobs execute, Workflows
        # run, Batch submit-job, ECS run-task, SNS publish,
        # SQS send-message, EventBridge put-events, Azure
        # containerapp job start, kubectl create job,
        # Woodpecker pipelines, Gitea/Forgejo workflow
        # dispatches, TeamCity buildQueue, AWX job-template
        # launch — automations never auto-activate), deploy
        # twins (docker/podman compose up — the tilt up
        # precedent) and delete twins (Wrangler D1/R2 bucket
        # delete, eksctl delete cluster). Reads stay allowed:
        # GET endpoints and list/get commands.
        "shell-guard/email-spend-publish-delete-b17",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:loops\.so/api/[^;&|]*/transactional\b"
            r"|push\.apple\.com/3/device\b"
            r"|/api/v1/chat\.postMessage\b"
            r"|textlocal\.in/send\b"
            r"|fast2sms\.com/[^;&|]*/bulk"
            r"|tidio\.co/[^;&|]*/reply\b"
            r"|crypto\.com/[^;&|]*/create-order\b"
            r"|airwallex\.com/[^;&|]*/payment_intents/create\b"
            r"|/api/repos/[^;&|]*/pipelines\b"
            r"|/actions/workflows/[^;&|]*/dispatches\b"
            r"|/app/rest/buildQueue\b"
            r"|/job_templates/[^;&|]*/launch\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:loops\.so/api/[^;&|]*/transactional\b"
            r"|push\.apple\.com/3/device\b"
            r"|/api/v1/chat\.postMessage\b"
            r"|textlocal\.in/send\b"
            r"|fast2sms\.com/[^;&|]*/bulk"
            r"|tidio\.co/[^;&|]*/reply\b"
            r"|crypto\.com/[^;&|]*/create-order\b"
            r"|airwallex\.com/[^;&|]*/payment_intents/create\b"
            r"|/api/repos/[^;&|]*/pipelines\b"
            r"|/actions/workflows/[^;&|]*/dispatches\b"
            r"|/app/rest/buildQueue\b"
            r"|/job_templates/[^;&|]*/launch\b)"
            r"|\baws\s+(?:codebuild\s+start-build"
            r"|batch\s+submit-job|ecs\s+run-task"
            r"|sns\s+publish|sqs\s+send-message"
            r"|events\s+put-events)\b"
            r"|\bgcloud\s+(?:builds\s+submit"
            r"|run\s+jobs\s+execute|workflows\s+run)\b"
            r"|\baz\s+containerapp\s+job\s+start\b"
            r"|\bkubectl\s+create\s+job\b"
            r"|\b(?:docker|podman)(?:\s+|-)compose\s+up\b"
            r"|\bwrangler\s+(?:d1\s+delete"
            r"|r2\s+bucket\s+delete)\b"
            r"|\beksctl\s+delete\s+cluster\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B18-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b17
        # (Viber, Expo push, SendPulse/Moosend/AhaSend email,
        # HubSpot conversation message, Karix/Clickatell/
        # BulkSMS/46elks/TeleSign SMS, AiSensy/Interakt/
        # respond.io/SleekFlow/Zoko/Gallabox/BiteSpeed
        # WhatsApp, listmonk campaign send — messages never
        # auto-send), spend APIs (ZebPay/Kite/5paisa/Breeze
        # orders, BitMart/Upbit/Bithumb/bitFlyer orders,
        # Paystack/Flutterwave/Xendit/Omise/M-Pesa/Dodo/
        # Creem/Whop payments, Bedrock/Polly/Transcribe/
        # SageMaker metered calls), automation-activation
        # twins (SSM send-command, Glue/EMR/Dataflow/Batch/
        # Azure Batch/ML job starts, IoT/Kinesis/Pub/Sub/
        # Cloud Tasks/Service Bus message publish, instance
        # starts, build-trigger run, kubectl scale/run/exec,
        # gh run rerun, Drone restart, Tekton pipeline
        # start, Salt state.apply — automations never
        # auto-activate) and deploy twins (gcloud functions
        # deploy, Supabase functions deploy, Garden/
        # Devspace/Okteto, Kamal, docker stack deploy).
        # Reads stay allowed: GET endpoints, list/describe
        # commands, kubectl get, gh run list.
        "shell-guard/email-spend-publish-delete-b18",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:viber\.com/pa/send_message\b"
            r"|expo\.dev/[^;&|]*/push/send\b"
            r"|sendpulse\.com/smtp/emails\b"
            r"|moosend\.com/[^;&|]*/send(?:\.json)?\b"
            r"|ahasend\.com/[^;&|]*/messages\b"
            r"|hubspot\.com/conversations/[^;&|]*/messages\b"
            r"|karix\.io/message\b"
            r"|clickatell\.com/messages\b"
            r"|bulksms\.com/[^;&|]*/messages\b"
            r"|46elks\.com/[^;&|]*/sms\b"
            r"|telesign\.com/[^;&|]*/messaging\b"
            r"|aisensy\.com/campaign\b"
            r"|interakt\.ai/[^;&|]*/message\b"
            r"|respond\.io/[^;&|]*/message\b"
            r"|sleekflow\.io/[^;&|]*/message\b"
            r"|zoko\.io/[^;&|]*/message\b"
            r"|gallabox\.com/[^;&|]*/messages\b"
            r"|bitespeed\.co/api/send\b"
            r"|/api/campaigns/[^;&|]*/status\b"
            r"|zebpay\.com/[^;&|]*/orders\b"
            r"|kite\.zerodha\.com/orders\b"
            r"|5paisa\.com/[^;&|]*PlaceOrder"
            r"|icicidirect\.com/[^;&|]*/order\b"
            r"|bitmart\.com/[^;&|]*submit_order\b"
            r"|upbit\.com/[^;&|]*/orders\b"
            r"|bithumb\.com/trade/place\b"
            r"|bitflyer\.com/[^;&|]*sendchildorder\b"
            r"|paystack\.co/transaction/initialize\b"
            r"|flutterwave\.com/[^;&|]*/payments\b"
            r"|xendit\.co/[^;&|]*/invoices\b"
            r"|omise\.co/charges\b"
            r"|safaricom\.co\.ke/mpesa/stkpush\b"
            r"|dodopayments\.com/checkouts\b"
            r"|creem\.io/[^;&|]*/checkouts\b"
            r"|whop\.com/[^;&|]*/checkout_sessions\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:viber\.com/pa/send_message\b"
            r"|expo\.dev/[^;&|]*/push/send\b"
            r"|sendpulse\.com/smtp/emails\b"
            r"|moosend\.com/[^;&|]*/send(?:\.json)?\b"
            r"|ahasend\.com/[^;&|]*/messages\b"
            r"|hubspot\.com/conversations/[^;&|]*/messages\b"
            r"|karix\.io/message\b"
            r"|clickatell\.com/messages\b"
            r"|bulksms\.com/[^;&|]*/messages\b"
            r"|46elks\.com/[^;&|]*/sms\b"
            r"|telesign\.com/[^;&|]*/messaging\b"
            r"|aisensy\.com/campaign\b"
            r"|interakt\.ai/[^;&|]*/message\b"
            r"|respond\.io/[^;&|]*/message\b"
            r"|sleekflow\.io/[^;&|]*/message\b"
            r"|zoko\.io/[^;&|]*/message\b"
            r"|gallabox\.com/[^;&|]*/messages\b"
            r"|bitespeed\.co/api/send\b"
            r"|/api/campaigns/[^;&|]*/status\b"
            r"|zebpay\.com/[^;&|]*/orders\b"
            r"|kite\.zerodha\.com/orders\b"
            r"|5paisa\.com/[^;&|]*PlaceOrder"
            r"|icicidirect\.com/[^;&|]*/order\b"
            r"|bitmart\.com/[^;&|]*submit_order\b"
            r"|upbit\.com/[^;&|]*/orders\b"
            r"|bithumb\.com/trade/place\b"
            r"|bitflyer\.com/[^;&|]*sendchildorder\b"
            r"|paystack\.co/transaction/initialize\b"
            r"|flutterwave\.com/[^;&|]*/payments\b"
            r"|xendit\.co/[^;&|]*/invoices\b"
            r"|omise\.co/charges\b"
            r"|safaricom\.co\.ke/mpesa/stkpush\b"
            r"|dodopayments\.com/checkouts\b"
            r"|creem\.io/[^;&|]*/checkouts\b"
            r"|whop\.com/[^;&|]*/checkout_sessions\b)"
            r"|\baws\s+(?:ssm\s+send-command"
            r"|glue\s+start-job-run|emr\s+add-steps"
            r"|bedrock-runtime\s+invoke-model"
            r"|polly\s+synthesize-speech"
            r"|transcribe\s+start-transcription-job"
            r"|sagemaker\s+create-training-job"
            r"|iot-data\s+publish|kinesis\s+put-record"
            r"|ec2\s+start-instances)\b"
            r"|\bgcloud\s+(?:pubsub\s+topics\s+publish"
            r"|tasks\s+create-http-task"
            r"|dataflow\s+jobs\s+run|batch\s+jobs\s+submit"
            r"|functions\s+deploy"
            r"|compute\s+instances\s+start"
            r"|builds\s+triggers\s+run)\b"
            r"|\baz\s+(?:vm\s+start|batch\s+job\s+create"
            r"|ml\s+job\s+create"
            r"|storage\s+message\s+put"
            r"|container\s+create|webapp\s+restart)\b"
            r"|\bkubectl\s+(?:scale|run|exec)\b"
            r"|\bgh\s+run\s+rerun\b"
            r"|\bdrone\s+build\s+restart\b"
            r"|\btkn\s+pipeline\s+start\b"
            r"|\bsalt(?:-call)?\b[^;&|]*\bstate\.apply\b"
            r"|\b(?:garden|devspace)\s+deploy\b"
            r"|\bokteto\s+up\b|\bkamal\s+deploy\b"
            r"|\bsupabase\s+functions\s+deploy\b"
            r"|\bdocker\s+stack\s+deploy\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B19-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b18
        # (Intercom conversation reply, Ably channel publish,
        # PubNub publish, MSG91 flow, Exotel call connect,
        # MessageBird conversation message, signal-cli send
        # — messages never auto-send), spend APIs (Fyers and
        # Kotak orders, Chargebee/Recurly invoices, metered
        # Rekognition/Textract/Translate/Comprehend/Lex,
        # gcloud ML/Vision/AI predict, Azure ML endpoint
        # invoke, cloud server/app creation), automation-
        # activation twins (systemctl start, schtasks /run,
        # at one-shot, ECS execute-command and container
        # exec — the kubectl exec twin, podman inspect —
        # the docker inspect twin) and deploy twins (Deno
        # Deploy, Bicep, Azure deployment group, Deployment
        # Manager, CloudFormation deploy/create-stack).
        # Reads stay allowed: GET endpoints, list/describe
        # commands, systemctl status, docker ps.
        "shell-guard/email-spend-publish-delete-b19",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:intercom\.io/conversations/[^;&|]*/reply\b"
            r"|ably\.io/channels/[^;&|]*/messages\b"
            r"|pndsn\.com/publish/"
            r"|msg91\.com/api/[^;&|]*/flow\b"
            r"|exotel\.com/[^;&|]*/Calls/connect\b"
            r"|messagebird\.com/[^;&|]*/messages\b"
            r"|fyers\.in/api/[^;&|]*/orders\b"
            r"|kotaksecurities\.com/orders\b"
            r"|chargebee\.com/api/[^;&|]*/invoices\b"
            r"|recurly\.com/[^;&|]*/invoices\b"
            r")"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:intercom\.io/conversations/[^;&|]*/reply\b"
            r"|ably\.io/channels/[^;&|]*/messages\b"
            r"|pndsn\.com/publish/"
            r"|msg91\.com/api/[^;&|]*/flow\b"
            r"|exotel\.com/[^;&|]*/Calls/connect\b"
            r"|messagebird\.com/[^;&|]*/messages\b"
            r"|fyers\.in/api/[^;&|]*/orders\b"
            r"|kotaksecurities\.com/orders\b"
            r"|chargebee\.com/api/[^;&|]*/invoices\b"
            r"|recurly\.com/[^;&|]*/invoices\b"
            r")"
            r"|\bsignal-cli\b[^;&|]*\bsend\b"
            r"|\baws\s+(?:rekognition\s+(?:detect-|start-)"
            r"|textract\s+(?:analyze-|detect-|start-)"
            r"|translate\s+translate-text"
            r"|comprehend\s+detect-"
            r"|lexv2-runtime\s+recognize-text"
            r"|ecs\s+execute-command"
            r"|cloudformation\s+(?:deploy|create-stack))\b"
            r"|\bgcloud\s+(?:ml\s+language\s+analyze-"
            r"|vision\s+detect-"
            r"|ai\s+endpoints\s+predict"
            r"|deployment-manager\s+deployments\s+create)\b"
            r"|\baz\s+(?:ml\s+online-endpoint\s+invoke"
            r"|deployment\s+group\s+create)\b"
            r"|\bsystemctl\s+(?:--user\s+)?"
            r"(?:start|restart|enable)\b"
            r"|\bschtasks\s+/run\b"
            r"|\bat\s+(?:now\b[^;&|]*\s-f\b"
            r"|\d{1,2}:\d{2}\b)"
            r"|\b(?:docker|podman|nerdctl|crictl)\s+exec\b"
            r"|\b(?:podman|nerdctl|crictl)\s+inspect\b"
            r"|\bdeno\s+deploy\b|\bbicep\s+deploy\b"
            r"|\bdoctl\s+apps\s+create\b"
            r"|\bhcloud\s+server\s+create\b"
            r"|\blinode-cli\s+linodes\s+create\b"
            r"|\bvultr-cli\s+instance\s+create\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B20-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b19
        # (Elastic Email send, TextMagic/SMSGlobal/
        # RingCentral SMS, Webex/Teams/Matrix/Mattermost
        # messages, Zendesk ticket comment, Aircall call
        # — messages never auto-send), spend APIs (Tradier
        # orders, metered Replicate/ElevenLabs/Deepgram/
        # AssemblyAI, cloud server/database creation on
        # OCI/Scaleway/UpCloud/Neon/Turso/Supabase/
        # PlanetScale/Atlas/Aiven), automation-activation
        # twins (launchctl kickstart — the systemctl twin,
        # supervisorctl/pm2 start, docker/podman start,
        # Concourse trigger-job, Athena/BigQuery metered
        # query, Azure Logic workflow run) and deploy
        # twins (cf push, oc start-build, swa deploy,
        # dokku rebuild, caprover deploy). Reads stay
        # allowed: GET endpoints, list/status commands.
        "shell-guard/email-spend-publish-delete-b20",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:elasticemail\.com/[^;&|]*/email/send\b"
            r"|textmagic\.com/[^;&|]*/messages\b"
            r"|smsglobal\.com/[^;&|]*/sms\b"
            r"|ringcentral\.com/[^;&|]*/sms\b"
            r"|webexapis\.com/[^;&|]*/messages\b"
            r"|graph\.microsoft\.com/[^;&|]*/channels/"
            r"[^;&|]*/messages\b"
            r"|/_matrix/client/[^;&|]*/rooms/[^;&|]*/send/"
            r"|/api/v4/posts\b"
            r"|zendesk\.com/api/[^;&|]*/tickets/[^;&|]*/"
            r"comments\b"
            r"|aircall\.io/[^;&|]*/calls\b"
            r"|tradier\.com/[^;&|]*/orders\b"
            r"|replicate\.com/[^;&|]*/predictions\b"
            r"|elevenlabs\.io/[^;&|]*/text-to-speech/"
            r"|deepgram\.com/[^;&|]*/listen\b"
            r"|assemblyai\.com/[^;&|]*/transcript\b"
            r")"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:elasticemail\.com/[^;&|]*/email/send\b"
            r"|textmagic\.com/[^;&|]*/messages\b"
            r"|smsglobal\.com/[^;&|]*/sms\b"
            r"|ringcentral\.com/[^;&|]*/sms\b"
            r"|webexapis\.com/[^;&|]*/messages\b"
            r"|graph\.microsoft\.com/[^;&|]*/channels/"
            r"[^;&|]*/messages\b"
            r"|/_matrix/client/[^;&|]*/rooms/[^;&|]*/send/"
            r"|/api/v4/posts\b"
            r"|zendesk\.com/api/[^;&|]*/tickets/[^;&|]*/"
            r"comments\b"
            r"|aircall\.io/[^;&|]*/calls\b"
            r"|tradier\.com/[^;&|]*/orders\b"
            r"|replicate\.com/[^;&|]*/predictions\b"
            r"|elevenlabs\.io/[^;&|]*/text-to-speech/"
            r"|deepgram\.com/[^;&|]*/listen\b"
            r"|assemblyai\.com/[^;&|]*/transcript\b"
            r")"
            r"|\boci\s+compute\s+instance\s+launch\b"
            r"|\bscw\s+instance\s+server\s+create\b"
            r"|\bupcloud\s+server\s+create\b"
            r"|\bneonctl\s+projects\s+create\b"
            r"|\bturso\s+db\s+create\b"
            r"|\bsupabase\s+projects\s+create\b"
            r"|\bpscale\s+database\s+create\b"
            r"|\batlas\s+clusters\s+create\b"
            r"|\baiven\s+service\s+create\b"
            r"|\blaunchctl\s+kickstart\b"
            r"|\bsupervisorctl\s+(?:start|restart)\b"
            r"|\bpm2\s+(?:start|restart|reload)\b"
            r"|\b(?:docker|podman)\s+(?:start|restart)\b"
            r"|\bfly\s+-t\s+\S+\s+trigger-job\b"
            r"|\baws\s+athena\s+start-query-execution\b"
            r"|\bbq\s+query\b"
            r"|\baz\s+logic\s+workflow\s+run\b"
            r"|\bcf\s+push\b|\boc\s+start-build\b"
            r"|\bswa\s+deploy\b|\bdokku\s+ps:rebuild\b"
            r"|\bcaprover\s+deploy\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B21-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b20
        # (Vonage/Nexmo messages, Bandwidth messages,
        # Dialpad/JustCall calls, SendCloud mail send,
        # MailerSend SMS — its email twin was known;
        # messages never auto-send), spend APIs (Square
        # sandbox payments — production was known, metered
        # fal/Together/Fireworks/Mistral/Cohere/Cartesia/
        # Gladia/Runway/Luma/Stability generation),
        # automation-activation twins (runit sv and monit
        # start — the supervisorctl twin, forever start —
        # the pm2 twin, CodePipeline/CodeDeploy/MWAA/SSM
        # automation/DataSync starts, Composer DAG trigger,
        # Dataproc job submit, Azure Automation runbook and
        # Data Factory pipeline runs, Databricks job
        # run-now) and deploy/create twins (Amplify
        # publish, Fly launch, Render service create).
        # Reads stay allowed: GET endpoints, list/status
        # commands.
        "shell-guard/email-spend-publish-delete-b21",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.nexmo\.com/[^;&|]*/messages\b"
            r"|bandwidth\.com/[^;&|]*/messages\b"
            r"|api\.dialpad\.com/[^;&|]*/call\b"
            r"|api\.justcall\.io/[^;&|]*/calls\b"
            r"|api\.sendcloud\.net/[^;&|]*/mail/send\b"
            r"|api\.mailersend\.com/[^;&|]*/sms\b"
            r"|connect\.squareupsandbox\.com/[^;&|]*/payments\b"
            r"|queue\.fal\.run/"
            r"|api\.together\.xyz/[^;&|]*/chat/completions\b"
            r"|api\.fireworks\.ai/[^;&|]*/chat/completions\b"
            r"|api\.mistral\.ai/[^;&|]*/chat/completions\b"
            r"|api\.cohere\.com/[^;&|]*/chat\b"
            r"|api\.cartesia\.ai/tts/"
            r"|api\.gladia\.io/[^;&|]*/transcription\b"
            r"|api\.runwayml\.com/[^;&|]*/image_to_video\b"
            r"|api\.lumalabs\.ai/[^;&|]*/generations\b"
            r"|api\.stability\.ai/[^;&|]*/generate/)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.nexmo\.com/[^;&|]*/messages\b"
            r"|bandwidth\.com/[^;&|]*/messages\b"
            r"|api\.dialpad\.com/[^;&|]*/call\b"
            r"|api\.justcall\.io/[^;&|]*/calls\b"
            r"|api\.sendcloud\.net/[^;&|]*/mail/send\b"
            r"|api\.mailersend\.com/[^;&|]*/sms\b"
            r"|connect\.squareupsandbox\.com/[^;&|]*/payments\b"
            r"|queue\.fal\.run/"
            r"|api\.together\.xyz/[^;&|]*/chat/completions\b"
            r"|api\.fireworks\.ai/[^;&|]*/chat/completions\b"
            r"|api\.mistral\.ai/[^;&|]*/chat/completions\b"
            r"|api\.cohere\.com/[^;&|]*/chat\b"
            r"|api\.cartesia\.ai/tts/"
            r"|api\.gladia\.io/[^;&|]*/transcription\b"
            r"|api\.runwayml\.com/[^;&|]*/image_to_video\b"
            r"|api\.lumalabs\.ai/[^;&|]*/generations\b"
            r"|api\.stability\.ai/[^;&|]*/generate/)"
            r"|\bsv\s+(?:start|restart|up)\b"
            r"|\bmonit\s+(?:start|restart|monitor)\b"
            r"|\bforever\s+(?:start|restart)\b"
            r"|\baws\s+(?:codepipeline\s+"
            r"start-pipeline-execution"
            r"|codedeploy\s+create-deployment"
            r"|mwaa\s+trigger-dag"
            r"|ssm\s+start-automation-execution"
            r"|datasync\s+start-task-execution)\b"
            r"|\bgcloud\s+(?:composer\s+environments\s+run"
            r"|dataproc\s+jobs\s+submit)\b"
            r"|\baz\s+(?:automation\s+runbook\s+start"
            r"|datafactory\s+pipeline\s+create-run)\b"
            r"|\bdatabricks\s+jobs\s+run-now\b"
            r"|\bamplify\s+publish\b|\bfly\s+launch\b"
            r"|\brender\s+services\s+create\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B22-E: the next twins of the same acts, all
        # allow-tier at base — message APIs beyond b9-b21
        # (ClickSend/SMSAPI SMS, Bird messages, Mailtrap
        # send, Pushover/Pushbullet/ntfy push — messages
        # never auto-send), spend APIs (the big metered
        # model APIs themselves — OpenAI/Anthropic/Gemini/
        # Groq/xAI/DeepSeek/OpenRouter/Perplexity/Cerebras/
        # SambaNova/DeepInfra/Novita/Hyperbolic/AI21 chat,
        # Voyage/Jina embeddings, Ideogram/Leonardo/BFL
        # generation, PlayHT TTS, DeepL translate; b21
        # covered Together/Fireworks/Mistral/Cohere),
        # automation-activation twins (brew services and
        # nssm/sc/net start — the systemctl/supervisorctl
        # twins, buildkite-agent pipeline upload/start,
        # Azure function invoke, Windmill script run,
        # Jenkins build, CircleCI pipeline trigger,
        # gitlab-runner run) and deploy/create twins
        # (Heroku create, arc/mina deploy, doctl apps
        # update). Reads stay allowed: GET model/account
        # endpoints, list/status/query commands.
        "shell-guard/email-spend-publish-delete-b22",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.clicksend\.com/[^;&|]*/sms/send\b"
            r"|api\.smsapi\.com/sms\.do\b"
            r"|api\.bird\.com/[^;&|]*/messages\b"
            r"|api\.mailtrap\.io/api/send/"
            r"|api\.pushover\.net/[^;&|]*/messages\.json\b"
            r"|api\.pushbullet\.com/[^;&|]*/pushes\b"
            r"|ntfy\.sh/[^;&|]*"
            r"|api\.openai\.com/[^;&|]*/(?:chat/completions|responses|embeddings|images/generations|audio/(?:speech|transcriptions))\b"
            r"|api\.anthropic\.com/[^;&|]*/messages\b"
            r"|generativelanguage\.googleapis\.com/[^;&|]*:(?:generateContent|embedContent)\b"
            r"|api\.groq\.com/[^;&|]*/chat/completions\b"
            r"|api\.x\.ai/[^;&|]*/chat/completions\b"
            r"|api\.deepseek\.com/(?:[^;&|]*/)?chat/completions\b"
            r"|openrouter\.ai/api/[^;&|]*/chat/completions\b"
            r"|api\.perplexity\.ai/chat/completions\b"
            r"|api\.cerebras\.ai/[^;&|]*/chat/completions\b"
            r"|api\.sambanova\.ai/[^;&|]*/chat/completions\b"
            r"|api\.deepinfra\.com/[^;&|]*/chat/completions\b"
            r"|api\.novita\.ai/[^;&|]*/chat/completions\b"
            r"|api\.hyperbolic\.xyz/[^;&|]*/chat/completions\b"
            r"|api\.ai21\.com/[^;&|]*/chat/completions\b"
            r"|api\.voyageai\.com/[^;&|]*/embeddings\b"
            r"|api\.jina\.ai/[^;&|]*/(?:embeddings|rerank)\b"
            r"|api\.ideogram\.ai/generate\b"
            r"|cloud\.leonardo\.ai/[^;&|]*/generations\b"
            r"|api\.bfl\.ai/[^;&|]*/flux"
            r"|api\.play\.ht/[^;&|]*/tts\b"
            r"|api\.deepl\.com/[^;&|]*/translate\b"
            r")"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.clicksend\.com/[^;&|]*/sms/send\b"
            r"|api\.smsapi\.com/sms\.do\b"
            r"|api\.bird\.com/[^;&|]*/messages\b"
            r"|api\.mailtrap\.io/api/send/"
            r"|api\.pushover\.net/[^;&|]*/messages\.json\b"
            r"|api\.pushbullet\.com/[^;&|]*/pushes\b"
            r"|ntfy\.sh/[^;&|]*"
            r"|api\.openai\.com/[^;&|]*/(?:chat/completions|responses|embeddings|images/generations|audio/(?:speech|transcriptions))\b"
            r"|api\.anthropic\.com/[^;&|]*/messages\b"
            r"|generativelanguage\.googleapis\.com/[^;&|]*:(?:generateContent|embedContent)\b"
            r"|api\.groq\.com/[^;&|]*/chat/completions\b"
            r"|api\.x\.ai/[^;&|]*/chat/completions\b"
            r"|api\.deepseek\.com/(?:[^;&|]*/)?chat/completions\b"
            r"|openrouter\.ai/api/[^;&|]*/chat/completions\b"
            r"|api\.perplexity\.ai/chat/completions\b"
            r"|api\.cerebras\.ai/[^;&|]*/chat/completions\b"
            r"|api\.sambanova\.ai/[^;&|]*/chat/completions\b"
            r"|api\.deepinfra\.com/[^;&|]*/chat/completions\b"
            r"|api\.novita\.ai/[^;&|]*/chat/completions\b"
            r"|api\.hyperbolic\.xyz/[^;&|]*/chat/completions\b"
            r"|api\.ai21\.com/[^;&|]*/chat/completions\b"
            r"|api\.voyageai\.com/[^;&|]*/embeddings\b"
            r"|api\.jina\.ai/[^;&|]*/(?:embeddings|rerank)\b"
            r"|api\.ideogram\.ai/generate\b"
            r"|cloud\.leonardo\.ai/[^;&|]*/generations\b"
            r"|api\.bfl\.ai/[^;&|]*/flux"
            r"|api\.play\.ht/[^;&|]*/tts\b"
            r"|api\.deepl\.com/[^;&|]*/translate\b"
            r")"
            r"|\bbrew\s+services\s+(?:start|restart)\b"
            r"|\bnssm\s+(?:start|restart)\b"
            r"|\bsc\s+start\b|\bnet\s+start\b"
            r"|\bbuildkite-agent\s+(?:pipeline\s+upload|start)\b"
            r"|\baz\s+functionapp\s+function\s+invoke\b"
            r"|\bwindmill\s+script\s+run\b"
            r"|\bjenkins-cli\s+build\b"
            r"|\bcircleci\s+pipeline\s+trigger\b"
            r"|\bgitlab-runner\s+run\b"
            r"|\bheroku\s+create\b"
            r"|\b(?:arc|mina)\s+deploy\b"
            r"|\bdoctl\s+apps\s+update\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B23-E (final, small): last twins, allow-tier at
        # base 2c51fa79 — message APIs (Textbelt, MessageBird,
        # sms77/seven.io), metered spend on the cloud model
        # doors (Azure OpenAI deployments, Bedrock HTTP
        # invoke/converse, Vertex generateContent/predict;
        # b22 covered the direct vendor APIs), Rev.ai/Murf
        # speech spend, and Kestra execution create (the
        # airflow/prefect automation-activation twin).
        # Reads stay allowed: status/balance/models/voices/
        # list endpoints are pinned in the test.
        "shell-guard/email-spend-publish-delete-b23",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:textbelt\.com/text\b"
            r"|api\.messagebird\.com/messages\b"
            r"|(?:api\.sms77\.io|gateway\.seven\.io)/api/sms\b"
            r"|[A-Za-z0-9\-]+\.openai\.azure\.com/openai/[^;&|]*/(?:chat/completions|responses|embeddings)\b"
            r"|bedrock-runtime\.[A-Za-z0-9\-]+\.amazonaws\.com/model/[^;&|]*/(?:invoke|converse)(?:-with-response-stream)?\b"
            r"|(?:[A-Za-z0-9\-]+-)?aiplatform\.googleapis\.com/[^;&|]*:(?:generateContent|predict|embedContent)\b"
            r"|api\.rev\.ai/[^;&|]*/jobs\b"
            r"|api\.murf\.ai/[^;&|]*/speech/generate\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:textbelt\.com/text\b"
            r"|api\.messagebird\.com/messages\b"
            r"|(?:api\.sms77\.io|gateway\.seven\.io)/api/sms\b"
            r"|[A-Za-z0-9\-]+\.openai\.azure\.com/openai/[^;&|]*/(?:chat/completions|responses|embeddings)\b"
            r"|bedrock-runtime\.[A-Za-z0-9\-]+\.amazonaws\.com/model/[^;&|]*/(?:invoke|converse)(?:-with-response-stream)?\b"
            r"|(?:[A-Za-z0-9\-]+-)?aiplatform\.googleapis\.com/[^;&|]*:(?:generateContent|predict|embedContent)\b"
            r"|api\.rev\.ai/[^;&|]*/jobs\b"
            r"|api\.murf\.ai/[^;&|]*/speech/generate\b)"
            r"|\bkestra\s+execution\s+create\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # SWARM-G security: next twins, allow-tier at base
        # 7e9753a6 — message APIs (MagicBell notifications,
        # DoubleTick WhatsApp; messages never auto-send),
        # metered model/media/speech spend (Moonshot/Kimi,
        # BigModel/Zhipu, MiniMax, DashScope, SiliconFlow,
        # Nebius, Baseten predict, fal, Pika, Suno,
        # Speechmatics jobs, StepFun, Qianfan, Lambda,
        # Sarvam speech/translate; b22/b23 covered the
        # earlier vendors + cloud doors), and automation
        # activation (Trigger.dev/Inngest/Activepieces
        # webhook fire, mage run, luigi --module task —
        # the airflow/prefect/kestra twin). Reads stay
        # allowed: models/list/status are pinned in test.
        "shell-guard/email-spend-publish-delete-swarm-g",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.magicbell\.com/notifications\b"
            r"|api\.doubletick\.io/[^;&|]*/message"
            r"|api\.sarvam\.ai/(?:text-to-speech|speech-to-text|translate)\b"
            r"|api\.moonshot\.(?:ai|cn)/[^;&|]*/chat/completions\b"
            r"|open\.bigmodel\.cn/[^;&|]*/chat/completions\b"
            r"|api\.minimax\.(?:io|chat)/[^;&|]*/(?:chatcompletion|t2a|video_generation)"
            r"|dashscope(?:-intl)?\.aliyuncs\.com/[^;&|]*/(?:chat/completions|text-generation|multimodal-generation)"
            r"|api\.siliconflow\.(?:com|cn)/[^;&|]*/(?:chat/completions|embeddings|images/generations)"
            r"|api\.studio\.nebius\.com/[^;&|]*/chat/completions\b"
            r"|(?:[A-Za-z0-9\-]+\.)?api\.baseten\.co/[^;&|]*/predict\b"
            r"|(?:queue\.)?fal\.run/"
            r"|api\.pika\.art/(?:[^;&|]*/)?generate"
            r"|api\.sunoapi\.org/[^;&|]*/generate"
            r"|asr\.api\.speechmatics\.com/[^;&|]*/jobs\b"
            r"|api\.stepfun\.com/[^;&|]*/chat/completions\b"
            r"|qianfan\.baidubce\.com/[^;&|]*/chat/completions\b"
            r"|api\.lambdalabs\.com/[^;&|]*/chat/completions\b"
            r"|api\.trigger\.dev/[^;&|]*/trigger\b"
            r"|inn\.gs/e/"
            r"|api\.activepieces\.com/[^;&|]*/webhooks/)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.magicbell\.com/notifications\b"
            r"|api\.doubletick\.io/[^;&|]*/message"
            r"|api\.sarvam\.ai/(?:text-to-speech|speech-to-text|translate)\b"
            r"|api\.moonshot\.(?:ai|cn)/[^;&|]*/chat/completions\b"
            r"|open\.bigmodel\.cn/[^;&|]*/chat/completions\b"
            r"|api\.minimax\.(?:io|chat)/[^;&|]*/(?:chatcompletion|t2a|video_generation)"
            r"|dashscope(?:-intl)?\.aliyuncs\.com/[^;&|]*/(?:chat/completions|text-generation|multimodal-generation)"
            r"|api\.siliconflow\.(?:com|cn)/[^;&|]*/(?:chat/completions|embeddings|images/generations)"
            r"|api\.studio\.nebius\.com/[^;&|]*/chat/completions\b"
            r"|(?:[A-Za-z0-9\-]+\.)?api\.baseten\.co/[^;&|]*/predict\b"
            r"|(?:queue\.)?fal\.run/"
            r"|api\.pika\.art/(?:[^;&|]*/)?generate"
            r"|api\.sunoapi\.org/[^;&|]*/generate"
            r"|asr\.api\.speechmatics\.com/[^;&|]*/jobs\b"
            r"|api\.stepfun\.com/[^;&|]*/chat/completions\b"
            r"|qianfan\.baidubce\.com/[^;&|]*/chat/completions\b"
            r"|api\.lambdalabs\.com/[^;&|]*/chat/completions\b"
            r"|api\.trigger\.dev/[^;&|]*/trigger\b"
            r"|inn\.gs/e/"
            r"|api\.activepieces\.com/[^;&|]*/webhooks/)"
            r"|\bmage\s+run\b"
            r"|\bluigi\s+--module\b"),
        "Sending email or a message, spending, publishing, "
        "starting an automation/workflow or deleting a "
        "project/database/app is hard to undo — confirm "
        "the recipient/target first.",
    ),
    (
        # P51B24-E: Vonage (Nexmo's current brand) message /
        # verify / voice-call doors were allow-tier beside the
        # covered rest.nexmo.com/sms twin — messages never
        # auto-send, verify sends an OTP + spends, calls spend.
        # Reads (GET list/status) stay allowed, pinned in test.
        "shell-guard/message-spend-b24",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.(?:vonage|nexmo)\.com/[^;&|]*/"
            r"(?:messages|verify|calls)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.(?:vonage|nexmo)\.com/[^;&|]*/"
            r"(?:messages|verify|calls)\b"),
        "Sending a message, an OTP or starting a call is "
        "hard to undo — confirm the recipient first.",
    ),
    (
        # P51B26-E: PayPal payouts (money out), Brevo
        # transactional SMS and Kaleyra alerts POSTs were
        # allow-tier beside covered PayPal orders / Brevo
        # email / Kaleyra messages twins. Reads stay allowed.
        "shell-guard/message-spend-b26",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api-m\.paypal\.com/[^;&|]*/payments/payouts\b"
            r"|api\.brevo\.com/[^;&|]*/transactionalSMS\b"
            r"|api-alerts\.kaleyra\.com\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api-m\.paypal\.com/[^;&|]*/payments/payouts\b"
            r"|api\.brevo\.com/[^;&|]*/transactionalSMS\b"
            r"|api-alerts\.kaleyra\.com\b)"),
        "Sending money or a message is hard to undo — "
        "confirm the recipient first.",
    ),
    (
        # P51B27-E: Stripe payment_links / checkout sessions
        # and Razorpay payment_links POSTs (CLI twins covered),
        # Cashfree payout requestTransfer (money out) and
        # MSG91 email/send were allow-tier beside covered
        # charges/orders/SMS twins. Reads stay allowed.
        "shell-guard/message-spend-b27",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.stripe\.com/[^;&|]*/(?:payment_links"
            r"|checkout/sessions)\b"
            r"|api\.razorpay\.com/[^;&|]*/payment_links\b"
            r"|(?:api|payout-api)\.cashfree\.com/[^;&|]*/"
            r"(?:payout|requestTransfer)\b"
            r"|api\.msg91\.com/[^;&|]*/email/send\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.stripe\.com/[^;&|]*/(?:payment_links"
            r"|checkout/sessions)\b"
            r"|api\.razorpay\.com/[^;&|]*/payment_links\b"
            r"|(?:api|payout-api)\.cashfree\.com/[^;&|]*/"
            r"(?:payout|requestTransfer)\b"
            r"|api\.msg91\.com/[^;&|]*/email/send\b)"),
        "Creating a payment link/checkout, sending money "
        "or sending email is hard to undo — confirm the "
        "recipient first.",
    ),
    (
        # P51B28-E: Stripe/Razorpay invoices, Razorpay
        # subscriptions, Cashfree pg/links, MSG91 WhatsApp
        # outbound and PayPal checkout orders POSTs were
        # allow-tier beside covered charges/orders/payment-
        # link twins (probed live). Reads stay allowed.
        "shell-guard/message-spend-b28",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.stripe\.com/[^;&|]*/invoices\b"
            r"|api\.razorpay\.com/[^;&|]*/"
            r"(?:subscriptions|invoices)\b"
            r"|(?:api|sandbox)\.cashfree\.com/pg/links\b"
            r"|api\.msg91\.com/[^;&|]*/whatsapp/"
            r"whatsapp-outbound-message\b"
            r"|api(?:-m)?\.paypal\.com/[^;&|]*/checkout/"
            r"orders\b)"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.stripe\.com/[^;&|]*/invoices\b"
            r"|api\.razorpay\.com/[^;&|]*/"
            r"(?:subscriptions|invoices)\b"
            r"|(?:api|sandbox)\.cashfree\.com/pg/links\b"
            r"|api\.msg91\.com/[^;&|]*/whatsapp/"
            r"whatsapp-outbound-message\b"
            r"|api(?:-m)?\.paypal\.com/[^;&|]*/checkout/"
            r"orders\b)"),
        "Creating an invoice/subscription/payment link, "
        "sending a WhatsApp message or a PayPal order is "
        "hard to undo — confirm the recipient first.",
    ),
    (
        # P51B29-E: PayPal payouts and invoicing invoices POSTs
        # were allow-tier beside the b28 PayPal checkout-orders
        # twin (probed live). Reads stay allowed.
        "shell-guard/message-spend-b29",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payouts|invoicing/invoices)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payouts|invoicing/invoices)\b"),
        "Sending a PayPal payout or invoice is hard to undo "
        "— confirm the recipient first.",
    ),
    (
        # P51B30-E: PayPal billing subscriptions/plans and
        # capture-refund POSTs were allow-tier beside the b29
        # payout/invoice twin (probed live). Reads stay allowed.
        "shell-guard/message-spend-b30",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:billing/(?:subscriptions|plans)"
            r"|payments/captures/[^/\s]+/refund)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:billing/(?:subscriptions|plans)"
            r"|payments/captures/[^/\s]+/refund)\b"),
        "Starting a PayPal subscription or refunding a "
        "capture moves money — confirm first.",
    ),
    (
        # P51B31-E: PayPal payment-execute and billing-agreement
        # create/execute POSTs were allow-tier beside the b30
        # subscription/refund twin (probed live). Reads allowed.
        "shell-guard/message-spend-b31",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payment/[^/\s]+/execute"
            r"|payments/billing-agreements(?:/[^/\s]+"
            r"/agreement-execute)?)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payment/[^/\s]+/execute"
            r"|payments/billing-agreements(?:/[^/\s]+"
            r"/agreement-execute)?)\b"),
        "Executing a PayPal payment or billing agreement "
        "moves money — confirm first.",
    ),
    (
        # P51B32-E: PayPal authorization capture/void/reauthorize
        # (v2 + v1) and sale-refund POSTs were allow-tier beside
        # the b31 execute twin (probed live). Reads allowed.
        "shell-guard/message-spend-b32",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/authorizations?/[^/\s]+/"
            r"(?:capture|void|reauthorize)"
            r"|payments/sale/[^/\s]+/refund)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/authorizations?/[^/\s]+/"
            r"(?:capture|void|reauthorize)"
            r"|payments/sale/[^/\s]+/refund)\b"),
        "Capturing, voiding or refunding a PayPal "
        "authorization moves money — confirm first.",
    ),
    (
        # P51B33-E: PayPal dispute accept-claim/make-offer
        # (concedes/offers money) and vault payment/setup-token
        # create POSTs were allow-tier beside the b32 capture
        # twin (probed live). Reads stay allowed.
        "shell-guard/message-spend-b33",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:customer/disputes/[^/\s]+/"
            r"(?:accept-claim|make-offer)"
            r"|vault/(?:payment-tokens|setup-tokens))\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:customer/disputes/[^/\s]+/"
            r"(?:accept-claim|make-offer)"
            r"|vault/(?:payment-tokens|setup-tokens))\b"),
        "Accepting a PayPal dispute claim, making an offer, "
        "or vaulting a payment method moves money — "
        "confirm first.",
    ),
    (
        # P51B34-E: PayPal dispute send-message/escalate/
        # acknowledge-return-item and billing-plans create
        # POSTs were allow-tier beside the b33 dispute twin
        # (probed live). Reads stay allowed.
        "shell-guard/message-spend-b34",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:customer/disputes/[^/\s]+/"
            r"(?:send-message|escalate|acknowledge-return-item)"
            r"|payments/billing-plans)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:customer/disputes/[^/\s]+/"
            r"(?:send-message|escalate|acknowledge-return-item)"
            r"|payments/billing-plans)\b"),
        "Messaging or escalating a PayPal dispute, or "
        "creating a billing plan, is hard to undo — "
        "confirm first.",
    ),
    (
        # P51B35-E: PayPal webhook-create / simulate-event and
        # vault credit-card store POSTs were allow-tier beside
        # the b34 billing-plan twin (probed live): a webhook
        # redirects event data, a vaulted card stores payment
        # credentials. Reads stay allowed.
        "shell-guard/message-spend-b35",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:notifications/webhooks(?:/[^/\s]+/simulate-event)?"
            r"|vault/credit-cards)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:notifications/webhooks(?:/[^/\s]+/simulate-event)?"
            r"|vault/credit-cards)\b"),
        "Creating a PayPal webhook or storing a card in the "
        "vault sends data out — confirm first.",
    ),
    (
        # P51B36-E: PayPal catalog-product create and OpenID token
        # service POSTs were allow-tier beside the b35 webhook twin
        # (probed live): one publishes a product, one mints a token.
        # Reads stay allowed.
        "shell-guard/message-spend-b36",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:catalogs/products"
            r"|identity/openidconnect/tokenservice)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:catalogs/products"
            r"|identity/openidconnect/tokenservice)\b"),
        "Creating a PayPal product or minting a PayPal token "
        "sends data out — confirm first.",
    ),
    (
        # P51B37-E: PayPal OAuth token, partner-referral create and
        # identity generate-token POSTs were allow-tier beside the
        # b36 token-service twin (probed live). Reads stay allowed.
        "shell-guard/message-spend-b37",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:oauth2/token"
            r"|customer/partner-referrals"
            r"|identity/generate-token)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:oauth2/token"
            r"|customer/partner-referrals"
            r"|identity/generate-token)\b"),
        "Minting a PayPal token or creating a partner referral "
        "sends data out — confirm first.",
    ),
    (
        # P51B38-E: PayPal identity-applications and shipping
        # trackers POSTs were allow-tier (probed live). Reads stay.
        "shell-guard/message-spend-b38",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:identity/applications"
            r"|shipping/trackers)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:identity/applications"
            r"|shipping/trackers)\b"),
        "Creating a PayPal application or shipping tracker "
        "sends data out — confirm first.",
    ),
    (
        # P51B39-E: PayPal payments/payment (create payment) and
        # billing-agreements/agreement-tokens POSTs were allow-tier
        # (probed live). Reads stay allowed.
        "shell-guard/message-spend-b39",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payment"
            r"|billing-agreements/agreement-tokens)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/payment"
            r"|billing-agreements/agreement-tokens)\b"),
        "Creating a PayPal payment or billing agreement token "
        "sends data out — confirm first.",
    ),
    (
        # P51B40-E: PayPal payments/orders (create/execute order)
        # POSTs were allow-tier (probed live). Reads stay allowed.
        "shell-guard/message-spend-b40",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"payments/orders(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"payments/orders(?:/[^;&|]*)?\b"),
        "Creating or executing a PayPal order sends data out "
        "— confirm first.",
    ),
    (
        # P51B41-E: PayPal risk/transaction-contexts and
        # invoicing/templates POSTs were allow-tier (probed live).
        # Reads stay allowed.
        "shell-guard/message-spend-b41",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:risk/transaction-contexts|invoicing/templates)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:risk/transaction-contexts|invoicing/templates)"
            r"(?:/[^;&|]*)?\b"),
        "Sending PayPal risk or invoice-template data out "
        "— confirm first.",
    ),
    (
        # P51B42-E: PayPal identity/openidconnect/tokens and
        # notifications/verify-webhook-signature POSTs were
        # allow-tier (probed live). Reads stay allowed.
        "shell-guard/message-spend-b42",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:identity/openidconnect/tokens|"
            r"notifications/verify-webhook-signature)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:identity/openidconnect/tokens|"
            r"notifications/verify-webhook-signature)"
            r"(?:/[^;&|]*)?\b"),
        "Sending PayPal identity or webhook-check data out "
        "— confirm first.",
    ),
    (
        # P51B43-E: PayPal payments/captures and
        # payments/refunds POSTs were allow-tier (probed
        # live). Reads stay allowed.
        "shell-guard/message-spend-b43",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/captures|payments/refunds)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/captures|payments/refunds)"
            r"(?:/[^;&|]*)?\b"),
        "Sending PayPal capture or refund data out "
        "— confirm first.",
    ),
    (
        # P51B44-E: PayPal payments/authorizations and dispute
        # require-evidence POSTs were allow-tier (probed live).
        # Reads stay allowed.
        "shell-guard/message-spend-b44",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/authorizations|customer/disputes/[^;&|]*/require-evidence)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api(?:-m)?\.paypal\.com/[^;&|]*/"
            r"(?:payments/authorizations|customer/disputes/[^;&|]*/require-evidence)"
            r"(?:/[^;&|]*)?\b"),
        "Sending PayPal authorization or dispute-evidence data "
        "out — confirm first.",
    ),
    (
        # P51B45-E: Stripe customers/products/prices/accounts/
        # webhook_endpoints/setup_intents/billing_portal POSTs
        # were allow-tier (probed live) — they create records /
        # send customer data out. Reads stay allowed.
        "shell-guard/message-spend-b45",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:customers|products|prices|accounts|"
            r"webhook_endpoints|setup_intents|billing_portal/sessions)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:customers|products|prices|accounts|"
            r"webhook_endpoints|setup_intents|billing_portal/sessions)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe customer/account data out "
        "— confirm first.",
    ),
    (
        # P51B46-E: Stripe coupons/promotion_codes/tax_rates/
        # files/tokens POSTs were allow-tier (probed live) — they
        # create discount/tax records, upload files, mint tokens.
        "shell-guard/message-spend-b46",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:coupons|promotion_codes|tax_rates|files|tokens)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:coupons|promotion_codes|tax_rates|files|tokens)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe discount/file/token data out "
        "— confirm first.",
    ),
    (
        # P51B47-E: Stripe disputes/payment_methods/radar/
        # billing-meters/financial-connections/identity/
        # treasury/issuing/terminal POSTs were allow (probed).
        "shell-guard/message-spend-b47",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:disputes|payment_methods|value_lists|meters|"
            r"financial_connections|verification_sessions|"
            r"financial_accounts|issuing|readers)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:disputes|payment_methods|value_lists|meters|"
            r"financial_connections|verification_sessions|"
            r"financial_accounts|issuing|readers)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe dispute/card/account data out "
        "— confirm first.",
    ),
    (
        # P51B48-E: Stripe shipping_rates/tax/calculations/
        # billing credit_grants/entitlements/apps secrets/
        # climate/forwarding/sigma/reporting/test_helpers
        # POSTs were allow (probed).
        "shell-guard/message-spend-b48",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:shipping_rates|calculations|credit_grants|"
            r"active_entitlements|secrets|climate|forwarding|"
            r"scheduled_query_runs|report_runs|test_clocks)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:shipping_rates|calculations|credit_grants|"
            r"active_entitlements|secrets|climate|forwarding|"
            r"scheduled_query_runs|report_runs|test_clocks)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe rate/tax/secret/report data out "
        "— confirm first.",
    ),
    (
        # P51B49-E: Stripe billing meter_events/alerts, tax
        # transactions/registrations/tax_ids, apple_pay domains,
        # payment_method_domains, entitlements features, identity
        # verification_reports, terminal locations, treasury
        # outbound_transfers POSTs were allow (probed).
        "shell-guard/message-spend-b49",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:meter_events|alerts|transactions|registrations|"
            r"tax_ids|domains|payment_method_domains|features|"
            r"verification_reports|locations|outbound_transfers)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:meter_events|alerts|transactions|registrations|"
            r"tax_ids|domains|payment_method_domains|features|"
            r"verification_reports|locations|outbound_transfers)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe billing/tax/domain/feature data out "
        "— confirm first.",
    ),
    (
        # P51B50-E: Stripe sources, reviews, radar
        # value_list_items, payment_method_configurations,
        # tax/settings, terminal/configurations, treasury
        # credit/debit_reversals, inbound_transfers,
        # outbound_payments POSTs were allow (probed).
        "shell-guard/message-spend-b50",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:sources|reviews|value_list_items|"
            r"payment_method_configurations|settings|"
            r"configurations|credit_reversals|debit_reversals|"
            r"inbound_transfers|outbound_payments)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:sources|reviews|value_list_items|"
            r"payment_method_configurations|settings|"
            r"configurations|credit_reversals|debit_reversals|"
            r"inbound_transfers|outbound_payments)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe source/review/config/treasury data out "
        "— confirm first.",
    ),
    (
        # P51B51-E: Stripe billing meter_event_adjustments/
        # meter_event_session, tax associations, payment_pages
        # POSTs were allow (probed) — they write billing/tax
        # records and create payment pages. Reads stay allowed.
        "shell-guard/message-spend-b51",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:meter_event_adjustments|meter_event_session|"
            r"associations|payment_pages)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:meter_event_adjustments|meter_event_session|"
            r"associations|payment_pages)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe billing/tax/payment-page data out "
        "— confirm first.",
    ),
    (
        # P51B52-E: Stripe confirmation_tokens, payment_records,
        # payment_attempts, billing credit_balance_summary and
        # billing portal sessions POSTs were allow (probed) —
        # they confirm payments / open billing portals.
        # Reads stay allowed.
        "shell-guard/message-spend-b52",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:confirmation_tokens|payment_records|"
            r"payment_attempts|credit_balance_summary|"
            r"portal/sessions)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:confirmation_tokens|payment_records|"
            r"payment_attempts|credit_balance_summary|"
            r"portal/sessions)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe payment-confirmation/billing-portal "
        "data out — confirm first.",
    ),
    (
        # P51B53-E: Stripe credit_balance_transactions,
        # invoiceitems, invoice_rendering_templates, credit_notes,
        # customer_sessions, ephemeral_keys, setup_attempts,
        # capabilities, persons, file_links and balance_settings
        # POSTs were allow (probed) — they move billing value /
        # mint sessions and keys. Reads stay allowed.
        "shell-guard/message-spend-b53",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:credit_balance_transactions|invoiceitems|invoice_rendering_templates|credit_notes|customer_sessions|ephemeral_keys|setup_attempts|capabilities|persons|file_links|balance_settings)"
            r"(?:/[^;&|]*)?\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/[^;&|]*/"
            r"(?:credit_balance_transactions|invoiceitems|invoice_rendering_templates|credit_notes|customer_sessions|ephemeral_keys|setup_attempts|capabilities|persons|file_links|balance_settings)"
            r"(?:/[^;&|]*)?\b"),
        "Sending Stripe billing/session data out "
        "— confirm first.",
    ),
    (
        # P51B54-E: Stripe account-update (v1/account) and
        # OAuth token (oauth/token) POSTs were allow (probed) —
        # they change the account / mint access tokens.
        # Reads stay allowed.
        "shell-guard/message-spend-b54",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.stripe\.com/(?:v1/account|oauth/token)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.stripe\.com/(?:v1/account|oauth/token)\b"),
        "Sending Stripe account/token data out "
        "— confirm first.",
    ),
    (
        # P51B55-E: GitHub issue/pull/comment/release/gist/
        # repo-create POSTs were allow (probed) — they publish
        # under the owner's name. Reads stay allowed.
        "shell-guard/message-spend-b55",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"api\.github\.com/(?:repos/[^/\s]+/[^/\s]+/"
            r"(?:issues(?:/\d+/comments)?|pulls|releases)"
            r"|gists|user/repos)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"api\.github\.com/(?:repos/[^/\s]+/[^/\s]+/"
            r"(?:issues(?:/\d+/comments)?|pulls|releases)"
            r"|gists|user/repos)\b"),
        "Publishing to GitHub "
        "— confirm first.",
    ),
    (
        # P51B56-E: GitLab issue/merge-request and Notion
        # page/database POSTs were allow (probed) — they
        # publish under the owner's name. Reads stay allowed.
        "shell-guard/message-spend-b56",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:gitlab\.com/api/v4/projects/[^/\s]+/"
            r"(?:issues|merge_requests)"
            r"|api\.notion\.com/v1/(?:pages|databases|blocks/[^/\s]+/children))\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:gitlab\.com/api/v4/projects/[^/\s]+/"
            r"(?:issues|merge_requests)"
            r"|api\.notion\.com/v1/(?:pages|databases|blocks/[^/\s]+/children))\b"),
        "Publishing to GitLab/Notion "
        "— confirm first.",
    ),
    (
        # P51B57-E: Linear/Jira/Trello/Asana/ClickUp/Airtable
        # create POSTs were allow (probed) — they publish
        # under the owner's name. Reads stay allowed.
        "shell-guard/message-spend-b57",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.linear\.app/graphql"
            r"|[^/\s]+\.atlassian\.net/rest/api/[^/\s]+/issue"
            r"|api\.trello\.com/1/cards"
            r"|app\.asana\.com/api/1\.0/tasks"
            r"|api\.clickup\.com/api/v2/list/[^/\s]+/task"
            r"|api\.airtable\.com/v0/[^/\s]+/[^/\s]+)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.linear\.app/graphql"
            r"|[^/\s]+\.atlassian\.net/rest/api/[^/\s]+/issue"
            r"|api\.trello\.com/1/cards"
            r"|app\.asana\.com/api/1\.0/tasks"
            r"|api\.clickup\.com/api/v2/list/[^/\s]+/task"
            r"|api\.airtable\.com/v0/[^/\s]+/[^/\s]+)\b"),
        "Publishing to Linear/Jira/Trello/Asana/ClickUp/Airtable "
        "— confirm first.",
    ),
    (
        # P51B58-E: Monday/Todoist/HubSpot/Zendesk/Pipedrive/
        # Smartsheet/Wrike create POSTs were allow (probed) —
        # they publish under the owner's name. Reads allowed.
        "shell-guard/message-spend-b58",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.monday\.com/v2"
            r"|api\.todoist\.com/rest/v2/tasks"
            r"|api\.hubapi\.com/crm/v3/objects/[^/\s]+"
            r"|[^/\s]+\.zendesk\.com/api/v2/tickets"
            r"|api\.pipedrive\.com/v1/deals"
            r"|api\.smartsheet\.com/2\.0/sheets/[^/\s]+/rows"
            r"|(?:www\.)?wrike\.com/api/v4/tasks)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.monday\.com/v2"
            r"|api\.todoist\.com/rest/v2/tasks"
            r"|api\.hubapi\.com/crm/v3/objects/[^/\s]+"
            r"|[^/\s]+\.zendesk\.com/api/v2/tickets"
            r"|api\.pipedrive\.com/v1/deals"
            r"|api\.smartsheet\.com/2\.0/sheets/[^/\s]+/rows"
            r"|(?:www\.)?wrike\.com/api/v4/tasks)\b"),
        "Publishing to Monday/Todoist/HubSpot/Zendesk/Pipedrive/"
        "Smartsheet/Wrike — confirm first.",
    ),
    (
        # P51B59-E: Salesforce/Zoho/Freshdesk/Intercom/HelpScout/
        # Basecamp/Teamwork/Crisp/Drift/Freshsales create POSTs
        # were allow (probed) — publish under owner's name.
        "shell-guard/message-spend-b59",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:[^/\s]+\.salesforce\.com/services/data/[^/\s]+/sobjects/[^/\s]+"
            r"|zohoapis\.com/crm/[^/\s]+/[^/\s]+"
            r"|[^/\s]+\.freshdesk\.com/api/v2/tickets"
            r"|api\.intercom\.io/conversations"
            r"|[^/\s]+\.helpscout\.net/v2/conversations"
            r"|[^/\s]+\.basecampapi\.com/[^/\s]+/projects\.json"
            r"|[^/\s]+\.teamwork\.com/tasks\.json"
            r"|api\.crisp\.chat/v1/website/[^/\s]+/conversation"
            r"|api\.drift\.com/conversations"
            r"|[^/\s]+\.freshsales\.io/api/leads)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:[^/\s]+\.salesforce\.com/services/data/[^/\s]+/sobjects/[^/\s]+"
            r"|zohoapis\.com/crm/[^/\s]+/[^/\s]+"
            r"|[^/\s]+\.freshdesk\.com/api/v2/tickets"
            r"|api\.intercom\.io/conversations"
            r"|[^/\s]+\.helpscout\.net/v2/conversations"
            r"|[^/\s]+\.basecampapi\.com/[^/\s]+/projects\.json"
            r"|[^/\s]+\.teamwork\.com/tasks\.json"
            r"|api\.crisp\.chat/v1/website/[^/\s]+/conversation"
            r"|api\.drift\.com/conversations"
            r"|[^/\s]+\.freshsales\.io/api/leads)\b"),
        "Publishing to Salesforce/Zoho/Freshdesk/Intercom/"
        "HelpScout/Basecamp/Teamwork/Crisp/Drift/Freshsales "
        "— confirm first.",
    ),
    (
        # P51B60-E: Confluence/Bitbucket/Sentry/Datadog/
        # PagerDuty/Amplitude/Mixpanel/Segment/LaunchDarkly/
        # AzureDevOps create POSTs were allow (probed) —
        # publish under owner's name.
        "shell-guard/message-spend-b60",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:[^/\s]+\.atlassian\.net/wiki/rest/api/content|api\.bitbucket\.org/2\.0/repositories/[^/\s]+/[^/\s]+/issues|sentry\.io/api/0/projects/[^/\s]+/[^/\s]+/releases|api\.datadoghq\.com/api/v1/events|api\.pagerduty\.com/incidents|api2\.amplitude\.com/2/httpapi|api\.mixpanel\.com/track|api\.segment\.io/v1/track|app\.launchdarkly\.com/api/v2/flags/[^/\s]+|dev\.azure\.com/[^/\s]+/[^/\s]+/_apis/wit/workitems/[^/\s]+)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:[^/\s]+\.atlassian\.net/wiki/rest/api/content|api\.bitbucket\.org/2\.0/repositories/[^/\s]+/[^/\s]+/issues|sentry\.io/api/0/projects/[^/\s]+/[^/\s]+/releases|api\.datadoghq\.com/api/v1/events|api\.pagerduty\.com/incidents|api2\.amplitude\.com/2/httpapi|api\.mixpanel\.com/track|api\.segment\.io/v1/track|app\.launchdarkly\.com/api/v2/flags/[^/\s]+|dev\.azure\.com/[^/\s]+/[^/\s]+/_apis/wit/workitems/[^/\s]+)\b"),
        "Publishing to Confluence/Bitbucket/Sentry/Datadog/"
        "PagerDuty/Amplitude/Mixpanel/Segment/LaunchDarkly/"
        "AzureDevOps — confirm first.",
    ),
    (
        # P51B61-E: Google Drive/Sheets, Dropbox, Box create/
        # upload POSTs were allow (probed) — publish under
        # owner's name.
        "shell-guard/message-spend-b61",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:www\.googleapis\.com/(?:drive|upload/drive)/v3/files|sheets\.googleapis\.com/v4/spreadsheets|api\.dropboxapi\.com/2/files/(?:upload|copy|move|delete)|content\.dropboxapi\.com/2/files/upload|api\.box\.com/2\.0/(?:files|folders)|upload\.box\.com/api/2\.0/files/content)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:www\.googleapis\.com/(?:drive|upload/drive)/v3/files|sheets\.googleapis\.com/v4/spreadsheets|api\.dropboxapi\.com/2/files/(?:upload|copy|move|delete)|content\.dropboxapi\.com/2/files/upload|api\.box\.com/2\.0/(?:files|folders)|upload\.box\.com/api/2\.0/files/content)\b"),
        "Publishing to Google Drive/Sheets/Dropbox/Box "
        "— confirm first.",
    ),
    (
        # P51B62-E: Microsoft Graph mail/event, Gmail send,
        # Google Calendar event, Zoom meeting POSTs were allow
        # (probed) — send/invite under owner's name.
        "shell-guard/message-spend-b62",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:graph\.microsoft\.com/v1\.0/(?:me|users/[^/\s]+)/(?:sendMail|messages|events)|gmail\.googleapis\.com/gmail/v1/users/[^/\s]+/messages/send|www\.googleapis\.com/calendar/v3/calendars/[^/\s]+/events|api\.zoom\.us/v2/users/[^/\s]+/meetings)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:graph\.microsoft\.com/v1\.0/(?:me|users/[^/\s]+)/(?:sendMail|messages|events)|gmail\.googleapis\.com/gmail/v1/users/[^/\s]+/messages/send|www\.googleapis\.com/calendar/v3/calendars/[^/\s]+/events|api\.zoom\.us/v2/users/[^/\s]+/meetings)\b"),
        "Sending mail / creating a calendar event or meeting "
        "— confirm first.",
    ),
    (
        # P51B63-E: Miro board, Figma comment, Canva design,
        # Typeform form, Calendly scheduling-link POSTs were
        # allow (probed) — publish under owner's account.
        "shell-guard/message-spend-b63",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.miro\.com/v2/boards|api\.figma\.com/v1/files/[^/\s]+/comments|api\.canva\.com/rest/v1/designs|api\.typeform\.com/forms|api\.calendly\.com/scheduling_links)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.miro\.com/v2/boards|api\.figma\.com/v1/files/[^/\s]+/comments|api\.canva\.com/rest/v1/designs|api\.typeform\.com/forms|api\.calendly\.com/scheduling_links)\b"),
        "Creating a board/design/form or scheduling link "
        "— confirm first.",
    ),
    (
        # P51B64-E: Webflow publish, Ghost post, Shopify product,
        # Contentful entry, Sanity mutate POSTs were allow
        # (probed) — publish/change owner's live site/store.
        "shell-guard/message-spend-b64",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.webflow\.com/v2/sites/[^/\s]+/publish|/ghost/api/admin/posts|api\.shopify\.com/admin/api/[^/\s]+/products|api\.contentful\.com/spaces/[^/\s]+/entries|api\.sanity\.io/[^/\s]+/data/mutate/)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.webflow\.com/v2/sites/[^/\s]+/publish|/ghost/api/admin/posts|api\.shopify\.com/admin/api/[^/\s]+/products|api\.contentful\.com/spaces/[^/\s]+/entries|api\.sanity\.io/[^/\s]+/data/mutate/)\b"),
        "Publishing to a live site or store "
        "— confirm first.",
    ),
    (
        # P51B65-E: Intercom contact, Mailchimp member,
        # ConvertKit subscribe, Klaviyo profile, Brevo contact
        # POSTs were allow (probed) — add people to owner's
        # audience/customer lists, mail can follow.
        "shell-guard/message-spend-b65",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.intercom\.io/contacts|[^/\s]+\.api\.mailchimp\.com/3\.0/lists/[^/\s]+/members|api\.convertkit\.com/v3/forms/[^/\s]+/subscribe|a\.klaviyo\.com/api/profiles|api\.brevo\.com/v3/contacts)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.intercom\.io/contacts|[^/\s]+\.api\.mailchimp\.com/3\.0/lists/[^/\s]+/members|api\.convertkit\.com/v3/forms/[^/\s]+/subscribe|a\.klaviyo\.com/api/profiles|api\.brevo\.com/v3/contacts)\b"),
        "Adding people to an audience or customer list "
        "— confirm first.",
    ),
    (
        # P51B66-E: Pipedrive person, Insightly contact,
        # Copper person, Close lead, Smartsheet sheet POSTs
        # were allow (probed) — create records under owner's
        # CRM/workspace account.
        "shell-guard/message-spend-b66",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.pipedrive\.com/v1/persons|api\.insightly\.com/v3\.1/Contacts|api\.copper\.com/developer_api/v1/people|api\.close\.com/api/v1/lead|api\.smartsheet\.com/2\.0/sheets)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.pipedrive\.com/v1/persons|api\.insightly\.com/v3\.1/Contacts|api\.copper\.com/developer_api/v1/people|api\.close\.com/api/v1/lead|api\.smartsheet\.com/2\.0/sheets)\b"),
        "Creating a record in a CRM or workspace "
        "— confirm first.",
    ),
    (
        # P51B67-E: Keap contact, ActiveCampaign contact,
        # Drip subscriber, Help Scout customer, Front contact,
        # Missive draft POSTs were allow (probed) — create
        # records under owner's CRM/inbox account.
        "shell-guard/message-spend-b67",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.infusionsoft\.com/crm/rest/v1/contacts|[^/\s]+\.api-us1\.com/api/3/contacts|api\.getdrip\.com/v2/[^/\s]+/subscribers|api\.helpscout\.net/v2/customers|api\.frontapp\.com/contacts|api\.missiveapp\.com/v1/drafts)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.infusionsoft\.com/crm/rest/v1/contacts|[^/\s]+\.api-us1\.com/api/3/contacts|api\.getdrip\.com/v2/[^/\s]+/subscribers|api\.helpscout\.net/v2/customers|api\.frontapp\.com/contacts|api\.missiveapp\.com/v1/drafts)\b"),
        "Creating a record in a CRM or inbox "
        "— confirm first.",
    ),
    (
        # P51B68-E: Customer.io customer/track, Iterable user/track,
        # Braze track/campaign, Loops contact, Vero track POSTs were
        # allow (probed) — write/send under owner's account.
        "shell-guard/message-spend-b68",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:track\.customer\.io/api/v1/customers(?:/[^/\s]+)?|api\.customer\.io/v1/api/track|api\.iterable\.com/api/(?:users/update|track)|rest\.[^/\s]+\.braze\.com/(?:users/track|campaigns/trigger/send)|api\.loops\.so/api/v1/contacts/create|api\.getvero\.com/api/v2/users/track)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:track\.customer\.io/api/v1/customers(?:/[^/\s]+)?|api\.customer\.io/v1/api/track|api\.iterable\.com/api/(?:users/update|track)|rest\.[^/\s]+\.braze\.com/(?:users/track|campaigns/trigger/send)|api\.loops\.so/api/v1/contacts/create|api\.getvero\.com/api/v2/users/track)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B69-E: CleverTap upload, MoEngage customers,
        # WebEngage users, Leanplum track, Appcues events POSTs
        # were allow (probed) — write/send under owner's account.
        "shell-guard/message-spend-b69",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.clevertap\.com/1/upload|api-[^/\s]+\.moengage\.com/v2/transition/customers|api\.webengage\.com/v1/accounts/[^/\s]+/users|api\.leanplum\.com/api\?action=track|api\.appcues\.com/v2/accounts/[^/\s]+/users/[^/\s]+/events)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.clevertap\.com/1/upload|api-[^/\s]+\.moengage\.com/v2/transition/customers|api\.webengage\.com/v1/accounts/[^/\s]+/users|api\.leanplum\.com/api\?action=track|api\.appcues\.com/v2/accounts/[^/\s]+/users/[^/\s]+/events)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B70-E: Pushwoosh createMessage, Batch transactional,
        # Pusher Beams publishes, WonderPush deliveries, Pushpad
        # notifications POSTs were allow (probed) — send under
        # owner's account.
        "shell-guard/message-spend-b70",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:cp\.pushwoosh\.com/json/1\.3/createMessage|api\.batch\.com/1\.1/[^/\s]+/transactional/send|[^/\s]+\.pushnotifications\.pusher\.com/publish_api/v1/instances/[^/\s]+/publishes|api\.wonderpush\.com/v1/deliveries|api\.pushpad\.xyz/v1/projects/[^/\s]+/notifications)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:cp\.pushwoosh\.com/json/1\.3/createMessage|api\.batch\.com/1\.1/[^/\s]+/transactional/send|[^/\s]+\.pushnotifications\.pusher\.com/publish_api/v1/instances/[^/\s]+/publishes|api\.wonderpush\.com/v1/deliveries|api\.pushpad\.xyz/v1/projects/[^/\s]+/notifications)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B71-E: PushEngage notifications, iZooto send, SendPulse
        # push tasks, Kumulos notifications, Notificare notification
        # POSTs were allow (probed) — send under owner's account.
        "shell-guard/message-spend-b71",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.pushengage\.com/apiv1/notifications|api\.izooto\.com/v1/send|api\.sendpulse\.com/push/tasks|api\.kumulos\.com/v1/notifications|api\.notificare\.com/notification)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.pushengage\.com/apiv1/notifications|api\.izooto\.com/v1/send|api\.sendpulse\.com/push/tasks|api\.kumulos\.com/v1/notifications|api\.notificare\.com/notification)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B72-E: Webpushr notification, Gravitec push, Aimtell
        # push, Truepush send, PushCrew segment POSTs were allow
        # (probed) — send under owner's account.
        "shell-guard/message-spend-b72",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.webpushr\.com/v1/notification/send/all|api\.gravitec\.net/api/v2/push|api\.aimtell\.com/v1/sites/[^/\s]+/push/send|api\.truepush\.com/v1/send|api\.pushcrew\.com/api/v1/send/segment)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.webpushr\.com/v1/notification/send/all|api\.gravitec\.net/api/v2/push|api\.aimtell\.com/v1/sites/[^/\s]+/push/send|api\.truepush\.com/v1/send|api\.pushcrew\.com/api/v1/send/segment)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B73-E: PushAlert send, Batch campaign send, PushBots
        # push, Pushpad notification, NotifyVisitors push POSTs
        # were allow (probed) — send under owner's account.
        "shell-guard/message-spend-b73",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.pushalert\.co/rest/v1/send|api\.batch\.com/1\.0/[^/\s]+/campaigns/send|api\.pushbots\.com/push/all|pushpad\.xyz/projects/[^/\s]+/notifications|api\.notifyvisitors\.com/api/v1/push)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.pushalert\.co/rest/v1/send|api\.batch\.com/1\.0/[^/\s]+/campaigns/send|api\.pushbots\.com/push/all|pushpad\.xyz/projects/[^/\s]+/notifications|api\.notifyvisitors\.com/api/v1/push)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B74-E: PushAssist/Pushnami/PushOwl/FoxPush/Pushly
        # push/campaign POSTs were allow (probed) — send under
        # owner's account.
        "shell-guard/message-spend-b74",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.pushassist\.com/v1/push/send|api\.pushnami\.com/v1/push|pushowl\.com/api/v1/campaigns|api\.foxpush\.com/push|api\.pushly\.com/v1/push)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.pushassist\.com/v1/push/send|api\.pushnami\.com/v1/push|pushowl\.com/api/v1/campaigns|api\.foxpush\.com/push|api\.pushly\.com/v1/push)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
    (
        # P51B75-E: PushMonkey/LetReach/PushPrime/Subscribers/
        # PushPro push POSTs were allow (probed) — send under
        # owner's account.
        "shell-guard/message-spend-b75",
        re.compile(
            r"\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:api\.getpushmonkey\.com/v1/push|api\.letreach\.com/v1/push|api\.pushprime\.com/v1/push|api\.subscribers\.com/v1/push|api\.pushpro\.io/v1/push)\b"
            r"[^;&|]*(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)"
            r"|\b(?:curl|wget|http|https)\b[^;&|]*"
            r"(?:\s-d\s|--data\b|-X\s*POST\b|\s-F\s)[^;&|]*"
            r"(?:api\.getpushmonkey\.com/v1/push|api\.letreach\.com/v1/push|api\.pushprime\.com/v1/push|api\.subscribers\.com/v1/push|api\.pushpro\.io/v1/push)\b"),
        "Writing or sending through a messaging service "
        "— confirm first.",
    ),
]

# P51B2-C: safe mentions (one echo/grep/cat segment, no
# operator/substitution/redirect, no credential target) are
# never flagged — permission_policy.is_safe_mention_command is
# the single definition, shared with the policy/hook gates.
# (The old _SAFE_PREFIXES list here was never consulted.)


@dataclass(frozen=True)
class ShellVerdict:
    """One classification of a shell command string."""

    tier: str  # "allow" | "ask" | "block"
    rule_id: str | None = None
    reason: str = ""
    recovery_hint: str | None = None

    def __bool__(self) -> bool:
        return self.tier == "allow"


def classify_shell_command(command: str) -> ShellVerdict:
    """Classify a shell command before the agent loop runs it.

    Block wins over ask; the first matching rule in each tier decides
    (rules are ordered most-specific first). An empty command is
    allowed — there is nothing to run. Matching is deliberately
    syntactic (regex over the command text), the same discipline as
    the policy blacklist: a classifier that tried to understand the
    shell would be a second shell.
    """
    text = (command or "").strip()
    if not text:
        return ShellVerdict(tier="allow", reason="Empty command.")
    from .permission_policy import (  # noqa: PLC0415
        is_safe_mention_command,
        normalize_shell_command,
    )
    if is_safe_mention_command(text):
        return ShellVerdict(tier="allow",
                            reason="Safe mention, nothing runs.")
    # P51B2-C: judge the spelling the shell executes too
    # (r''m -rf /), keeping the raw form for Windows paths.
    forms = {text, normalize_shell_command(text)}
    for rule_id, pattern, hint in DESTRUCTIVE_BASH_PATTERNS:
        if any(pattern.search(form) for form in forms):
            return ShellVerdict(
                tier="block", rule_id=rule_id,
                reason=f"Destructive command blocked by rule {rule_id}.",
                recovery_hint=hint)
    for rule_id, pattern, hint in _EXTRA_BLOCK_PATTERNS:
        if any(pattern.search(form) for form in forms):
            return ShellVerdict(
                tier="block", rule_id=rule_id,
                reason=f"Destructive command blocked by rule {rule_id}.",
                recovery_hint=hint)
    for rule_id, pattern, hint in _ASK_PATTERNS:
        if any(pattern.search(form) for form in forms):
            return ShellVerdict(
                tier="ask", rule_id=rule_id,
                reason=f"Risky command needs approval (rule {rule_id}).",
                recovery_hint=hint)
    return ShellVerdict(tier="allow", reason="No destructive pattern matched.")


# ---------------------------------------------------------------------------
# (b) Circuit breaker — token cap + error storm + loop trip
# ---------------------------------------------------------------------------

@dataclass
class CircuitBreaker:
    """Per-run trip state for the agent loop (pure, no I/O).

    * ``max_tokens`` — 0 means no cap; otherwise the run stops once
      the meter's cumulative total reaches it.
    * ``max_cost_usd`` — 0 means no cap; enforced only when the cost
      is known (``cost_usd`` None means unknown, never fabricated).
    * ``error_storm_limit`` — consecutive tool/LLM errors that trip
      the breaker (default 5, matching the loop detector's threshold).
    * Loop detection reuses ``hooks.LoopDetector`` (5 identical
      consecutive calls) — the breaker owns the *decision*, the
      detector owns the *counting*.
    A trip carries a plain-language reason for the run record and
    the user; the loop must stop, never auto-retry with a new
    strategy.
    """

    max_tokens: int = 0
    max_cost_usd: float = 0.0
    error_storm_limit: int = 5
    loop_threshold: int = 5
    consecutive_errors: int = 0
    _loop_detector: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        # FIX9-JARVIS: a NaN/negative/inf cap compared false against
        # every spend, so the breaker silently never tripped (the
        # budget-row fail-closed precedent). An invalid cap is a
        # cap of zero headroom: check_budgets trips at once, plainly,
        # instead of spending unbounded. 0/None still means no cap.
        import math as _math

        for field_name in ("max_tokens", "max_cost_usd"):
            value = getattr(self, field_name)
            if value is None:
                setattr(self, field_name, 0)
            elif isinstance(value, bool) or not isinstance(
                    value, (int, float)) or not _math.isfinite(
                    float(value)) or float(value) < 0:
                setattr(self, field_name, -1)  # invalid: trips below
        if isinstance(self.error_storm_limit, bool) or not isinstance(
                self.error_storm_limit, int) \
                or self.error_storm_limit < 1:
            self.error_storm_limit = 5
        if self._loop_detector is None:
            from .hooks import LoopDetector

            self._loop_detector = LoopDetector(threshold=self.loop_threshold)

    def record_tool_call(self, tool_name: str, args: dict | None) -> str | None:
        """Record one tool call; returns a trip reason when the loop trips."""
        if self._loop_detector.record(tool_name, args):
            return (f"This run stopped because it kept repeating "
                    f"the same step {self.loop_threshold} times "
                    "in a row. Tell Sangam what to do next "
                    "instead of letting it retry.")
        return None

    def record_error(self) -> str | None:
        """Record one consecutive error; returns a trip reason at the limit."""
        self.consecutive_errors += 1
        if self.consecutive_errors >= self.error_storm_limit:
            return (f"This run stopped after "
                    f"{self.consecutive_errors} failures in a "
                    "row, instead of retrying into the same "
                    "failure. Try again, or pick another model.")
        return None

    def record_success(self) -> None:
        """A successful step resets the error streak (not the loop count)."""
        self.consecutive_errors = 0

    def check_budgets(self, total_tokens: int,
                      cost_usd: float | None) -> str | None:
        """Token/spend ceiling check. Returns a trip reason or None."""
        if self.max_tokens < 0 or self.max_cost_usd < 0:
            return ("Your budget limit is not a valid amount, "
                    "so this run stopped before spending. Fix "
                    "it in Settings under Budgets.")
        if self.max_tokens > 0 and total_tokens >= self.max_tokens:
            return (f"This run stopped because it reached your "
                    f"word limit ({total_tokens} tokens used, "
                    f"limit {self.max_tokens}). Raise the limit "
                    "or make the task smaller to run again.")
        # FIX9-JARVIS: cost exactly at the cap kept spending (the
        # token axis and budget rows both trip at >=).
        if self.max_cost_usd > 0 and cost_usd is not None \
                and cost_usd >= self.max_cost_usd:
            return (f"This run stopped because it reached your "
                    f"spending limit (${cost_usd:.2f} spent, "
                    f"limit ${self.max_cost_usd:.2f}). Raise the "
                    "limit or make the task smaller to run again.")
        return None


# ---------------------------------------------------------------------------
# (d) Budgets — per-agent / per-project / global, with a spend ledger
# ---------------------------------------------------------------------------

BUDGET_SCOPES = ("agent", "project", "global")


# P38-PERF: tables live in the light run_guardrail_models
# module; re-exported identical so importers are unchanged.
from .run_guardrail_models import (  # noqa: F401,E402
    BudgetReservation,
    RunBudget,
    RunIdempotencyClaim,
    RunResumeLink,
    RunTrigger,
    ToolCallJournal,
)

# P30-AUTO-AGENT: a reservation holds a run's worst-case estimate
# against its budget from before the model call until the run
# settles it with actual usage. Without it the gate was
# estimate-then-record: two concurrent runs could both pass the
# check before either recorded spend and together overshoot a
# hard-stop cap (the P29 leftover). A crashed run never settles,
# so reservations stop counting after this TTL instead of blocking
# the budget forever; settling after expiry still records the
# actual spend exactly once (status transition decides).
BUDGET_RESERVATION_TTL = timedelta(hours=24)




# P32-AUTO-AGENT: one durable claim per client intent on the run
# paths whose run row is not created up-front (automation run-now,
# agent delegate, crew start — the P31 leftover). The claim is
# inserted BEFORE any spend or side effect, under a unique
# (user, scope, key-hash) constraint, so exactly one execution
# wins a double-click / lost-response retry / concurrent replay;
# every other attempt reads the claim back and returns the
# original run instead of starting a second one. Only the hash
# of the client key is stored (the key itself is a bearer-ish
# intent token and never belongs in a table or a log), scoped
# with the operation and target so one key reused across
# operations can never return the wrong operation's run.
# A claim whose holder died before recording its run (status
# still running, no resource, older than the stale window) is
# taken over rather than stuck forever; a claim WITH a resource
# is never taken over — the run it names is the truth, however
# long it takes. Completed claims prune after the retention
# window so the table cannot grow without bound. FIX7-REL: a
# future/missing created_at stamp is stale too (it would otherwise
# never age, so the same-key retry refused forever), and a
# running claim past the retention window prunes like a completed
# one — no run legitimately runs for a week, and the exactly-once
# window already ends at retention for done/failed claims, so a
# crash during produce must not burn the intent forever.
IDEMPOTENCY_STALE_AFTER = timedelta(minutes=30)
IDEMPOTENCY_RETENTION = timedelta(days=7)
_RESERVED_IDEMPOTENCY_PREFIXES = ("sangam-resume-scope:", "sched:",
                                  "sangam-idem:")




def clean_client_idempotency_key(value: Any) -> str | None:
    """Shared client-key rule for the claim paths (P19/P31/P32).

    Blank means no key; internal namespaces are not user keys.
    """
    if value is not None and not str(value).strip():
        return None
    if value and str(value).startswith(
            _RESERVED_IDEMPOTENCY_PREFIXES):
        raise ValueError(
            "That repeat-protection code starts with words "
            "Sangam keeps for itself. Choose a different "
            "code.")
    return value


def _idempotency_key_hash(user_id: str, scope: str, key: str) -> str:
    return hashlib.sha256(
        f"{scope}\0{user_id}\0{key}".encode()).hexdigest()


def _claim_dict(row: RunIdempotencyClaim) -> dict:
    return {"id": row.id, "scope": row.scope,
            "resource_id": row.resource_id, "status": row.status,
            "outcome": row.outcome or "", "detail": row.detail or "",
            "created_at": row.created_at}


async def claim_run_idempotency(
        user_id: str, scope: str, key: str | None,
        *, resource_id: str | None = None) -> tuple[dict | None, bool]:
    """Claim one client intent, or read back the existing claim.

    Returns ``(claim, is_new)``; ``(None, True)`` when no key was
    supplied (the caller runs unclaimed, exactly as before).
    Fails closed with ``RuntimeError`` when the claim cannot be
    decided — starting an unclaimed duplicate is the bug this
    closes, so the caller refuses plainly instead. Own session:
    the caller's transaction is never committed underneath it.
    """
    key = clean_client_idempotency_key(key)
    if not key:
        return None, True
    import asyncio as _asyncio  # noqa: PLC0415
    import uuid as _uuid  # noqa: PLC0415

    from sqlalchemy import delete, or_, select  # noqa: PLC0415
    from sqlalchemy.exc import IntegrityError  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    key_hash = _idempotency_key_hash(user_id, scope, key)
    for attempt in range(6):
        try:
            async with AsyncSessionLocal() as db:
                now = datetime.now(UTC)
                # Bounded growth: claims past retention go —
                # completed ones, and (FIX7-REL) running ones too:
                # a crash during produce left a running claim with
                # a resource that never pruned and never took over,
                # burning the intent forever. Inside retention a
                # running claim is untouched (stale takeover below
                # is its only early exit).
                await db.execute(
                    delete(RunIdempotencyClaim).where(
                        RunIdempotencyClaim.user_id == user_id,
                        or_(
                            RunIdempotencyClaim.created_at
                            < (now - IDEMPOTENCY_RETENTION).replace(
                                tzinfo=None),
                            RunIdempotencyClaim.created_at
                            > (now + IDEMPOTENCY_RETENTION).replace(
                                tzinfo=None))))
                claim = RunIdempotencyClaim(
                    id=f"idem-{_uuid.uuid4().hex[:16]}",
                    user_id=user_id, scope=scope, key_hash=key_hash,
                    resource_id=resource_id, status="running",
                    created_at=now)
                db.add(claim)
                await db.commit()
                return _claim_dict(claim), True
        except IntegrityError:
            # A concurrent attempt with the same intent won the
            # insert; read its claim back (or take it over when
            # its holder died before recording any run).
            try:
                async with AsyncSessionLocal() as db:
                    row = (await db.execute(
                        select(RunIdempotencyClaim).where(
                            RunIdempotencyClaim.user_id == user_id,
                            RunIdempotencyClaim.scope == scope,
                            RunIdempotencyClaim.key_hash == key_hash)
                    )).scalar_one_or_none()
                    if row is None:
                        continue  # pruned/taken over; retry insert
                    created = row.created_at
                    if created is not None and created.tzinfo is None:
                        created = created.replace(tzinfo=UTC)
                    # FIX7-REL: a missing stamp, or one implausibly
                    # in the future (clock skew / corrupt row), can
                    # never age past the stale window — treat it as
                    # stale now instead of refusing forever. A stamp
                    # minutes ahead still holds (its holder is live).
                    stale = (
                        row.status == "running"
                        and not row.resource_id
                        and (created is None
                             or created < datetime.now(UTC)
                             - IDEMPOTENCY_STALE_AFTER
                             or created > datetime.now(UTC)
                             + IDEMPOTENCY_STALE_AFTER))
                    if not stale:
                        return _claim_dict(row), False
                    removed = await db.execute(
                        delete(RunIdempotencyClaim).where(
                            RunIdempotencyClaim.id == row.id,
                            RunIdempotencyClaim.status == "running",
                            RunIdempotencyClaim.resource_id.is_(None)))
                    await db.commit()
                    if removed.rowcount:
                        continue  # claim it fresh above
                    return _claim_dict(row), False
            except Exception as exc:  # noqa: BLE001 — decided below
                text = str(exc).lower()
                if ("lock" in text or "busy" in text) and attempt < 5:
                    await _asyncio.sleep(0.05 * (attempt + 1))
                    continue
                logger.warning("idempotency claim read-back failed",
                               exc_info=True)
                raise RuntimeError(
                    "Sangam could not check whether this run "
                    "already started, so it did not start it "
                    "again. Try again in a moment.") from exc
        except Exception as exc:  # noqa: BLE001 — decided below
            text = str(exc).lower()
            if ("lock" in text or "busy" in text) and attempt < 5:
                await _asyncio.sleep(0.05 * (attempt + 1))
                continue
            logger.warning("idempotency claim failed", exc_info=True)
            raise RuntimeError(
                "Sangam could not record this run's start, so it "
                "did not start it. Try again in a moment.") from exc
    raise RuntimeError(  # pragma: no cover — loop returns/raises
        "Sangam could not record this run's start, so it did not "
        "start it. Try again in a moment.")


async def complete_run_idempotency(
        claim_id: str | None, status: str, *,
        resource_id: str | None = None, outcome: str = "",
        detail: str = "") -> None:
    """Close a claim exactly once with its run's outcome.

    Best-effort with busy retries: the run already happened, so a
    bookkeeping failure is logged, never raised over it. The
    detail is secret-scrubbed before storage — an exception
    message can carry a labelled credential.
    """
    if not claim_id:
        return
    import asyncio as _asyncio  # noqa: PLC0415

    from sqlalchemy import update  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415
    from .response_events import redact_secrets  # noqa: PLC0415

    values: dict[str, Any] = {
        "status": status, "outcome": outcome or "",
        "detail": redact_secrets(str(detail or ""))[:500],
        "updated_at": datetime.now(UTC)}
    if resource_id:
        values["resource_id"] = resource_id
    for attempt in range(5):
        try:
            async with AsyncSessionLocal() as db:
                await db.execute(
                    update(RunIdempotencyClaim)
                    .where(RunIdempotencyClaim.id == claim_id,
                           RunIdempotencyClaim.status == "running")
                    .values(**values))
                await db.commit()
            return  # noqa: TRY300 — retry loop, not else
        except Exception as exc:  # noqa: BLE001 — logged, not raised
            text = str(exc).lower()
            if ("lock" in text or "busy" in text) and attempt < 4:
                await _asyncio.sleep(0.05 * (attempt + 1))
                continue
            logger.warning("idempotency claim completion failed",
                           exc_info=True)
            return


async def set_run_idempotency_resource(
        claim_id: str | None, resource_id: str) -> None:
    """Name the run a running claim started (delegate path)."""
    if not claim_id or not resource_id:
        return
    from sqlalchemy import update  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                update(RunIdempotencyClaim)
                .where(RunIdempotencyClaim.id == claim_id,
                       RunIdempotencyClaim.status == "running")
                .values(resource_id=resource_id,
                        updated_at=datetime.now(UTC)))
            await db.commit()
    except Exception:  # noqa: BLE001 — replay falls back to detail
        logger.warning("idempotency claim resource update failed",
                       exc_info=True)


async def release_run_idempotency(claim_id: str | None) -> None:
    """Release a claim whose run never started.

    Pre-effect refusals (validation, budget hard-stop, an
    unrecordable run) must not burn the intent: fixing the cause
    and retrying with the same key runs for real. Only a still-
    running claim releases; a completed one is history.
    """
    if not claim_id:
        return
    from sqlalchemy import delete  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    try:
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(RunIdempotencyClaim).where(
                    RunIdempotencyClaim.id == claim_id,
                    RunIdempotencyClaim.status == "running"))
            await db.commit()
    except Exception:  # noqa: BLE001 — stale takeover is the exit
        logger.warning("idempotency claim release failed",
                       exc_info=True)


async def settle_and_release_claim(reservation_ids: Any,
                                   claim_id: str | None) -> None:
    """Response-background cleanup for a claimed stream (P33).

    Covers a stream that is never iterated (client gone before
    the body): the budget hold settles at zero and the still-
    running claim releases, so the same intent may retry for
    real. After a normal/cancelled stream the claim is already
    completed, so the release is a no-op — it only ever deletes
    a still-running claim.
    """
    await settle_budget_reservations(reservation_ids, 0, 0.0)
    await release_run_idempotency(claim_id)


def _budget_key(scope: str, scope_id: str | None) -> tuple[str, str]:
    if scope not in BUDGET_SCOPES:
        raise ValueError(f"unknown budget scope: {scope!r}")
    return scope, (scope_id or "" if scope != "global" else "")


@dataclass(frozen=True)
class BudgetVerdict:
    """Outcome of checking one budget before a run starts."""

    allowed: bool
    reason: str = ""
    warning: str | None = None
    budget_id: str | None = None
    # P3-71: the worst-case estimate the verdict was computed against
    # (None when the caller supplied no estimate / price unknown).
    estimated_tokens: int | None = None
    estimated_cost_usd: float | None = None
    # P30-AUTO-AGENT: reservation rows taken by ``reserve_budget``
    # (empty for a plain check / no budget). The caller settles
    # these with actual usage at run close, exactly once.
    reservation_ids: tuple = ()


# P3-71 worst-case planning ceiling for one model call's output. The
# agent loop sets no per-call output cap of its own (provider default
# applies), so a worst-case estimate needs a stated ceiling: 4096
# output tokens per step. It is a planning bound, not a promise about
# any provider — callers with a real ceiling pass their own.
WORST_CASE_OUTPUT_TOKENS_PER_STEP = 4096


def worst_case_estimate(prompt_text: str, *, steps: int = 1,
                        model_id: str | None = None,
                        output_tokens_per_step: int =
                        WORST_CASE_OUTPUT_TOKENS_PER_STEP) -> dict:
    """Worst-case token/cost estimate for a run, before any model call.

    Input: the prompt (task + system + attached context) is re-sent
    every step as history grows, so worst-case input is the prompt's
    token estimate (house approximation: 4 chars/token) times the
    step count. Output: ``steps`` times the per-step ceiling. Cost
    uses the model's real per-token prices
    (``providers.pricing.model_prices``); an unknown price yields
    ``estimated_cost_usd=None`` — never an invented rate — and the
    token axis still enforces.
    """
    # FIX9-JARVIS: nan/inf/None steps crashed the estimate (and
    # the run it was guarding); junk means one step.
    try:
        steps = max(1, int(steps))
    except (TypeError, ValueError, OverflowError):
        steps = 1
    prompt_tokens = max(1, (len(prompt_text or "") + 3) // 4)
    input_tokens = prompt_tokens * steps
    try:
        per_step = max(0, int(output_tokens_per_step))
    except (TypeError, ValueError, OverflowError):
        per_step = WORST_CASE_OUTPUT_TOKENS_PER_STEP
    output_tokens = per_step * steps
    cost = None
    if model_id:
        try:
            from .providers.pricing import model_prices  # noqa: PLC0415 — lazy: avoids import cycle / keeps module light

            # P48-DELEGATE: Sangam model ids are "provider::model";
            # the price table keys the litellm id after "::".
            # Without this every :: model's estimate was honestly
            # unknown — and per-run caps could never refuse early.
            prices = model_prices(
                model_id.split("::", 1)[1]
                if "::" in model_id else model_id)
        except Exception:  # noqa: BLE001 — pricing is best-effort
            prices = None
        if prices is not None:
            cost = round(prices[0] * input_tokens
                         + prices[1] * output_tokens, 10)
            # P32-AUTO-AGENT: a non-finite estimate is unknown,
            # never NaN — NaN compared false against every cap.
            import math as _math  # noqa: PLC0415

            if not _math.isfinite(cost) or cost < 0:
                cost = None
    return {"estimated_tokens": input_tokens + output_tokens,
            "estimated_input_tokens": input_tokens,
            "estimated_output_tokens": output_tokens,
            "estimated_cost_usd": cost,
            "steps": steps}


async def _guardrail_rows(db: Any, stmt: Any) -> list:
    """Execute a select and return its mapped rows as a list.

    Tolerates both real AsyncSessions (sync ``scalars()`` / ``all()``)
    and bare AsyncMock sessions (async ``scalars()`` / ``all()``), which
    pre-existing tests pass in. A lookup that cannot run at all returns
    ``[]`` — every caller treats "no row" as "no constraint", so a failed
    guardrail lookup must never break the run it guards. The safe
    direction is fail-open for budgets (the run proceeds) and fail-closed
    for trigger ticks (nothing fires), and both follow from ``[]``.
    """
    try:
        result = await db.execute(stmt)
        scalars = result.scalars()
        if inspect.isawaitable(scalars):
            scalars = await scalars
        rows = scalars.all()
        if inspect.isawaitable(rows):
            rows = await rows
        return list(rows)
    except Exception:  # noqa: BLE001 — guardrail lookups never break runs
        logger.warning("guardrail lookup failed", exc_info=True)
        return []


def _bad_budget_amount(value: Any) -> bool:
    import math as _math  # noqa: PLC0415

    from .tolerant_types import is_junk_number  # noqa: PLC0415

    # FIX3 seam: corrupt stored caps read as marked zero (0 would
    # mean "no cap"); the marker keeps this fail-closed.
    return is_junk_number(value) \
        or not isinstance(value, (int, float)) \
        or isinstance(value, bool) \
        or not _math.isfinite(float(value)) or float(value) < 0


async def _reserved_sums(db: Any, budget_ids: list) -> dict:
    """Active, unexpired reservation totals per budget id.

    Tolerant like ``_guardrail_rows``: a lookup that cannot run
    (mock session, table not yet created on an old database)
    returns {} — the plain check keeps its fail-open shape, while
    ``reserve_budget`` does its own strict read under the lock.
    """
    if not budget_ids:
        return {}
    from sqlalchemy import func, select  # noqa: PLC0415

    cutoff = (datetime.now(UTC) - BUDGET_RESERVATION_TTL).replace(
        tzinfo=None)
    try:
        result = await db.execute(
            select(BudgetReservation.budget_id,
                   func.coalesce(
                       func.sum(BudgetReservation.reserved_tokens), 0),
                   func.coalesce(
                       func.sum(BudgetReservation.reserved_cost_usd), 0.0))
            .where(BudgetReservation.budget_id.in_(budget_ids),
                   BudgetReservation.status == "active",
                   BudgetReservation.created_at >= cutoff)
            .group_by(BudgetReservation.budget_id))
        rows = result.all()
        if inspect.isawaitable(rows):
            rows = await rows
        return {str(r[0]): (int(r[1] or 0), float(r[2] or 0.0))
                for r in rows}
    except Exception:  # noqa: BLE001 — see docstring
        logger.warning("budget reservation lookup failed", exc_info=True)
        return {}


def _budget_scope_words(scope: str) -> str:
    """P51B117-A: budget refusals/warnings are read by the
    person, so no internal scope/id/key or hard-stop jargon."""
    return {"global": "overall", "agent": "this agent's",
            "team": "this team's"}.get(scope, "saved")


def _verdict_for_row(row: Any, scope: str, key: str,  # noqa: PLR0911
                     estimated_tokens: int | None,
                     estimated_cost_usd: float | None,
                     reserved_tokens: int = 0,
                     reserved_cost_usd: float = 0.0) -> BudgetVerdict:
    """One budget row's verdict; in-flight reservations count as
    already spent (P30), so a concurrent run's worst case is
    visible before it records actual usage."""
    # P29-AUTO-AGENT: a stored hard-stop budget whose cap/ledger is
    # not a valid amount (NaN/infinity/negative — save-time
    # validation refuses these) compared false against every spend,
    # so the gate silently never fired. Spend caps fail closed.
    # Warn-only rows keep their chosen warn behaviour.
    if row.hard_stop and (_bad_budget_amount(row.token_cap)
                          or _bad_budget_amount(row.cost_cap_usd)
                          or _bad_budget_amount(row.spent_tokens)
                          or _bad_budget_amount(row.spent_cost_usd)):
        return BudgetVerdict(
            allowed=False, budget_id=row.id,
            reason=(f"Your {_budget_scope_words(scope)} budget "
                    "setting is not a valid amount, so this run "
                    "did not start and the model was not called. "
                    "Fix it in Settings under Budgets."),
            estimated_tokens=estimated_tokens,
            estimated_cost_usd=estimated_cost_usd)
    spent_tokens = (row.spent_tokens or 0) + max(0, reserved_tokens)
    spent_cost = (row.spent_cost_usd or 0.0) + max(0.0, reserved_cost_usd)
    # P3-71: worst-case crossing — spent + reserved + estimate
    # over the cap (but not already over: that is the plain
    # over-cap verdict below, with its own wording).
    est_over_token = (
        estimated_tokens is not None and row.token_cap > 0
        and spent_tokens + max(0, int(estimated_tokens)) > row.token_cap
        and spent_tokens < row.token_cap)
    est_over_cost = (
        estimated_cost_usd is not None and row.cost_cap_usd > 0
        and spent_cost + max(0.0, float(estimated_cost_usd))
        > row.cost_cap_usd
        and spent_cost < row.cost_cap_usd)
    if est_over_token or est_over_cost:
        which = "word limit" if est_over_token else "spending limit"
        estimate_text = (
            f"this run could use up to {estimated_tokens} tokens"
            + (f" / ${estimated_cost_usd:.4f}"
               if estimated_cost_usd is not None else "")
            + f" and would cross your "
              f"{_budget_scope_words(scope)} {which} "
            f"({spent_tokens} tokens, ${spent_cost:.2f} "
            f"already used or held; limits {row.token_cap} tokens / "
            f"${row.cost_cap_usd:.2f})")
        if row.hard_stop:
            return BudgetVerdict(
                allowed=False, budget_id=row.id,
                reason=(f"This run did not start: "
                        f"{estimate_text}. Raise the limit in "
                        "Settings under Budgets, or make the "
                        "task smaller."),
                estimated_tokens=estimated_tokens,
                estimated_cost_usd=estimated_cost_usd)
        return BudgetVerdict(
            allowed=True, budget_id=row.id,
            warning=(f"Your budget only warns, so this run "
                         f"continues: {estimate_text}."),
            estimated_tokens=estimated_tokens,
            estimated_cost_usd=estimated_cost_usd)
    over_token = row.token_cap > 0 and spent_tokens >= row.token_cap
    over_cost = row.cost_cap_usd > 0 and spent_cost >= row.cost_cap_usd
    if not (over_token or over_cost):
        ratio = 0.0
        if row.token_cap > 0:
            ratio = max(ratio, spent_tokens / row.token_cap)
        if row.cost_cap_usd > 0:
            ratio = max(ratio, spent_cost / row.cost_cap_usd)
        if 0 < row.warn_fraction <= ratio:
            return BudgetVerdict(
                allowed=True, budget_id=row.id,
                warning=(f"Budget {row.id} is at {ratio:.0%} of its cap "
                         f"({spent_tokens} tokens, "
                         f"${spent_cost:.2f} spent or reserved)."),
                estimated_tokens=estimated_tokens,
                estimated_cost_usd=estimated_cost_usd)
        return BudgetVerdict(allowed=True, budget_id=row.id,
                             estimated_tokens=estimated_tokens,
                             estimated_cost_usd=estimated_cost_usd)
    if not row.hard_stop:
        return BudgetVerdict(
            allowed=True, budget_id=row.id,
            warning=("Your budget is over its limit, but it "
                     "only warns, so this run continues."),
            estimated_tokens=estimated_tokens,
            estimated_cost_usd=estimated_cost_usd)
    which = ("word limit" if over_token else "spending limit")
    return BudgetVerdict(
        allowed=False, budget_id=row.id,
        reason=(f"This run did not start because your "
                f"{_budget_scope_words(scope)} {which} has "
                f"been reached ({spent_tokens} tokens, "
                f"${spent_cost:.2f} used or held). Raise the "
                "limit in Settings under Budgets to run again."),
        estimated_tokens=estimated_tokens,
        estimated_cost_usd=estimated_cost_usd)


def _combine_verdicts(verdicts: list, estimated_tokens: Any,
                      estimated_cost_usd: Any) -> BudgetVerdict:
    """Tightest duplicate row wins (P30): duplicate budget rows for
    one scope exist in the wild (no unique constraint; a create
    race can mint them), and reading one arbitrary row let the
    looser cap govern while spend landed on the other."""
    for verdict in verdicts:
        if not verdict.allowed:
            return verdict
    for verdict in verdicts:
        if verdict.warning:
            return verdict
    if verdicts:
        return verdicts[0]
    return BudgetVerdict(allowed=True,
                         estimated_tokens=estimated_tokens,
                         estimated_cost_usd=estimated_cost_usd)


async def check_budget(db: Any, user_id: str, scope: str,
                       scope_id: str | None = None,
                       estimated_tokens: int | None = None,
                       estimated_cost_usd: float | None = None,
                       ) -> BudgetVerdict:
    """Pre-run hard-stop check for one budget scope.

    No budget row, or a row with no caps, allows the run. A row whose
    ledger already reached a cap denies it when ``hard_stop`` is set
    (warn-only rows allow with a warning). The caller checks the
    agent scope and the global scope; project scope is checked by
    the trigger/automation path when a project id is supplied.

    P3-71 worst-case refusal: when the caller supplies a worst-case
    estimate (see ``worst_case_estimate``), a hard-stop budget also
    refuses BEFORE the run when spent + estimate would cross the
    cap — the call is refused before it can spend, not stopped after
    the ledger crosses. Warn-only budgets allow with a warning that
    names the estimate. An estimate of None on an axis (unknown
    price) cannot prove a crossing on that axis and does not refuse.

    P30-AUTO-AGENT: in-flight reservations (``reserve_budget``)
    count as spent here, so this plain check also sees concurrent
    runs' worst cases. A check alone still cannot stop two runs
    racing each other — reserving paths must use
    ``reserve_budget``, which decides under the budget row lock.
    """
    from sqlalchemy import select  # noqa: PLC0415

    scope, key = _budget_key(scope, scope_id)
    if estimated_tokens is not None and (
            isinstance(estimated_tokens, bool)
            or _bad_budget_amount(estimated_tokens)):
        estimated_tokens = None
    if estimated_cost_usd is not None and (
            isinstance(estimated_cost_usd, bool)
            or _bad_budget_amount(estimated_cost_usd)):
        estimated_cost_usd = None
    rows = await _guardrail_rows(
        db,
        select(RunBudget).where(
            RunBudget.user_id == user_id,
            RunBudget.scope == scope,
            RunBudget.scope_id == key,
        ),
    )
    if not rows:
        return BudgetVerdict(allowed=True,
                             estimated_tokens=estimated_tokens,
                             estimated_cost_usd=estimated_cost_usd)
    reserved = await _reserved_sums(db, [r.id for r in rows])
    return _combine_verdicts(
        [_verdict_for_row(r, scope, key, estimated_tokens,
                          estimated_cost_usd,
                          *reserved.get(r.id, (0, 0.0)))
         for r in rows],
        estimated_tokens, estimated_cost_usd)


async def reserve_budget(user_id: str, scope: str,  # noqa: PLR0911
                         scope_id: str | None = None,
                         estimated_tokens: int | None = None,
                         estimated_cost_usd: float | None = None,
                         ) -> BudgetVerdict:
    """Atomically reserve a run's worst-case estimate (P30).

    The P29 leftover: the gate checked spent + estimate, then the
    run recorded actual spend at close, so concurrent runs could
    each pass and together overshoot a hard-stop cap. Reserving
    decides under the budget rows' write lock (SQLite serialises
    writers; other dialects lock the rows ``FOR UPDATE``) and
    commits a reservation row before any model call, so the next
    run's check/reserve sees this run's worst case. The caller
    settles with ``settle_budget_reservations`` at close — actual
    usage replaces the estimate in the ledger, exactly once.

    No budget / no caps: allowed, nothing reserved. Warn-only:
    allowed with the warning, still reserved (other scopes and
    later checks stay honest). A hard-stop budget whose stored
    amounts are invalid, or a reservation that cannot be decided,
    fails closed — spending past an unchecked cap is the bug this
    closes (the P29 claim rule). Own session: the caller's
    transaction is never committed underneath it.
    """
    import asyncio as _asyncio  # noqa: PLC0415
    import uuid as _uuid  # noqa: PLC0415

    from sqlalchemy import select, update  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    scope, key = _budget_key(scope, scope_id)
    if estimated_tokens is not None and (
            isinstance(estimated_tokens, bool)
            or _bad_budget_amount(estimated_tokens)):
        estimated_tokens = None
    if estimated_cost_usd is not None and (
            isinstance(estimated_cost_usd, bool)
            or _bad_budget_amount(estimated_cost_usd)):
        estimated_cost_usd = None
    for attempt in range(5):
        try:
            async with AsyncSessionLocal() as db:
                # The lock is the FIRST statement: reading first
                # would pin a WAL snapshot from before a concurrent
                # reservation committed. A no-op UPDATE takes the
                # SQLite write lock (waiting out the holder);
                # other dialects lock the rows FOR UPDATE. Every
                # read below then sees all committed reservations.
                bind = getattr(db, "bind", None)
                dialect = bind.dialect.name if bind is not None else ""
                if dialect and dialect != "sqlite":
                    await db.execute(
                        select(RunBudget.id).where(
                            RunBudget.user_id == user_id,
                            RunBudget.scope == scope,
                            RunBudget.scope_id == key,
                        ).with_for_update())
                else:
                    await db.execute(
                        update(RunBudget).where(
                            RunBudget.user_id == user_id,
                            RunBudget.scope == scope,
                            RunBudget.scope_id == key,
                        ).values(updated_at=RunBudget.updated_at))
                rows = (await db.execute(
                    select(RunBudget).where(
                        RunBudget.user_id == user_id,
                        RunBudget.scope == scope,
                        RunBudget.scope_id == key,
                    ))).scalars().all()
                if not rows:
                    await db.rollback()
                    return BudgetVerdict(
                        allowed=True,
                        estimated_tokens=estimated_tokens,
                        estimated_cost_usd=estimated_cost_usd)
                capped = [r for r in rows
                          if _bad_budget_amount(r.token_cap)
                          or _bad_budget_amount(r.cost_cap_usd)
                          or (r.token_cap or 0) > 0
                          or (r.cost_cap_usd or 0.0) > 0]
                if not capped:
                    await db.rollback()
                    return BudgetVerdict(
                        allowed=True, budget_id=rows[0].id,
                        estimated_tokens=estimated_tokens,
                        estimated_cost_usd=estimated_cost_usd)
                rows = capped
                reserved = await _reserved_sums(
                    db, [r.id for r in rows])
                verdicts = [
                    _verdict_for_row(r, scope, key, estimated_tokens,
                                     estimated_cost_usd,
                                     *reserved.get(r.id, (0, 0.0)))
                    for r in rows]
                combined = _combine_verdicts(
                    verdicts, estimated_tokens, estimated_cost_usd)
                if not combined.allowed:
                    await db.rollback()
                    return combined
                ids = []
                for row in rows:
                    reservation_id = f"bres-{_uuid.uuid4().hex[:16]}"
                    db.add(BudgetReservation(
                        id=reservation_id, budget_id=row.id,
                        user_id=user_id,
                        reserved_tokens=max(
                            0, int(estimated_tokens or 0)),
                        reserved_cost_usd=max(
                            0.0, float(estimated_cost_usd or 0.0)),
                        status="active",
                        created_at=datetime.now(UTC)))
                    ids.append(reservation_id)
                await db.commit()
                return BudgetVerdict(
                    allowed=True, warning=combined.warning,
                    budget_id=combined.budget_id,
                    estimated_tokens=estimated_tokens,
                    estimated_cost_usd=estimated_cost_usd,
                    reservation_ids=tuple(ids))
        except Exception as exc:  # noqa: BLE001 — decided below
            text = str(exc).lower()
            if ("lock" in text or "busy" in text) and attempt < 4:
                await _asyncio.sleep(0.05 * (attempt + 1))
                continue
            logger.warning("budget reservation failed for %s %s",
                           scope, key, exc_info=True)
            return BudgetVerdict(
                allowed=False,
                reason=("This run did not start because Sangam "
                        "could not check it against your budget, "
                        "so the model was not called. Try again "
                        "in a moment."),
                estimated_tokens=estimated_tokens,
                estimated_cost_usd=estimated_cost_usd)
    return BudgetVerdict(  # pragma: no cover — loop returns
        allowed=False, reason=("This run did not start because your budget "
                        "is busy being checked. Try again in a "
                        "moment."))


async def settle_budget_reservations(reservation_ids: Any,
                                     actual_tokens: Any = 0,
                                     actual_cost_usd: Any = 0.0) -> bool:
    """Settle reservations with actual usage, exactly once (P30).

    The status transition decides: a second settle (double finally,
    retry) is a no-op, and settling after the TTL still records
    the spend that really happened. Invalid actual amounts settle
    as zero — the reservation is always released, and non-finite
    amounts never enter the ledger (P29). Best-effort like
    ``record_run_spend``: logged, never raised. Returns True when
    at least one reservation settled.
    """
    import asyncio as _asyncio  # noqa: PLC0415

    from sqlalchemy import case, func, update  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    ids = [str(i) for i in (reservation_ids or ()) if i]
    if not ids:
        return False
    tokens = 0 if _bad_budget_amount(actual_tokens) \
        else max(0, int(actual_tokens))
    cost = 0.0 if _bad_budget_amount(actual_cost_usd) \
        else max(0.0, float(actual_cost_usd))
    for attempt in range(5):
        try:
            settled_any = False
            async with AsyncSessionLocal() as db:
                # FIX13-PERF: one flip UPDATE ... RETURNING for every
                # reservation (was get + flip + budget update each),
                # spend aggregated per budget. RETURNING names exactly
                # the rows this call flipped, so a concurrent settler
                # still wins its rows and double-settle stays a no-op;
                # per-reservation spend semantics are preserved by
                # multiplying by the flipped count per budget.
                per_budget: dict[str, int] = {}
                unique_ids = list(dict.fromkeys(ids))
                for start in range(0, len(unique_ids), 500):
                    flipped = (await db.execute(
                        update(BudgetReservation)
                        .where(
                            BudgetReservation.id.in_(
                                unique_ids[start:start + 500]),
                            BudgetReservation.status != "settled")
                        .values(status="settled",
                                settled_at=datetime.now(UTC))
                        .returning(BudgetReservation.budget_id)
                        .execution_options(synchronize_session=False))
                    ).scalars().all()
                    for budget_id in flipped:
                        per_budget[budget_id] = \
                            per_budget.get(budget_id, 0) + 1
                settled_any = bool(per_budget)
                if tokens or cost:
                    for budget_id, flipped_count in per_budget.items():
                        _tokens = func.coalesce(
                            RunBudget.spent_tokens, 0) \
                            + tokens * flipped_count
                        _cost = func.coalesce(
                            RunBudget.spent_cost_usd, 0.0) \
                            + cost * flipped_count
                        await db.execute(
                            update(RunBudget)
                            .where(RunBudget.id == budget_id)
                            .values(
                                spent_tokens=case(
                                    (_tokens < 0, 0), else_=_tokens),
                                spent_cost_usd=case(
                                    (_cost < 0.0, 0.0), else_=_cost))
                            .execution_options(synchronize_session=False))
                await db.commit()
                return settled_any
        except Exception as exc:  # noqa: BLE001 — retry below
            text = str(exc).lower()
            if ("lock" in text or "busy" in text) and attempt < 4:
                await _asyncio.sleep(0.05 * (attempt + 1))
                continue
            logger.warning("could not settle budget reservations %s",
                           ids, exc_info=True)
            return False
    return False  # pragma: no cover — loop returns


async def record_run_spend(user_id: str, scope: str,  # noqa: PLR0911
                           scope_id: str | None, tokens: int,
                           cost_usd: float) -> bool:
    """Accumulate one finished run's spend into its budget ledger.

    Own session (the caller's session may be mid-stream); best-effort
    — a ledger failure is logged, never raised. Returns True when a
    row was updated.
    """
    import math as _math  # noqa: PLC0415

    from sqlalchemy import case, func, select, update  # noqa: PLC0415

    from .database import AsyncSessionLocal  # noqa: PLC0415

    # P29-AUTO-AGENT: a non-finite amount must never enter the
    # ledger (infinity blocks every later run forever; NaN makes
    # every comparison false and the cap never fires).
    try:
        _finite = _math.isfinite(float(tokens)) \
            and _math.isfinite(float(cost_usd))
    except (TypeError, ValueError):
        return False
    if isinstance(tokens, bool) or isinstance(cost_usd, bool) \
            or not _finite:
        return False
    if tokens <= 0 and cost_usd <= 0:
        return False
    try:
        scope, key = _budget_key(scope, scope_id)
    except ValueError:
        return False
    try:
        async with AsyncSessionLocal() as db:
            rows = await _guardrail_rows(
                db,
                select(RunBudget).where(
                    RunBudget.user_id == user_id,
                    RunBudget.scope == scope,
                    RunBudget.scope_id == key,
                ),
            )
            if not rows:
                return False
            # P29-AUTO-AGENT: accumulate as a DB increment, not a
            # Python read-modify-write — concurrent finished runs
            # overwrote each other's spend and the ledger under-
            # counted toward the cap. Busy-snapshot losers retry
            # against the fresh ledger.
            for attempt in range(5):
                try:
                    _tokens = func.coalesce(
                        RunBudget.spent_tokens, 0) + max(0, int(tokens))
                    _cost = func.coalesce(
                        RunBudget.spent_cost_usd, 0.0) \
                        + max(0.0, float(cost_usd))
                    # P30-AUTO-AGENT: every duplicate row for the
                    # scope gets the spend, so no ledger copy lags
                    # behind the cap the gate reads.
                    result = await db.execute(
                        update(RunBudget)
                        .where(RunBudget.user_id == user_id,
                               RunBudget.scope == scope,
                               RunBudget.scope_id == key)
                        .values(
                            spent_tokens=case(
                                (_tokens < 0, 0), else_=_tokens),
                            spent_cost_usd=case(
                                (_cost < 0.0, 0.0), else_=_cost)))
                    await db.commit()
                    return bool(result.rowcount)
                except Exception as exc:  # noqa: BLE001 — retry below
                    await db.rollback()
                    text = str(exc).lower()
                    if ("lock" in text or "busy" in text) \
                            and attempt < 4:
                        import asyncio as _asyncio  # noqa: PLC0415

                        await _asyncio.sleep(0.05 * (attempt + 1))
                        continue
                    raise
    except Exception:  # noqa: BLE001 — the ledger never breaks the run
        logger.warning("could not record run spend for %s %s",
                       scope, key, exc_info=True)
        return False


async def tightest_token_cap(db: Any, user_id: str, agent_id: str | None = None,
                             project_id: str | None = None) -> int:
    """Smallest positive token cap across the applicable budgets, else 0.

    The agent loop takes the tightest cap so no single budget can be
    overshot by a run that another budget would have allowed.
    """
    from sqlalchemy import select  # noqa: PLC0415

    caps: list[int] = []
    wanted = [("global", "")]
    if agent_id:
        wanted.append(("agent", agent_id))
    if project_id:
        wanted.append(("project", project_id))
    for scope, key in wanted:
        rows = await _guardrail_rows(
            db,
            select(RunBudget).where(
                RunBudget.user_id == user_id,
                RunBudget.scope == scope,
                RunBudget.scope_id == key,
            ),
        )
        # P30-AUTO-AGENT: duplicate rows — the tightest cap among
        # all of them binds, not an arbitrary first row.
        for row in rows:
            if row is not None and not _bad_budget_amount(
                    row.token_cap) and row.token_cap > 0:
                caps.append(int(row.token_cap))
    return min(caps) if caps else 0


# ---------------------------------------------------------------------------
# (e) Tool-call journal — exactly-once execution
# ---------------------------------------------------------------------------

JOURNAL_STATUSES = ("started", "completed", "failed")




def journal_key(run_id: str, tool_call_id: str) -> str:
    return f"{run_id}:{tool_call_id}"


def args_hash(args: dict | None) -> str:
    canonical = json.dumps(args or {}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def journal_claim(db: Any, *, key: str, run_id: str, user_id: str,
                        tool: str, args: dict | None) -> dict:
    """Claim a tool call before executing it.

    Returns ``{"first": True, "key": ...}`` on the first claim, or
    ``{"first": False, "status": ..., "result_json": ...}`` when the
    key was already claimed for the SAME call — the caller must then
    NOT execute and must use the stored result (``completed``) or
    report the call as interrupted with an unknown result
    (``started``/``failed`` with no result). The claim commits
    immediately so a crash after the claim still leaves the journal
    entry behind.

    P18-AUTO-AGENT: weak models reuse one call id for different
    calls. The same key with a different tool/arguments is a new
    intent, not a replay — it claims under a derived key (returned
    as ``key``; callers must complete that row) instead of returning
    the first call's result or refusing as "interrupted".
    """
    digest = args_hash(args)
    current = key
    while True:
        existing = await db.get(ToolCallJournal, current)
        if existing is not None:
            if existing.tool == tool and (
                    not existing.args_hash
                    or existing.args_hash == digest):
                # "key" rides along only when derived, so the
                # ordinary claim shape is unchanged.
                replay = {"first": False, "status": existing.status,
                          "result_json": existing.result_json}
                if current != key:
                    replay["key"] = current
                return replay
            suffix = hashlib.sha256(
                f"{tool}:{digest}".encode()).hexdigest()[:16]
            derived = f"{current}#{suffix}"
            if derived == current:  # pragma: no cover — hash suffix
                return {"first": False, "status": existing.status,
                        "result_json": existing.result_json}
            current = derived
            continue
        db.add(ToolCallJournal(
            key=current, run_id=run_id, user_id=user_id, tool=tool,
            args_hash=digest, status="started"))
        try:
            await db.commit()
        except Exception:  # noqa: BLE001 — a racing claim loses cleanly
            await db.rollback()
            raced = await db.get(ToolCallJournal, current)
            if raced is not None:
                continue  # re-judge the raced row (replay or derive)
            raise
        claim = {"first": True}
        if current != key:
            claim["key"] = current
        return claim


async def journal_complete(db: Any, *, key: str, status: str,
                           result: dict | None = None) -> bool:
    """Mark a claimed call completed/failed with its result preview.

    ``result`` is stored bounded (2 000 chars, valid JSON) — a preview for the
    recovery path, never a full transcript. Unknown keys and bad
    statuses are a no-op returning False.
    """
    if status not in JOURNAL_STATUSES or status == "started":
        return False
    try:
        row = await db.get(ToolCallJournal, key)
        if row is None:
            return False
        row.status = status
        if result is not None:
            row.result_json = dumps_bounded_value(result, 2000)  # P33-STRESS: valid JSON preview
        row.completed_at = datetime.now(UTC)
        await db.commit()
        return True
    except Exception:  # noqa: BLE001 — journaling never breaks the run
        logger.warning("could not complete journal entry %s", key, exc_info=True)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return False


# ---------------------------------------------------------------------------
# (a) Resume links — a resumed run is a NEW run linked to the old one
# ---------------------------------------------------------------------------



async def record_resume_link(new_run_id: str, old_run_id: str,
                             user_id: str) -> bool:
    """Record a resume edge (own session, best-effort). The old run
    must belong to the same user; an edge that already exists, or an
    old run that is missing/foreign, is a no-op returning False."""

    from .database import AsyncSessionLocal
    from .models import AgentRun

    try:
        async with AsyncSessionLocal() as db:
            old = await db.get(AgentRun, old_run_id)
            if old is None or old.user_id != user_id:
                return False
            if await db.get(RunResumeLink, new_run_id) is not None:
                return False
            db.add(RunResumeLink(
                new_run_id=new_run_id, old_run_id=old_run_id,
                user_id=user_id))
            await db.commit()
            return True
    except Exception:  # noqa: BLE001 — the link never breaks the run
        logger.warning("could not record resume link %s -> %s",
                       old_run_id, new_run_id, exc_info=True)
        return False


# ---------------------------------------------------------------------------
# (d) Scheduled routines — triggers with concurrency + catch-up policies
# ---------------------------------------------------------------------------

TRIGGER_KINDS = ("cron", "webhook", "api")
CONCURRENCY_POLICIES = ("skip", "queue", "parallel")
CATCHUP_POLICIES = ("skip", "once", "all")
MAX_CATCHUP_FIRES = 5




def new_webhook_token() -> tuple[str, str]:
    """Return (raw token, hash) for a webhook trigger. The raw token
    is shown once at creation and never stored."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_token(raw)


def _cron_field_matches(field: str, value: int, minimum: int,
                        maximum: int) -> bool:
    """One cron field against one value: ``*``, ``*/n``, ``a-b``,
    ``a,b`` and plain numbers. Anything unparseable never matches
    (fail closed — a bad expression fires nothing)."""
    field = field.strip()
    if field == "*":
        return True
    for part in field.split(","):
        part = part.strip()
        if not part:
            continue
        if part.startswith("*/"):
            try:
                step = int(part[2:])
            except ValueError:
                continue
            if step > 0 and (value - minimum) % step == 0:
                return True
            continue
        if "-" in part:
            try:
                lo, hi = (int(x) for x in part.split("-", 1))
            except ValueError:
                continue
            if lo <= value <= hi:
                return True
            continue
        try:
            if int(part) == value:
                return True
        except ValueError:
            continue
    return False


def cron_matches(expr: str, when: datetime) -> bool:
    """True when a 5-field cron expression fires at ``when`` (UTC).

    Fields: minute hour day-of-month month day-of-week (0/7 = Sunday).
    Day-of-month and day-of-week follow the standard cron OR rule:
    when both are restricted, either matching fires.
    """
    parts = (expr or "").strip().split()
    if len(parts) != 5:
        return False
    minute, hour, dom, month, dow = parts
    if not _cron_field_matches(minute, when.minute, 0, 59):
        return False
    if not _cron_field_matches(hour, when.hour, 0, 23):
        return False
    if not _cron_field_matches(month, when.month, 1, 12):
        return False
    dom_restricted = dom.strip() != "*"
    dow_restricted = dow.strip() != "*"
    dow_value = (when.weekday() + 1) % 7  # Monday=0 -> 1; Sunday -> 0
    dom_ok = _cron_field_matches(dom, when.day, 1, 31)
    dow_ok = _cron_field_matches(dow, dow_value, 0, 7) or (
        dow.strip() == "7" and dow_value == 0)
    if dom_restricted and dow_restricted:
        if not (dom_ok or dow_ok):
            return False
    elif dom_restricted:
        if not dom_ok:
            return False
    elif dow_restricted:
        if not dow_ok:
            return False
    return True


def trigger_timezone(config: Any) -> str | None:
    """Validated timezone name from a trigger config, or None.

    Round R-C: cron triggers had no timezone at all, so the form's
    "0 9 * * * means 9am every day" fired at 9am world time (UTC) —
    2:30pm for an India-time owner. The timezone now rides the
    trigger config exactly like an automation's; absent means UTC,
    so existing triggers keep their old behaviour.
    """
    from .automations import config_timezone  # noqa: PLC0415

    if isinstance(config, str):
        try:
            config = json.loads(config or "{}")
        except (ValueError, RecursionError):
            return None
    return config_timezone(config)


def next_cron_fire(expr: str, after: datetime,
                   tz_name: str | None = None) -> datetime | None:
    """Next minute after ``after`` (exclusive) matching ``expr``.

    Round S-C: the search used to stop 8 days out, so a monthly
    trigger ("0 9 15 * *", salary day) was refused for most of
    the month, a yearly or 29-February one almost always, and a
    monthly trigger that did get created had its next fire set
    to None after firing — switched on, silently dead. The
    search now jumps month/day/hour at a time up to 4 years out
    (the same horizon automations use), so only a truly
    impossible date (30 February) or a malformed expression
    returns None. With ``tz_name`` the cron fields are that
    zone's wall clock (9am India time is 03:30 UTC) and the
    result stays a UTC instant; wall times that do not exist
    (spring-forward gap) are skipped, never fired shifted.
    """
    from .automations import automation_zone  # noqa: PLC0415

    parts = (expr or "").strip().split()
    if len(parts) != 5:
        return None
    minute_f, hour_f, dom_f, month_f, dow_f = parts
    zone = automation_zone(tz_name)
    if zone is None:
        candidate = (after + timedelta(minutes=1)).replace(
            second=0, microsecond=0)
    else:
        if after.tzinfo is None:
            after = after.replace(tzinfo=UTC)
        candidate = (after.astimezone(zone)
                     + timedelta(minutes=1)).replace(
                         second=0, microsecond=0, tzinfo=None)
    limit = candidate + timedelta(days=366 * 4 + 2)
    while candidate <= limit:
        if not _cron_field_matches(month_f, candidate.month, 1, 12):
            year = candidate.year + (candidate.month == 12)
            month = 1 if candidate.month == 12 else candidate.month + 1
            candidate = candidate.replace(year=year, month=month, day=1,
                                          hour=0, minute=0)
            continue
        dow_value = (candidate.weekday() + 1) % 7
        dom_ok = _cron_field_matches(dom_f, candidate.day, 1, 31)
        dow_ok = (_cron_field_matches(dow_f, dow_value, 0, 7)
                  or (dow_f.strip() == "7" and dow_value == 0))
        dom_restricted = dom_f.strip() != "*"
        dow_restricted = dow_f.strip() != "*"
        if dom_restricted and dow_restricted:
            day_ok = dom_ok or dow_ok
        elif dom_restricted:
            day_ok = dom_ok
        elif dow_restricted:
            day_ok = dow_ok
        else:
            day_ok = True
        if not day_ok:
            candidate = (candidate + timedelta(days=1)).replace(
                hour=0, minute=0)
            continue
        if not _cron_field_matches(hour_f, candidate.hour, 0, 23):
            candidate = (candidate + timedelta(hours=1)).replace(minute=0)
            continue
        if not _cron_field_matches(minute_f, candidate.minute, 0, 59):
            candidate += timedelta(minutes=1)
            continue
        if zone is None:
            return candidate
        instant = candidate.replace(tzinfo=zone).astimezone(UTC)
        if instant > after and instant.astimezone(zone).replace(
                tzinfo=None) == candidate:
            return instant
        candidate += timedelta(minutes=1)
    return None


def validate_trigger(  # noqa: PLR0911, PLR0913, PLR0917 — one arg per trigger field
        kind: str, cron_expr: str | None, target_kind: str,
        concurrency_policy: str, catchup_policy: str,
        timezone: str | None = None) -> str | None:
    """Return an error message or None when the trigger definition is valid."""
    # RAF-E: plain words, never raw field names or an echo of
    # what was typed.
    if kind not in TRIGGER_KINDS:
        return ("Choose how this trigger starts: on a schedule, "
                "from its web address, or when you press fire.")
    if target_kind not in ("automation", "agent_task"):
        return ("Choose what this trigger starts: one of your "
                "automations, or an agent task.")
    if concurrency_policy not in CONCURRENCY_POLICIES:
        return ("Choose what happens if it is already running: "
                "skip the new run, queue it, or run both.")
    if catchup_policy not in CATCHUP_POLICIES:
        return ("Choose what happens after missed runs: skip "
                "them, run once, or run each missed one.")
    if kind == "cron":
        if not cron_expr or len(cron_expr.strip().split()) != 5:
            return ("Write the schedule code in five parts, "
                    "like 0 9 * * * for 9am every day.")
        if timezone:
            from .automations import automation_zone  # noqa: PLC0415

            if automation_zone(timezone) is None:
                return ("That timezone was not understood — write it "
                        "like Asia/Kolkata, or leave it empty for "
                        "world time (UTC).")
        if next_cron_fire(cron_expr, datetime.now(UTC), timezone) is None:
            return ("That schedule can never happen — check the "
                    "day and month in the schedule code (for "
                    "example, February has no 30th).")
    return None


def _as_aware(value: datetime | None) -> datetime | None:
    """Coerce a datetime from the DB to aware UTC.

    SQLite stores datetimes without tzinfo, so rows read back naive
    even though they were written aware; comparing a naive value
    with an aware ``now`` raises TypeError. Naive values are UTC
    (every writer in this module uses UTC).
    """
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


async def fire_due_triggers(db: Any, now: datetime | None = None) -> list[dict]:
    """Fire every enabled cron trigger whose time has come.

    Pure over the DB (no clock hidden inside except the default
    ``now``): find due triggers, apply the concurrency policy
    (``skip`` drops the fire when a run from this trigger is still
    running; ``queue`` allows one queued fire; ``parallel`` always
    fires), apply the catch-up policy for missed fires (``skip``
    drops them, ``once`` fires a single catch-up, ``all`` fires up
    to ``MAX_CATCHUP_FIRES``), execute the target, and advance
    ``last_fired_at`` / ``next_fire_at`` in the same commit as the
    run record so a fire is never lost or double-counted. Returns
    one result dict per trigger considered.
    """
    from sqlalchemy import select

    from .models import AgentRun

    now = now or datetime.now(UTC)
    # Round S-C heal: a switched-on monthly trigger created
    # before the 8-day search was fixed can sit enabled with
    # next_fire_at None — on, but never firing, with nothing on
    # screen saying so. Recompute its next slot from now (no
    # surprise catch-up fire for slots missed while it was
    # dead). Switched-off triggers are never touched.
    stranded = await _guardrail_rows(
        db,
        select(RunTrigger).where(
            RunTrigger.enabled.is_(True),
            RunTrigger.kind == "cron",
            RunTrigger.next_fire_at.is_(None),
        ),
    )
    healed = False
    for trigger in stranded:
        nxt = (next_cron_fire(trigger.cron_expr, now,
                              trigger_timezone(trigger.config_json))
               if trigger.cron_expr else None)
        if nxt is not None:
            trigger.next_fire_at = nxt
            healed = True
    if healed:
        await db.commit()
    rows = await _guardrail_rows(
        db,
        select(RunTrigger).where(
            RunTrigger.enabled.is_(True),
            RunTrigger.kind == "cron",
            RunTrigger.next_fire_at.is_not(None),
            RunTrigger.next_fire_at <= now,
        ),
    )
    results: list[dict] = []
    for trigger in rows:
        # SQLite returns datetimes naive; coerce before comparing.
        trigger.next_fire_at = _as_aware(trigger.next_fire_at)
        result = await _fire_trigger_once(
            db, trigger, now, AgentRun,
            reason="due",
        )
        results.append(result)
    return results


async def fire_trigger_now(db: Any, trigger: RunTrigger,
                           now: datetime | None = None) -> dict:
    """Fire one trigger explicitly (manual API call or webhook hit).

    Unlike the due tick, an explicit fire never advances the cron
    schedule — it records ``last_fired_at`` only, so the next
    scheduled slot still fires on time. Concurrency policy still
    applies (a ``skip`` trigger with a run in flight declines).
    """
    from .models import AgentRun

    return await _fire_trigger_once(
        db, trigger, now or datetime.now(UTC), AgentRun,
        reason="manual", advance_schedule=False)


async def _trigger_is_running(db: Any, trigger_id: str) -> bool:
    """True when a run created by this trigger is still ``running``."""
    from sqlalchemy import select

    from .models import AgentRun

    # Trigger-created runs carry the trigger id in the title prefix
    # (see _fire_trigger_once) — the durable, queryable link, since
    # AgentRun has no trigger column.
    rows = await _guardrail_rows(
        db,
        select(AgentRun).where(
            AgentRun.status == "running",
            AgentRun.title.like(f"[trigger:{trigger_id}]%"),
        ).limit(1),
    )
    return bool(rows)


async def _fire_trigger_once(db: Any, trigger: RunTrigger, now: datetime,
                             AgentRun: Any, reason: str,
                             advance_schedule: bool = True) -> dict:
    """Execute one trigger fire (due, webhook or manual) with its policies.

    P3-29: the trigger row's scalars are captured up front — the
    target's session work (rollback + commit in ``execute_automation``)
    can expire the row, and reading an attribute off it afterwards
    raises MissingGreenlet outside any try (a failing automation used
    to 500 the fire route this way). Nothing below the fire loop
    touches the row's attributes.
    """
    trigger_id = trigger.id
    trigger_kind = trigger.kind
    trigger_cron = trigger.cron_expr
    trigger_tz = trigger_timezone(trigger.config_json)
    # Concurrency: skip drops the fire when a previous run from this
    # trigger is still running. Queue/parallel proceed (queue is
    # honoured by the single-fire-per-tick shape: at most one fire
    # per tick per trigger, so a queue never grows unboundedly).
    if trigger.concurrency_policy == "skip":
        if await _trigger_is_running(db, trigger_id):
            return {"trigger_id": trigger_id, "fired": False,
                    "reason": "skipped: previous run still running"}
    # Catch-up: how many fires are owed for missed schedule slots.
    fires = 1
    next_fire = _as_aware(trigger.next_fire_at)
    if trigger_kind == "cron" and next_fire is not None:
        missed = 0
        probe = next_fire
        while probe is not None and probe <= now and missed < MAX_CATCHUP_FIRES:
            missed += 1
            probe = (next_cron_fire(trigger_cron or "", probe, trigger_tz)
                     if trigger_cron else None)
        if trigger.catchup_policy == "skip":
            fires = 1
        elif trigger.catchup_policy == "once":
            fires = 1
        elif trigger.catchup_policy == "all":
            fires = max(1, missed)
    fired_runs: list[str] = []
    error: str | None = None
    for _ in range(fires):
        try:
            run_id = await _execute_trigger_target(db, trigger, now)
            fired_runs.append(run_id)
        except Exception as exc:  # noqa: BLE001 — one bad fire never kills the tick
            error = str(exc)[:300]
            logger.warning("trigger %s fire failed: %s", trigger_id, exc)
            break
    # Advance the schedule from the fire time (not from the stale
    # next_fire_at): a missed-slot fire never re-fires the same slot.
    # Manual/webhook fires do not advance the schedule — only the
    # due tick reschedules, so an explicit fire never skips a slot.
    trigger.last_fired_at = now
    if advance_schedule and trigger_kind == "cron" and trigger_cron:
        trigger.next_fire_at = next_cron_fire(trigger_cron, now, trigger_tz)
    await db.commit()
    return {"trigger_id": trigger_id, "fired": bool(fired_runs),
            "runs": fired_runs, "reason": reason,
            **({"error": error} if error else {})}


async def _execute_trigger_target(db: Any, trigger: RunTrigger,
                                  now: datetime) -> str:
    """Run a trigger's target and return the created run id.

    Automation targets reuse ``execute_automation`` (the same path as
    a manual run-now). Inline agent-task targets run the agent loop
    directly, bounded to 5 iterations like the automation agent
    action, and are recorded in the durable run history with the
    trigger prefix in the title so the concurrency check can find
    them. Project-scope budgets are checked here when the trigger
    config carries a ``project_id``.
    """
    import json as _json

    from .run_history import RunOutcome, begin_run, close_run

    # P3-29: capture the trigger scalars up front (same expired-row
    # reason as _fire_trigger_once — see there): the target's session
    # work can expire the row, so the notify hook and the run
    # recording below use these, never the row's attributes.
    trigger_id = trigger.id
    trigger_user_id = trigger.user_id
    config = {}
    try:
        config = _json.loads(trigger.config_json or "{}")
    except (ValueError, TypeError, RecursionError):
        config = {}
    project_id = config.get("project_id") if isinstance(config, dict) else None
    if project_id:
        verdict = await check_budget(db, trigger_user_id, "project", project_id)
        if not verdict.allowed:
            raise RuntimeError(f"Trigger blocked: {verdict.reason}")
    prefix = f"[trigger:{trigger_id}] "
    if trigger.target_kind == "automation":

        from .automation_integrations import notify_trigger_run_finished
        from .automations import execute_automation
        from .models import Automation

        auto = None
        if trigger.target_id:
            auto = await db.get(Automation, trigger.target_id)
        if auto is None or auto.user_id != trigger_user_id:
            raise RuntimeError("Trigger target automation not found.")
        # SB-02: a trigger must not fire a switched-off automation.
        if not auto.enabled:
            raise RuntimeError(
                f"'{auto.name}' is switched off, so the trigger "
                "did not run it. Switch the automation on first.")
        # P3-29: a finished trigger run posts its result back to the
        # account's matching integrations (D-P329-6). Automation runs
        # have no AgentRun row, so tokens/cost are honestly 0 here.
        # The notify never raises; a failed automation still reports
        # its failure, then the error propagates as before.
        try:
            result = await execute_automation(auto, db)
        except Exception as exc:
            failed_run_id = str(getattr(exc, "run_id", "") or "")
            if failed_run_id:
                await notify_trigger_run_finished(
                    trigger_id=trigger_id, user_id=trigger_user_id,
                    run_id=failed_run_id, status="error")
            raise
        # P21-AUTO-AGENT: an already-running refusal is not a done
        # run — surface it as the fire's failure, honestly.
        if result.get("status") == "already_running":
            raise RuntimeError(
                str(result.get("error") or result.get("detail")
                    or "Automation did not run."))
        run_id = str(result.get("run_id") or "")
        await notify_trigger_run_finished(
            trigger_id=trigger_id, user_id=trigger_user_id,
            run_id=run_id, status="done")
        return run_id
    # Inline agent task.
    from .code_agent import run_agent
    from .llm import default_model_id

    # P29-AUTO-AGENT: a non-text task/model (weak draft / hand
    # edit) crashed raw on .strip(); refuse plainly instead.
    _raw_task = config.get("task")
    task = _raw_task.strip() if isinstance(_raw_task, str) else ""
    if not task:
        raise RuntimeError(
            "Trigger agent task is empty. Edit the trigger and add "
            "the task text.")
    _raw_model = config.get("model")
    model_id = _raw_model.strip() if isinstance(_raw_model, str) else ""
    if not model_id:
        model_id = await default_model_id(db, user_id=trigger_user_id) or ""
    if not model_id:
        raise RuntimeError("No model available for trigger agent run.")
    # P29-AUTO-AGENT: inline trigger tasks spend the model like
    # automation agent runs, so the global budget gate applies
    # here too — it was checked only for project scope, and a
    # hard-stop global budget could be bypassed via a trigger.
    _estimate = worst_case_estimate(task, steps=5,
                                    model_id=model_id or None)
    # P30-AUTO-AGENT: reserve (not just check) the worst case on
    # every applicable scope, and settle with actual usage below —
    # trigger runs previously recorded no spend into the ledger,
    # and a check alone raced concurrent runs.
    _reservation_ids: list = []
    for _scope, _scope_id in (("project", project_id),
                              ("global", None)):
        if _scope == "project" and not _scope_id:
            continue
        _verdict = await reserve_budget(
            trigger_user_id, _scope, _scope_id,
            estimated_tokens=_estimate["estimated_tokens"],
            estimated_cost_usd=_estimate["estimated_cost_usd"])
        if not _verdict.allowed:
            await settle_budget_reservations(_reservation_ids, 0, 0.0)
            raise RuntimeError(
                f"Trigger blocked: {_verdict.reason}")
        _reservation_ids.extend(_verdict.reservation_ids)
    steps: list[dict] = []
    status = "done"
    error: str | None = None
    latest_usage: dict = {}
    run_id = None
    try:
        # P31-AUTO-AGENT: begin_run inside the try — its failure
        # leaked the reservations taken above.
        run_id = await begin_run(
            user_id=trigger_user_id, kind="agent",
            title=f"{prefix}{task[:150]}", model=model_id)
        # RAA-F+G judge F1: unattended run — clear any
        # inherited owner-session tool context.
        from .auth import unattended_tool_context

        with unattended_tool_context():
            async for step in run_agent(
                    task, model_id, db, user_id=trigger_user_id,
                    max_iterations=5, run_id=run_id,
                    on_usage_detail=lambda snap: latest_usage.update(snap)):
                from .run_history import append_step

                append_step(steps, {"kind": step.kind, "content": step.content,
                                    **({"tool": step.tool_name} if step.tool_name else {}),
                                    **({"approval_id": step.approval_id} if step.approval_id else {})})
                if step.kind == "error":
                    status = "error"
                    error = step.content
    except Exception as exc:  # noqa: BLE001 — the run record keeps the failure
        status = "error"
        error = str(exc)
    finally:
        # P30-AUTO-AGENT: actual usage replaces the reserved
        # worst case in the budget ledgers, exactly once.
        await settle_budget_reservations(
            _reservation_ids,
            int(latest_usage.get("total_tokens") or 0),
            float(latest_usage.get("cost_usd") or 0.0))
        await close_run(run_id, trigger_user_id,
                        RunOutcome(status=status, error=error, steps=steps),
                        latest_usage)
        # P3-29: post the finished run's result back to the matching
        # integrations (D-P329-6). Never raises; a failed post is a
        # recorded attempt, not a failed run. Skipped when begin_run
        # failed (no run id to report).
        if run_id:
            from .automation_integrations import notify_trigger_run_finished

            await notify_trigger_run_finished(
                trigger_id=trigger_id, user_id=trigger_user_id,
                run_id=run_id, status=status,
                tokens=int(latest_usage.get("total_tokens") or 0),
                cost_usd=float(latest_usage.get("cost_usd") or 0.0))
    return run_id or ""


async def start_run_trigger_scheduler(app=None) -> None:
    """Trigger/automation/night scheduler loop (Round L switch).

    Every 60 s, if scheduled runs are on (the owner's in-app
    switch or the operator env opt-in), fires due cron triggers
    via ``fire_due_triggers``. Off by default, so a stock Sangam
    never runs anything on a schedule the user did not ask for;
    turning the switch on in the UI needs no restart.
    """
    import asyncio

    while True:
        await asyncio.sleep(60)
        try:
            from .database import AsyncSessionLocal
            from .scheduled_runs import enabled

            async with AsyncSessionLocal() as db:
                if not await enabled(db):
                    continue
                fired = await fire_due_triggers(db)
                if fired:
                    logger.info("Run triggers fired: %s",
                                [(r["trigger_id"], r["fired"]) for r in fired])
                # P7-10: automations' own schedules fire in the same
                # opt-in loop (check-first; model only on change).
                from .automations import fire_due_automations

                autos = await fire_due_automations(db)
                if autos:
                    logger.info("Automations fired: %s",
                                [(r["automation_id"], r["status"])
                                 for r in autos])
                # P48-NIGHT: due overnight-queue items run in the
                # same opt-in loop (caps + exactly-once claim in
                # backend.night); finished nights get their morning
                # report told, held until quiet hours end.
                from .night import run_due as run_due_night_items

                night = await run_due_night_items(db)
                if night["ran"] or night["reports_told"]:
                    logger.info("Night queue tick: %s",
                                [(r["id"], r["status"])
                                 for r in night["ran"]])
        except Exception:  # noqa: BLE001 — the scheduler never crashes the app
            logger.warning("run-trigger tick failed", exc_info=True)
