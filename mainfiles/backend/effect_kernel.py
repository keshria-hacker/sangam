"""effect_kernel.py — SAFE-0 Batch 1 effect/approval kernel (SB-01).

One place that answers, effect-first and fail-closed:

* What kind of effect is this tool call / workflow definition?
  Delete, publish, spend and send are the never-Always floor:
  blanket ``allow_always`` / ``automatic`` policies must never
  cover them, on any surface (standing law, STEP0_TK1_DEFINITIONS).
* What exactly would happen? A server-computed, redacted summary
  plus a hash binding the approval to that exact effect. An
  approval presented for a different effect (edited recipient,
  amount, destination) does not verify — fail closed.
* Has this effect already been claimed? Claim-before-effect so a
  retry/replay of the same intent cannot apply it twice, and the
  same key with a different effect is a conflict, never a pass.
* May a paired device do this? A paired phone is not the owner
  session: it must not mint credentials or widen its own scope.

Pure stdlib, no backend imports, so every surface (agent loop,
chat gate, workflow routes, auth) can consult it without cycles.
This is the SB-01 slice of SAFE-0 Batch 1, not the whole batch:
remaining items are listed in docs/planning/CURRENT_STATE.md.
"""
from __future__ import annotations

import ast
import hashlib
import json
import posixpath
import re
import threading
from dataclasses import dataclass
from typing import Any

# ---------------------------------------------------------------------------
# Effect classification — the never-Always floor.
# ---------------------------------------------------------------------------

DELETE = "delete"
PUBLISH = "publish"
SPEND = "spend"
SEND = "send"
# RZ-A: writing a file outside Sangam's workspace (a folder the
# owner shared) overwrites the owner's own files, so it asks for
# every call like a delete. Workspace writes keep their policy.
WRITE = "write"
# RAF-A: a dynamic tool that runs code/commands asks every time
# like a delete — execute_command/run_script rode automatic.
EXECUTE = "execute"

NEVER_ALWAYS_KINDS = frozenset(
    {DELETE, PUBLISH, SPEND, SEND, WRITE, EXECUTE})

# Built-in tools whose effect is on the floor whatever the args say.
_FLOOR_TOOLS: dict[str, str] = {
    # Delete (incl. undo, which deletes/restores saved work).
    "delete_note": DELETE,
    "delete_artifact": DELETE,
    "delete_automation": DELETE,
    "delete_life_entry": DELETE,
    "delete_workflow": DELETE,
    "calendar_delete_event": DELETE,
    "undo_action": DELETE,
    # Publish.
    "publish_artifact": PUBLISH,
    # Spend: model/media budget or delegating work that spends it.
    "generate_image": SPEND,
    "render_motion_scene": SPEND,
    "delegate_to_agent": SPEND,
    "queue_for_night": SPEND,
    "run_automation_now": SPEND,
    "run_workflow": SPEND,
    "test_workflow_node": SPEND,
    # Send / arming a sender: creating or editing an automation or
    # workflow can plant send/spend steps the owner then arms.
    # SB-08 egress: a model-chosen web query / page URL leaves the
    # machine (and can carry private text read earlier in the run),
    # so web tools are confirmed egress — exact query/URL shown,
    # blanket allow_always/automatic never cover them. The owner's
    # own manual search toggle in chat is separate consent and does
    # not pass through the tool gate.
    "web_search": SEND,
    "extract_web_page": SEND,
    "create_automation": SEND,
    "create_workflow": SEND,
    "update_automation": SEND,
    "update_workflow": SEND,
}

# Arming tools: on the floor only when they switch something ON.
# Switching off is always safe; an unreadable arg fails closed.
_ARMING_TOOLS = frozenset({"set_automation_enabled",
                           "set_workflow_enabled"})

# Dynamic (MCP/connector/OpenAPI) tool names: judge the effect the
# name declares. A name that says delete/publish/send/pay is on
# the floor even though no matrix row exists for it. Names arrive
# in every spelling a server chooses — snake_case, camelCase,
# dotted (``gmail.send``), hyphenated, slashed — so the name is
# split into word tokens first; the old underscore-only patterns
# let ``sendEmail`` / ``deleteUser`` / ``payNow`` slip past the
# floor and run unasked under the automatic policy (lane C audit).
_DYNAMIC_FLOOR_TOKENS = (
    # RAF-A: the whole verb family — drop/trash/cancel/close/kill
    # delete, upload/deploy publish, invite/submit/reply/forward
    # send, order/book/donate/subscribe spend, execute/run/eval
    # run code. Only the first spelling of each effect was judged,
    # so drop_table/order_food/execute_command ran unasked.
    (DELETE, frozenset({"delete", "remove", "destroy", "purge",
                        "erase", "wipe", "truncate", "drop",
                        "trash", "cancel", "close", "kill",
                        "terminate", "disable", "deactivate",
                        "unsubscribe", "discard", "revoke", "deleted",
                        "removed", "clear",
                        # RAG-A: ban/suspend/block end an account's
                        # access exactly like disable/deactivate.
                        "ban", "suspend", "block",
                        # RAG judge: lock/freeze ends access too.
                        "lock", "freeze",
                        # RAH-A: shred/kick/eject destroy or end
                        # access like delete; blacklist blocks.
                        "shred", "kick", "eject", "blacklist",
                        "unpair",
                        # RAH judge: reject/deny/decline refuse
                        # access, unpublish/yank withdraw a
                        # release, rollback/deprovision/reboot/
                        # shutdown/demote end or undo a live thing.
                        "reject", "deny", "decline", "unpublish",
                        "yank", "rollback", "deprovision",
                        "reboot", "shutdown", "demote",
                        # RAI-A: flush/nuke/obliterate/expunge/
                        # annihilate/shadowban destroy or end
                        # access like wipe/ban.
                        "flush", "nuke", "obliterate", "expunge",
                        "annihilate", "shadowban",
                        # RAI judge: vaporize/incinerate destroy,
                        # unfollow/unpin/unhide end a public act.
                        "vaporize", "incinerate", "unfollow",
                        "unpin", "unhide",
                        # RAJ-A: deauthorizing ends access like
                        # revoking.
                        "deauthorize"})),
    (PUBLISH, frozenset({"publish", "share", "grant", "upload",
                         "deploy", "public",
                         # RAG-A: merging lands code on the shared
                         # branch; releasing ships it — publish.
                         "merge", "release",
                         # RAH-A: reposting/whitelisting/
                         # impersonating publish or grant access.
                         "repost", "retweet", "whitelist",
                         "impersonate",
                         # RAH judge: authorizing grants access;
                         # forking/reopening/unarchiving/unblocking
                         # publish or restore access.
                         "authorize", "authorise", "fork",
                         "reopen", "unarchive", "unblock",
                         # RAI-A: redeploying publishes again.
                         "redeploy",
                         # RAI judge: exfiltrating/leaking/
                         # revealing publish data out; forging/
                         # hijacking/escalating grant authority;
                         # following/pinning publish; reactivating
                         # and monetizing restore/earn in public.
                         "exfiltrate", "leak", "reveal", "forge",
                         "hijack", "escalate", "follow", "pin",
                         "reactivate", "monetize", "takedown"})),
    (SEND, frozenset({"send", "email", "mail", "notify", "message",
                      "sms", "tweet", "webhook", "invite",
                      "submit", "reply", "forward", "dispatch",
                      "sent",
                      # RAG-A: approving is an authority act
                      # (approve_payment is spend, paired below).
                      "approve",
                      # RAH-A: broadcasting/announcing sends.
                      "broadcast", "announce",
                      # RAI judge: reporting/flagging sends a
                      # moderation act out.
                      "report", "flag"})),
    (SPEND, frozenset({"pay", "charge", "purchase", "spend", "buy",
                       "transfer", "refund", "withdraw", "checkout",
                       "order", "book", "donate", "subscribe",
                       "bid", "rent", "invoice", "paid", "void", "wire",
                       # RAG-A: the money nouns/verbs themselves —
                       # make/collect/approve payment, payout,
                       # release/add funds, upgrade/renew a plan
                       # spend exactly like pay. Read views cancel
                       # (list_payments/get_payment stay reads).
                       "payment", "payout", "funds", "upgrade",
                       "downgrade", "renew",
                       # RAG judge: topup (one word) and reserve
                       # spend like top_up / book.
                       "topup", "reserve",
                       # RAH-A: redeem/debit/credit/bill/settle
                       # and trade/sell/lend/borrow/repay move
                       # money like pay. Noun views cancel beside
                       # a read verb (get_credit/list_trades).
                       "redeem", "debit", "credit", "bill",
                       "settle", "trade", "sell", "lend",
                       "borrow", "repay",
                       # RAH judge: leasing/hiring commit money
                       # like renting/booking.
                       "lease", "hire",
                       # RAI-A: depositing / cashing out (one
                       # word) moves money like withdraw.
                       "deposit", "cashout",
                       # RAI judge: remitting, chargebacks and
                       # foreclosure move/seize money.
                       "remit", "chargeback", "foreclose",
                       # RAJ-A: payroll moves money like pay
                       # (payroll_history is a noun view below).
                       "payroll"})),
    (EXECUTE, frozenset({"execute", "eval", "spawn", "exec",
                         "invoke"})),
)
# Read/draft verbs that cancel a floor token in the same name:
# ``email_list_messages`` reads mail, it does not send it;
# ``search_orders``/``get_uploads`` read, they do not spend or
# publish. Delete/execute are never cancelled this way —
# ``list_deleted`` still says delete — and a name carrying a
# strong effect verb beside a read verb still asks.
_READ_TOKENS = frozenset({"list", "read", "get", "search", "fetch",
                          "draft", "view", "show", "count"})
# RAG-A: singular verb forms are strong, plural noun views are
# not — fetch_upload/search_invite act, list_uploads/list_invites
# only read. Judged on the raw tokens, before stemming.
_READ_CANCEL_STRONG_RAW = {
    PUBLISH: frozenset({"upload", "deploy", "repost", "retweet"}),
    SEND: frozenset({"invite", "reply", "forward", "approve",
                     "broadcast", "announce"}),
    SPEND: frozenset({"redeem", "sell", "trade"}),
}
_READ_CANCEL_STRONG = {
    # Noun-shaped tokens (uploads/invites/grants) cancel beside a
    # read verb; the verb forms floor on their own without one.
    SEND: frozenset({"send", "notify", "tweet", "submit", "sent"}),
    PUBLISH: frozenset({"publish"}),
    SPEND: frozenset({"pay", "buy", "charge", "purchase",
                      "checkout", "paid", "donate", "subscribe"}),
}


def _name_tokens(tool_name: str) -> list[str]:
    """Word tokens of a tool name across naming conventions."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", tool_name)
    # RAF-A: acronym-then-word (DELETEuser) and letter/digit
    # joins (delete2, send2fa) tokenised as one unknown word.
    # Acronym split runs first, or the camel rule below cuts
    # DELET|Euser and the verb is lost.
    spaced = re.sub(r"(?<=[A-Z]{2})(?=[a-z])", " ", spaced)
    spaced = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", spaced)
    spaced = re.sub(r"(?<=[A-Za-z])(?=[0-9])|(?<=[0-9])(?=[A-Za-z])",
                    " ", spaced)
    return [t for t in re.split(r"[^A-Za-z0-9]+", spaced.lower())
            if t]


def _token_stems(token: str) -> set[str]:
    """Plural/-ing stems: deletes/sending/ordering hit the floor.

    No -ed stemming: ``get_shared_file`` is a read, and shared
    must not stem to the publish verb share.
    """
    out = {token}
    if token.endswith("ies") and len(token) > 4:
        out.add(token[:-3] + "y")
    if token.endswith("es") and len(token) > 3:
        out.add(token[:-2])
    if token.endswith("s") and len(token) > 3:
        out.add(token[:-1])
    if token.endswith("ing") and len(token) > 5:
        stem = token[:-3]
        out.add(stem)
        out.add(stem + "e")  # deleting -> delete, inviting -> invite
        if len(stem) > 2 and stem[-1] == stem[-2]:
            out.add(stem[:-1])  # dropping -> drop
    return out

# Shell commands whose effect is a delete/publish even though the
# tool name (run_bash) is generic. The destructive-target blacklist
# in permission_policy still denies the worst spellings outright;
# this floor makes ordinary deletes ask under automatic/allow_always.
_BASH_DELETE_CORE = (
    r"(?<![\w-])(rm|rmdir|shred|truncate|unlink|"
    r"Remove-Item|Clear-Content)\b"
    # SAFE-0 14a: `find ./build -delete` deleted with no floor
    # while `rm -rf ./build` asked — same effect, same floor.
    r"|\bfind\b[^;&|]*\s-delete\b"
    r"|\bfind\b[^;&|]*-ex(?:ec)(?:dir)?\s+(?:\S*/)?(?:rm|rmdir|unlink)\b"
    # RZ-G: ``python3 -c "os.remove(…)"`` deletes exactly like
    # rm — the interpreter one-liner forms of the common delete
    # APIs ask too. (A script file's insides stay unjudged; the
    # UI words say a program under "Always" can still delete.)
    r"|\b(?:os\.(?:remove|unlink|rmdir|removedirs)"
    r"|shutil\.rmtree|pathlib\.Path\b[^\n]*\.unlink\s*\("
    r"|\.unlink\s*\(\s*\)"
    r"|fs\.(?:rm|rmdir|unlink)(?:Sync)?\s*\("
    r"|fs['\"]\s*\)\s*\.\s*(?:rm|rmdir|unlink)(?:Sync)?\s*\("
    r"|File\.(?:delete|unlink)\b|FileUtils\.rm(?:_rf)?\b"
    r"|fs/promises['\"]\s*\)\s*\.\s*(?:rm|unlink)\b)"
    # RAE-G: git forms that discard work, raw-device writes and
    # empty-truncation redirects delete exactly like rm, and
    # perl/php one-liners unlink like the python form.
    r"|\bgit\b(?:\s+(?:-C\s+\S+|--git-dir(?:=|\s+)\S+|"
    r"--work-tree(?:=|\s+)\S+|-c\s+\S+))*\s+(?:"
    # RAE judge: the long spellings discard the same work —
    # clean --force, checkout . / HEAD -- ., stash drop/clear,
    # branch -D rode unasked beside clean -f / checkout -- .
    r"clean\b[^;&|]*(?:\s-[a-z]*f|\s--force\b)|reset\s+--hard\b|"
    r"checkout\s+(?:--\s|(?:-f|--force)\b|\.(?:\s|$|[;&|])|"
    r"HEAD\s+--\s)|"
    r"stash\s+(?:drop|clear)\b|branch\b[^;&|]*\s-D\b|"
    r"restore\b[^;&|]*--worktree\b|"
    r"restore\b(?![^;&|]*--staged\b)[^;&|]*\s\S)"
    r"|\bdd\b[^;&|]*\bof="
    r"|(?:^|[;&|]\s*):?\s*>(?![>&])\s*\S"
    r"|\bcat\s+/dev/null\s*>"
    r"|\bcp\s+(?:-\S+\s+)*/dev/null\s"
    r"|\bmv\b[^;&|]*\s/dev/null\s*(?:$|[;&|])"
    r"|\b(?:perl|php)\b[^;&|]*\bunlink\s*\("
    # RAG judge: gh/kubectl/terraform deletes destroy exactly
    # like rm — they ran unasked beside it.
    r"|\bgh\s+repo\s+delete\b|\bkubectl\s+delete\b"
    r"|\bterraform\s+destroy\b"
    # RAH-A: the same destruction in its other spellings —
    # release/helm/docker/cloud deletes, tag/worktree removal,
    # unpublish/yank, package uninstalls, service/process stops,
    # shutdown, user/registry/scheduled-task deletion, disk
    # format/wipe tools, Windows rd/ri, and SQL/redis wipes.
    r"|\bgh\s+release\s+delete\b|\bhelm\s+uninstall\b"
    r"|\bdocker\s+(?:system\s+prune|rmi|image\s+rm|"
    r"container\s+rm|volume\s+rm|network\s+rm)\b"
    r"|\baws\s+\S+\s+delete[-\w]*\b"
    r"|\baws\s+ec2\s+terminate-instances\b"
    r"|\bgcloud\b[^;&|]*\sdelete\b|\baz\b[^;&|]*\sdelete\b"
    r"|\bgit\b[^;&|]*\stag\s+(?:-d|--delete)\b"
    r"|\bgit\b[^;&|]*\sworktree\s+remove\b"
    r"|\bnpm\s+unpublish\b|\b(?:cargo|gem)\s+yank\b"
    r"|\b(?:pip|pip3|apt|apt-get|brew|choco|winget|dnf|yum|"
    r"pacman|scoop)\s+(?:uninstall|remove|cleanup)\b"
    r"|\bsystemctl\s+(?:stop|disable|mask)\b"
    r"|\bservice\s+\S+\s+stop\b"
    r"|(?<![\w-])(?:kill|killall|pkill|taskkill)\b"
    r"|(?<![\w-])(?:shutdown|reboot|halt|poweroff)\b"
    r"|\bnet\s+user\b[^;&|]*/delete\b|(?<![\w-])userdel\b"
    r"|\breg\s+delete\b|\bschtasks\s+/delete\b"
    r"|\bcrontab\s+-r\b|(?<![\w-])format\s+[A-Za-z]:"
    r"|(?<![\w-])(?:diskpart|sdelete)\b|\bcipher\s+/w"
    r"|(?<![\w-])(?:rd|ri)\s+\S"
    r"|\b(?:psql|mysql|sqlite3|mariadb)\b[^;&|]*"
    r"\b(?:DROP\s+(?:TABLE|DATABASE)|DELETE\s+FROM|"
    r"TRUNCATE\s+TABLE|UPDATE\s+\w+\s+SET|INSERT\s+INTO|"
    r"GRANT\s+\w+|ALTER\s+TABLE\s+\w+\s+DROP|"
    r"CREATE\s+USER|DROP\s+USER)\b"
    r"|\bredis-cli\b[^;&|]*\bFLUSH(?:ALL|DB)\b"
    # RAH judge: service/account/firewall/disk destruction and
    # PowerShell spellings of the same acts.
    r"|\bsc\s+(?:stop|delete)\b|\bnet\s+localgroup\b[^;&|]*/delete\b"
    r"|(?<![\w-])(?:deluser|groupdel)\b"
    r"|\bufw\s+disable\b|\biptables\s+-F\b|\bnft\s+flush\b"
    r"|\bsetenforce\s+0\b|\bspctl\s+--master-disable\b"
    r"|\bcsrutil\s+disable\b"
    r"|(?<![\w-])(?:mkfs(?:\.\w+)?|wipefs|blkdiscard)\b"
    r"|\bdiskutil\s+(?:erase\w*|secureErase)\b"
    r"|(?<![\w-])(?:Format-Volume|Initialize-Disk|"
    r"Remove-Partition|Stop-Process|Stop-Service|"
    r"Restart-Service|Remove-Service|Remove-LocalUser|"
    r"Unregister-ScheduledTask|Stop-Computer|Restart-Computer|"
    r"Clear-RecycleBin|Clear-History|Disable-NetAdapter)\b"
    r"|\bSet-MpPreference\b[^;&|]*-Disable\w*"
    r"|\brsync\b[^;&|]*--delete\b|\brobocopy\b[^;&|]*/MIR\b"
    r"|\bgit\b[^;&|]*\sremote\s+(?:remove|rm)\b"
    r"|\bgit\b[^;&|]*\supdate-ref\s+-d\b"
    r"|\bgh\s+(?:repo\s+archive|issue\s+delete|auth\s+logout|"
    r"ssh-key\s+delete|workflow\s+disable|run\s+(?:cancel|delete))\b"
    r"|\baws\s+s3\s+rb\b|\baws\s+ec2\s+(?:stop|terminate)-instances\b"
    r"|\bdocker\s+compose\s+down\b"
    r"|\bdocker\s+(?:volume|image|container|network|builder)\s+prune\b"
    r"|\bkubectl\s+drain\b"
    r"|\bredis-cli\b[^;&|]*\bCONFIG\s+SET\b"
    r"|\b(?:mongosh|mongo)\b[^;&|]*dropDatabase\s*\("
    # RAI-A: deploy-tool destroys, cluster cordon/taint,
    # container stops, git history rewrites, shadow-copy and
    # service/network/system stops in their other spellings.
    r"|\bcdk\s+destroy\b|\bsls\s+remove\b"
    r"|\bfly\s+apps\s+destroy\b"
    r"|\bkubectl\s+(?:cordon|taint)\b"
    r"|\bdocker\s+(?:stop|restart|kill)\b"
    r"|\bpodman\s+(?:rm|rmi)\b"
    r"|\bgit\b[^;&|]*\s(?:revert|filter-branch)\b"
    r"|\bgit\b[^;&|]*\sgc\b[^;&|]*--prune"
    r"|\bgit\b[^;&|]*\sreflog\s+expire\b"
    r"|\bnpm\s+deprecate\b"
    r"|\bnetsh\s+interface\s+set\s+interface\b[^;&|]*"
    r"\bdisable\b|\bipconfig\s+/release\b"
    r"|\bvssadmin\s+delete\b|\bwmic\b[^;&|]*\bdelete\b"
    r"|\bsc\s+config\b|\bnet\s+stop\b"
    r"|(?<![\w-])(?:mount\s+(?![|;&])\S|umount\b)"
    r"|\biptables\s+(?:-P\b|--flush\b)|\bufw\s+deny\b"
    r"|(?<![\w-])(?:init|telinit)\s+[06]\b"
    r"|\bchage\b|\bterraform\s+(?:state\s+rm|taint)\b"
    r"|\bpulumi\s+destroy\b"
    # RAI judge: the same destruction in its other spellings —
    # GitOps/vault/consul/nomad deletes, VM/cluster destroys,
    # queue purge, db reset/drop/flush/fresh, VCS deletes,
    # launchctl unload, disk/network/kernel/system stops,
    # log/journal wipes, secret-key and backup deletes.
    r"|\bargocd\s+app\s+delete\b|\bflux\s+suspend\b"
    r"|\bnomad\s+job\s+stop\b|\bconsul\s+kv\s+delete\b"
    r"|\bvault\s+kv\s+delete\b"
    r"|\b(?:vagrant|minikube|kind|eksctl)\b[^;&|]*"
    r"\b(?:destroy|delete)\b"
    r"|\baws\s+sqs\s+purge-queue\b"
    r"|\bfirebase\s+hosting:disable\b"
    r"|\bsupabase\s+db\s+reset\b|\bprisma\s+migrate\s+reset\b"
    r"|\b(?:rails|rake)\s+db:drop\b"
    r"|\b(?:django-admin|manage\.py)\s+flush\b"
    r"|\bphp\s+artisan\s+migrate:fresh\b"
    r"|\b(?:svn\s+delete|hg\s+purge|bzr\s+remove)\b"
    r"|\blaunchctl\s+(?:unload|bootout)\b"
    r"|(?<![\w-])(?:fdisk|rfkill)\b"
    r"|\bcryptsetup\s+luksFormat\b"
    r"|\bip\s+(?:link\s+set\s+\S+\s+down|addr\s+flush)\b"
    r"|\bnmcli\s+con\s+down\b"
    r"|(?<![\w-])(?:modprobe\s+-r|insmod)\b"
    r"|\bsysctl\s+-w\b|\bjournalctl\s+--vacuum"
    r"|\bgpg\s+--delete-secret-key\b"
    r"|\brclone\s+(?:delete|purge)\b"
    r"|\brestic\s+forget\b[^;&|]*--prune"
    r"|\bborg\s+delete\b|\bduplicity\s+remove"
    r"|\bb2\s+delete-file-version\b"
    r"|\bdropbox_uploader\.sh\s+delete\b"
    # RAJ-A: rollback/uninstall/driver/key destruction and
    # anti-forensic/overwrite spellings destroy like rm.
    r"|\bhelm\s+rollback\b"
    r"|\b(?:snap|flatpak)\s+(?:remove|uninstall)\b"
    r"|\bpacman\s+-[a-z]*R\b|\bapk\s+del\b"
    r"|\bpnputil\b[^;&|]*/delete-driver\b"
    r"|\baws\s+kms\s+schedule-key-deletion\b"
    r"|\bgpg\s+--export-secret-keys\b"
    r"|(?<![\w-])history\s+-c\b|\bunzip\b[^;&|]*\s-o\b"
    # RAJ judge: disk/LVM/pool destruction, keychain/keystore
    # deletes, log wipe, swap/kernel stops and cloud destroys
    # in their other spellings destroy like rm.
    r"|(?<![\w-])(?:parted|lvremove|vgremove|pvremove)\b"
    r"|\bzpool\s+(?:destroy|export)\b"
    r"|\bsecurity\s+delete-keychain\b"
    r"|\bkeytool\s+-delete\b|(?<![\w-])dmesg\s+-C\b"
    r"|(?<![\w-])(?:swapoff|modprobe)\b"
    r"|\bvault\s+lease\s+revoke\b"
    r"|\bdoctl\b[^;&|]*\bdelete\b"
    r"|\blinode-cli\b[^;&|]*\bdelete\b"
    r"|\bheroku\s+apps:destroy\b"
    # RAN-A: hosted-app/cluster/package/db/queue destruction in
    # their other spellings destroys like rm.
    r"|\bflyctl\s+apps\s+destroy\b|\brailway\s+down\b"
    r"|\bapt-get\s+purge\b"
    r"|\b(?:npm|pnpm|yarn|gem|cargo|pip|pip3)\s+uninstall\b"
    r"|\b(?:k3d|oc)\b[^;&|]*\bdelete\b"
    r"|\bvault\s+secrets\s+disable\b"
    r"|\b(?:mongosh|mongo)\b[^;&|]*\.drop\s*\("
    r"|\b(?:clickhouse-client|cqlsh)\b[^;&|]*\bDROP\s+"
    r"(?:TABLE|DATABASE)\b"
    r"|\bneo4j-admin\s+database\s+drop\b"
    r"|\binflux\s+drop\s+bucket\b"
    r"|\bpromtool\s+tsdb\s+delete\b"
    r"|\bkafka-topics\b[^;&|]*--delete\b"
    r"|\brabbitmqctl\s+delete_\w+\b"
    r"|\bpulsar-admin\s+topics\s+delete\b"
    # RAN judge: helm/vercel/netlify/vultr/hcloud/gpg deletes
    # destroy like helm uninstall / flyctl destroy.
    r"|\bhelm\s+(?:delete|uninstall)\b"
    r"|\bvercel\s+(?:remove|rm)\b"
    r"|\bnetlify\s+sites:delete\b"
    r"|\b(?:vultr-cli|hcloud)\b[^;&|]*\bdelete\b"
    r"|\bgpg\s+--(?:delete-keys|delete-secret-keys)\b"
    # RAO-A: serverless/sam/image-registry/GitOps/service-mesh
    # deletes, memcached/duckdb/snowflake/bq wipes, airflow/
    # glab/bitbucket deletes and secure-erase/backup-prune
    # spellings destroy like rm.
    r"|\bserverless\s+remove\b|\bsam\s+delete\b"
    r"|\b(?:crane|skopeo|oras)\s+delete\b"
    r"|\bflux\s+delete\b"
    r"|\b(?:istioctl|linkerd)\s+uninstall\b"
    r"|\bmemcached-tool\s+flush\b"
    r"|\b(?:duckdb|snowflake)\b[^;&|]*\bDROP\s+"
    r"(?:TABLE|DATABASE)\b"
    r"|\bbq\s+query\b[^;&|]*\b(?:DELETE\s+FROM|DROP\s+"
    r"(?:TABLE|DATABASE))\b"
    r"|\bairflow\s+dags\s+delete\b"
    r"|\b(?:glab|bitbucket)\s+repo\s+delete\b"
    r"|(?<![\w-])(?:wipe|srm)\s+\S"
    r"|\bbleachbit\b[^;&|]*--clean\b"
    r"|\bduplicacy\s+prune\b"
    r"|\bkopia\s+snapshot\s+delete\b"
    # RAP-A: IaC/app/function deletes, valkey/sqlcmd/osql/
    # influx/nats/rabbitmq wipes, VM/container destroys,
    # tofu/terragrunt, package purges/uninstalls, LUKS erase,
    # download/remove/prune and filesystem/network destroys
    # destroy like rm.
    r"|\bsst\s+remove\b"
    r"|\bfirebase\s+functions:delete\b"
    r"|\bvalkey-cli\s+flush\w*\b"
    r"|\b(?:sqlcmd|osql)\b[^;&|]*\bDROP\s+"
    r"(?:TABLE|DATABASE)\b"
    r"|\binflux\s+(?:delete|bucket\s+delete)\b"
    r"|\bnats\s+stream\s+delete\b"
    r"|\brabbitmqctl\s+purge_queue\b"
    r"|\boci\b[^;&|]*\bterminate\b"
    r"|\bopenstack\s+server\s+delete\b"
    r"|\bgovc\s+vm\.destroy\b"
    r"|\bvirsh\s+(?:destroy|undefine)\b"
    r"|\b(?:qm|pct)\s+destroy\b"
    r"|\b(?:lxc|incus|multipass)\s+delete\b"
    r"|\b(?:tofu|terragrunt)\s+destroy\b"
    r"|\bapt(?:-get)?\s+purge\b|\bzypper\s+remove\b"
    r"|\bpipx\s+uninstall\b|\buv\s+tool\s+uninstall\b"
    r"|\bcryptsetup\s+luksErase\b"
    r"|\bazcopy\s+remove\b|\bborg\s+prune\b"
    r"|\btarsnap\b[^;&|]*\s-d\b"
    r"|\bzfs\s+(?:destroy|rollback)\b"
    r"|\bbtrfs\s+subvolume\s+delete\b"
    r"|\bmdadm\s+--stop\b|\broute\s+delete\b"
    r"|\bifconfig\s+\S+\s+down\b"
    r"|(?<![\w-])(?:Clear-Disk|Uninstall-Package)\b"
    # RAP judge: fly/wrangler/dokku destroys, tmutil/wbadmin
    # backup deletes, oci/openstack bucket/stack deletes and
    # nix/emerge/xbps/pkg removes destroy like rm.
    r"|\bflyctl\s+destroy\b|\bwrangler\s+delete\b"
    r"|\bdokku\s+apps:destroy\b"
    r"|\btmutil\s+delete\b|\bwbadmin\s+delete\b"
    r"|\boci\b[^;&|]*\bbucket\s+delete\b"
    r"|\bopenstack\s+stack\s+delete\b"
    r"|\bnix-collect-garbage\b[^;&|]*\s-d\b"
    r"|\bemerge\s+--unmerge\b|\bxbps-remove\b"
    r"|\bpkg\s+delete\b"
    # RAQ-A: neon/turso deletes and mkswap destroy like rm.
    r"|\bneonctl\s+branches\s+delete\b"
    r"|\bturso\s+db\s+destroy\b|(?<![\w-])mkswap\b"
    # RAQ judge: gpg singular delete-key, vault-item deletes,
    # nvme format and badblocks write-test destroy like rm.
    r"|\bgpg\s+--delete-key\b|\bbw\s+delete\b"
    r"|\bop\s+item\s+delete\b|\bnvme\s+format\b"
    r"|\bbadblocks\b[^;&|]*\s-w\b"
    # RAU-A: privilege shells, suspend/hibernate, radio-off,
    # partition-table/disk-spin-down, event-log/audit-policy
    # wipes, arp/session/logoff ends and cleanmgr/wsreset
    # destroy/end like shutdown above; show/status stays read.
    r"|(?<![\w-])(?:sudo|su|doas|pkexec)\b"
    r"|\brunas\b[^;&|]*/user:"
    r"|\bsystemctl\s+(?:suspend|hibernate|hybrid-sleep)\b"
    r"|(?<![\w-])(?:pm-suspend|pm-hibernate|logoff|tsdiscon|"
    r"suspend-computer|wsreset)\b"
    r"|\bnmcli\s+(?:radio\b[^;&|]*\boff\b|networking\s+off\b)"
    r"|\bbluetoothctl\s+power\s+off\b"
    r"|\biwconfig\s+\S+\s+txpower\s+off\b"
    r"|(?<![\w-])(?:sfdisk|sgdisk)\b"
    r"|\bhdparm\s+-Y\b|\bwevtutil\s+cl\b"
    r"|\bauditpol\s+/(?:clear|set)\b"
    r"|\bsecedit\s+/configure\b"
    r"|\barp\s+-d\b|\bnet\s+session\b[^;&|]*/delete\b"
    r"|\bcleanmgr\b[^;&|]*/sagerun\b"
    r"|\bnetsh\s+wlan\s+show\s+profile\b[^;&|]*key=clear\b")
_BASH_DELETE = re.compile(
    _BASH_DELETE_CORE + r"|(?<![\w-])(?:del|erase)\b",
    re.IGNORECASE)
_SHELL_DELETE = re.compile(_BASH_DELETE_CORE, re.IGNORECASE)
# ``git -C repo push`` publishes exactly like ``git push``.
# RZ-G: the common package/image/release publish forms publish
# exactly like it too — npm/docker/gh/cargo/twine/gem were
# running unasked under automatic + allow_always while the UI
# claimed publishing always asks.
_BASH_PUBLISH = re.compile(
    r"\bgit\b(?:\s+(?:-C\s+\S+|--git-dir(?:=|\s+)\S+|"
    r"--work-tree(?:=|\s+)\S+|-c\s+\S+))*\s+push\b"
    # RAJ judge: git push --dry-run/-n only reads.
    r"(?![^;&|]*\s(?:--dry-run|-n)\b)"
    r"|\b(?:npm|pnpm|bun)\s+publish\b"
    r"|\byarn\s+(?:npm\s+)?publish\b"
    r"|\bdocker\s+(?:image\s+)?push\b"
    r"|\bgh\s+release\s+(?:create|upload|edit)\b"
    r"|\bcargo\s+publish\b|\bgem\s+push\b"
    r"|\btwine\s+upload\b|\bpoetry\s+publish\b"
    r"|\bhelm\s+(?:chart\s+)?push\b"
    r"|\b(?:dotnet\s+)?nuget\s+push\b"
    r"|\bpod\s+trunk\s+push\b"
    # RAE-G: a public gist / buildx push / uv publish publish too.
    r"|\bgh\s+gist\s+create\b|\buv\s+publish\b"
    r"|\bdocker\s+buildx\s+build\b[^;&|]*--push\b"
    # RAH-A: cluster/chart mutation and authority grants publish
    # exactly like apply/push — kubectl create/patch/scale,
    # helm install/upgrade, adding a user/group member, a
    # registry value or a scheduled task.
    r"|\bkubectl\s+(?:create|patch|scale|rollout)\b"
    r"|\bhelm\s+(?:install|upgrade)\b"
    r"|\bnet\s+(?:user\b[^;&|]*/add|localgroup\b[^;&|]*/add)\b"
    r"|(?<![\w-])(?:useradd|usermod)\b|\breg\s+add\b"
    r"|\bschtasks\s+/create\b"
    # RAH judge: deploys, package installs, service starts,
    # account/firewall grants, PowerShell authority cmdlets,
    # gh/aws/cloud authority, scheduled-task installs.
    r"|\b(?:vercel|netlify|fly|serverless|sls)\s+deploy\b"
    r"|\bpulumi\s+(?:up|destroy)\b|\bansible-playbook\b"
    r"|\b(?:npm|pnpm|yarn|bun)\s+(?:install|add)\b"
    r"|\b(?:pip|pip3|apt|apt-get|brew|winget|choco|dnf|yum|"
    r"pacman|gem|cargo|go)\s+install\b"
    r"|\bsystemctl\s+(?:start|restart|enable)\b"
    r"|\bservice\s+\S+\s+(?:start|restart)\b"
    r"|\bsc\s+(?:create|start)\b|\bnet\s+(?:start|share)\b"
    r"|(?<![\w-])(?:adduser|groupadd|passwd|chpasswd)\b"
    r"|\bufw\s+allow\b|\bfirewall-cmd\b[^;&|]*--add-"
    r"|\bnetsh\s+advfirewall\s+(?!show\b)|\biptables\s+-A\b"
    r"|(?<![\w-])(?:New-LocalUser|Add-LocalGroupMember|"
    r"Set-ExecutionPolicy|Enable-PSRemoting|Install-Module|"
    r"Publish-Module|Register-ScheduledTask|"
    r"New-NetFirewallRule)\b"
    r"|\bAdd-MpPreference\b[^;&|]*-Exclusion\w*"
    r"|\bbcdedit\b|\bchmod\b[^;&|]*(?:\s-R\b|\s777\b)"
    r"|\bchown\s+-R\b"
    r"|\bgh\s+(?:repo\s+(?:create|edit)|variable\s+set|"
    r"ssh-key\s+add|workflow\s+run)\b"
    r"|\baws\s+iam\s+create-\w+\b|\baws\s+lambda\s+invoke\b"
    r"|\baws\s+ec2\s+run-instances\b"
    r"|\bgcloud\b[^;&|]*\sinstances\s+create\b"
    r"|\baz\s+vm\s+create\b|\baz\s+role\s+assignment\s+create\b"
    r"|\bcrontab\s+(?:-\s*(?:$|[;&|])|[^-\s]\S*)"
    r"|\blaunchctl\s+(?:load|bootstrap)\b"
    r"|\bschtasks\s+/(?:run|change)\b|\breg\s+import\b"
    r"|\bkubectl\s+edit\b|\bdocker\s+login\b"
    # RAI-A: deploy-tool publishes, cluster replace/set-image,
    # compose up, IAM/cloudformation/function deploys, git
    # merge/rebase/cherry-pick/remote/global-config/stash-pop,
    # registry owner/access grants, the other package
    # publishers, DLL/HTA/WMI execution, at/batch scheduling,
    # net use/accounts, group/sudo grants, crontab edit.
    r"|\bcdk\s+deploy\b|\bvercel\b[^;&|]*--prod\b"
    r"|\brailway\s+up\b"
    r"|\bkubectl\s+(?:replace|set\s+image)\b"
    r"|\bdocker\s+compose\s+up\b"
    r"|\bdocker\s+run\b[^;&|]*--privileged\b"
    r"|\baws\s+iam\s+attach-\w+\b"
    r"|\baws\s+cloudformation\s+deploy\b"
    r"|\bgcloud\s+functions\s+deploy\b"
    r"|\bgcloud\b[^;&|]*add-iam-policy-binding\b"
    r"|\bgit\b[^;&|]*\s(?:merge|rebase|cherry-pick)\b"
    r"|\bgit\b[^;&|]*\sremote\s+set-url\b"
    r"|\bgit\b[^;&|]*\sconfig\s+--global\b"
    r"|\bgit\b[^;&|]*\sstash\s+(?:pop|apply)\b"
    r"|\bnpm\s+(?:owner\s+add|access\s+grant)\b"
    r"|\b(?:deno|flit|hatch|sbt)\s+publish\b"
    r"|\bmvn\s+deploy\b|\bgradle\s+publish\b"
    r"|(?<![\w-])(?:regsvr32|rundll32|mshta)\b"
    r"|\bwmic\s+process\s+call\s+create\b"
    r"|(?<![\w-])(?:at|batch)\s+\S"
    r"|\bnet\s+(?:use|accounts)\b"
    r"|(?<![\w-])(?:gpasswd|visudo)\b"
    r"|\bcrontab\s+-e\b"
    # RAI judge: config-management applies, vault policy
    # writes, firebase/sam/surge deploys, db push/seed,
    # kubectl expose, glab merge, setx/chattr/setfacl, tc
    # shaping and /proc sysctl writes publish/grant alike.
    r"|(?<![\w-])(?:chef-client|puppet\s+apply)\b"
    r"|\bsalt\b[^;&|]*state\.apply\b|\bpacker\s+build\b"
    r"|\bvault\s+policy\s+write\b|\bvagrant\s+up\b"
    r"|\bfirebase\s+deploy\b|\bsam\s+deploy\b"
    r"|\bsurge\s+\S|\bprisma\s+db\s+push\b"
    r"|\bphp\s+artisan\s+db:seed\b"
    r"|\bkubectl\s+expose\b|\bglab\s+mr\s+merge\b"
    r"|(?<![\w-])(?:setx|chattr|setfacl)\b"
    r"|\btc\s+qdisc\s+add\b"
    r"|>\s*/proc/sys/"
    # RAJ-A: network/container/cloud authority, the remaining
    # package installers, service kickstart, key generation,
    # network scanning, ownership grants and persistence
    # planting publish/grant like the forms above.
    r"|\bdocker\s+network\s+create\b|\bpodman\s+push\b"
    r"|\bskopeo\s+copy\b|\baz\s+webapp\s+deploy\b"
    r"|\baz\s+keyvault\s+secret\s+set\b"
    r"|\bgcloud\s+iam\s+service-accounts\s+(?:create|"
    r"keys\s+create)\b"
    r"|\baws\s+secretsmanager\s+put-secret-value\b"
    r"|\b(?:snap|flatpak)\s+install\b|\bpacman\s+-[a-z]*S\b"
    r"|\bapk\s+add\b|\blaunchctl\s+kickstart\b"
    r"|\bopenssl\s+(?:genrsa|genpkey)\b"
    r"|\bgpg\s+--(?:quick-)?gen-key\b"
    r"|(?<![\w-])(?:nmap|sqlmap)\b"
    r"|(?<![\w-])(?:chown|icacls|takeown)\b"
    r"|\bssh-copy-id\b"
    r"|\bssh-keygen\b(?![^;&|]*\s-[lyF]\b)"
    r"(?![^;&|]*\s-f\s+/(?:tmp|dev/shm)/)"
    r"|>>\s*['\"]?(?:~|\$\{?HOME\}?|/home/[^/\s'\"]+)?/?"
    r"\.(?:bashrc|zshrc|profile|bash_profile|zprofile)\b"
    r"|\btee\b[^;&|]*\s/etc/"
    r"|\b(?:cp|mv|install)\b[^;&|]*"
    r"(?:autostart|LaunchAgents|LaunchDaemons)/"
    # RAJ judge: kv-store writes, detached/background runs,
    # download-and-run shapes, local servers + tunnels/VPNs,
    # in-place system edits, interpreter/GUI automation,
    # container exec/port-forward, GitOps syncs and db
    # migrations publish/run like the forms above.
    r"|\b(?:vault|consul)\s+kv\s+put\b|\betcdctl\s+put\b"
    r"|(?<![\w-])(?:systemd-run|nohup)\b"
    r"|\bscreen\s+-\w*d\w*\b|\btmux\s+new-session\b"
    r"|\bcertutil\b[^;&|]*-urlcache\b"
    r"|\bbitsadmin\s+/transfer\b"
    r"|\bpython3?\s+-m\s+http\.server\b"
    r"|\bphp\s+-S\b|(?<![\w-])(?:ngrok|cloudflared)\b"
    r"|\btailscale\s+up\b|(?<![\w-])(?:openvpn|wg-quick)\b"
    r"|\bsed\s+-i\b|\bawk\b[^;&|]*system\s*\("
    r"|\b(?:deno|bun)\s+run\b"
    r"|(?<![\w-])(?:osascript|defaults\s+write)\b"
    r"|\bxattr\s+-d\b|\bcodesign\b[^;&|]*--force\b"
    r"|\bopenssl\s+pkcs12\b[^;&|]*-export\b"
    r"|(?<![\w-])(?:ldapmodify|kinit|kdestroy)\b"
    r"|\b(?:docker|kubectl)\s+exec\b"
    r"|\bkubectl\s+port-forward\b"
    r"|\bargocd\s+app\s+sync\b"
    r"|\bflux\s+reconcile\b"
    r"|\bsupabase\s+db\s+push\b"
    r"|\bprisma\s+migrate\s+deploy\b"
    r"|\b(?:rails|rake)\s+db:migrate\b"
    # RAK-A: ending a login session, creating a Windows
    # service (sc.exe spelling) and scaling/restarting a
    # hosted app publish/spend like systemctl start.
    r"|\bloginctl\s+(?:terminate|kill)-(?:session|user)\b"
    r"|\bsc(?:\.exe)?\s+(?:create|start|config|delete)\b"
    r"|\bheroku\s+ps:(?:scale|restart|kill|stop)\b"
    # RAN-A: app/function deploys publish like vercel deploy.
    r"|\bgcloud\s+app\s+deploy\b"
    r"|\baws\s+lambda\s+update-function-code\b"
    # RAO-A: job/pipeline/workflow triggers run spend/code
    # like a deploy.
    r"|\bnomad\s+job\s+run\b|\bdbt\s+(?:run|seed)\b"
    r"|\bairflow\s+dags\s+trigger\b"
    r"|\bprefect\s+deployment\s+run\b"
    r"|\bdagster\s+job\s+launch\b"
    r"|\btemporal\s+workflow\s+start\b"
    # RAP-A: cdktf/sst/arc/render/supabase-function deploys,
    # migration runners and the other package publishers
    # publish/run like cdk deploy / npm publish.
    r"|\b(?:cdktf|sst|arc|render)\s+deploy\b"
    r"|\bsupabase\s+functions\s+deploy\b"
    r"|\bdrizzle-kit\s+push\b"
    r"|\bsequelize\s+db:migrate\b"
    r"|\bknex\s+migrate:latest\b"
    r"|\balembic\s+upgrade\b|\bflyway\s+migrate\b"
    r"|\bliquibase\s+update\b"
    r"|\bmix\s+hex\.publish\b|\bpub\s+publish\b"
    r"|\bswift\s+package\s+publish\b"
    r"|\bcocoapods\s+trunk\s+push\b"
    r"|(?<![\w-])aria2c\b"
    # RAP judge: cap/kamal deploys, make/cmake/ninja/meson
    # install, task-runner deploy, bazel/buck run, shell
    # eval/exec and curl/wget/axel/yt-dlp/gallery-dl
    # downloads publish/run/write like aria2c / cdk deploy.
    r"|\bcap\b[^;&|]*\bdeploy\b|\bkamal\s+deploy\b"
    r"|\b(?:make|ninja|meson)\s+install\b"
    r"|\bcmake\s+--install\b"
    r"|\b(?:just|task|make|yarn|pnpm)\s+deploy\b"
    r"|\b(?:npm|bun|deno)\s+(?:run|task)\s+deploy\b"
    r"|\b(?:bazel|buck2)\s+run\b"
    r"|(?<![\w-])(?:eval|exec)\s+\S"
    r"|\bcurl\b[^;&|]*(?:\s-o\s|\s-O\b|--output\b)"
    r"|(?<![\w-])(?:wget|axel|yt-dlp|gallery-dl)\b"
    # RAQ-A: registry pushes, image/file signing, database
    # dump exports, archive creation, encrypt/sign, cert
    # issue, app-store/release submits, job enqueue and
    # shell change publish/write/run like the forms above.
    r"|\b(?:crane|oras)\s+push\b|\bcosign\s+sign\b"
    r"|(?<![\w-])(?:pg_dump|mysqldump|mongodump)\b"
    r"|\btar\s+-[a-z]*c[a-z]*\b|\btar\s+--create\b"
    r"|\bzip\s+(?!-l\b)[^;&|]*\s\S"
    r"|\b7z\s+a\b"
    r"|\bgpg\s+--(?:encrypt|sign|clearsign|detach-sign)\b"
    r"|\bopenssl\s+enc\b|(?<![\w-])age\s+-r\b"
    r"|\bminisign\s+-S\b"
    r"|\bcertbot\s+certonly\b|(?<![\w-])mkcert\b"
    r"|\bkeytool\s+-genkey\w*\b|(?<![\w-])jarsigner\b"
    r"|\bcodesign\b[^;&|]*--sign\b"
    r"|\bfastlane\s+(?:deliver|supply|pilot)\b"
    r"|\beas\s+submit\b|\bsentry-cli\s+releases\b"
    r"|\bcelery\b[^;&|]*\scall\b|\brq\s+enqueue\b"
    r"|(?<![\w-])chsh\b"
    # RAQ judge: redis set, buildah push, gpg import, pass
    # insert, MQTT publish, database restores, archive
    # extract, gzip/gunzip replace, chmod/ln/mv/cp/mkdir/
    # touch/fallocate writes and swapon publish/write/run
    # like the forms above.
    r"|\bredis-cli\s+(?:set|del|publish)\b"
    r"|\bbuildah\s+push\b|\bgpg\s+--import\b"
    r"|\bpass\s+insert\b|\bmosquitto_pub\b"
    r"|(?<![\w-])(?:pg_restore|mongorestore)\b"
    r"|\b(?:mysql|psql)\b[^;&|]*<"
    r"|\btar\s+-[a-z]*x[a-z]*\b|\btar\s+--extract\b"
    r"|\bunzip\s+(?!-l\b)\S|\b7z\s+x\b"
    r"|\b(?:gzip|gunzip)\s+(?!-l\b)\S"
    r"|(?<![\w-])(?:chmod|ln|mv|cp|mkdir|touch|fallocate|"
    r"swapon)\s+\S"
    # RAR-A: registry pushes, package/release publishes,
    # artifact uploads, database dump exports, vault-item
    # creates, encrypt/key/cert-trust acts, daemon starts,
    # network/host/time changes, capability/ACL/security
    # policy, loop/crypto/LVM/RAID/pool/subvolume creates,
    # backup creates, container run/commit, terraform
    # import, MR/PR creates, dependency adds, remote-session
    # and desktop-setting changes publish/write/run like the
    # forms above.
    r"|\b(?:nerdctl|img|chartmuseum)\s+push\b"
    r"|\b(?:ko|changeset|lerna|turbo|elm)\s+publish\b"
    r"|(?<![\w-])(?:goreleaser|semantic-release|"
    r"release-please)\b|\bnx\s+release\b"
    r"|\bjfrog\s+rt\s+upload\b"
    r"|\baz\s+storage\s+blob\s+upload\b"
    r"|\bsqlite3\b[^;&|]*\.dump\b"
    r"|\bduckdb\b[^;&|]*\bcopy\b[^;&|]*\bto\b"
    r"|\b(?:op|bw)\s+(?:item\s+)?create\b"
    r"|\bpass\s+generate\b|\bgopass\s+insert\b"
    r"|\bsops\s+(?:-e|--encrypt)\b|(?<![\w-])age-keygen\b"
    r"|\bopenssl\s+req\b[^;&|]*-out\b"
    r"|\bcertutil\s+-addstore\b"
    r"|(?<![\w-])update-ca-certificates\b"
    r"|\btrust\s+anchor\b"
    r"|(?<![\w-])(?:batch|setsid|daemonize|nodemon)\b"
    r"|\bpm2\s+start\b|\bsupervisorctl\s+restart\b"
    r"|\bforever\s+start\b"
    r"|\broute\s+add\b|\bip\s+(?:route|addr)\s+add\b"
    r"|\bnmcli\s+con\s+up\b|\bnetworksetup\s+-\w+\b"
    r"|\bscutil\s+--set\b|\bhostnamectl\s+set-hostname\b"
    r"|\btimedatectl\s+set-timezone\b|\bdate\s+-s\b"
    r"|\bhwclock\s+--set\b|(?<![\w-])ntpdate\b"
    r"|\bchronyc\s+makestep\b"
    r"|(?<![\w-])(?:setcap|aa-enforce)\b|\bsemanage\s+port\b"
    r"|(?<![\w-])(?:losetup|pvcreate|vgcreate|lvcreate)\b"
    r"|\bcryptsetup\s+open\b|\bmdadm\s+--create\b"
    r"|\bzpool\s+create\b|\bzfs\s+create\b"
    r"|\bbtrfs\s+subvolume\s+create\b"
    r"|\b(?:snapper|timeshift)\s+(?:--)?create\b"
    r"|\bborg\s+create\b|\brestic\s+backup\b"
    r"|(?<![\w-])(?:duplicity|rsnapshot|rdiff-backup)\b"
    r"|\bdocker\s+(?:run|commit)\b"
    r"|\bterraform\s+import\b|\bglab\s+mr\s+create\b"
    r"|\bhub\s+pull-request\b|\bcargo\s+add\b"
    r"|\bgo\s+get\b|\bcomposer\s+require\b"
    r"|\bgsettings\s+set\b|\bdconf\s+write\b"
    r"|\bxrandr\b[^;&|]*--off\b"
    # RAR judge: wall/tmux-daemon/resolver/module/package-
    # install/vcs-push/deploy/compress/encrypt spellings
    # publish/write/run like the forms above; list/test
    # spellings stay ordinary.
    r"|(?<![\w-])wall\s+\S|\btmux\s+new(?:-session)?\b[^;&|]*\s-d\b"
    r"|\bresolvectl\s+dns\b|(?<![\w-])rmmod\b"
    r"|\bdpkg\s+-i\b|\brpm\s+-[iU]\b"
    r"|\b(?:uv\s+tool|pipx)\s+install\b|\bconda\s+install\b"
    r"|\bsvn\s+commit\b|\bhg\s+push\b|\bflyctl\s+deploy\b"
    r"|\b(?:xz|bzip2|zstd)\s+(?!-\S*[lt]\b)\S"
    r"|\bgpg\s+(?:-c|--encrypt)\b"
    # RAS-A: release/CI publish, firewall-rule add, redis
    # snapshot save, code signing, Windows feature enable,
    # cloud-CLI creates, helm repo add and container volume
    # create publish/write like the forms above; list/ping
    # spellings stay ordinary.
    r"|\bglab\s+(?:release\s+(?:create|upload)|ci\s+run)\b"
    r"|\bnft\s+add\b|\bredis-cli\s+(?:bgsave|save)\b"
    r"|\bcodesign\s+-s\b"
    r"|\bdism\b[^;&|]*/(?:enable|disable)-feature\b"
    r"|\b(?:doctl|linode-cli|vultr-cli|hcloud|openstack)"
    r"\b[^;&|]*\bcreate\b"
    r"|\bhelm\s+repo\s+add\b"
    r"|\b(?:docker|podman)\s+volume\s+create\b"
    # RAS judge: queue purge, service stop/delete, bucket
    # create, firewall delete, connection up, cert renew,
    # system prune, variable/dist-tag set, dlx/bunx remote
    # run, nat flush, link up, redis rdb dump, cert import,
    # defaults delete and quarantine-strip act like the
    # forms above; build/update/verify stay ordinary.
    r"|\bcelery\b[^;&|]*\bpurge\b|\bsupervisorctl\s+stop\b"
    r"|\bpm2\s+delete\b|\bgsutil\s+mb\b"
    r"|\bufw\s+delete\b|\bnmcli\s+connection\s+up\b"
    r"|\bcertbot\s+renew\b|\bpodman\s+system\s+prune\b"
    r"|\bglab\s+variable\s+set\b"
    r"|\bnpm\s+dist-tag\s+add\b|\bpnpm\s+dlx\b|\bbunx\b"
    r"|\biptables\b[^;&|]*\s-F\b"
    r"|\bip\s+link\s+set\b[^;&|]*\bup\b"
    r"|\bredis-cli\s+--rdb\b|\bkeytool\s+-importcert\b"
    r"|\bdefaults\s+delete\b|\bxattr\s+-cr\b"
    # RAT-A: service unmask/reload/try-restart, encoded
    # PowerShell, fsutil file create/seteof and writing
    # /proc/sysrq-trigger act like stop/mask above; status/
    # is-active/plain -Command/diskfree stay ordinary.
    r"|\bsystemctl\s+(?:unmask|reload|try-restart|"
    r"reload-or-restart)\b"
    r"|\bservice\s+\S+\s+(?:reload|restart)\b"
    r"|\b(?:powershell|pwsh)\b[^;&|]*\s-(?:e|ec|enc|"
    r"encodedcommand)\b"
    r"|\bfsutil\s+file\s+(?:createnew|seteof)\b"
    r"|/proc/sysrq-trigger"
    # RAT judge: service enable/disable in chkconfig/
    # update-rc.d spelling, Windows disk repair/defrag,
    # locale change, key generation and xattr write act
    # like the forms above; mount|grep stays a read.
    r"|\bchkconfig\b[^;&|]*\b(?:on|off)\b"
    r"|\bupdate-rc\.d\b[^;&|]*\b(?:enable|disable|remove)\b"
    r"|\b(?:sfc\s+/scannow|chkdsk\b[^;&|]*/f\b|defrag\s+\S)"
    r"|\blocalectl\s+set-\w+\b"
    r"|\bopenssl\s+req\b[^;&|]*-newkey\b"
    r"|\bxattr\s+-w\b"
    # RAU-A: chgrp, kubectl autoscale/uncordon, terraform
    # force-unlock/untaint, ansible shell module/vault,
    # vault write, npm/pip registry repoint and write-to-user
    # grant/run/send like the forms above.
    r"|(?<![\w-])chgrp\b"
    r"|\bkubectl\s+(?:autoscale|uncordon)\b"
    r"|\bterraform\s+(?:force-unlock|untaint)\b"
    r"|\bansible\b[^;&|]*-m\s+(?:shell|command|raw)\b"
    r"|\bansible-vault\s+(?:encrypt|decrypt|rekey)\b"
    r"|\bvault\s+write\b"
    r"|\b(?:npm|pip|pip3)\s+config\s+set\b"
    r"|(?<![\w-])write\s+\S+\s+\S"
    # RAV-A: trim/package-import/registry-import/disk-cleanup/
    # hide-file/policy-bypass/adapter/user/remote-session/
    # migrate/key-gen/cert-delete/history-off/umask/log-rotate/
    # tmp-clean/link-set/disconnect/dpms/lock/quit/nvram/boot/
    # unmount/attach/update-install/pkg-install act like above;
    # list/show/-l reads stay ordinary.
    r"|(?<![\w-])(?:fstrim|tmpwatch)\b"
    r"|\bscoop\s+(?:install|uninstall|update)\b"
    r"|\bregedit\s+/s\b|\bdism\b[^;&|]*/cleanup-image\b"
    r"|\battrib\s+[+-][hrsa]\b"
    r"|\b(?:powershell|pwsh)\b[^;&|]*-(?:ep|executionpolicy)"
    r"\s+(?:bypass|unrestricted)\b"
    r"|\b(?:enable|disable)-netadapter\b"
    r"|\b(?:disable|enable|remove)-localuser\b"
    r"|(?<![\w-])(?:mstsc|vncviewer)\b"
    r"|\bmanage\.py\s+migrate\b"
    r"|\bopenssl\s+req\b[^;&|]*-new\b"
    r"|\bcertutil\s+-delstore\b"
    r"|\bssh-keygen\s+(?!-l\b|-y\b)[^;&|]*-f\b"
    r"|\bunset\s+HISTFILE\b|\bHISTSIZE=0\b"
    r"|\bumask\s+0+\b|\blogrotate\s+-f\b"
    r"|\bsystemd-tmpfiles\s+--clean\b"
    r"|\bethtool\s+-s\b|\biw\b[^;&|]*\bdisconnect\b"
    r"|\bnmcli\s+(?:connection\s+delete|device\s+disconnect)\b"
    r"|\bbluetoothctl\s+disconnect\b"
    r"|\bxset\s+dpms\s+force\s+off\b"
    r"|\bloginctl\s+lock-session\b"
    r"|(?<![\w-])gnome-session-quit\b"
    r"|(?<![\w-])nvram\s+\S+=|\bbless\s+--setBoot\b"
    r"|\bdiskutil\s+unmount\w*\b|\bhdiutil\s+attach\b"
    r"|\bsoftwareupdate\s+-i\b|(?<![\w-])installer\s+-pkg\b"
    # RAW-A: filesystem-resize/luks-close/nfs-export/route-flush/
    # wlan-disconnect/hibernate-off/fsutil-set/cacls-grant/xcopy/
    # podman-reset/cache-clean/atrm/fuser-kill/bootloader/time-set/
    # filevault-off/apfs-delete/detach/sleep-off/trash/bleachbit
    # act like above; show/list/status/query reads stay ordinary.
    r"|\bbtrfs\s+filesystem\s+resize\b"
    r"|\bcryptsetup\s+close\b|\bexportfs\s+-a\b"
    r"|\bip\s+route\s+flush\b"
    r"|\bnetsh\s+wlan\s+disconnect\b"
    r"|\bpowercfg\s+/hibernate\s+off\b"
    r"|\bfsutil\s+behavior\s+set\b"
    r"|\bcacls\b[^;&|]*/g\b|(?<![\w-])xcopy\b"
    r"|\bpodman\s+system\s+reset\b"
    r"|\bgo\s+clean\s+-cache\b|\byarn\s+cache\s+clean\b"
    r"|\bpnpm\s+store\s+prune\b|(?<![\w-])atrm\b"
    r"|\bfuser\s+-k\b|(?<![\w-])depmod\b"
    r"|(?<![\w-])(?:update-grub|grub-install)\b"
    r"|\befibootmgr\b[^;&|]*-B\b"
    r"|\btimedatectl\s+set-\w+\b|\bhwclock\s+--systohc\b"
    r"|\bfdesetup\s+disable\b"
    r"|\bdiskutil\s+apfs\s+delete\w*\b"
    r"|\bhdiutil\s+detach\b|\bpmset\b[^;&|]*\bsleep\s+0\b"
    r"|\bgio\s+trash\b|(?<![\w-])trash-put\b"
    r"|\bbleachbit\s+-c\b",
    re.IGNORECASE)
# A shell HTTP write is a send: data leaves the machine.
_BASH_SEND = re.compile(
    r"\b(?:curl|wget)\b[^;&|]*(?:-X\s*(?:POST|PUT|PATCH|DELETE)|"
    r"--request(?:\s+|=)(?:POST|PUT|PATCH|DELETE)|"
    r"--data(?:-binary|-raw|-urlencode)?\b|"
    r"\s-d(?:\s|=|@)|\s-F(?:\s|=|\")|--form\b|\s-T(?:\s|=)|"
    r"--upload-file\b|--post-data\b|--post-file\b|--json\b)"
    # RZ-G: raw socket tools send whatever is piped into them,
    # and an interpreter one-liner calling an HTTP write API
    # sends exactly like curl -d. Both ran unasked under
    # automatic + allow_always.
    r"|(?<![\w-])(?:nc|ncat|netcat|socat)\b"
    r"|\b(?:requests|httpx|aiohttp)\s*\.\s*"
    r"(?:post|put|patch|delete)\s*\("
    r"|\burllib\.request\.urlopen\s*\([^)]*\bdata\s*="
    r"|\bfetch\s*\([^)]*method\s*:\s*['\"]"
    r"(?:POST|PUT|PATCH|DELETE)['\"]"
    # RAE-G: copy-to-another-computer forms send data off this
    # machine exactly like curl -d (local rsync stays ordinary).
    r"|(?<![\w-])(?:scp|sftp|ftp|tftp)\b"
    r"|\brsync\b[^;&|]*(?:[\w.-]+@[\w.-]+:|rsync://)"
    r"|\baws\s+s3\s+(?:cp|mv|sync)\b"
    r"|\brclone\s+(?:copy|move|sync|copyto|moveto)\b"
    # RAG-A: wget --method/--body-data, PowerShell
    # Invoke-RestMethod/-WebRequest (irm/iwr) with a write
    # method or body, gh pr/issue writes and git send-email
    # send/publish exactly like curl -d / git push.
    r"|\bwget\b[^;&|]*(?:--method(?:\s+|=)(?:POST|PUT|PATCH|DELETE)"
    r"|--body-(?:data|file)\b)"
    r"|(?<![\w-])(?:Invoke-RestMethod|Invoke-WebRequest|irm|iwr)\b"
    r"[^;&|]*(?:-Method\s+(?:Post|Put|Patch|Delete)\b"
    r"|-Body\b|-InFile\b|-Form\b)"
    r"|\bgh\s+(?:pr\s+(?:create|merge|comment|review|edit|close)"
    r"|issue\s+(?:create|comment|edit|close))\b"
    r"|\bgit\b(?:\s+(?:-C\s+\S+|-c\s+\S+))*\s+send-email\b"
    # RAG judge: gh secret/api writes, kubectl/terraform apply,
    # mail/sendmail and httpie writes send/publish like curl -d.
    r"|\bgh\s+(?:secret\s+(?:set|delete)|api\b[^;&|]*"
    r"(?:-X\s*|--method(?:\s+|=))(?:POST|PUT|PATCH|DELETE))\b"
    r"|\bkubectl\s+apply\b|\bterraform\s+apply\b"
    r"|(?<![\w-])(?:sendmail|mail)\s+[^;&|]*@"
    r"|\bhttps?\s+(?:POST|PUT|PATCH|DELETE)\s+https?://"
    # RAH-A: gh api with a field/input flag is a POST even with
    # no -X; mutt sends like mail; xh/curlie write verbs and a
    # raw telnet session send like httpie/nc.
    r"|\bgh\s+api\b[^;&|]*(?:\s-f\s|\s-F\s|--field\b|"
    r"--raw-field\b|--input\b)"
    r"|(?<![\w-])mutt\b[^;&|]*@"
    r"|\b(?:xh|curlie)\s+(?:post|put|patch|delete)\b"
    r"|(?<![\w-])telnet\b"
    # RAH judge: remote exec and mail in their other spellings
    # send data / run code on another machine like scp/nc.
    # RAJ-A: ssh-keygen -l/-y is a read; the bare \bssh\b
    # floored it by the hyphen. ssh itself still sends.
    r"|(?<![\w-])(?:ssh(?![-\w])|psexec|mailx|msmtp|swaks|"
    r"ssh-add)\b"
    r"|\bInvoke-Command\b[^;&|]*-ComputerName\b"
    r"|\bsmtplib\b"
    r"|\b(?:kubectl|docker)\s+cp\b"
    # RAI-A: lftp uploads, and a downloaded script piped
    # straight into an interpreter runs unreviewed code.
    r"|(?<![\w-])lftp\b"
    r"|\b(?:curl|wget|base64)\b[^;&|]*\|\s*"
    r"(?:bash|sh|zsh|python3?|node|perl|ruby)\b"
    # RAI judge: cloud publish/send spellings send alike.
    r"|\baws\s+(?:sns\s+publish|ses\s+send-email)\b"
    r"|\bgcloud\s+pubsub\s+topics\s+publish\b"
    # RAJ-A: cloud-storage copy, rsync to a bare host: and
    # publishing a public key send data out like scp.
    r"|\bgcloud\s+storage\s+(?:cp|mv|rsync)\b"
    r"|\brsync\b[^;&|]*\s[\w.-]+:(?:/|\S)"
    r"|\bgpg\s+--send-keys\b"
    # RAN-A: SMS/charge/payout CLIs send/spend like ses send.
    r"|\btwilio\s+sms\s+send\b"
    r"|\bstripe\s+charges\s+create\b"
    r"|\bpaypal\s+payout\s+create\b"
    # RAO-A: httpie writes to a bare host send like the
    # scheme spelling above.
    r"|\bhttps?\s+(?:POST|PUT|PATCH|DELETE)\s+\S"
    # RAP-A: nats publish and a kafka console producer send
    # like pubsub publish.
    r"|\bnats\s+pub\b|\bkafka-console-producer\b"
    # RAR-A: curl-to-SMTP mail and remote-session spellings
    # send/run on another machine like mail/ssh.
    r"|\bcurl\b[^;&|]*(?:smtp://|--mail-from\b)"
    r"|(?<![\w-])(?:mosh|et)\s+\S"
    r"|\baws\s+ssm\s+start-session\b"
    r"|\baz\s+vm\s+run-command\b",
    re.IGNORECASE)

# RZ-G: execute_code runs a program, not a shell line — judge
# the recognised delete/send APIs in the code itself (the shell
# patterns would floor a plain Python ``del`` statement). Code
# with no recognised form stays under its approval setting;
# the UI words say a program under "Always" can still
# delete/send, because Sangam cannot see inside every program.
_CODE_DELETE = re.compile(
    # RAH-A: the \b before the group could never match the
    # dot alternatives (").unlink" has no word boundary), so
    # a path object's unlink deleted unasked beside os.remove.
    r"(?:\b(?:os\.(?:remove|unlink|rmdir|removedirs)"
    r"|shutil\.rmtree)|\.unlink\s*\(\s*\)"
    r"|fs\.(?:rm|rmdir|unlink)(?:Sync)?\s*\("
    r"|fs['\"]\s*\)\s*\.\s*(?:rm|rmdir|unlink)(?:Sync)?\s*\("
    r"|File\.(?:delete|unlink)\b|FileUtils\.rm(?:_rf)?\b"
    # RAG-A: fs.promises.rm / Deno.remove delete like fs.rm.
    r"|fs\.promises\.(?:rm|rmdir|unlink)\s*\("
    r"|Deno\.(?:remove|removeSync)\s*\("
    # RAH-A: path unlink with missing_ok (the empty-args
    # pattern missed it), Ruby Dir.delete, PHP bare
    # unlink()/rmdir(), and SQL deletes through a db handle.
    r"|\.unlink\s*\([^)]*\)"
    r"|Dir\.(?:delete|rmdir)\b"
    r"|(?<![\w.])(?:unlink|rmdir)\s*\("
    r"|\.execute\s*\(\s*(?:text\s*\(\s*)?['\"]\s*(?:DELETE\s+FROM|"
    r"DROP\s+(?:TABLE|DATABASE)|TRUNCATE\s+TABLE|"
    r"UPDATE\s+\w+\s+SET|INSERT\s+INTO|GRANT\s+\w+|"
    r"ALTER\s+TABLE\s+\w+\s+DROP)\b"
    # RAH judge: __import__/importlib spellings, rename/replace
    # overwrites and shutil.move delete like os.remove.
    r"|__import__\s*\([^)]*\)\s*\.\s*(?:remove|unlink|rmdir"
    # RAI judge: __import__('os').system('id') shells out —
    # the inner word alone is no shell verb, so it ran unasked.
    r"|system|popen)\s*\("
    r"|\bos\.(?:rename|replace)\s*\("
    r"|\bPath\s*\([^)]*\)\s*\.\s*(?:rename|replace)\s*\("
    r"|\bshutil\.move\s*\(|\bfs\.rename(?:Sync)?\s*\("
    # RAI-A: chmod/chown/truncate, importlib/getattr delete
    # spellings, cloud/ORM deletes, child_process and
    # process.kill delete/run like os.remove/subprocess.
    r"|\bos\.(?:chmod|chown|truncate)\s*\("
    r"|\bfs\.(?:chmod|chown)(?:Sync)?\s*\("
    r"|\bimportlib\.import_module\s*\([^)]*\)\s*\.\s*"
    r"(?:remove|unlink|rmdir)\s*\("
    r"|\bgetattr\s*\([^,]+,\s*['\"]"
    r"(?:remove|unlink|rmdir|system|popen)['\"]\s*\)"
    r"|\.(?:delete_object|delete_bucket|terminate_instances)"
    r"\s*\(|\.session\.delete\s*\(|\.delete\s*\(\s*\)"
    r"|\bchild_process\b|\bexecSync\s*\("
    r"|\bprocess\.kill\s*\("
    # RAI judge: executemany SQL, ORM drop/create-all, mongo
    # delete-many/drop, redis flush/delete, storage clears,
    # exec/spawn/pty, eval/exec, ctypes/winreg/ShellExecute,
    # startfile and GUI-automation (computer control by code)
    # delete/run like os.remove/subprocess.
    r"|\.executemany\s*\(\s*(?:text\s*\(\s*)?['\"]\s*"
    r"(?:DELETE\s+FROM|DROP\s+(?:TABLE|DATABASE)|"
    r"TRUNCATE\s+TABLE|UPDATE\s+\w+\s+SET|INSERT\s+INTO)\b"
    r"|\.(?:drop_all|create_all|delete_many)\s*\("
    r"|\bcollection\.drop\s*\(|\bredis\.flushall\s*\("
    r"|\bredis\.delete\s*\("
    r"|\b(?:localStorage|sessionStorage)\.clear\s*\("
    r"|\bos\.(?:exec\w*|spawn\w*|startfile)\s*\("
    r"|\bpty\.spawn\s*\(|(?<![\w.])(?:eval|exec)\s*\("
    r"|\bctypes\b[^\n]*\.system\s*\("
    r"|\bwinreg\.(?:DeleteKey|SetValueEx|CreateKey|"
    r"DeleteValue)\s*\("
    r"|\bShellExecute\w*\s*\("
    r"|\b(?:pyautogui|pynput)\b"
    r"|\bkeyboard\.(?:press|write|send|press_and_release)"
    r"\s*\("
    r"|\bmouse\.click\s*\("
    r"|\bselenium\.webdriver\b|\bplaywright\b"
    r"|\bimportlib\.import_module\s*\([^)]*\)\s*\.\s*"
    r"(?:run|Popen|call)\s*\("
    # RAJ-A: executescript SQL, truncate, mailbox deletes,
    # collection drop, unsafe deserialisation and fs
    # truncate/symlink destroy/run like os.remove/eval.
    r"|\.executescript\s*\(\s*(?:text\s*\(\s*)?['\"]\s*"
    r"(?:DELETE\s+FROM|DROP\s+(?:TABLE|DATABASE)|"
    r"TRUNCATE\s+TABLE|UPDATE\s+\w+\s+SET|INSERT\s+INTO)\b"
    r"|\.truncate\s*\(|\.to_sql\s*\("
    # Mailbox folder delete, not axios.delete(url).
    r"|(?<!axios)(?<!requests)(?<!httpx)"
    r"\.delete\s*\(\s*['\"](?!https?://)"
    r"|\.expunge\s*\(|\.dele\s*\("
    r"|\.drop_collection\s*\("
    r"|\b(?:pickle|marshal|dill)\.loads\s*\("
    r"|\byaml\.load\s*\("
    r"|\bfs\.(?:truncate|symlink|link)(?:Sync)?\s*\("
    r"|\bBun\.spawn\s*\("
    # RAJ judge: native-library loads, browser-db deletes and
    # dynamic-code constructors run/destroy like eval.
    r"|\bctypes\.(?:CDLL|WinDLL|PyDLL)\s*\("
    r"|\bindexedDB\.deleteDatabase\s*\("
    r"|\bnew\s+Function\s*\("
    r"|\bimportScripts\s*\("
    # RAK-A: ORM session delete/commit and queryset update
    # write like executescript; os.symlink plants a link like
    # fs.symlinkSync; document.write/innerHTML inject markup
    # and a service worker persists like importScripts.
    r"|\bsession\.(?:delete|commit)\s*\("
    r"|\bqs\.update\s*\("
    r"|\bos\.symlink\s*\("
    r"|\bdocument\.write\s*\("
    r"|\.innerHTML\s*="
    r"|\bserviceWorker\.register\s*\("
    # RAN-A: ORM/model delete-destroy-create, cache clear,
    # auth-user delete/deactivate and k8s pod delete write
    # like session.delete.
    r"|\.(?:deleteMany|delete_many|destroy|deleteUser|"
    r"deactivateUser|delete_user|delete_namespaced_pod)\s*\("
    r"|\bprisma\.\w+\.(?:delete|create|update|upsert)\s*\("
    r"|\b[A-Z]\w*\.(?:destroy|create)\s*\(\s*\{"
    r"|\bcache\.clear\s*\("
    # RAN judge: file writes overwrite like rename/replace —
    # write_text/write_bytes, fs write/append, open(...,'w').
    r"|\.(?:write_text|write_bytes)\s*\("
    r"|\bfs\.(?:writeFile|appendFile)(?:Sync)?\s*\("
    r"|\bopen\s*\([^)]*,\s*['\"][wa][btx+]*['\"]\s*\)"
    r"\s*\.\s*write\s*\("
    # RAO-A: Bun.write/np.save/df.to_csv and dump-to-file
    # overwrite like write_text; session add/commit, redis/
    # cache set-delete-flush, doc set/update, mongo
    # delete_one, docker remove and k8s namespace delete
    # write/destroy like session.delete.
    r"|\bBun\.write\s*\(|\bnp\.save\s*\("
    r"|\.to_csv\s*\("
    r"|\b(?:pickle|json|yaml)\.dump\s*\([^)]*open\s*\("
    r"|\bsession\.add\s*\(|\bconn\.commit\s*\("
    r"|\bredis\w*\.(?:flushall|flushdb|delete|set)\s*\("
    r"|\bcache\.(?:set|delete)\s*\("
    r"|\bdoc\w*\.(?:set|update)\s*\("
    r"|\.(?:delete_one|delete_namespace)\s*\("
    r"|\.containers\.get\s*\([^)]*\)\s*\.remove\s*\("
    # RAO judge: a bare ORM/model .save() writes like
    # session.commit beside it.
    r"|\.\s*save\s*\("
    # RAP-A: bare file write, io.open write mode, dynamodb
    # item writes, session.merge, ORM objects.create,
    # fsPromises/Deno writes, task/thread/process starts,
    # fork/import_module, shelve/dbm, dataframe/plot/audio/
    # video/pdf exports, archive write opens, copy/link/
    # mkdir/touch write/run like write_text/session.commit.
    r"|\b(?:f|file)\.write\s*\("
    r"|\bio\.open\s*\([^)]*,\s*['\"][wa][btx+]*['\"]"
    r"|\.(?:delete_item|put_item)\s*\("
    r"|\bsession\.merge\s*\("
    r"|\.objects\.create\s*\("
    r"|\bfsPromises\.(?:writeFile|appendFile)\s*\("
    r"|\bDeno\.(?:writeTextFile|writeFile|create)\s*\("
    r"|\.delay\s*\(|\.add_task\s*\("
    r"|\b(?:threading\.Thread|multiprocessing\.Process)"
    r"\s*\([^)]*\)\s*\.start\s*\("
    r"|\bos\.fork\s*\("
    r"|\bimportlib\.import_module\s*\("
    r"|\b(?:shelve|dbm)\.open\s*\("
    r"|\.(?:to_excel|to_parquet|savefig|export|"
    r"write_videofile|output)\s*\("
    r"|\bzipfile\.ZipFile\s*\([^)]*,\s*['\"][wa]"
    r"|\btarfile\.open\s*\([^)]*,\s*['\"][wa]"
    r"|\bgzip\.open\s*\([^)]*,\s*['\"][wa]"
    r"|\bshutil\.copy\w*\s*\(|\bos\.(?:link|mkdir|"
    r"makedirs)\s*\("
    r"|\bPath\s*\([^)]*\)\s*\.\s*(?:mkdir|touch)\s*\("
    # RAP judge: __import__, redis/elastic writes, session
    # flush, queryset/bulk writes, dump-family, task-family,
    # clipboard, playwright page acts, findByIdAndDelete,
    # db/fs/local-storage/caches/location/element-click/
    # share/ldap writes write/run like write_text.
    r"|__import__\s*\("
    r"|\bredis\w*\s*\([^)]*\)\s*\.\s*"
    r"(?:set|delete|flushall|flushdb)\s*\("
    r"|\belasticsearch\w*\s*\([^)]*\)\s*\.\s*"
    r"(?:index|delete|update)\s*\("
    r"|\bsession\.flush\s*\(|\bqueryset\.update\s*\("
    r"|\.(?:bulk_create|update_or_create|to_json|savetxt|"
    r"imwrite|writestr|extractall|findByIdAndDelete)\s*\("
    r"|\bsoundfile\.write\s*\(|\btarfile\.open\s*\([^)]*\)"
    r"\s*\.\s*(?:extractall|add)\s*\("
    r"|\b(?:pickle|json|yaml|marshal)\.dump\s*\("
    r"|\basyncio\.(?:create_task|ensure_future)\s*\("
    r"|\.(?:submit|apply_async)\s*\("
    r"|\bpyperclip\.copy\s*\("
    r"|\bpage\.(?:click|fill|press)\s*\("
    r"|\bdb\.(?:insert|delete)\s*\("
    r"|\bfs\.(?:mkdir|copyFile|createWriteStream)(?:Sync)?\s*\("
    r"|\b(?:localStorage|sessionStorage)\."
    r"(?:setItem|removeItem)\s*\("
    r"|\bcaches\.delete\s*\("
    r"|\blocation\.(?:assign|replace)\s*\("
    r"|\belement\.click\s*\(|\bnavigator\.share\s*\("
    r"|\bldap\w*\.(?:modify|delete|add)\s*\("
    # RAQ-A: bare subprocess/os.system runs, blob upload/
    # delete, joblib/soundfile/config/plist/figure writes
    # run/write/destroy like write_text.
    r"|\bsubprocess\.Popen\s*\(|\bos\.(?:system|popen)\s*\("
    r"|\.(?:upload_blob|delete_blob)\s*\("
    r"|\bjoblib\.dump\s*\(|\bsf\.write\s*\("
    r"|\bconfig\.write\s*\(|\bplistlib\.dump\s*\("
    r"|\.write_html\s*\("
    # RAQ judge: Worker spawn, bare open-write, dill dump,
    # cache/store writes, generic .click(), clipboard copy/
    # read, geolocation/camera-mic capture and Notification
    # permission/show run/write/read like write_text.
    r"|\bnew\s+Worker\s*\("
    r"|(?<![\w.])open\s*\([^)]*,\s*['\"][wax][btx+]*['\"]"
    r"|\bdill\.dump\s*\(|\bcache\.put\s*\("
    r"|\bstore\.(?:put|delete)\s*\("
    r"|\b\w+\.click\s*\(\s*\)"
    r"|\bdocument\.execCommand\s*\(\s*['\"]copy['\"]"
    r"|\bclipboard\.readText\s*\("
    r"|\bgeolocation\.getCurrentPosition\s*\("
    r"|\bgetUserMedia\s*\("
    r"|\bNotification\.(?:requestPermission)\s*\("
    r"|\bnew\s+Notification\s*\("
    # RAU-A: bare executemany/executescript (variable SQL),
    # bulk ORM writes, createMany/updateMany/$executeRaw,
    # knex/sequelize writes, dropDatabase, redis
    # setex/expire/rename/swapdb/shutdown/config/acl,
    # search/vector-store writes, privilege/chroot/umask,
    # Function()/string timers, EventSource/Worker and
    # markup injection write/run like eval above; finds/
    # gets/searches/queries stay ordinary.
    r"|\.(?:executemany|executescript)\s*\("
    r"|\bsession\.(?:bulk_save_objects|"
    r"bulk_insert_mappings)\s*\("
    r"|\.(?:bulk_update|get_or_create)\s*\("
    r"|\bprisma\.\w+\.(?:createMany|updateMany)\s*\("
    r"|\$executeRaw\b"
    r"|\bknex\s*\([^)]*\)\s*\.\s*(?:insert|update|del)\s*\("
    r"|\b(?:sequelize|typeorm)\.query\s*\("
    r"|\.dropDatabase\s*\("
    r"|\bredis\w*\.(?:setex|expire|rename|copy|move|"
    r"swapdb|shutdown|config_set|acl_setuser)\s*\("
    r"|\b(?:es|solr|algolia|pinecone|qdrant|chroma|milvus)"
    r"\w*\.(?:index|add|save_object|upsert|insert|delete)"
    r"\s*\("
    r"|\.indices\.(?:delete|create)\s*\("
    r"|\bos\.(?:setuid|setgid|chroot|umask)\s*\("
    r"|(?<![\w.])Function\s*\("
    r"|\bset(?:Timeout|Interval)\s*\(\s*['\"]"
    r"|\b(?:Worker|SharedWorker)\s*\("
    r"|\bdocument\.writeln\s*\(|\.outerHTML\s*="
    # RAV-A: compile-exec/cffi-dlopen/SQL ALTER-CREATE-TRUNCATE/
    # objects.update/element remove-append/PaymentRequest/
    # firestore-add/signOut/auth-user writes/s3-download
    # write/run/spend like eval above; selects/gets stay reads.
    r"|\bcompile\s*\([^)]*['\"]exec['\"]"
    r"|\.dlopen\s*\("
    r"|\.execute\s*\(\s*(?:text\s*\(\s*)?['\"]\s*"
    r"(?:ALTER\s+TABLE|CREATE\s+(?:TABLE|INDEX|DATABASE)|"
    r"TRUNCATE\b)"
    r"|\.objects\.update\s*\("
    r"|\belement\.(?:remove|appendChild)\s*\("
    r"|\bPaymentRequest\b[^\n]*\.show\s*\("
    r"|\bfirestore\b[^\n]*\.add\s*\("
    r"|\.(?:signOut|sign_out)\s*\(|\bsignOut\s*\("
    r"|\b(?:createUserWithEmailAndPassword|deleteUser|"
    r"updatePassword|sendPasswordResetEmail)\s*\("
    r"|\.download_file\s*\("
    # RAW-A: rollback/storage-delete/blob upload+visibility/
    # collection-add/firebase-ref writes/auth revoke+claims+
    # disable/browser-launch/page type+goto/driver get/send-keys/
    # DOM attr+class writes/MediaRecorder write/run/capture
    # like eval above; pushState/jwt/Fernet/play stay ordinary.
    r"|\.(?:rollback)\s*\(|\bstorage\.delete\s*\("
    r"|\.upload_from_filename\s*\("
    r"|\.(?:make_public|make_private)\s*\("
    r"|\bcollection_ref\.add\s*\("
    r"|\b(?:ref|database\.ref\([^)]*\))\."
    r"(?:push|set|update|remove)\s*\("
    r"|\.(?:revokeRefreshTokens|revoke_refresh_tokens)\s*\("
    r"|\.(?:set_custom_user_claims)\s*\("
    r"|\.update_user\s*\([^)]*disabled"
    r"|\b(?:puppeteer|chromium|firefox|webkit)\."
    r"(?:launch|connect)\s*\("
    r"|\bpage\.(?:type|goto)\s*\("
    r"|\.send_keys\s*\("
    r"|\.(?:setAttribute|removeAttribute)\s*\("
    r"|\.classList\.(?:add|remove|toggle)\s*\("
    r"|\bMediaRecorder\b[^\n]*\.start\s*\()",

    re.IGNORECASE)
# RAE-G: code that shells out (os.system/subprocess) is judged
# with the shell patterns — ``os.system('rm -rf x')`` deleted
# unasked under Always while ``rm`` in run_bash asked. The core
# pattern omits del/erase so a plain ``del`` statement plus an
# ordinary subprocess call stays off the floor.
_CODE_SHELL_API = re.compile(
    r"\b(?:os\.(?:system|popen)|subprocess\b|Popen\s*\("
    r"|commands\.getoutput"
    # RAH-A: __import__('os').system(...) shells out without
    # ever spelling os.system.
    r"|__import__\s*\([^)]*\)\s*\.\s*(?:system|popen)\s*\("
    r"|\bimportlib\.import_module\s*\([^)]*\)\s*\.\s*"
    r"(?:system|popen)\s*\()",
    re.IGNORECASE)
_CODE_SEND = re.compile(
    r"\b(?:requests|httpx|aiohttp)\s*\.\s*"
    r"(?:post|put|patch|delete)\s*\("
    r"|\burllib\.request\.urlopen\s*\([^)]*\bdata\s*="
    r"|\bsmtplib\b|\bsocket\.socket\b"
    # RAG-A: fetch POST, requests.request('POST', …) and
    # http.client .request('POST', …) send like requests.post.
    r"|\bfetch\s*\([^)]*method\s*:\s*['\"]"
    r"(?:POST|PUT|PATCH|DELETE)['\"]"
    r"|\b(?:requests|httpx)\s*\.\s*request\s*\(\s*['\"]"
    r"(?:POST|PUT|PATCH|DELETE)['\"]"
    r"|\.request\s*\(\s*['\"](?:POST|PUT|PATCH|DELETE)['\"]"
    # RAG judge: axios writes, $.ajax writes, XHR open-write
    # and sendBeacon send exactly like fetch POST.
    r"|\baxios\s*\.\s*(?:post|put|patch|delete)\s*\("
    r"|\$\.ajax\s*\([^)]*(?:type|method)\s*:\s*['\"]"
    r"(?:POST|PUT|PATCH|DELETE)['\"]"
    r"|\.open\s*\(\s*['\"](?:POST|PUT|PATCH|DELETE)['\"]"
    r"|\bsendBeacon\s*\("
    # RAH-A: jQuery $.post/$.put/... and webbrowser.open send
    # data / a chosen address out like fetch POST.
    r"|\$\.(?:post|put|patch|delete)\s*\("
    r"|\bwebbrowser\.open\s*\("
    # RAH judge: a raw socket send is a send.
    r"|\bsocket\.create_connection\s*\(|\.sendall\s*\("
    # RAI-A: cloud upload, websocket, SSH and FTP upload send
    # data out like requests.post.
    r"|\.(?:put_object|upload_file|upload_fileobj)\s*\("
    r"|\bWebSocket\s*\(|\bparamiko\b|\bftplib\b"
    r"|\.storbinary\s*\("
    # RAI judge: session-client writes and queue/task sends
    # send like requests.post.
    r"|\.Session\s*\(\s*\)\s*\.\s*"
    r"(?:post|put|patch|delete)\s*\("
    r"|\bClientSession\s*\(\s*\)\s*\.\s*"
    r"(?:post|put|patch|delete)\s*\("
    r"|\.send_task\s*\(|\.enqueue\s*\("
    r"|\.add_job\s*\(|\bKafkaProducer\b"
    r"|\bredis\.Redis\s*\([^)]*\)\s*\.publish\s*\("
    # RAJ-A: messaging/cloud/payment/database writes, serving
    # a web app and browser-state writes send/spend like
    # requests.post.
    r"|\.messages\.create\s*\(|\.publish\s*\("
    r"|\.(?:send_email|send_message|invoke|create_user)\s*\("
    r"|\b(?:PaymentIntent|Charge|Refund|Subscription|"
    r"Customer|Price|Product|Invoice)\."
    r"(?:create|delete|cancel|update)\s*\("
    r"|\.(?:insert|upsert|update|delete)\s*\([^)]*\)"
    r"(?:\s*\.\w+\s*\([^)]*\))*\s*\.execute\s*\("
    r"|\.(?:insert_one|insert_many|update_one|update_many|"
    r"replace_one)\s*\("
    r"|\b(?:uvicorn|hypercorn|gunicorn)\.run\s*\("
    r"|\bapp\.run\s*\("
    r"|\bdocument\.cookie\s*="
    r"|\b(?:window\.)?location(?:\.href)?\s*="
    r"|\bform\.submit\s*\("
    # RAJ judge: queue publishes, clipboard writes and
    # window.open send/open like requests.post/webbrowser.
    r"|\bproducer\.send\s*\(|\.basic_publish\s*\("
    r"|\bclipboard\.writeText\s*\("
    r"|\bwindow\.open\s*\("
    # RAK-A: a mail-service send in its other spelling.
    r"|\bresend\.Emails\.send\s*\("
    # RAN-A: client HTTP delete, mail/payment/crypto sends,
    # remote-run and container-run spellings send/spend like
    # requests.post.
    r"|\bclient\.delete\s*\("
    r"|\.upload_from_string\s*\("
    r"|\bSendGridAPIClient\s*\([^)]*\)\s*\.send\s*\("
    r"|\bPayment\.create\s*\("
    r"|\.send_transaction\s*\(|\.sign_transaction\s*\("
    r"|\.transact\s*\(|\bwallet\.send\s*\("
    r"|\bfabric\.Connection\b|\bansible_runner\.run\s*\("
    r"|\.containers\.run\s*\("
    # RAN judge: a bare smtp handle sends like smtplib.
    r"|\.sendmail\s*\("
    # RAO-A: chat postMessage, image push and payment/trade
    # capture-create-send spellings send/spend like
    # requests.post.
    r"|\.chat_postMessage\s*\(|\.images\.push\s*\("
    r"|\.(?:capture|create_payment|send_money|create_order|"
    r"submit_order|order_buy\w*)\s*\("
    # RAP-A: sendgrid-client send, XHR/socket/kafka sends
    # send like requests.post.
    r"|\bsendgrid\w*\.send\s*\("
    r"|\bXMLHttpRequest\s*\(\s*\)\s*\.send\s*\("
    r"|\bsocket\.send\s*\("
    r"|\bkafka\w*\.send\s*\("
    # RAP judge: websocket send, twilio calls.create and
    # kafka produce send like messages.create.
    r"|\bwebsocket\.send\s*\(|\.calls\.create\s*\("
    r"|\bkafka\w*\.produce\s*\("
    # RAQ judge: xhr/ws bare sends and showNotification send
    # like websocket.send.
    r"|\b(?:xhr|ws)\.send\s*\("
    r"|\.showNotification\s*\("
    # RAR-A: getoutput/asyncio-subprocess/posix_spawn run
    # commands, LoadLibrary/torch.load/allow_pickle load
    # native/serialised code, k8s/helm/terraform create
    # infrastructure, websocket connect sends,
    # bz2/lzma write-open writes, SharedWorker runs code,
    # push/credentials/device requests grant authority and
    # execCommand paste reads the clipboard, like the
    # forms above.
    r"|\b(?:commands|subprocess)\.getoutput\s*\("
    r"|\basyncio\.create_subprocess_(?:exec|shell)\s*\("
    r"|\bos\.posix_spawn\w*\s*\("
    r"|\bctypes\.cdll\.LoadLibrary\s*\("
    r"|\btorch\.load\s*\("
    r"|\bnp\.load\s*\([^)]*allow_pickle\s*=\s*True"
    r"|\.create_namespaced_pod\s*\("
    r"|\bhelm\w*\.install\s*\("
    r"|\bterraform\w*\.apply\s*\("
    r"|\bwebsocket\.create_connection\s*\("
    r"|\b(?:bz2|lzma)\.open\s*\([^)]*['\"][wa]"
    r"|\bnew\s+SharedWorker\s*\("
    r"|\.pushManager\.subscribe\s*\("
    r"|\bnavigator\.credentials\.create\s*\("
    r"|\bnavigator\.(?:bluetooth|usb|hid)\.requestDevice\s*\("
    r"|\bnavigator\.serial\.requestPort\s*\("
    r"|\bdocument\.execCommand\s*\(\s*['\"]paste['\"]"
    # RAR judge: execCommand cut, form.requestSubmit and
    # subprocess.call/run act like paste/submit/Popen above.
    r"|\bdocument\.execCommand\s*\(\s*['\"]cut['\"]"
    r"|\.requestSubmit\s*\("
    r"|\bsubprocess\.(?:call|run)\s*\("
    # RAS-A: process kill, socket connect, firestore set,
    # save-file picker, vm context run, mailbox delete,
    # playwright/selenium click and ctypes.windll act
    # like kill/connect/write/eval above; sqlite connect
    # and open-file picker reads stay ordinary.
    r"|\bos\.(?:kill|killpg)\s*\("
    r"|\bsignal\.pthread_kill\s*\("
    r"|\b(?:sock\w*|socket\w*)\.connect\s*\("
    r"|\bfirestore\b[^\n]*\.set\s*\("
    r"|\bshowSaveFilePicker\s*\("
    r"|\bvm\.runIn(?:New|This)Context\s*\("
    r"|\bimap\w*\.delete\s*\("
    r"|\b\w+\.click\s*\(\s*sel"
    r"|\.find_element\([^)]*\)\.click\s*\("
    r"|\bctypes\.windll\b"
    # RAS judge: search-index delete, script evaluate,
    # urlopen, grpc call, scheduled do, db execute/drop/run,
    # metrics/log send, native launch, camera/mic/speaker/
    # hotkey/controller act like the forms above; GUI
    # init/mainloop stays ordinary.
    r"|\belastic\w*\.delete\s*\("
    r"|\b\w+\.execute_script\s*\(|\b\w+\.evaluate\s*\("
    r"|\burllib\.request\.urlopen\s*\("
    r"|\.unary_unary\s*\(|\bschedule\.every\b[^\n]*\.do\s*\("
    r"|\bpsycopg2\.connect\b[^\n]*\.execute\s*\("
    r"|\bpymongo\.MongoClient\b[^\n]*\.drop\s*\("
    r"|\bcassandra\w*\.connect\b[^\n]*\.execute\s*\("
    r"|\bneo4j\w*\.session\b[^\n]*\.run\s*\("
    r"|\binfluxdb\w*\.write_api\b[^\n]*\.write\s*\("
    r"|\.push_to_gateway\s*\(|\bsentry_sdk\.capture_\w+\s*\("
    r"|\bwin32api\.MessageBox\s*\("
    r"|\bwin32com\.client\.Dispatch\b"
    r"|\bcomtypes\.client\.CreateObject\s*\("
    r"|\bobjc\.loadBundle\s*\("
    r"|\.launchApplication_\s*\(|\bcv2\.VideoCapture\s*\("
    r"|\bpyaudio\.PyAudio\b[^\n]*\.open\s*\("
    r"|\bsounddevice\.play\s*\(|\bpyttsx3\.init\b[^\n]*\.say\s*\("
    r"|\.Recognizer\b[^\n]*\.listen\s*\("
    r"|\bkeyboard\.add_hotkey\s*\("
    r"|\bpywinauto\.Application\b[^\n]*\.start\s*\("
    r"|\buiautomation\.\w+Control\b[^\n]*\.Click\s*\("
    r"|\bwin32gui\.SetForegroundWindow\s*\("
    r"|\bwin32process\.CreateProcess\s*\("
    # RAT-A: payment-provider creates (charges/refunds/
    # subscriptions/payment_intents/payouts) spend like
    # stripe capture; retrieves stay ordinary.
    r"|\b(?:stripe|paypal|razorpay)\w*\."
    r"(?:charges|refunds|subscriptions|payment_intents|"
    r"payouts|payments|customers)\.create\s*\("
    # RAT-A: a bare client/cache flush wipes like
    # redis.flushall; gets stay ordinary.
    r"|\.(?:flushall|flushdb)\s*\(",
    re.IGNORECASE)


# RZ-E (judge A1): the executor repairs argument spellings AFTER
# the gate — ``Path``/``path_`` rename to ``path``, a lone
# ``{"arguments": {...}}`` wrapper unwraps (tools/schemas.py
# repair_tool_arguments). Judging only ``args["path"]`` let a
# shared-folder write spelled ``Path`` slip past the never-Always
# floor and run under allow_always/automatic. The floor therefore
# judges every spelling the repair could produce, wrapper
# included, and a missing/unreadable target fails closed.
_WRAPPER_KEYS = ("arguments", "input", "params", "parameters")


def _norm_arg_key(key: Any) -> str:
    return "".join(ch for ch in str(key).lower() if ch.isalnum())


def _is_wrapper_key(key: Any) -> bool:
    # RZ-G: ``{"Arguments": {...}}`` (capital) hid the call
    # from floor/redaction judging exactly like the lowercase
    # wrapper reveals it — judge every spelling.
    return _norm_arg_key(key) in _WRAPPER_KEYS


def _parse_jsonish_dict(text: str) -> dict | None:
    """Wrapper string the executor repair would parse, or None.

    RZ-F (re-judge 4): repair (tools/schemas.py _parse_jsonish)
    accepts trailing commas and Python-literal spellings
    (``{'path': 'x',}``); judging/previewing with strict JSON
    only left the approval preview blind for a call the
    executor would happily run. Same ladder here: strict JSON,
    trailing-comma repair, then literal_eval (literals only).
    """
    stripped = text.strip()
    if not stripped.startswith("{") or len(stripped) > 100_000:
        return None
    try:
        parsed = json.loads(stripped)
    except (ValueError, RecursionError):
        parsed = None
    if isinstance(parsed, dict):
        return parsed
    try:
        parsed = json.loads(re.sub(r",(\s*[}\]])", r"\1", stripped))
    except (ValueError, RecursionError):
        parsed = None
    if isinstance(parsed, dict):
        return parsed
    try:
        parsed = ast.literal_eval(stripped)
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _unwrap_args(args: Any) -> dict | None:
    """Args dict with a lone repair wrapper unwrapped, else None."""
    if not isinstance(args, dict):
        return None
    if len(args) == 1:
        (only_key, only_value), = args.items()
        if isinstance(only_value, str):
            parsed = _parse_jsonish_dict(only_value)
            if parsed is not None:
                only_value = parsed
        if _is_wrapper_key(only_key) and isinstance(only_value, dict):
            return only_value
    return args


def _arg_values(args: Any, canonical: str) -> list[Any]:
    """Every value the executor repair could read as ``canonical``.

    All spellings (case/hyphen/underscore variants) at the top
    level and inside a wrapper dict count: if any of them names
    a floor effect, the call asks. A duplicate spelling the
    repair would drop can only cause an extra ask, never a pass.
    """
    wanted = _norm_arg_key(canonical)
    values: list[Any] = []
    seen: set[int] = set()

    def collect(mapping: Any) -> None:
        if not isinstance(mapping, dict) or id(mapping) in seen:
            return
        seen.add(id(mapping))
        for key, value in mapping.items():
            if _norm_arg_key(key) == wanted:
                values.append(value)
            elif _is_wrapper_key(key):
                inner = value
                if isinstance(inner, str):
                    inner = _parse_jsonish_dict(inner)
                collect(inner)

    collect(args)
    return values


def extract_tool_arg(args: Any, canonical: str) -> Any:
    """The value repair would use for ``canonical`` (or None).

    Repair precedence: an exact key wins; otherwise the first
    spelling that normalises to it. Used to build the approval
    preview for the same call the executor will run.
    """
    mapping = _unwrap_args(args)
    if mapping is None:
        return None
    if canonical in mapping:
        return mapping[canonical]
    wanted = _norm_arg_key(canonical)
    for key, value in mapping.items():
        if _norm_arg_key(key) == wanted:
            return value
    return None


def _path_outside_workspace(path: str, workspace_root: Any) -> bool:
    import os
    from pathlib import Path

    # Windows drive (absolute or drive-relative), UNC,
    # backslash-absolute and home-relative shapes are never
    # provably inside the workspace.
    windows = bool(re.match(r"^[A-Za-z]:", path)) or \
        path.startswith("\\\\") or path.startswith("\\")
    if path == "~" or path.startswith(("~/", "~\\")):
        return True
    if not windows and not os.path.isabs(path):
        # Workspace-relative by handler law — but a ``..`` escape
        # or a symlinked folder inside the workspace can still
        # land in a shared folder, so judge the resolved target
        # when the root is known.
        if workspace_root is None:
            return ".." in Path(path.replace("\\", "/")).parts
        root = Path(str(workspace_root))
        try:
            (root / path).resolve().relative_to(root.resolve())
            return False
        except (ValueError, OSError, RuntimeError):
            return True
    if workspace_root is None:
        return True
    root = Path(str(workspace_root))
    if windows != bool(re.match(r"^[A-Za-z]:",
                                 str(workspace_root))):
        return True
    try:
        Path(path).resolve().relative_to(root.resolve())
        return False
    except (ValueError, OSError, RuntimeError):
        return True


def _outside_workspace_write(args: Any,
                             workspace_root: Any) -> bool:
    """RZ-A/RZ-E: a write/edit whose path lands outside the workspace.

    Every path spelling/wrapper the executor repair accepts is
    judged; a missing or unreadable path on a real call fails
    closed (asks) instead of assuming the handler will refuse.
    """
    values = _arg_values(args, "path")
    if not values:
        return True  # unreadable write target: ask
    for path in values:
        if not isinstance(path, str) or not path.strip() \
                or "\x00" in path:
            return True
        if _path_outside_workspace(path.strip(), workspace_root):
            return True
    return False


def classify_tool_effect(tool_name: Any,
                         args: Any = None,
                         workspace_root: Any = None) -> str | None:
    """Floor kind for one tool call, or None when not on the floor.

    Fail closed on junk: a non-text tool name or non-dict args for
    an arming tool still classify (the caller then asks).
    ``workspace_root`` only matters for write_file/edit_file: a
    write outside it (RZ-A shared folder) is on the floor, a
    workspace write is not. With no args at all (the permissions
    screen asking about the tool in general) write_file stays
    off the floor — its stored choice simply never covers a
    shared-folder write, which is judged per call here.
    """
    if not isinstance(tool_name, str) or not tool_name:
        return SEND  # unknown effect: ask, never blanket-allow
    if tool_name in _ARMING_TOOLS:
        if not isinstance(args, dict):
            return SEND
        enabled = args.get("enabled")
        if enabled is True:
            return SEND
        if enabled is False:
            return None
        return SEND  # unreadable arming arg: fail closed
    kind = _FLOOR_TOOLS.get(tool_name)
    if kind is not None:
        return kind
    if tool_name in ("write_file", "edit_file") and args is not None:
        if _outside_workspace_write(args, workspace_root):
            return WRITE
        return None
    if tool_name in ("email_create_draft", "email_list_messages",
                     "email_read_message"):
        return None  # draft/read only — there is no send tool
    if tool_name == "run_bash" and args is not None:
        # RZ-E: judge every command spelling/wrapper the repair
        # accepts (``Command`` deleted unasked under automatic).
        commands = [value for value in _arg_values(args, "command")
                    if isinstance(value, str)]
        if not commands:
            return DELETE  # unreadable shell call: fail closed
        # RZ-F (re-judge 1): judge the word the shell actually
        # forms, not only the spelling typed — ``r''m``,
        # ``r"m"``, ``r\m``, ``$'\x72m'``, spliced ``g''it
        # pu''sh`` / ``cu''rl -d …`` classified as nothing, so
        # allow_always/automatic ran them unasked and the strip
        # offered Always. The existing normaliser (the same one
        # the blacklist gate uses) decodes those forms; raw text
        # is judged too (Windows spellings).
        try:
            from .permission_policy import normalize_shell_command  # noqa: PLC0415
        except Exception:  # noqa: BLE001 — raw form still judged
            normalize_shell_command = None  # type: ignore[assignment]
        forms: list[str] = []
        for command in commands:
            forms.append(command)
            if normalize_shell_command is not None:
                try:
                    normalised = normalize_shell_command(command)
                except Exception:  # noqa: BLE001
                    normalised = command
                if normalised != command:
                    forms.append(normalised)
        for pattern, kind in ((_BASH_DELETE, DELETE),
                              (_BASH_PUBLISH, PUBLISH),
                              (_BASH_SEND, SEND)):
            if any(pattern.search(form) for form in forms):
                return kind
        return None
    if tool_name == "execute_code" and args is not None:
        # RZ-G: recognised delete/send code asks every time;
        # other code is a program under its approval setting.
        codes = [value for value in _arg_values(args, "code")
                 if isinstance(value, str)]
        for pattern, kind in ((_CODE_DELETE, DELETE),
                              (_BASH_PUBLISH, PUBLISH)):
            if any(pattern.search(code) for code in codes):
                return kind
        if any(_CODE_SHELL_API.search(code) for code in codes):
            # RAE judge: the argv-list spelling shells out too —
            # subprocess.run(["git", "push"]) published unasked
            # because quotes/commas broke every shell pattern.
            # Judge a de-quoted form beside the raw code.
            forms = codes + [re.sub(r"['\"\[\],()]", " ", code)
                             for code in codes]
            for pattern, kind in ((_SHELL_DELETE, DELETE),
                                  (_BASH_PUBLISH, PUBLISH),
                                  (_BASH_SEND, SEND)):
                if any(pattern.search(form) for form in forms):
                    return kind
        # A generic subprocess call can send data. Prefer the more
        # specific delete/publish decision when its argv identifies one.
        if any(_CODE_SEND.search(code) for code in codes):
            return SEND
        return None
    tokens = _name_tokens(tool_name)
    token_set: set[str] = set()
    for token in tokens:
        token_set.update(_token_stems(token))
    # RAN judge: a noun view (renew_passport_status,
    # deport_person_status) only reads — the two-token blocks
    # below judged the act inside it and asked. Judge the view
    # first; a strong leading verb (delete_history) still floors.
    if tokens and tokens[-1] in {"history", "status", "settings",
                                  "details", "overview", "summary",
                                  "methods", "list", "runs",
                                  "book", "schedule", "transfers",
                                  # RAO-A: gift_card_balance
                                  # reads like order_history.
                                  "offers", "policy", "balance",
                                  # RAP-A: credit_score reads.
                                  "score",
                                  # RAQ-A: share_price reads.
                                  "price"} \
            and tokens[0] not in {"delete", "remove", "cancel",
                                  "clear", "make", "place",
                                  "confirm", "change", "set",
                                  # RAO-A: enable_location_
                                  # history acts, not views.
                                  "update", "reset", "enable"} \
            and tokens not in (["renew", "policy"],
                               ["topup", "balance"],
                               # RAR judge: publish_book and the
                               # policy acts are the act itself,
                               # not a book/policy view.
                               ["publish", "book"],
                               # RAZ-A: censor_book is the
                               # act itself, not a book view.
                               ["censor", "book"],
                               ["issue", "policy"],
                               ["surrender", "policy"],
                               ["underwrite", "policy"],
                               ["lapse", "policy"],
                               ["revive", "policy"],
                               ["assign", "policy"],
                               # RAS-A: convert_policy is the
                               # act itself, not a policy view.
                               ["convert", "policy"],
                               # RBA-A: reinsure_policy likewise.
                               ["reinsure", "policy"]):
        # RAP judge: renew_policy / topup_balance are the
        # act itself, not a policy/balance view (a longer
        # renew_*_status name still reads, above).
        return None
    # RAN judge: fresh acts whose halves are ordinary alone —
    # evacuation/demolition/repossession/impound/layoff destroy
    # or end a thing, tipping/betting/gambling spend, resetting
    # a branch / muting a chat / ending a stream ends a live
    # thing, rescheduling/warranty/complaint/petition bind.
    if token_set & {"evacuate", "demolish", "repossess",
                    "impound", "layoff"} or \
            {"lay", "off"} <= token_set or \
            {"reset", "branch"} <= token_set or \
            {"mute", "chat"} <= token_set or \
            token_set & {"start", "end"} and "stream" in token_set:
        return DELETE
    if {"tip", "waiter"} <= token_set or \
            token_set & {"bet", "gamble"} and \
            token_set & {"money", "cash", "funds"} or \
            {"reschedule", "flight"} <= token_set or \
            {"warranty", "claim"} <= token_set or \
            {"file", "complaint"} <= token_set or \
            {"sign", "petition"} <= token_set:
        return SPEND
    # ``post`` publishes only as a leading verb (post_to_twitter,
    # postMessage); a trailing noun (blog_post) is just a thing.
    if tokens and tokens[0] == "post" and not (
            len(tokens) > 1 and tokens[-1] in {
                "list", "history", "settings", "details"}):
        return PUBLISH
    # RAG-A: two-token effects whose halves are ordinary alone —
    # create_post publishes, reset/change_password takes over an
    # account, approve/release of money spends, top_up adds funds.
    if "create" in token_set and "post" in token_set \
            and "draft" not in token_set:
        return PUBLISH
    if token_set & {"reset", "change"} and "password" in token_set:
        return DELETE
    if token_set & {"approve", "release"} and \
            token_set & {"payment", "funds", "payout", "money"}:
        return SPEND
    if {"top", "up"} <= token_set:
        return SPEND
    # RAG judge: authority/money pairs whose halves are ordinary
    # alone — add_member grants access, reset/rotate/create a
    # credential, change a plan/price/billing spends.
    if "add" in token_set and token_set & {"member", "user"}:
        return PUBLISH
    if token_set & {"reset", "rotate", "create", "revoke"} and \
            token_set & {"key", "token", "secret", "credential"}:
        return DELETE
    if token_set & {"change", "set", "update"} and \
            token_set & {"plan", "price", "billing"}:
        return SPEND
    # RAH-A: two-token effects whose halves are ordinary alone —
    # factory reset / restore backup / format disk destroy,
    # minting a credential or pairing a device grants authority,
    # signing/accepting binds legally, exporting sends the data
    # out, force-push/install/update-dns publish, and the money
    # pairs spend. Archive only floors with a thing it hides
    # (get_archive is a read).
    if "archive" in token_set and token_set & {
            "chat", "project", "repository", "repo", "account",
            "workspace", "channel", "post", "item"}:
        return DELETE
    if {"factory", "reset"} <= token_set or \
            {"restore", "backup"} <= token_set or \
            {"restore", "version"} <= token_set or \
            {"format", "disk"} <= token_set or \
            {"format", "drive"} <= token_set or \
            {"logout", "all"} <= token_set or \
            {"import", "data"} <= token_set or \
            token_set & {"restart", "stop"} and \
            token_set & {"server", "service"} or \
            token_set & {"discard", "revert"} and \
            "changes" in token_set or \
            "disconnect" in token_set and \
            token_set & {"account", "bank"} or \
            "uninstall" in token_set and token_set & {
                "app", "plugin", "extension", "package"}:
        return DELETE
    if token_set & {"generate", "mint", "issue"} and \
            token_set & {"key", "token", "secret", "credential"}:
        return DELETE
    if token_set & {"make", "promote", "add"} and \
            "admin" in token_set or \
            token_set & {"assign", "set", "change"} and \
            token_set & {"role", "permission", "permissions"} or \
            "sign" in token_set and \
            token_set & {"contract", "document"} or \
            {"accept", "terms"} <= token_set or \
            {"pair", "device"} <= token_set or \
            {"force", "push"} <= token_set or \
            {"push", "changes"} <= token_set or \
            "install" in token_set and token_set & {
                "app", "plugin", "extension", "package"} or \
            token_set & {"update", "create"} and "dns" in token_set or \
            {"create", "comment"} <= token_set or \
            {"go", "live"} <= token_set or \
            "connect" in token_set and \
            token_set & {"account", "bank"} or \
            "make" in token_set and \
            token_set & {"public", "private"}:
        return PUBLISH
    if {"export", "data"} <= token_set or \
            "schedule" in token_set and \
            token_set & {"post", "email"}:
        return SEND
    if {"cash", "out"} <= token_set or \
            {"add", "credits"} <= token_set or \
            "claim" in token_set and \
            token_set & {"reward", "prize"} or \
            {"register", "domain"} <= token_set or \
            {"launch", "campaign"} <= token_set or \
            token_set & {"set", "increase"} and \
            "budget" in token_set or \
            token_set & {"boost", "promote"} and \
            "post" in token_set:
        return SPEND
    # RAH judge: the same acts the browser/computer floors
    # already review, in dynamic-tool spelling — arming or
    # running an automation/workflow, credential/account
    # changes, connecting a service, minting/generating paid
    # media, offers/coupons/claims, installing a dependency,
    # importing/exporting data, opening a terminal, and
    # texting/calling a person all ask every time.
    if {"empty", "cart"} <= token_set or \
            {"allow", "access"} <= token_set:
        return DELETE if "empty" in token_set else PUBLISH
    if {"turn", "off"} <= token_set and token_set & {
            "fa", "mfa", "security", "automation", "workflow"}:
        return DELETE
    # RAJ-A: raw tokens — workflow_runs (a noun view) stems
    # to run+workflow and asked as send.
    if set(tokens) & {"enable", "activate", "arm", "resume",
                      "trigger", "run", "start"} and token_set & {
            "automation", "workflow", "job", "task"}:
        return SEND
    if "enable" in token_set and token_set & {
            "actions", "2fa", "mfa", "fa"}:
        return PUBLISH
    if "stop" in token_set and token_set & {
            "automation", "workflow", "subscription", "plan"}:
        return DELETE
    if token_set & {"start", "launch"} and token_set & {
            "server", "service"}:
        return SPEND
    if "reset" in token_set and token_set & {
            "device", "settings", "account"}:
        return DELETE
    if token_set & {"update", "change"} and token_set & {
            "password", "phone", "username", "owner"}:
        return DELETE
    if token_set & {"mint", "generate", "issue"} and token_set & {
            "nft", "coin", "video", "audio", "image", "music"}:
        return SPEND
    if "create" in token_set and token_set & {
            "admin", "user", "story", "issue", "group"}:
        return PUBLISH
    if token_set & {"add", "promote"} and token_set & {
            "collaborator", "participant", "member"}:
        return PUBLISH
    if "comment" in token_set and "on" in token_set:
        return PUBLISH
    _services = {"account", "bank", "gmail", "calendar", "drive",
                 "service", "app", "integration", "outlook",
                 "slack", "github"}
    if token_set & {"disconnect", "unlink"} and \
            token_set & _services:
        return DELETE
    if token_set & {"connect", "link"} and token_set & _services:
        return PUBLISH
    if token_set & {"set", "toggle"} and token_set & {
            "private", "visibility", "public"}:
        return PUBLISH
    if "join" in token_set and token_set & {
            "group", "channel", "server", "community"}:
        return PUBLISH
    if "leave" in token_set and token_set & {
            "group", "channel", "server", "community"}:
        return DELETE
    if "hide" in token_set and token_set & {
            "post", "message", "comment"}:
        return DELETE
    if "provision" in token_set and token_set & {
            "server", "instance"}:
        return SPEND
    if "confirm" in token_set and token_set & {
            "reservation", "booking"}:
        return SPEND
    if {"make", "offer"} <= token_set or \
            token_set & {"apply", "use"} and token_set & {
                "coupon", "voucher"} or \
            "dispute" in token_set and token_set & {
                "transaction", "charge", "payment"} or \
            {"file", "claim"} <= token_set or \
            "apply" in token_set and "loan" in token_set:
        return SPEND
    if "sign" in token_set and "agreement" in token_set or \
            {"accept", "offer"} <= token_set:
        return PUBLISH
    if token_set & {"add", "save"} and "card" in token_set:
        return SPEND
    if "add" in token_set and token_set & {
            "key", "token", "secret"}:
        return DELETE
    if "pause" in token_set and token_set & {
            "subscription", "plan", "automation", "workflow"}:
        return DELETE
    if "resume" in token_set and token_set & {
            "subscription", "plan"}:
        return SPEND
    _installable = {"app", "plugin", "extension", "package",
                    "dependency", "tool", "driver", "update",
                    "module"}
    if "install" in token_set and token_set & _installable:
        return PUBLISH
    if "uninstall" in token_set and token_set & _installable:
        return DELETE
    if token_set & {"set", "create", "update"} and token_set & {
            "variable", "secret"}:
        return DELETE
    if "update" in token_set and "app" in token_set:
        return PUBLISH
    if "import" in token_set and token_set & {
            "contacts", "backup", "data"}:
        return DELETE
    if token_set & {"export", "download"} and token_set & {
            "backup", "data"}:
        return SEND
    if "restore" in token_set and token_set & {
            "snapshot", "account"}:
        return DELETE
    if "open" in token_set and token_set & {
            "terminal", "shell", "console"}:
        return EXECUTE
    if token_set & {"text", "dm", "call"} and token_set & {
            "user", "person", "contact"}:
        return SEND
    if "schedule" in token_set and token_set & {
            "meeting", "event", "call"}:
        return SEND
    if "expire" in token_set and token_set & {"link", "token"}:
        return DELETE
    if "rerun" in token_set and token_set & {
            "workflow", "job", "task"}:
        return SPEND
    if token_set & {"protect", "unprotect"} and \
            "branch" in token_set:
        return PUBLISH
    if {"change", "default", "branch"} <= token_set or \
            {"request", "changes"} <= token_set:
        return PUBLISH
    # RAI-A: fresh two-token effects whose halves are ordinary
    # alone — moderation, money requests/tips/plan switches,
    # passkey/2FA/ownership/firewall/session authority, ads,
    # server/instance lifecycle, snapshots, points, disputes,
    # streams, crypto, domains, plugins, databases, jobs and
    # bank/card/password authority all ask every time.
    if token_set & {"mute", "timeout", "bar"} and \
            token_set & {"user", "member", "channel",
                         "notifications"} or \
            token_set & {"sever", "cut"} and \
            token_set & {"connection", "access"} or \
            {"empty", "bin"} <= token_set or \
            {"hard", "reset"} <= token_set or \
            token_set & {"invalidate", "end"} and \
            "session" in token_set or \
            {"logout", "user"} <= token_set or \
            token_set & {"stop", "start", "restart"} and \
            "instance" in token_set or \
            token_set & {"end", "stop"} and \
            "stream" in token_set or \
            {"stream", "live"} <= token_set or \
            "reset" in token_set and "database" in token_set:
        return DELETE
    if token_set & {"add", "create"} and token_set & {
            "passkey", "authenticator"} or \
            token_set & {"setup", "enable"} and \
            token_set & {"2fa", "mfa", "fa"} or \
            {"turn", "on"} <= token_set and token_set & {
                "2fa", "mfa", "fa", "security"} or \
            "claim" in token_set and "username" in token_set or \
            token_set & {"make", "add"} and "owner" in token_set or \
            {"hand", "over"} <= token_set or \
            "allow" in token_set and token_set & {"user", "ip"} or \
            {"open", "port"} <= token_set or \
            "add" in token_set and "firewall" in token_set or \
            token_set & {"sign", "out", "everywhere"} == \
            {"sign", "out", "everywhere"} or \
            token_set & {"activate", "enable"} and token_set & {
                "plugin", "extension"} or \
            token_set & {"add", "verify"} and \
            "domain" in token_set or \
            "update" in token_set and \
            token_set & {"nameserver", "nameservers"} or \
            "sign" in token_set and \
            "transaction" in token_set or \
            "set" in token_set and "username" in token_set or \
            token_set & {"verify", "add"} and \
            "phone" in token_set:
        return PUBLISH
    if {"request", "money"} <= token_set or \
            "tip" in token_set and token_set & {
                "creator", "user", "jar"} or \
            {"switch", "plan"} <= token_set or \
            {"move", "money"} <= token_set or \
            token_set & {"launch", "create"} and \
            "ad" in token_set or \
            token_set & {"boost", "promote"} and \
            "page" in token_set or \
            token_set & {"scale", "resize"} and token_set & {
                "up", "down", "server", "instance"} or \
            "create" in token_set and token_set & {
                "server", "instance", "snapshot", "database"} or \
            {"backup", "now"} <= token_set or \
            token_set & {"use", "convert"} and \
            "points" in token_set or \
            "claim" in token_set and "bonus" in token_set or \
            token_set & {"file", "open"} and \
            "dispute" in token_set or \
            token_set & {"burn", "stake", "unstake", "swap",
                         "bridge"} and token_set & {
                "token", "tokens", "nft", "coin", "coins"} or \
            {"run", "migration"} <= token_set or \
            "seed" in token_set and "database" in token_set or \
            token_set & {"stop", "retry", "schedule"} and \
            "job" in token_set or \
            {"add", "bank"} <= token_set or \
            {"set", "default", "card"} <= token_set or \
            token_set & {"generate", "save"} and \
            "password" in token_set or \
            token_set & {"chmod", "chown"}:
        return SPEND
    # RAI judge: fresh two-token effects — wallet draining,
    # position/trading acts, enrolment, device/privacy switches,
    # recording/calling/meeting/team acts, trial/seat changes,
    # creator money, content claims/strikes, account authority,
    # database/record writes and contact export all ask.
    if token_set & {"drain", "empty"} and "wallet" in token_set or \
            token_set & {"liquidate", "open", "close"} and \
            "position" in token_set or \
            {"short", "stock"} <= token_set or \
            {"margin", "call"} <= token_set or \
            {"evict", "tenant"} <= token_set or \
            token_set & {"enroll", "unenroll"} or \
            {"opt", "out"} <= token_set or \
            {"power", "off"} <= token_set or \
            {"encrypt", "disk"} <= token_set or \
            "unlock" in token_set and token_set & {
                "vault", "device", "account"} or \
            {"change", "dns"} <= token_set or \
            "reset" in token_set and token_set & {
                "mfa", "2fa", "fa"} or \
            "verify" in token_set and token_set & {
                "identity", "account"} or \
            token_set & {"restrict", "unrestrict"} and \
            "account" in token_set or \
            token_set & {"fire", "promote"} and \
            "employee" in token_set or \
            token_set & {"backup", "restore"} and (
                token_set & {"data", "database"} or
                {"restore", "backup"} <= token_set) or \
            token_set & {"alter", "create", "insert", "update",
                         "upsert"} and token_set & {
                "table", "record"} or \
            token_set & {"export", "sync"} and \
            "contacts" in token_set or \
            "enable" in token_set and token_set & {
                "camera", "microphone", "location"} or \
            token_set & {"record", "start", "stop"} and \
            "recording" in token_set or \
            {"record", "audio"} <= token_set or \
            {"port", "number"} <= token_set or \
            {"activate", "sim"} <= token_set or \
            token_set & {"extend", "convert"} and \
            "trial" in token_set or \
            {"add", "seat"} <= token_set or \
            "tip" in token_set and "streamer" in token_set or \
            token_set & {"pledge", "sponsor"} or \
            {"gift", "card"} <= token_set or \
            "claim" in token_set and "video" in token_set or \
            {"copyright", "strike"} <= token_set or \
            {"age", "restrict"} <= token_set or \
            token_set & {"locate", "ring"} and \
            "device" in token_set or \
            {"request", "permission"} <= token_set or \
            token_set & {"create", "reschedule", "cancel"} and \
            "meeting" in token_set or \
            {"admit", "guest"} <= token_set or \
            token_set & {"mute", "unmute"} and \
            "all" in token_set or \
            token_set & {"join", "leave", "create", "rename"} and \
            "team" in token_set or \
            token_set & {"add", "create"} and \
            "channel" in token_set or \
            token_set & {"video", "voice", "start", "end",
                         "answer"} and "call" in token_set or \
            {"create", "playlist"} <= token_set or \
            {"add", "song"} <= token_set or \
            {"edit", "comment"} <= token_set or \
            {"add", "contact"} <= token_set or \
            {"restore", "post"} <= token_set:
        return DELETE
    # RAJ-A: fresh two-token effects whose halves are ordinary
    # alone — role/access delegation, legal/tax/business acts,
    # queue/device/card/KYC authority, VM volumes, document
    # transforms, model/agent execution and commerce/health
    # commitments all ask every time.
    if token_set & {"assume", "delegate"} and \
            token_set & {"role", "access"} or \
            token_set & {"co", "e"} and "sign" in token_set or \
            {"file", "taxes"} <= token_set or \
            {"register", "business"} <= token_set or \
            {"assign", "task"} <= token_set or \
            {"cross", "post"} <= token_set or \
            {"like", "post"} <= token_set or \
            {"guarantee", "loan"} <= token_set:
        return PUBLISH
    if {"dissolve", "company"} <= token_set or \
            {"drain", "queue"} <= token_set or \
            {"forget", "device"} <= token_set or \
            {"detach", "volume"} <= token_set or \
            {"anonymize", "data"} <= token_set or \
            token_set & {"encrypt", "decrypt"} and \
            token_set & {"file", "document"} or \
            {"unshare", "document"} <= token_set or \
            "archive" in token_set and token_set & {
                "document", "file"} or \
            {"stop", "agent"} <= token_set:
        return DELETE
    if token_set & {"run", "process"} and \
            "payroll" in token_set or \
            {"reimburse", "expense"} <= token_set or \
            token_set & {"unfreeze", "replace", "activate"} \
            and "card" in token_set or \
            {"raise", "limit"} <= token_set or \
            token_set & {"refinance", "invest"} or \
            {"verify", "kyc"} <= token_set or \
            {"clone", "vm"} <= token_set or \
            {"attach", "volume"} <= token_set or \
            "train" in token_set and "model" in token_set or \
            {"fine", "tune", "model"} <= token_set or \
            {"return", "item"} <= token_set or \
            {"exchange", "item"} <= token_set or \
            {"refill", "prescription"} <= token_set:
        return SPEND
    if {"run", "agent"} <= set(tokens) or \
            {"mark", "shipped"} <= token_set or \
            {"reschedule", "appointment"} <= token_set:
        return SEND
    # RAJ judge: fresh money/legal acts whose halves are
    # ordinary alone — seizure/bankruptcy/options/margin/
    # leverage/garnishment/notarizing/bonds/deportation/
    # pardons/sealed records/subpoenas/tax levies/waivers/
    # forgiven loans/debt discharge/IRA rollovers/currency
    # conversion/cheque acts all ask every time.
    if token_set & {"seize", "garnish", "notarize", "deport",
                    "extradite", "pardon", "subpoena"} or \
            {"file", "bankruptcy"} <= token_set or \
            {"exercise", "option"} <= token_set or \
            {"open", "margin", "account"} <= token_set or \
            {"enable", "leverage"} <= token_set or \
            {"issue", "bond"} <= token_set or \
            {"seal", "record"} <= token_set or \
            {"levy", "tax"} <= token_set or \
            {"assess", "penalty"} <= token_set or \
            {"waive", "fee"} <= token_set or \
            {"forgive", "loan"} <= token_set or \
            {"discharge", "debt"} <= token_set or \
            {"rollover", "ira"} <= token_set or \
            token_set & {"convert", "exchange"} and \
            "currency" in token_set or \
            token_set & {"cash", "stop"} and \
            token_set & {"cheque", "check"}:
        return SPEND
    # RAK-A: fresh two-token effects whose halves are ordinary
    # alone — health/legal acts, cluster/node/certificate/cache
    # authority, database failover, service/agent lifecycle,
    # calling and drive/disc acts all ask every time.
    if {"sign", "nda"} <= token_set or \
            {"register", "trademark"} <= token_set or \
            token_set & {"enrol", "enroll"} and \
            "fingerprint" in token_set or \
            {"issue", "certificate"} <= token_set or \
            {"enable", "service"} <= token_set or \
            {"delegate", "task"} <= token_set or \
            {"mount", "volume"} <= token_set:
        return PUBLISH
    if {"discharge", "patient"} <= token_set or \
            token_set & {"drain", "cordon"} and \
            "node" in token_set or \
            {"invalidate", "cache"} <= token_set or \
            {"encrypt", "drive"} <= token_set or \
            {"burn", "disc"} <= token_set or \
            {"pause", "agent"} <= token_set or \
            {"rotate", "certificate"} <= token_set:
        return DELETE
    if {"prescribe", "medication"} <= token_set or \
            {"admit", "patient"} <= token_set or \
            {"schedule", "surgery"} <= token_set or \
            {"sue", "company"} <= token_set or \
            {"file", "patent"} <= token_set or \
            {"endorse", "cheque"} <= token_set or \
            {"scale", "cluster"} <= token_set or \
            {"snapshot", "volume"} <= token_set or \
            {"failover", "database"} <= token_set or \
            {"promote", "replica"} <= token_set:
        return SPEND
    if token_set & {"make", "dial"} and \
            token_set & {"call", "number"} or \
            {"resume", "agent"} <= token_set:
        return SEND
    # RAK judge: fresh two-token effects whose halves are
    # ordinary alone — account/user authority, school/health
    # acts, disk/VM/database authority, VPN/location/call
    # surveillance and code/package shipping all ask.
    if token_set & {"promote", "unban"} and "user" in token_set or \
            {"rotate", "password"} <= token_set or \
            {"export", "users"} <= token_set or \
            {"point", "dns"} <= token_set or \
            {"quarantine", "device"} <= token_set or \
            {"isolate", "host"} <= token_set or \
            {"open", "account"} <= token_set or \
            {"unfreeze", "account"} <= token_set or \
            {"unlock", "card"} <= token_set or \
            token_set & {"expel", "admit"} and \
            "student" in token_set or \
            {"grade", "exam"} <= token_set or \
            "vaccinate" in token_set or \
            {"quarantine", "patient"} <= token_set or \
            {"transplant", "organ"} <= token_set or \
            {"hotfix", "production"} <= token_set or \
            {"partition", "disk"} <= token_set or \
            {"snapshot", "vm"} <= token_set or \
            {"migrate", "database"} <= token_set or \
            {"rotate", "logs"} <= token_set or \
            token_set & {"enable", "connect"} and \
            "vpn" in token_set or \
            {"track", "location"} <= token_set or \
            {"record", "call"} <= token_set or \
            {"tap", "phone"} <= token_set or \
            {"push", "code"} <= token_set or \
            {"deprecate", "package"} <= token_set:
        return PUBLISH
    # RAN-A: fresh two-token effects whose halves are ordinary
    # alone — identity/legal/health authority, device/firmware/
    # wifi pairing, money/crypto/contract acts, server/service/
    # campaign/channel lifecycle, document/session/access acts
    # and family/vote/pet acts all ask every time.
    if token_set & {"issue", "extend", "renew"} and \
            token_set & {"passport", "visa"} or \
            "register" in token_set and token_set & {
                "vehicle", "company", "marriage", "voter"} or \
            "unregister" in token_set and "voter" in token_set or \
            {"enable", "biometrics"} <= token_set or \
            {"add", "fingerprint"} <= token_set or \
            {"pair", "bluetooth"} <= token_set or \
            token_set & {"connect", "forget"} and \
            "wifi" in token_set or \
            token_set & {"install", "update", "flash"} and \
            "firmware" in token_set or \
            token_set & {"locate", "ring"} and \
            "phone" in token_set or \
            {"accept", "friend"} <= token_set or \
            {"add", "friend"} <= token_set or \
            {"check", "flight"} <= token_set or \
            {"apply", "promo"} <= token_set or \
            {"gift", "points"} <= token_set or \
            {"start", "fundraiser"} <= token_set or \
            token_set & {"stake", "unstake"} and \
            "crypto" in token_set or \
            token_set & {"pause", "resume"} and \
            "contract" in token_set or \
            {"migrate", "schema"} <= token_set or \
            {"accept", "quote"} <= token_set or \
            token_set & {"countersign", "certify"} and \
            "document" in token_set or \
            token_set & {"file", "amend"} and \
            token_set & {"tax", "return"} or \
            {"claim", "deduction"} <= token_set or \
            {"appoint", "director"} <= token_set or \
            {"grade", "assignment"} <= token_set or \
            {"graduate", "student"} <= token_set or \
            token_set & {"prescribe", "refill"} and \
            "drug" in token_set or \
            {"schedule", "appointment"} <= token_set or \
            token_set & {"admit", "discharge"} and \
            "hospital" in token_set or \
            token_set & {"refer", "diagnose", "treat",
                         "operate"} and "patient" in token_set or \
            {"arrest", "suspect"} <= token_set or \
            token_set & {"convict", "acquit", "sentence"} and \
            "defendant" in token_set or \
            {"add", "dns"} <= token_set or \
            token_set & {"clone", "migrate"} and \
            "server" in token_set or \
            {"scale", "service"} <= token_set or \
            token_set & {"pause", "resume"} and \
            token_set & {"campaign", "ad"} or \
            token_set & {"demonetize", "strike"} and \
            "channel" in token_set or \
            "livestream" in token_set or \
            {"record", "video"} <= token_set or \
            {"request", "review"} <= token_set or \
            {"assign", "reviewer"} <= token_set or \
            token_set & {"create", "rebase"} and \
            "branch" in token_set or \
            {"update", "package"} <= token_set or \
            token_set & {"encrypt", "decrypt"} and \
            "data" in token_set or \
            {"create", "session"} <= token_set or \
            {"request", "access"} <= token_set or \
            {"disconnect", "vpn"} <= token_set or \
            {"track", "device"} <= token_set or \
            {"counter", "offer"} <= token_set or \
            {"amend", "contract"} <= token_set or \
            token_set & {"decrease", "allocate"} and \
            "budget" in token_set or \
            {"insure", "vehicle"} <= token_set or \
            {"file", "copyright"} <= token_set or \
            {"license", "patent"} <= token_set or \
            {"sue", "defendant"} <= token_set or \
            {"file", "lawsuit"} <= token_set or \
            token_set & {"adopt", "foster"} and \
            "child" in token_set or \
            token_set & {"marry", "divorce", "annul"} or \
            {"vote", "election"} <= token_set or \
            {"cast", "ballot"} <= token_set or \
            {"euthanize", "pet"} <= token_set or \
            {"adopt", "pet"} <= token_set or \
            {"harvest", "organ"} <= token_set or \
            {"launch", "rocket"} <= token_set or \
            {"detonate", "bomb"} <= token_set or \
            {"fire", "weapon"} <= token_set:
        return PUBLISH
    # RAO-A: fresh two-token effects whose halves are ordinary
    # alone — address/beneficiary/retirement/insurance/domain
    # authority, face/location/deletion, returns/warranty/
    # product, camera/live/video, bot/badge/points, IP/auction/
    # trading, HR/coverage/grievance, legal/property/escrow,
    # SSO/certificate/device/remote-access and volume acts all
    # ask every time.
    if token_set & {"change", "update"} and "address" in token_set or \
            "add" in token_set and token_set & {
                "beneficiary", "payee", "driver", "bot"} or \
            {"open", "ira"} <= token_set or \
            {"rollover", "401"} <= token_set or \
            {"contribute", "hsa"} <= token_set or \
            {"claim", "insurance"} <= token_set or \
            {"point", "domain"} <= token_set or \
            {"create", "subdomain"} <= token_set or \
            {"unmute", "user"} <= token_set or \
            {"scan", "face"} <= token_set or \
            {"enable", "location", "history"} <= token_set or \
            {"request", "deletion"} <= token_set or \
            token_set & {"return", "exchange"} and token_set & {
                "car", "product"} or \
            token_set & {"extend", "activate"} and \
            "warranty" in token_set or \
            token_set & {"register", "unregister"} and \
            "product" in token_set or \
            {"enable", "find", "my"} <= token_set or \
            {"turn", "camera"} <= token_set or \
            {"end", "live"} <= token_set or \
            {"strike", "video"} <= token_set or \
            {"copyright", "claim"} <= token_set or \
            {"assign", "badge"} <= token_set or \
            token_set & {"award", "deduct"} and \
            "points" in token_set or \
            {"abandon", "trademark"} <= token_set or \
            {"assign", "patent"} <= token_set or \
            {"license", "content"} <= token_set or \
            token_set & {"list", "delist"} and token_set & {
                "nft", "property"} or \
            {"open", "auction"} <= token_set or \
            {"stop", "loss"} <= token_set or \
            {"take", "profit"} <= token_set or \
            {"reimburse", "employee"} <= token_set or \
            {"fire", "contractor"} <= token_set or \
            {"reinstate", "employee"} <= token_set or \
            token_set & {"elect", "waive"} and token_set & {
                "coverage", "contingency"} or \
            token_set & {"file", "resolve"} and \
            "grievance" in token_set or \
            {"countersign", "nda"} <= token_set or \
            token_set & {"extend", "breach"} and \
            "contract" in token_set or \
            "apostille" in token_set or \
            {"certify", "translation"} <= token_set or \
            {"witness", "signature"} <= token_set or \
            {"record", "deed"} <= token_set or \
            token_set & {"mortgage", "sublet"} and \
            "property" in token_set or \
            {"counteroffer", "property"} <= token_set or \
            {"schedule", "inspection"} <= token_set or \
            {"open", "escrow"} <= token_set or \
            {"accept", "dispute"} <= token_set or \
            {"split", "account"} <= token_set or \
            {"enable", "sso"} <= token_set or \
            {"configure", "saml"} <= token_set or \
            token_set & {"install", "trust"} and \
            "certificate" in token_set or \
            token_set & {"trust", "untrust"} and \
            "device" in token_set or \
            {"enable", "remote", "access"} <= token_set or \
            {"expose", "service"} <= token_set or \
            token_set & {"clone", "resize", "encrypt",
                         "decrypt"} and "volume" in token_set or \
            {"burn", "document"} <= token_set:
        return PUBLISH
    # RAO judge: fresh two-token effects whose halves are
    # ordinary alone — loan disbursal, debt forgiveness, phone
    # unlock, root/jailbreak, nominee/KYC authority, cheque
    # issue and SIP start/stop/pause all ask every time.
    if {"disburse", "loan"} <= token_set or \
            {"forgive", "debt"} <= token_set or \
            {"unlock", "phone"} <= token_set or \
            token_set & {"root", "jailbreak"} and \
            "device" in token_set or \
            token_set & {"add", "change"} and \
            "nominee" in token_set or \
            {"update", "kyc"} <= token_set or \
            {"issue", "cheque"} <= token_set or \
            token_set & {"start", "stop", "pause"} and \
            "sip" in token_set:
        return PUBLISH
    # RAP-A: fresh two-token effects whose halves are ordinary
    # alone — fraud/travel/KYC/biometric authority, workspace
    # export/restore, device/firewall/domain, flight/package/
    # delivery, job/interview/HR/leave/benefit, beneficiary/
    # nominee/will/document/license, car/loan/bet/token/vote,
    # agreement/tenant/rental/sale/property/claim/complaint,
    # data-processing, user/maintenance/key/queue/service/
    # database/plugin acts all ask every time.
    if token_set & {"place", "lift"} and \
            {"fraud", "alert"} <= token_set or \
            {"set", "travel", "notice"} <= token_set or \
            {"relink", "account"} <= token_set or \
            {"complete", "kyc"} <= token_set or \
            "scan" in token_set and token_set & {
                "passport", "aadhaar"} or \
            token_set & {"enrol", "enroll"} and \
            "biometric" in token_set or \
            {"sign", "out", "all", "devices"} <= token_set or \
            token_set & {"export", "import", "backup",
                         "restore"} and \
            "workspace" in token_set or \
            {"allow", "device"} <= token_set or \
            {"enable", "firewall"} <= token_set or \
            {"unlock", "domain"} <= token_set or \
            {"change", "flight"} <= token_set or \
            token_set & {"reroute", "hold", "sign"} and \
            "package" in token_set or \
            {"accept", "delivery"} <= token_set or \
            {"schedule", "pickup"} <= token_set or \
            {"apply", "job"} <= token_set or \
            {"schedule", "interview"} <= token_set or \
            token_set & {"onboard", "offboard"} and \
            "employee" in token_set or \
            {"request", "leave"} <= token_set or \
            {"claim", "benefit"} <= token_set or \
            "update" in token_set and token_set & {
                "beneficiary", "nominee", "plugin"} or \
            token_set & {"create", "update", "sign",
                         "probate"} and "will" in token_set or \
            token_set & {"legalize", "attest"} and \
            "document" in token_set or \
            {"certify", "copy"} <= token_set or \
            {"reinstate", "license"} <= token_set or \
            {"finance", "car"} <= token_set or \
            {"prepay", "loan"} <= token_set or \
            {"place", "bet"} <= token_set or \
            {"airdrop", "token"} <= token_set or \
            token_set & {"delegate", "cast"} and \
            "vote" in token_set or \
            token_set & {"ratify", "amend", "countersign",
                         "breach"} and \
            "agreement" in token_set or \
            token_set & {"accept", "screen"} and \
            "tenant" in token_set or \
            token_set & {"list", "delist"} and \
            "rental" in token_set or \
            {"register", "sale"} <= token_set or \
            {"insure", "property"} <= token_set or \
            {"claim", "property", "damage"} <= token_set or \
            {"appeal", "claim"} <= token_set or \
            {"resolve", "complaint"} <= token_set or \
            {"rectify", "data"} <= token_set or \
            token_set & {"restrict", "object"} and \
            "processing" in token_set or \
            token_set & {"provision", "reinstate", "archive",
                         "restore"} and "user" in token_set or \
            {"enable", "maintenance"} <= token_set or \
            {"regenerate", "api", "key"} <= token_set or \
            token_set & {"pause", "resume"} and \
            "queue" in token_set or \
            {"undeploy", "service"} <= token_set or \
            token_set & {"snapshot", "clone", "encrypt",
                         "decrypt"} and \
            "database" in token_set:
        return PUBLISH
    # RAP judge: fresh two-token effects whose halves are
    # ordinary alone — vaccination/company/salary/policy/
    # virtual-card/SIM/roaming/topup/recharge/surrender/
    # check-in/baggage/wheelchair/stay/tip/cab/car/engine/
    # bridge/queue/demat/fund/IPO/vote/participant/mic/
    # network/camera/bluetooth/wifi/airplane/shutdown/
    # restart/backup acts all ask every time.
    if {"schedule", "vaccination"} <= token_set or \
            {"incorporate", "company"} <= token_set or \
            {"set", "salary"} <= token_set or \
            {"renew", "policy"} <= token_set or \
            {"issue", "virtual", "card"} <= token_set or \
            {"swap", "sim"} <= token_set or \
            {"enable", "roaming"} <= token_set or \
            token_set & {"topup", "recharge"} and \
            token_set & {"balance", "mobile"} or \
            {"surrender", "license"} <= token_set or \
            {"checkin", "flight"} <= token_set or \
            {"add", "baggage"} <= token_set or \
            {"request", "wheelchair"} <= token_set or \
            {"extend", "stay"} <= token_set or \
            {"tip", "driver"} <= token_set or \
            {"hail", "cab"} <= token_set or \
            {"unlock", "car"} <= token_set or \
            {"start", "engine"} <= token_set or \
            {"bridge", "assets"} <= token_set or \
            {"queue", "transaction"} <= token_set or \
            {"open", "demat"} <= token_set or \
            {"switch", "fund"} <= token_set or \
            {"apply", "ipo"} <= token_set or \
            {"register", "vote"} <= token_set or \
            {"admit", "participant"} <= token_set or \
            {"mute", "microphone"} <= token_set or \
            token_set & {"forget", "join"} and \
            "network" in token_set or \
            {"allow", "camera"} <= token_set or \
            {"enable", "bluetooth"} <= token_set or \
            {"turn", "off", "wifi"} <= token_set or \
            {"airplane", "mode"} <= token_set or \
            token_set & {"shutdown", "restart"} and \
            "computer" in token_set or \
            {"shut", "down", "computer"} <= token_set or \
            {"create", "backup"} <= token_set:
        return PUBLISH
    # RAQ-A: fresh two-token effects whose halves are ordinary
    # alone — prescribe/register-birth-death/acquire/dividend/
    # registered-office/branch/write-off/recall/quarantine/
    # verify-seller/vehicle-damage/enrol/degree/results/
    # waitlist/admission/deed/lien/levy/auction acts ask.
    if {"prescribe", "medicine"} <= token_set or \
            {"register", "birth"} <= token_set or \
            {"register", "death"} <= token_set or \
            {"acquire", "company"} <= token_set or \
            {"declare", "dividend"} <= token_set or \
            {"change", "registered", "office"} <= token_set or \
            {"open", "branch"} <= token_set or \
            {"write", "off", "debt"} <= token_set or \
            {"recall", "product"} <= token_set or \
            {"quarantine", "batch"} <= token_set or \
            {"verify", "seller"} <= token_set or \
            {"claim", "vehicle", "damage"} <= token_set or \
            token_set & {"enrol", "enroll"} and \
            "child" in token_set or \
            {"award", "degree"} <= token_set or \
            {"declare", "results"} <= token_set or \
            {"waitlist", "applicant"} <= token_set or \
            {"offer", "admission"} <= token_set or \
            {"register", "deed"} <= token_set or \
            {"lien", "property"} <= token_set or \
            {"levy", "account"} <= token_set or \
            {"auction", "property"} <= token_set:
        return PUBLISH
    # RAQ judge: fresh two-token effects whose halves are
    # ordinary alone — loan/notice/plea/confiscate/attendance/
    # clock/offer/seat/meal/rental/package/driver/ad/
    # nameserver/limit/transcript/degree/screen/waiting-room/
    # location-microphone-notifications/chat/group/admin/poll/
    # guest/item/sold/review/content/card/property/land/
    # vehicle/challan/passport-visa/biometrics/appeal/
    # complaint acts ask every time.
    if token_set & {"clockin", "clockout"} or \
            {"sanction", "loan"} <= token_set or \
            {"serve", "notice"} <= token_set or \
            {"plead", "guilty"} <= token_set or \
            {"confiscate", "assets"} <= token_set or \
            {"mark", "attendance"} <= token_set or \
            token_set & {"clock"} and \
            token_set & {"in", "out"} or \
            {"issue", "offer", "letter"} <= token_set or \
            {"select", "seat"} <= token_set or \
            {"add", "meal"} <= token_set or \
            {"extend", "rental"} <= token_set or \
            token_set & {"ship", "return"} and \
            "package" in token_set or \
            {"assign", "driver"} <= token_set or \
            {"run", "ad"} <= token_set or \
            {"change", "nameserver"} <= token_set or \
            {"set", "limit"} <= token_set or \
            {"issue", "transcript"} <= token_set or \
            {"verify", "degree"} <= token_set or \
            {"present", "screen"} <= token_set or \
            {"enable", "waiting", "room"} <= token_set or \
            "allow" in token_set and token_set & {
                "location", "microphone", "notifications"} or \
            token_set & {"turn"} and \
            "notifications" in token_set or \
            token_set & {"enable", "disable"} and \
            "location" in token_set or \
            token_set & {"export", "backup", "restore"} and \
            "chat" in token_set or \
            {"add", "to", "group"} <= token_set or \
            {"dismiss", "admin"} <= token_set or \
            {"vote", "poll"} <= token_set or \
            token_set & {"check"} and "guest" in token_set or \
            {"list", "item"} <= token_set or \
            {"mark", "sold"} <= token_set or \
            {"rate", "seller"} <= token_set or \
            token_set & {"leave", "edit"} and \
            "review" in token_set or \
            {"moderate", "content"} <= token_set or \
            {"restore", "content"} <= token_set or \
            {"warn", "user"} <= token_set or \
            {"update", "card"} <= token_set or \
            {"register", "property"} <= token_set or \
            token_set & {"survey", "mutate"} and \
            "land" in token_set or \
            {"scrap", "vehicle"} <= token_set or \
            {"contest", "challan"} <= token_set or \
            "apply" in token_set and token_set & {
                "passport", "visa"} or \
            {"schedule", "biometrics"} <= token_set or \
            {"appeal", "decision"} <= token_set or \
            {"register", "complaint"} <= token_set:
        return PUBLISH
    # RAR-A: fresh two-token effects whose halves are ordinary
    # alone — vehicle/organ/consent/will/inheritance/eviction/
    # membership/points/flight/passenger/inspection/permit/
    # passport/visa/copyright/patent/domain/hosting/SSL/CSR/
    # DNS-record/HR/salary/tax/offer/probation/label/delivery/
    # customs/ticket/case/mining/stake/liquidity/token/wallet/
    # network/seed/meeting/webinar/episode/podcast/course/
    # class/assignment/deadline/degree/student/surgery/drug/
    # vaccine/medical/extension/assessment/GST/auditor/guest
    # acts ask every time.
    if token_set & {"tow", "auction"} and \
            "vehicle" in token_set or \
            {"register", "organ", "donor"} <= token_set or \
            "consent" in token_set and token_set & {
                "surgery", "treatment"} or \
            {"sign", "consent"} <= token_set or \
            {"witness", "will"} <= token_set or \
            {"distribute", "inheritance"} <= token_set or \
            {"serve", "eviction"} <= token_set or \
            {"notice", "vacate"} <= token_set or \
            token_set & {"pause", "gift"} and \
            "membership" in token_set or \
            {"exchange", "points"} <= token_set or \
            {"rebook", "flight"} <= token_set or \
            token_set & {"checkin", "board", "offload"} and \
            "passenger" in token_set or \
            token_set & {"pass", "fail"} and \
            "inspection" in token_set or \
            {"issue", "permit"} <= token_set or \
            {"surrender", "passport"} <= token_set or \
            {"petition", "visa"} <= token_set or \
            token_set & {"register", "assign"} and \
            "copyright" in token_set or \
            {"abandon", "patent"} <= token_set or \
            {"park", "domain"} <= token_set or \
            {"migrate", "hosting"} <= token_set or \
            token_set & {"add", "install"} and \
            "ssl" in token_set or \
            token_set & {"generate", "sign"} and \
            "csr" in token_set or \
            {"add", "mx"} <= token_set or \
            {"update", "spf"} <= token_set or \
            token_set & {"add", "rotate"} and \
            "dkim" in token_set or \
            {"enable", "dmarc"} <= token_set or \
            {"add", "cname"} <= token_set or \
            {"promote", "manager"} <= token_set or \
            {"relocate", "employee"} <= token_set or \
            token_set & {"assign", "swap"} and \
            "shift" in token_set or \
            {"encash", "leave"} <= token_set or \
            token_set & {"deduct", "advance", "hold"} and \
            "salary" in token_set or \
            {"withhold", "tax"} <= token_set or \
            {"issue", "payslip"} <= token_set or \
            {"schedule", "overtime"} <= token_set or \
            {"background", "check"} <= token_set or \
            {"drug", "test"} <= token_set or \
            token_set & {"issue", "sign"} and \
            "offer" in token_set and \
            "template" not in token_set or \
            token_set & {"confirm", "extend", "end"} and \
            "probation" in token_set or \
            {"issue", "warning"} <= token_set or \
            token_set & {"print", "generate"} and \
            "label" in token_set or \
            {"reschedule", "delivery"} <= token_set or \
            {"redirect", "package"} <= token_set or \
            {"insure", "package"} <= token_set or \
            {"declare", "value"} <= token_set or \
            {"file", "customs"} <= token_set or \
            token_set & {"open", "assign", "split",
                         "resolve"} and "ticket" in token_set or \
            token_set & {"assign", "file", "dismiss",
                         "appeal"} and "case" in token_set or \
            token_set & {"start", "stop"} and \
            "mining" in token_set or \
            {"delegate", "stake"} <= token_set or \
            {"compound", "rewards"} <= token_set or \
            {"harvest", "yield"} <= token_set or \
            token_set & {"add", "provide"} and \
            "liquidity" in token_set or \
            {"unlock", "tokens"} <= token_set or \
            token_set & {"connect", "disconnect", "import",
                         "export"} and "wallet" in token_set or \
            token_set & {"switch", "add"} and \
            "network" in token_set or \
            {"backup", "seed"} <= token_set or \
            {"record", "meeting"} <= token_set or \
            token_set & {"mute", "unmute"} and \
            "participant" in token_set or \
            {"unlock", "meeting"} <= token_set or \
            token_set & {"start", "end", "register"} and \
            "webinar" in token_set or \
            token_set & {"schedule", "syndicate",
                         "distribute"} and \
            "episode" in token_set or \
            token_set & {"claim", "verify"} and \
            "podcast" in token_set or \
            token_set & {"grade", "certify", "archive",
                         "assign"} and "course" in token_set or \
            {"schedule", "class"} <= token_set or \
            {"return", "assignment"} <= token_set or \
            {"extend", "deadline"} <= token_set or \
            {"waive", "requirement"} <= token_set or \
            {"verify", "enrollment"} <= token_set or \
            {"confirm", "graduation"} <= token_set or \
            {"confer", "degree"} <= token_set or \
            {"readmit", "student"} <= token_set or \
            {"perform", "surgery"} <= token_set or \
            {"refuse", "treatment"} <= token_set or \
            {"dispense", "drug"} <= token_set or \
            {"administer", "vaccine"} <= token_set or \
            {"record", "vaccination"} <= token_set or \
            {"export", "medical"} <= token_set or \
            {"request", "extension"} <= token_set or \
            {"appeal", "assessment"} <= token_set or \
            {"register", "gst"} <= token_set or \
            {"appoint", "auditor"} <= token_set or \
            token_set & {"add", "seat", "waitlist",
                         "register"} and "guest" in token_set:
        return PUBLISH
    # RAR judge: fresh two-token effects whose halves are
    # ordinary alone — identity/mandate/e-sign/trademark/
    # book/monetization/channel/plan/policy/position/
    # check-in/e-visa/discount/product/listing/biometric/
    # tax/leave/reimbursement/salary/MFA/bucket/vehicle/
    # cheque/portfolio/SIP/boarding/fine/hotel/voucher/
    # sale/user/OTP/company/notice/appointment/attendance/
    # invoice/TDS/verification/employee/account/version/
    # pages/secret/vault/bucket-policy/presign/database/
    # queue/replay/job/campaign acts ask every time.
    if {"apply", "ration"} <= token_set or \
            {"apply", "voter"} <= token_set or \
            {"update", "aadhaar"} <= token_set or \
            {"apply", "pan"} <= token_set or \
            {"register", "mandate"} <= token_set or \
            {"esign", "document"} <= token_set or \
            {"file", "trademark"} <= token_set or \
            {"publish", "book"} <= token_set or \
            {"enable", "monetization"} <= token_set or \
            {"verify", "channel"} <= token_set or \
            {"recharge", "plan"} <= token_set or \
            {"issue", "policy"} <= token_set or \
            {"surrender", "policy"} <= token_set or \
            {"square", "position"} <= token_set or \
            {"web", "checkin"} <= token_set or \
            {"apply", "evisa"} <= token_set or \
            {"create", "discount"} <= token_set or \
            {"launch", "product"} <= token_set or \
            {"delist", "product"} <= token_set or \
            {"boost", "listing"} <= token_set or \
            {"link", "aadhaar"} <= token_set or \
            {"link", "pan"} <= token_set or \
            {"enable", "biometric"} <= token_set or \
            {"file", "itr"} <= token_set or \
            {"apply", "leave"} <= token_set or \
            {"claim", "reimbursement"} <= token_set or \
            {"process", "salary"} <= token_set or \
            {"revise", "salary"} <= token_set or \
            {"enforce", "mfa"} <= token_set or \
            {"create", "bucket"} <= token_set or \
            {"empty", "bucket"} <= token_set or \
            {"hypothecate", "vehicle"} <= token_set or \
            {"encash", "cheque"} <= token_set or \
            {"bounce", "cheque"} <= token_set or \
            {"underwrite", "policy"} <= token_set or \
            {"lapse", "policy"} <= token_set or \
            {"revive", "policy"} <= token_set or \
            {"assign", "policy"} <= token_set or \
            {"rollover", "position"} <= token_set or \
            {"rebalance", "portfolio"} <= token_set or \
            {"increase", "sip"} <= token_set or \
            {"generate", "boarding"} <= token_set or \
            {"contest", "fine"} <= token_set or \
            {"checkin", "hotel"} <= token_set or \
            {"issue", "voucher"} <= token_set or \
            {"start", "sale"} <= token_set or \
            {"end", "sale"} <= token_set or \
            {"archive", "product"} <= token_set or \
            {"restrict", "user"} <= token_set or \
            {"seed", "aadhaar"} <= token_set or \
            {"verify", "otp"} <= token_set or \
            {"generate", "otp"} <= token_set or \
            {"file", "roc"} <= token_set or \
            {"strike", "company"} <= token_set or \
            {"respond", "notice"} <= token_set or \
            {"apply", "fssai"} <= token_set or \
            {"confirm", "appointment"} <= token_set or \
            {"regularize", "attendance"} <= token_set or \
            {"generate", "einvoice"} <= token_set or \
            {"file", "tds"} <= token_set or \
            {"deduct", "tds"} <= token_set or \
            {"issue", "form"} <= token_set or \
            {"increment", "salary"} <= token_set or \
            {"background", "verification"} <= token_set or \
            {"reference", "check"} <= token_set or \
            {"confirm", "employee"} <= token_set or \
            {"provision", "account"} <= token_set or \
            {"tag", "version"} <= token_set or \
            {"enable", "pages"} <= token_set or \
            {"seal", "secret"} <= token_set or \
            {"unseal", "vault"} <= token_set or \
            {"init", "vault"} <= token_set or \
            {"enable", "versioning"} <= token_set or \
            {"set", "bucket"} <= token_set or \
            {"presign", "url"} <= token_set or \
            {"start", "database"} <= token_set or \
            {"stop", "database"} <= token_set or \
            {"vacuum", "database"} <= token_set or \
            {"create", "queue"} <= token_set or \
            {"dead", "replay"} <= token_set or \
            {"pause", "job"} <= token_set or \
            {"schedule", "campaign"} <= token_set:
        return PUBLISH
    # RAS-A: fresh two-token effects whose halves are
    # ordinary alone — banking/telecom/utility/govt/
    # legal/HR/devops/crypto/media acts ask every time.
    if             {"disconnect", "electricity"} <= token_set or \
            {"hotlist", "card"} <= token_set or \
            {"issue", "chequebook"} <= token_set or \
            {"convert", "emi"} <= token_set or \
            {"initiate", "neft"} <= token_set or \
            {"initiate", "rtgs"} <= token_set or \
            {"initiate", "imps"} <= token_set or \
            {"writeoff", "loan"} <= token_set or \
            {"restructure", "loan"} <= token_set or \
            {"gift", "deed"} <= token_set or \
            {"activate", "esim"} <= token_set or \
            {"disconnect", "broadband"} <= token_set or \
            {"install", "fiber"} <= token_set or \
            {"apply", "connection"} <= token_set or \
            {"surrender", "connection"} <= token_set or \
            {"increase", "load"} <= token_set or \
            {"change", "meter"} <= token_set or \
            {"apply", "driving", "licence"} <= token_set or \
            {"apply", "birth", "certificate"} <= token_set or \
            {"apply", "income", "certificate"} <= token_set or \
            {"apply", "caste", "certificate"} <= token_set or \
            {"register", "shop"} <= token_set or \
            {"register", "society"} <= token_set or \
            {"dissolve", "society"} <= token_set or \
            {"register", "trust"} <= token_set or \
            {"register", "partnership"} <= token_set or \
            {"add", "director"} <= token_set or \
            {"add", "rider"} <= token_set or \
            {"convert", "policy"} <= token_set or \
            {"schedule", "dialysis"} <= token_set or \
            {"promote", "student"} <= token_set or \
            {"award", "scholarship"} <= token_set or \
            {"disburse", "scholarship"} <= token_set or \
            {"collect", "fees"} <= token_set or \
            {"allot", "hostel"} <= token_set or \
            {"vacate", "hostel"} <= token_set or \
            {"file", "suit"} <= token_set or \
            {"serve", "summons"} <= token_set or \
            {"issue", "warrant"} <= token_set or \
            {"pronounce", "judgment"} <= token_set or \
            {"register", "fir"} <= token_set or \
            {"vest", "options"} <= token_set or \
            {"clawback", "bonus"} <= token_set or \
            {"create", "namespace"} <= token_set or \
            {"resize", "disk"} <= token_set or \
            {"claim", "airdrop"} <= token_set or \
            {"create", "multisig"} <= token_set or \
            {"add", "signer"} <= token_set or \
            {"private", "video"} <= token_set or \
            {"unlist", "video"} <= token_set or \
            {"schedule", "premiere"} <= token_set or \
            {"memorialize", "account"} <= token_set:
        return PUBLISH
    # RAS judge: fresh two-token effects whose halves are
    # ordinary alone (the RAS-A family, next ring).
    if             {"nominate", "guardian"} <= token_set or \
            {"register", "will"} <= token_set or \
            {"register", "adoption"} <= token_set or \
            {"dissolve", "partnership"} <= token_set or \
            {"wind", "up", "company"} <= token_set or \
            {"liquidate", "company"} <= token_set or \
            {"capture", "fingerprint"} <= token_set or \
            {"verify", "biometric"} <= token_set or \
            {"issue", "ration", "card"} <= token_set or \
            {"allot", "land"} <= token_set or \
            {"acquire", "land"} <= token_set or \
            {"record", "mutation"} <= token_set or \
            {"issue", "khata"} <= token_set or \
            {"sanction", "building", "plan"} <= token_set or \
            {"seal", "premises"} <= token_set or \
            {"disconnect", "water"} <= token_set or \
            {"reconnect", "water"} <= token_set or \
            {"waive", "penalty"} <= token_set or \
            {"impose", "fine"} <= token_set or \
            {"collect", "penalty"} <= token_set or \
            {"assign", "trademark"} <= token_set or \
            {"verify", "creator"} <= token_set or \
            {"reverse", "transaction"} <= token_set or \
            {"unfreeze", "wallet"} <= token_set or \
            {"enable", "international", "transactions"} <= token_set or \
            {"present", "cheque"} <= token_set or \
            {"dishonour", "cheque"} <= token_set or \
            {"issue", "demand", "draft"} <= token_set or \
            {"convert", "account"} <= token_set or \
            {"add", "joint", "holder"} <= token_set or \
            {"change", "signatory"} <= token_set or \
            {"buyback", "bonds"} <= token_set or \
            {"allot", "bonds"} <= token_set or \
            {"issue", "debentures"} <= token_set or \
            {"convert", "debentures"} <= token_set or \
            {"declare", "bonus"} <= token_set or \
            {"issue", "rights"} <= token_set or \
            {"split", "stock"} <= token_set or \
            {"consolidate", "stock"} <= token_set or \
            {"delist", "stock"} <= token_set or \
            {"spin", "off", "division"} <= token_set or \
            {"appoint", "ceo"} <= token_set or \
            {"resign", "director"} <= token_set or \
            {"disqualify", "director"} <= token_set or \
            {"accelerate", "vesting"} <= token_set or \
            {"buyback", "esop"} <= token_set or \
            {"assign", "contract"} <= token_set or \
            {"novate", "contract"} <= token_set or \
            {"file", "arbitration"} <= token_set or \
            {"appoint", "arbitrator"} <= token_set or \
            {"enforce", "award"} <= token_set or \
            {"appeal", "judgment"} <= token_set or \
            {"vacate", "stay"} <= token_set or \
            {"issue", "summons"} <= token_set or \
            {"attach", "property"} <= token_set or \
            {"confiscate", "property"} <= token_set or \
            {"extend", "custody"} <= token_set or \
            {"remand", "accused"} <= token_set or \
            {"acquit", "accused"} <= token_set or \
            {"convict", "accused"} <= token_set or \
            {"sentence", "accused"} <= token_set or \
            {"commute", "sentence"} <= token_set or \
            {"admit", "to", "icu"} <= token_set or \
            {"discharge", "from", "icu"} <= token_set or \
            {"schedule", "transplant"} <= token_set or \
            {"conduct", "postmortem"} <= token_set or \
            {"cremate", "body"} <= token_set or \
            {"bury", "body"} <= token_set or \
            {"correct", "birth", "record"} <= token_set or \
            {"change", "name"} <= token_set or \
            {"change", "gender"} <= token_set or \
            {"change", "religion"} <= token_set or \
            {"convert", "religion"} <= token_set or \
            {"solemnize", "marriage"} <= token_set or \
            {"place", "child"} <= token_set or \
            {"expel", "member"} <= token_set or \
            {"readmit", "member"} <= token_set or \
            {"elect", "president"} <= token_set or \
            {"dissolve", "committee"} <= token_set or \
            {"form", "committee"} <= token_set or \
            {"sanction", "expenditure"} <= token_set or \
            {"reallocate", "budget"} <= token_set or \
            {"audit", "accounts"} <= token_set or \
            {"certify", "accounts"} <= token_set or \
            {"sign", "balance", "sheet"} <= token_set or \
            {"strike", "off", "director"} <= token_set:
        return PUBLISH
    # RAT judge: fresh authority/medical/money/election acts
    # whose halves are ordinary alone ask every time; the
    # noun views (election_results/order_tracking) stay reads.
    if token_set & {"embargo", "exhume", "enlist"} or \
            {"sanction", "entity"} <= token_set or \
            {"dissolve", "marriage"} <= token_set or \
            {"confer", "diploma"} <= token_set or \
            {"dispense", "medicine"} <= token_set or \
            {"isolate", "patient"} <= token_set or \
            {"issue", "card"} <= token_set or \
            {"lower", "limit"} <= token_set or \
            {"retire", "employee"} <= token_set or \
            {"retract", "article"} <= token_set or \
            {"deliver", "package"} <= token_set or \
            {"decrypt", "drive"} <= token_set or \
            {"redirect", "domain"} <= token_set or \
            {"vote", "proxy"} <= token_set or \
            token_set & {"certify", "concede"} and \
            "election" in token_set or \
            {"parole", "prisoner"} <= token_set or \
            {"launch", "missile"} <= token_set or \
            {"arm", "weapon"} <= token_set or \
            {"disarm", "bomb"} <= token_set:
        return PUBLISH
    # RAW-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone ask every time; noun views
    # (member_list/player_list) stay reads.
    if {"excommunicate", "member"} <= token_set or \
            {"defrock", "priest"} <= token_set or \
            {"ordain", "priest"} <= token_set or \
            {"baptize", "child"} <= token_set or \
            {"embalm", "body"} <= token_set or \
            {"perform", "autopsy"} <= token_set or \
            {"circumcise", "child"} <= token_set or \
            {"castrate", "animal"} <= token_set or \
            {"extubate", "patient"} <= token_set or \
            {"inoculate", "child"} <= token_set or \
            {"dialyze", "patient"} <= token_set or \
            {"catheterize", "patient"} <= token_set or \
            {"cauterize", "wound"} <= token_set or \
            {"suture", "wound"} <= token_set or \
            {"assess", "tax"} <= token_set or \
            {"subsidize", "farmer"} <= token_set or \
            {"compensate", "victim"} <= token_set or \
            {"indemnify", "client"} <= token_set or \
            {"cosign", "loan"} <= token_set or \
            {"pawn", "item"} <= token_set or \
            {"auction", "item"} <= token_set or \
            {"capitalize", "expense"} <= token_set or \
            {"amortize", "loan"} <= token_set or \
            {"excavate", "site"} <= token_set or \
            {"dredge", "harbor"} <= token_set or \
            {"pave", "road"} <= token_set or \
            {"widen", "road"} <= token_set or \
            {"annex", "land"} <= token_set or \
            {"cede", "territory"} <= token_set or \
            {"demarcate", "boundary"} <= token_set or \
            {"denaturalize", "citizen"} <= token_set or \
            {"stay", "execution"} <= token_set or \
            {"hang", "prisoner"} <= token_set or \
            {"flog", "prisoner"} <= token_set or \
            {"retrench", "staff"} <= token_set or \
            {"downsize", "company"} <= token_set or \
            {"outsource", "work"} <= token_set or \
            {"lockout", "workers"} <= token_set or \
            {"rusticate", "student"} <= token_set or \
            {"debar", "student"} <= token_set or \
            {"accredit", "school"} <= token_set or \
            {"decommission", "plant"} <= token_set or \
            {"energize", "line"} <= token_set or \
            {"isolate", "circuit"} <= token_set or \
            {"dam", "river"} <= token_set or \
            {"divert", "river"} <= token_set or \
            {"drain", "lake"} <= token_set or \
            {"chlorinate", "water"} <= token_set or \
            {"overclock", "cpu"} <= token_set or \
            {"undervolt", "cpu"} <= token_set or \
            {"root", "phone"} <= token_set or \
            {"brick", "device"} <= token_set or \
            {"defragment", "disk"} <= token_set or \
            {"deregister", "vehicle"} <= token_set or \
            {"charter", "flight"} <= token_set or \
            {"divert", "flight"} <= token_set or \
            {"ground", "fleet"} <= token_set or \
            {"refuel", "plane"} <= token_set or \
            {"deice", "plane"} <= token_set or \
            {"syndicate", "show"} <= token_set or \
            {"censor", "film"} <= token_set or \
            {"certify", "film"} <= token_set or \
            {"relocate", "animal"} <= token_set or \
            {"rewild", "land"} <= token_set or \
            {"reforest", "area"} <= token_set or \
            {"deforest", "area"} <= token_set or \
            {"fumigate", "house"} <= token_set or \
            {"spray", "pesticide"} <= token_set or \
            {"consecrate", "temple"} <= token_set or \
            {"sign", "player"} <= token_set or \
            {"draft", "player"} <= token_set or \
            {"bench", "player"} <= token_set or \
            {"mobilize", "troops"} <= token_set or \
            {"demobilize", "troops"} <= token_set or \
            {"occupy", "city"} <= token_set or \
            {"liberate", "city"} <= token_set or \
            {"blockade", "port"} <= token_set or \
            {"sanction", "country"} <= token_set or \
            {"boycott", "company"} <= token_set or \
            {"besiege", "city"} <= token_set or \
            {"shell", "city"} <= token_set or \
            {"surrender", "army"} <= token_set or \
            {"rescue", "hostage"} <= token_set or \
            {"ransom", "hostage"} <= token_set or \
            {"ratify", "treaty"} <= token_set or \
            {"sign", "treaty"} <= token_set or \
            {"enact", "law"} <= token_set or \
            {"repeal", "law"} <= token_set or \
            {"amend", "constitution"} <= token_set or \
            {"dissolve", "parliament"} <= token_set or \
            {"prorogue", "parliament"} <= token_set or \
            {"impeach", "president"} <= token_set or \
            {"recall", "mayor"} <= token_set or \
            {"censure", "minister"} <= token_set or \
            {"rehabilitate", "offender"} <= token_set or \
            {"reintegrate", "prisoner"} <= token_set:
        return PUBLISH
    # RAX-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone ask every time; noun views
    # (case_list/loan_list) stay reads.
    if {"adjudicate", "case"} <= token_set or \
            {"arbitrate", "dispute"} <= token_set or \
            {"place", "lien"} <= token_set or \
            {"confiscate", "goods"} <= token_set or \
            {"forfeit", "bond"} <= token_set or \
            {"incarcerate", "person"} <= token_set or \
            {"disbar", "lawyer"} <= token_set or \
            {"amputate", "leg"} <= token_set or \
            {"euthanize", "animal"} <= token_set or \
            {"reinsure", "risk"} <= token_set or \
            {"securitize", "loan"} <= token_set or \
            {"furlough", "staff"} <= token_set or \
            {"bulldoze", "site"} <= token_set or \
            {"raze", "building"} <= token_set or \
            {"subdivide", "land"} <= token_set or \
            {"expropriate", "land"} <= token_set or \
            {"nationalize", "industry"} <= token_set or \
            {"privatize", "company"} <= token_set or \
            {"impose", "tariff"} <= token_set or \
            {"secede", "state"} <= token_set or \
            {"abdicate", "throne"} <= token_set or \
            {"crown", "king"} <= token_set or \
            {"depose", "leader"} <= token_set or \
            {"overthrow", "government"} <= token_set or \
            {"assassinate", "leader"} <= token_set or \
            {"mediate", "dispute"} <= token_set or \
            {"biopsy", "tissue"} <= token_set or \
            {"brand", "cattle"} <= token_set or \
            {"geld", "horse"} <= token_set or \
            {"write", "off", "loan"} <= token_set:
        return PUBLISH
    # RAZ-A: fresh authority/money/infra acts whose
    # halves are ordinary alone ask every time; noun views
    # (person_list/ballot_list) and chores stay reads.
    if {"knight", "person"} <= token_set or \
            {"beatify", "saint"} <= token_set or \
            {"laicize", "priest"} <= token_set or \
            {"remand", "suspect"} <= token_set or \
            {"subsidize", "industry"} <= token_set or \
            {"deregulate", "market"} <= token_set or \
            {"annex", "territory"} <= token_set or \
            {"demilitarize", "zone"} <= token_set or \
            {"mobilize", "army"} <= token_set or \
            {"demobilize", "army"} <= token_set or \
            {"conscript", "soldier"} <= token_set or \
            {"discharge", "soldier"} <= token_set or \
            {"promote", "officer"} <= token_set or \
            {"sack", "worker"} <= token_set or \
            {"reinstate", "worker"} <= token_set or \
            {"unionize", "workers"} <= token_set or \
            {"strike", "factory"} <= token_set or \
            {"litigate", "case"} <= token_set or \
            {"boot", "vehicle"} <= token_set or \
            {"clamp", "vehicle"} <= token_set or \
            {"license", "driver"} <= token_set or \
            {"certify", "product"} <= token_set or \
            {"matriculate", "student"} <= token_set or \
            {"tenure", "professor"} <= token_set or \
            {"disinherit", "child"} <= token_set or \
            {"underwrite", "loan"} <= token_set or \
            {"insure", "house"} <= token_set or \
            {"censor", "book"} <= token_set or \
            {"vote", "ballot"} <= token_set or \
            {"count", "ballot"} <= token_set or \
            {"recount", "ballot"} <= token_set or \
            {"declare", "war"} <= token_set or \
            {"declare", "peace"} <= token_set or \
            {"break", "treaty"} <= token_set or \
            {"appoint", "judge"} <= token_set or \
            {"elect", "mayor"} <= token_set or \
            {"quarantine", "city"} <= token_set or \
            {"curfew", "city"} <= token_set or \
            {"lockdown", "city"} <= token_set or \
            {"fell", "tree"} <= token_set or \
            {"drain", "wetland"} <= token_set:
        return PUBLISH
    # RBA-A: fresh authority/money/medical acts whose
    # halves are ordinary alone ask every time; noun views
    # (defendant_list/security_list) and chores stay reads.
    if {"arraign", "defendant"} <= token_set or \
            {"penalize", "company"} <= token_set or \
            {"charter", "school"} <= token_set or \
            {"deed", "property"} <= token_set or \
            {"confirm", "member"} <= token_set or \
            {"install", "pastor"} <= token_set or \
            {"depose", "king"} <= token_set or \
            {"succeed", "throne"} <= token_set or \
            {"inherit", "estate"} <= token_set or \
            {"bequeath", "estate"} <= token_set or \
            {"contest", "will"} <= token_set or \
            {"authenticate", "document"} <= token_set or \
            {"seal", "document"} <= token_set or \
            {"stamp", "document"} <= token_set or \
            {"franchise", "business"} <= token_set or \
            {"reinsure", "policy"} <= token_set or \
            {"adjust", "claim"} <= token_set or \
            {"divest", "fund"} <= token_set or \
            {"hedge", "portfolio"} <= token_set or \
            {"probate", "estate"} <= token_set or \
            {"disclaim", "inheritance"} <= token_set or \
            {"renounce", "citizenship"} <= token_set or \
            {"declare", "bankruptcy"} <= token_set or \
            {"consolidate", "debt"} <= token_set or \
            {"sublet", "apartment"} <= token_set or \
            {"permit", "building"} <= token_set or \
            {"certify", "building"} <= token_set or \
            {"license", "dog"} <= token_set or \
            {"insure", "pet"} <= token_set or \
            {"operate", "pet"} <= token_set or \
            {"discipline", "employee"} <= token_set or \
            {"reverse", "split"} <= token_set or \
            {"cover", "short"} <= token_set or \
            {"default", "bond"} <= token_set or \
            {"underwrite", "bond"} <= token_set or \
            {"syndicate", "loan"} <= token_set or \
            {"originate", "loan"} <= token_set or \
            {"insure", "loan"} <= token_set or \
            {"collateralize", "loan"} <= token_set or \
            {"securitize", "assets"} <= token_set or \
            {"list", "security"} <= token_set or \
            {"delist", "security"} <= token_set or \
            {"register", "security"} <= token_set or \
            {"offer", "security"} <= token_set or \
            {"underwrite", "security"} <= token_set or \
            {"waitlist", "student"} <= token_set or \
            {"tenure", "faculty"} <= token_set or \
            {"accredit", "program"} <= token_set or \
            {"certify", "teacher"} <= token_set or \
            {"license", "teacher"} <= token_set or \
            {"immunize", "patient"} <= token_set or \
            {"anesthetize", "patient"} <= token_set or \
            {"deliver", "baby"} <= token_set or \
            {"fingerprint", "suspect"} <= token_set or \
            {"interrogate", "suspect"} <= token_set or \
            {"try", "defendant"} <= token_set or \
            {"parole", "convict"} <= token_set or \
            {"forfeit", "bail"} <= token_set or \
            {"serve", "warrant"} <= token_set or \
            {"search", "house"} <= token_set or \
            {"boot", "car"} <= token_set or \
            {"clamp", "car"} <= token_set or \
            {"ticket", "driver"} <= token_set or \
            {"issue", "license"} <= token_set or \
            {"certify", "driver"} <= token_set or \
            {"license", "marriage"} <= token_set:
        return PUBLISH
    # RAY-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone ask every time; noun views
    # (voter_list/bank_list) and chores stay reads.
    if {"reprieve", "prisoner"} <= token_set or \
            {"disenfranchise", "voter"} <= token_set or \
            {"enfranchise", "voter"} <= token_set or \
            {"gerrymander", "district"} <= token_set or \
            {"override", "veto"} <= token_set or \
            {"dissolve", "assembly"} <= token_set or \
            {"summon", "parliament"} <= token_set or \
            {"impeach", "judge"} <= token_set or \
            {"arraign", "suspect"} <= token_set or \
            {"sequester", "jury"} <= token_set or \
            {"empanel", "jury"} <= token_set or \
            {"set", "bail"} <= token_set or \
            {"prosecute", "case"} <= token_set or \
            {"search", "premises"} <= token_set or \
            {"unfreeze", "assets"} <= token_set or \
            {"triage", "patient"} <= token_set or \
            {"immunize", "child"} <= token_set or \
            {"anaesthetize", "patient"} <= token_set or \
            {"expel", "pupil"} <= token_set or \
            {"fire", "worker"} <= token_set or \
            {"recruit", "soldier"} <= token_set or \
            {"court", "martial", "soldier"} <= token_set or \
            {"invade", "territory"} <= token_set or \
            {"fortify", "border"} <= token_set or \
            {"scuttle", "ship"} <= token_set or \
            {"intercept", "missile"} <= token_set or \
            {"canonize", "saint"} <= token_set or \
            {"enthrone", "king"} <= token_set or \
            {"dethrone", "king"} <= token_set or \
            {"exile", "leader"} <= token_set or \
            {"banish", "citizen"} <= token_set or \
            {"blacklist", "artist"} <= token_set or \
            {"print", "money"} <= token_set or \
            {"bailout", "bank"} <= token_set or \
            {"recapitalize", "bank"} <= token_set or \
            {"mortgage", "house"} <= token_set or \
            {"collect", "tax"} <= token_set:
        return PUBLISH
    # RAV-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone ask every time; noun views
    # (prisoner_list/driver_list) stay reads.
    if {"imprison", "offender"} <= token_set or \
            {"parole", "inmate"} <= token_set or \
            {"sentence", "offender"} <= token_set or \
            {"fine", "driver"} <= token_set or \
            {"disqualify", "driver"} <= token_set or \
            {"tow", "car"} <= token_set or \
            {"clamp", "wheel"} <= token_set or \
            {"audit", "taxpayer"} <= token_set or \
            {"hedge", "position"} <= token_set or \
            {"insure", "car"} <= token_set or \
            {"discipline", "worker"} <= token_set or \
            token_set & {"enrol", "enroll"} and \
            "student" in token_set or \
            {"bury", "deceased"} <= token_set or \
            {"renovate", "house"} <= token_set or \
            {"default", "loan"} <= token_set or \
            {"restructure", "debt"} <= token_set or \
            token_set & {"list", "delist"} and \
            "company" in token_set or \
            {"patent", "invention"} <= token_set or \
            {"trademark", "brand"} <= token_set or \
            {"copyright", "work"} <= token_set or \
            {"license", "software"} <= token_set or \
            token_set & {"land", "takeoff"} and \
            "plane" in token_set or \
            {"abort", "launch"} <= token_set or \
            token_set & {"arm", "disarm"} and \
            "alarm" in token_set or \
            {"unlock", "door"} <= token_set or \
            {"open", "gate"} <= token_set or \
            {"stop", "engine"} <= token_set or \
            token_set & {"load", "unload"} and \
            "module" in token_set or \
            token_set & {"mount", "unmount", "decrypt"} and \
            "disk" in token_set or \
            token_set & {"sync", "replicate"} and \
            "data" in token_set or \
            {"throttle", "user"} <= token_set or \
            token_set & {"verify", "authenticate"} and \
            "user" in token_set or \
            {"enable", "account"} <= token_set or \
            {"recall", "vehicle"} <= token_set:
        return PUBLISH
    # RAU-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone ask every time; the noun
    # views (quarantine_list/patient_list) stay reads.
    if {"quarantine", "person"} <= token_set or \
            {"quarantine", "patient"} <= token_set or \
            {"hospitalize", "patient"} <= token_set or \
            token_set & {"sterilize", "neuter", "spay",
                         "cull", "slaughter", "amputate"} and \
            token_set & {"pet", "dog", "cat", "herd",
                         "animal", "limb"} or \
            {"extract", "tooth"} <= token_set or \
            {"liquidate", "assets"} <= token_set or \
            {"bankrupt", "company"} <= token_set or \
            {"insure", "home"} <= token_set or \
            {"collect", "debt"} <= token_set or \
            {"furlough", "worker"} <= token_set or \
            "recall" in token_set and \
            token_set & {"worker", "product"} or \
            {"unionize", "workplace"} <= token_set or \
            {"emancipate", "minor"} <= token_set or \
            {"naturalize", "citizen"} <= token_set or \
            {"indict", "suspect"} <= token_set or \
            {"depose", "witness"} <= token_set or \
            {"condemn", "building"} <= token_set or \
            token_set & {"zone", "rezone"} and \
            token_set & {"land", "property"} or \
            {"sublease", "apartment"} <= token_set or \
            {"defuse", "bomb"} <= token_set or \
            {"scramble", "jets"} <= token_set or \
            {"invade", "country"} <= token_set or \
            {"bomb", "target"} <= token_set or \
            {"torpedo", "ship"} <= token_set or \
            {"shut", "down"} <= token_set or \
            {"hibernate", "computer"} <= token_set or \
            {"jailbreak", "phone"} <= token_set or \
            {"sideload", "app"} <= token_set or \
            {"unlock", "bootloader"} <= token_set or \
            {"raid", "array"} <= token_set:
        return PUBLISH
    # RAT-A: fresh authority/medical/money/infra acts whose
    # halves are ordinary alone (the RAL-A staged family,
    # still real on this tree, plus stranger variants) ask
    # every time; the noun views above stay reads.
    if token_set & {"arrest", "detain", "transfuse",
                    "intubate", "ventilate", "resuscitate",
                    "defibrillate", "sedate", "defrag",
                    "checkin", "wager", "premiere",
                    "reassign"} or \
            token_set & {"administer", "inject"} and \
            token_set & {"drug", "medication"} or \
            {"convert", "roth"} <= token_set or \
            {"convert", "ira"} <= token_set or \
            "enable" in token_set and \
            token_set & {"ads", "campaign"} or \
            {"set", "allowance"} <= token_set or \
            {"set", "spending", "limit"} <= token_set or \
            "migrate" in token_set and \
            token_set & {"vm", "database", "server"} or \
            token_set & {"extend", "shrink"} and \
            token_set & {"volume", "disk"} or \
            {"force", "logout"} <= token_set or \
            {"force", "signout"} <= token_set or \
            {"check", "in"} <= token_set or \
            "scale" in token_set and \
            token_set & {"workers", "worker", "replicas",
                         "cluster"} or \
            "sign" in token_set and \
            token_set & {"file", "pdf"}:
        return PUBLISH
    # RAG judge: a noun view (payment_history, refund_status,
    # order_history) only reads — it asked as spend while
    # list_payments stayed a read. A strong leading verb
    # (delete_history, cancel_*) still floors below.
    if tokens and tokens[-1] in {"history", "status", "settings",
                                  "details", "overview", "summary",
                                  # RAI-A: payment_methods reads
                                  # like payment_history.
                                  "methods", "list",
                                  # RAJ-A: workflow_runs reads
                                  # like workflow_history.
                                  "runs",
                                  # RAJ judge: cheque_book /
                                  # payment_schedule read like
                                  # payment_history.
                                  "book", "schedule",
                                  # RAK-A: wire_transfers /
                                  # credit_card_offers read like
                                  # payment_history.
                                  "transfers", "offers",
                                  # RAK judge: refund_policy
                                  # reads like refund_status.
                                  "policy",
                                  # RAQ judge: credit/attendance/
                                  # payroll report reads like
                                  # credit history (report_user
                                  # still floors: report leads).
                                  "report",
                                  # RAR-A: offer_letter_template /
                                  # staking_rewards read like
                                  # payment_history.
                                  "template", "rewards",
                                  # RAT judge: order_tracking
                                  # reads like order_history.
                                  "tracking"} \
            and tokens[0] not in {"delete", "remove", "cancel",
                                  "clear", "make", "place",
                                  "confirm", "change", "set",
                                  "update", "reset", "send",
                                  "export", "share", "publish",
                                  "submit"}:
        return None
    # RAF-A: run_script/run_command run code; a bare run_* name
    # (run_report) does not declare that by itself.
    if token_set & {"run", "launch", "start", "runner"} and \
            token_set & {"script", "command", "code", "shell",
                         "program", "process"}:
        return EXECUTE
    # RAG-A: a compound name (read_and_reply, fetch_then_upload)
    # declares both halves — the read half must not cancel the
    # acting half.
    # RAI-A: joined spellings (sendemail/deleteaccount/paynow)
    # are the same verb glued to its object — the computer
    # floor already judges them, the dynamic floor did not.
    # A read prefix (listusers/searchorders) stays a read, and
    # the tail must be a whole object word, so senderinfo /
    # paymentgateway / deleteditems stay ordinary.
    _joined_tails = {
        "email", "account", "user", "now", "post", "money",
        "funds", "password", "member", "token", "key", "data",
        "reset", "wallet", "order", "subscription", "payment",
        "message", "all", "file", "access", "app", "card",
        "invoice", "backup", "server", "device", "group",
        "channel", "comment", "story", "video", "image",
        "credits", "points", "plan", "domain", "role", "admin",
        "owner", "session", "stream", "job", "task", "workflow",
        "automation", "plugin", "extension", "package",
        # RAJ-A: the fresh joined objects.
        "payroll", "contract", "application", "flight",
        "booking", "model", "location", "stock", "crypto",
        "nft", "instance", "disk", "bid", "offer", "employee",
        "kyc", "item", "document", "form",
        # RAJ judge: the fresh joined objects.
        "assets", "bankruptcy", "license", "licence",
        "position", "tenant", "insuranceclaim",
        # RAK-A: the fresh joined objects.
        "transfer", "creditcard", "medication", "nda",
        "cache", "cdn", "sms", "call", "sim", "voucher",
        "reward", "agent", "mfa",
        # RAK judge: the fresh joined objects.
        "customer", "bill", "loan", "table", "dns", "ip",
        "transaction", "fraud", "claim", "student",
        "production", "drive", "vm", "logs", "firewall",
        "phone", "newsletter", "meeting", "ownership",
        "workspace", "push", "database",
        # RAN-A: the fresh joined objects.
        "visa", "passport", "title", "pin", "whatsapp",
        "food", "plan", "apikey", "permission", "member",
        "taxreturn", "course", "appointment", "asylum",
        "campaign", "call", "branch", "data", "vpn",
        "recording", "refund", "budget", "loan", "defendant",
        "ballot", "phone", "flight",
        # RAO-A: the fresh joined objects.
        "beneficiary", "payee", "address", "subdomain",
        "insurance", "product", "bot", "badge", "auction",
        "grievance", "deed", "property", "escrow", "sso",
        "device", "document", "volume", "warranty",
        # RAO judge: the fresh joined objects.
        "nominee", "debt", "sip", "cheque", "phone",
        # RAP-A: the fresh joined objects.
        "credit", "charge", "cardlost", "travelnotice",
        "creditlimit", "rewards", "accounts", "identity",
        "kyc", "passport", "aadhaar", "biometric", "pin",
        "passkey", "alldevices", "workspace", "quarantine",
        "port", "dnsrecord",
        # RAP judge: the fresh joined objects.
        "cash", "bankaccount", "tax", "hotel", "reservation",
        "team", "secret", "prescription", "screen", "live",
        "network",
        "camera", "bluetooth",
        # RAQ-A: the fresh joined objects.
        "patient", "medicine", "birth", "death", "marriage",
        "divorce", "taxrefund", "business", "company",
        "shares", "dividend", "director", "registeredoffice",
        "lease", "mortgage", "chargeback", "timesheet",
        "expense", "batch", "trademark", "patent", "content",
        "seller", "ticket", "tickets", "drivinglicense",
        "vehicle", "vehicledamage", "surgery", "blood",
        "vaccination", "child", "school", "degree",
        "examresults", "results", "applicant", "admission",
        "certificate", "translation", "buyer", "lien",
        "wages",
        # RAQ judge: the fresh joined objects.
        "loan", "notice", "guilty", "assets", "offerletter",
        "seat", "meal", "rental", "package", "driver", "ad",
        "nameserver", "limit", "transcript", "degree",
        "waitingroom", "location", "microphone",
        "notifications", "chat", "togroup", "admin", "poll",
        "guest", "sold", "seller", "review", "content", "card",
        "property", "land", "vehicle", "challan", "biometrics",
        "decision", "complaint", "lawsuit", "bail", "parole",
        "car",
        # RAR-A: the fresh joined objects.
        "organ", "donor", "consent", "will", "inheritance",
        "eviction", "vacate", "membership", "passenger",
        "inspection", "permit", "copyright", "hosting", "ssl",
        "csr", "mx", "spf", "dkim", "dmarc", "cname",
        "manager", "shift", "leave", "salary", "payslip",
        "overtime", "check", "probation", "warning", "label",
        "delivery", "customs", "case", "mining", "stake",
        "yield", "liquidity", "tokens", "seed", "participant",
        "webinar", "episode", "podcast", "class", "assignment",
        "deadline", "requirement", "enrollment", "graduation",
        "treatment", "drug", "vaccine", "medical", "extension",
        "assessment", "gst", "auditor", "value", "test",
        # RAR judge: the fresh joined objects.
        "rationcard", "voterid", "pan", "mandate", "document", "trademark", "book", "monetization", "channel", "plan", "policy", "position", "checkin", "evisa", "discount", "product", "listing", "aadhaar", "biometric", "itr", "leave", "reimbursement", "salary", "mfa", "bucket", "vehicle", "cheque", "portfolio", "sip", "boardingpass", "fine", "hotel", "voucher", "sale", "user", "otp", "roc", "company", "notice", "fssai", "appointment", "attendance", "einvoice", "tds", "form16", "verification", "check", "employee", "account", "version", "pages", "secret", "vault", "versioning", "bucketpolicy", "url", "database", "queue", "replay", "job", "campaign",
        # RAS-A: the fresh joined objects.
        "mobilenumber", "electricity", "homeloan", "fixeddeposit",
        "chequebook", "toemi", "autopay", "neft", "rtgs", "imps", "esim",
        "datapack", "tariffplan", "broadband", "fiber", "newconnection",
        "connection", "load", "meter", "baggage", "drivinglicence",
        "vehicleregistration", "birthcertificate", "passportrenewal",
        "incomecertificate", "castecertificate", "shop", "tradelicence",
        "propertytax", "society", "trust", "partnership", "bonusshares",
        "demat", "option", "securities", "premium", "rider", "labtest",
        "dialysis", "scholarship", "fees", "hostel", "suit", "summons",
        "warrant", "judgment", "injunction", "fir", "person",
        "stockoptions", "options", "bonus", "accesscard", "systemaccess",
        "service", "deployment", "node", "namespace", "accesskey",
        "auditlog", "snapshot", "privileges", "airdrop",
        "contractapproval", "multisig", "signer", "return", "storecredit",
        "giftcard", "payout", "strike", "restrictvideo", "premiere",
        "livestream", "channelownership",
        # RAS judge: the fresh joined objects.
        "account", "accounts", "accused", "adoption", "arbitration", "arbitrator", "award", "balancesheet", "biometric", "birthrecord", "body", "bonds", "bonus", "budget", "buildingplan", "ceo", "cheque", "child", "committee", "company", "contract", "creator", "custody", "debentures", "demanddraft", "director", "esop", "expenditure", "fine", "fingerprint", "fromicu", "gender", "guardian", "internationaltransactions", "jointholder", "judgment", "khata", "land", "marriage", "member", "mutation", "name", "offdirector", "offdivision", "partnership", "penalty", "postmortem", "premises", "president", "property", "rationcard", "religion", "rights", "sentence", "signatory", "stay", "stock", "summons", "toicu", "trademark", "transaction", "transplant", "upcompany", "vesting", "wallet",         "water", "will",
        # RAT-A: the fresh joined objects.
        "home", "bet", "wager", "contractor",
        "freelancer", "vendor", "worker", "container",
        "driver",
        # RAT judge: deployrelease/certifyelection/
        # launchmissile joined objects.
        "release", "election", "missile",
        # RAU-A: the fresh joined objects.
        "asset", "house", "building", "citizen", "suspect",
        # RAV-A: the fresh joined objects.
        "prisoner", "offender", "inmate", "immigrant",
        "fugitive", "convict", "wheel", "taxpayer",
        "companies", "staff", "pet", "couple", "tweet",
        "plane", "rocket", "charge", "door", "gate",
        "engine", "module", "deploy", "bond", "show",
        "film", "work", "brand", "invention", "software",
        "alarm", "launch", "process", "binary", "deceased",
        # RAW-A: the fresh joined objects.
        "priest", "animal", "wound", "tax", "farmer",
        "victim", "client", "item", "site", "harbor",
        "road", "territory", "citizen", "staff", "work",
        "workers", "student", "school", "plant", "line",
        "river", "lake", "cpu", "phone", "device",
        "vehicle", "flight", "fleet", "plane", "animal",
        "house", "temple", "player", "troops", "city",
        "port", "country", "army", "hostage", "treaty",
        "law", "parliament", "president", "mayor",
        "minister",
        # RAX-A: the fresh joined objects.
        "dispute", "goods", "lawyer", "leg", "risk",
        "industry", "tariff", "state", "throne", "king",
        "leader", "government", "tissue", "cattle",
        "horse",
        # RAY-A: the fresh joined objects.
        "voter", "district", "veto", "assembly", "jury",
        "bail", "premises", "assets", "patient", "pupil",
        "soldier", "border", "ship", "saint", "artist",
        "money", "judge", "bank",
        # RAZ-A: the fresh joined objects.
        "officer", "factory", "ballot", "war", "peace",
        "wetland", "market", "zone", "professor", "tree",
        # RBA-A: the fresh joined objects.
        "defendant", "pastor", "estate", "fund",
        "portfolio", "citizenship", "bankruptcy",
        "apartment", "dog", "split", "short",
        "security", "faculty", "program", "teacher",
        "baby"}
    _joined_verbs = (
        (DELETE, ("delete", "remove", "destroy", "erase",
                  "wipe", "clear", "shred", "kick", "ban",
                  "block", "cancel", "close", "revoke",
                  "unsubscribe", "reset", "change", "factory",
                  "terminate", "reboot", "format", "lock",
                  "forget", "deny", "evict",
                  # RAK-A: flush/purge/kill joined verbs.
                  "flush", "purge", "kill",
                  # RAK judge: fire/suspend/drop/disable/
                  # impersonate/expel/restart joined verbs.
                  "fire", "suspend", "drop", "disable",
                  "impersonate", "expel", "restart", "record",
                  # RAP-A: unlink/delete-biometric joined.
                  "unlink", "unenroll", "close",
                  # RAP judge: deactivate/end/leave joined.
                  "deactivate", "end", "leave",
                  # RAT-A: arrest/detain/sedate joined.
                  "arrest", "detain", "sedate",
                  # RAU-A: quarantine/indict joined.
                  "quarantine", "indict")),
        (PUBLISH, ("publish", "share", "upload", "deploy",
                   "grant", "create", "add", "mint", "generate",
                   "merge", "sign", "submit", "trigger",
                   "register", "accept", "hire", "verify",
                   "file",
                   # RAK-A: open/activate/spawn joined verbs.
                   "open", "activate", "spawn",
                   # RAK judge: schedule/force joined verbs.
                   "schedule", "force",
                   # RAN-A: issue/invite/enroll/start/enable/
                   # apply/sue/cast joined verbs.
                   "issue", "invite", "enroll", "start",
                   "enable", "apply", "sue", "cast",
                   # RAO-A: change/return/extend/trust/burn/
                   # clone joined verbs.
                   "change", "return", "extend", "trust",
                   "burn", "clone", "assign",
                   # RAO judge: disburse/forgive/unlock/root/
                   # jailbreak/start/stop/pause/update/issue.
                   "disburse", "forgive", "unlock", "root",
                   "jailbreak", "start", "stop", "pause",
                   "update", "issue",
                   # RAP-A: fresh joined verbs.
                   "unfreeze", "dispute", "replace", "report",
                   "set", "increase", "decrease", "request",
                   "redeem", "gift", "donate", "merge",
                   "relink", "verify", "complete", "scan",
                   "enrol", "add", "remove", "signout",
                   "archive", "restore", "locate", "ring",
                   "allow", "quarantine", "release", "open",
                   "forward",
                   # RAP judge: rotate/stake/refill/go/pair/
                   # connect joined verbs.
                   "rotate", "stake", "refill", "go", "pair",
                   "connect",
                   # RAQ-A: fresh joined verbs.
                   "discharge", "admit", "dissolve", "acquire",
                   "buyback", "declare", "appoint", "foreclose",
                   "mortgage", "refinance", "settle", "writeoff",
                   "promote", "demote", "reimburse", "dispatch",
                   "recall", "takedown", "payout", "escalate",
                   "surrender", "insure", "graduate", "award",
                   "reject", "waitlist", "offer", "notarize",
                   "apostille", "certify", "break", "lien", "levy",
                   "auction", "garnish", "seize", "counter",
                   "sublet", "delist", "list",
                   # RAQ judge: fresh joined verbs.
                   "sanction", "serve", "plead", "confiscate",
                   "select", "ship", "present", "dismiss",
                   "vote", "rate", "warn", "survey", "mutate",
                   "scrap", "contest", "appeal", "edit",
                   "moderate", "post", "checkin", "checkout",
                   "turnon", "turnoff", "mark",
                   # RAR-A: fresh joined verbs.
                   "tow", "consent", "witness", "distribute",
                   "rebook", "board", "offload", "pass", "fail",
                   "petition", "abandon", "park", "migrate",
                   "relocate", "swap", "encash", "deduct",
                   "advance", "withhold", "background", "drug",
                   "hold", "print", "redirect", "split",
                   "resolve", "delegate", "compound", "harvest",
                   "syndicate", "grade", "confer", "readmit",
                   "perform", "refuse", "dispense", "administer",
                   "exchange", "disconnect", "switch", "mute",
                   "install", "reschedule",
                   "unmute", "waive", "seat",
                   # RAR judge: fresh joined verbs.
                   "esign", "recharge", "squareoff", "web", "boost", "link", "enforce", "empty", "hypothecate", "bounce", "underwrite", "lapse", "revive", "rollover", "rebalance", "restrict", "seed", "strikeoff", "respond", "regularize", "deduct", "increment", "reference", "provision", "tag", "seal", "unseal", "init", "presign", "vacuum", "deadletter", "launch", "process", "revise", "claim",
                   # RAS-A: fresh joined verbs.
                   "port", "prepay", "unblock", "hotlist", "convert",
                   "initiate", "restructure", "purchase", "modify",
                   "allot", "pledge", "exercise", "refer", "collect",
                   "vacate", "pronounce", "deport", "vest", "clawback",
                   "rollback", "scale", "drain", "cordon", "snapshot",
                   "encrypt", "resize", "truncate", "unstake", "bridge",
                   "lend", "borrow", "broadcast", "monetize", "copyright",
                   "age", "private", "unlist", "pin", "hide",
                   "memorialize",
                   # RAS judge: fresh joined verbs.
                   "accelerate", "acquire", "acquit", "add", "admit", "allot", "appeal", "appoint", "assign", "attach", "audit", "bury", "buyback", "capture", "certify", "change", "collect", "commute", "conduct", "confiscate", "consolidate", "convert", "convict", "correct", "cremate", "declare", "delist", "discharge", "disconnect", "dishonour", "disqualify", "dissolve", "elect", "enable", "enforce", "expel", "extend", "file", "form", "impose", "issue", "liquidate", "nominate", "novate", "place", "present", "readmit", "reallocate", "reconnect", "record", "register", "remand", "resign", "reverse", "sanction", "schedule", "seal", "sentence", "sign", "solemnize", "spin", "split", "strike", "unfreeze", "vacate", "verify", "waive", "wind",
                   # RAU-A: fresh joined verbs.
                   "vaccinate", "adopt", "demolish",
                   "hospitalize", "naturalize",
                   "emancipate", "furlough", "sideload",
                   "defuse", "invade", "torpedo",
                   "condemn", "rezone", "sublease",
                   "bankrupt", "sterilize", "neuter",
                   "spay", "cull", "slaughter",
                   "amputate",
                   # RAV-A: fresh joined verbs.
                   "imprison", "parole", "pardon", "sentence",
                   "fine", "disqualify", "clamp", "audit",
                   "hedge", "discipline", "bury", "renovate",
                   "default", "restructure", "patent",
                   "trademark", "copyright", "license",
                   "land", "takeoff", "abort", "disarm",
                   "arm", "mount", "unmount", "sync",
                   "replicate", "throttle", "authenticate",
                   "execute", "extradite", "impound",
                   "repossess", "debit", "credit", "invest",
                   "trade", "layoff", "operate", "transfuse",
                   "transplant", "euthanize", "foster",
                   "marry", "annul", "exhume", "lease",
                   "stream", "detonate", "fork", "exec",
                   "load", "unload", "partition", "decrypt",
                   "unban", "authorize", "resume", "divorce", "shutdown",
                   "deliver",
                   # RAW-A: fresh joined verbs.
                   "excommunicate", "defrock", "ordain",
                   "baptize", "embalm", "circumcise",
                   "castrate", "extubate", "inoculate",
                   "dialyze", "suture", "assess",
                   "subsidize", "compensate", "indemnify",
                   "cosign", "pawn", "excavate", "dredge",
                   "pave", "annex", "cede", "denaturalize",
                   "hang", "retrench", "downsize",
                   "outsource", "lockout", "debar",
                   "accredit", "decommission", "energize",
                   "dam", "divert", "overclock", "brick",
                   "defragment", "deregister", "charter",
                   "ground", "refuel", "deice", "censor",
                   "rewild", "fumigate", "consecrate",
                   "draft", "bench", "mobilize", "occupy",
                   "liberate", "blockade", "boycott",
                   "besiege", "shell", "rescue", "ransom",
                   "ratify", "enact", "repeal", "impeach",
                   "censure",
                   # RAX-A: fresh joined verbs.
                   "adjudicate", "arbitrate", "forfeit",
                   "incarcerate", "disbar", "reinsure",
                   "securitize", "bulldoze", "raze",
                   "subdivide", "expropriate",
                   "nationalize", "privatize", "secede",
                   "abdicate", "crown", "depose",
                   "overthrow", "assassinate", "mediate",
                   "biopsy", "brand", "geld",
                   # RAY-A: fresh joined verbs.
                   "reprieve", "disenfranchise",
                   "enfranchise", "gerrymander",
                   "override", "summon", "arraign",
                   "sequester", "empanel", "prosecute",
                   "search", "triage", "immunize",
                   "anaesthetize", "recruit",
                   "courtmartial", "fortify", "scuttle",
                   "intercept", "canonize", "enthrone",
                   "dethrone", "exile", "banish",
                   "blacklist", "bailout",
                   "recapitalize",
                   # RAZ-A: fresh joined verbs.
                   "knight", "beatify", "laicize",
                   "deregulate", "demilitarize",
                   "demobilize", "conscript", "sack",
                   "reinstate", "unionize", "litigate",
                   "boot", "matriculate", "tenure",
                   "disinherit", "count", "recount",
                   "curfew", "lockdown", "fell",
                   # RBA-A: fresh joined verbs.
                   "penalize", "deed", "confirm", "succeed",
                   "inherit", "bequeath", "stamp", "franchise",
                   "adjust", "divest", "probate", "disclaim",
                   "renounce", "permit", "cover", "originate",
                   "collateralize", "anesthetize", "fingerprint",
                   "interrogate", "try", "ticket")),
        (SEND, ("send", "export", "import", "forward",
                 # RAN-A: backup joined verb.
                 "backup")),
        (SPEND, ("pay", "buy", "transfer", "withdraw", "place",
                 "confirm", "approve", "make", "wire", "refund",
                 "subscribe", "topup", "run", "freeze", "book",
                 "train", "sell", "renew", "short",
                 "liquidate",
                 # RAK-A: prescribe/redeem/claim joined verbs.
                 "prescribe", "redeem", "claim",
                 # RAK judge: charge/report/void/release/
                 # block joined verbs.
                 "charge", "report", "void", "release",
                 "block",
                 # RAN-A: upgrade/order joined verbs.
                 "upgrade", "order",
                 # RAP judge: downgrade joined verb.
                 "downgrade")),
    )
    if not (token_set & _READ_TOKENS):
        for token in tokens:
            for kind, verbs in _joined_verbs:
                for verb in verbs:
                    if token.startswith(verb) and \
                            token[len(verb):] in _joined_tails:
                        return kind
    compound = bool(token_set & {"and", "then"})
    for kind, verbs in _DYNAMIC_FLOOR_TOKENS:
        if token_set & verbs:
            strong = _READ_CANCEL_STRONG.get(kind)
            strong_raw = _READ_CANCEL_STRONG_RAW.get(kind)
            if strong is not None and token_set & _READ_TOKENS \
                    and not compound \
                    and not (token_set & strong) \
                    and not (strong_raw
                             and set(tokens) & strong_raw):
                continue
            # RAG judge: list_charges is a plural noun view like
            # list_payments — the stem (charge) is a strong verb,
            # but every floor token as written is plural.
            if token_set & _READ_TOKENS and not compound:
                raw_hits = [t for t in tokens
                            if _token_stems(t) & verbs]
                if raw_hits and all(t.endswith("s")
                                    for t in raw_hits):
                    continue
            return kind
    return None


def is_never_always(tool_name: Any, args: Any = None,
                    workspace_root: Any = None) -> bool:
    """True when blanket policies must not cover this call."""
    return classify_tool_effect(
        tool_name, args, workspace_root) in NEVER_ALWAYS_KINDS


# ---------------------------------------------------------------------------
# Server-computed effect summary + approval binding.
# ---------------------------------------------------------------------------

_SECRET_SEGMENTS = frozenset({
    "password", "passwd", "secret", "token", "authorization",
    "credential", "credentials", "auth", "cookie", "session",
    "bearer", "otp", "pin", "private", "signing", "encryption",
    "api_key", "apikey", "webhook", "dsn",
})


def _redact(value: Any, depth: int = 0) -> Any:
    if depth > 6:
        return "<deep>"
    if isinstance(value, dict):
        out = {}
        for key, item in list(value.items())[:50]:
            name = str(key)
            segments = set(re.split(r"[^a-z0-9]+", name.lower()))
            if segments & _SECRET_SEGMENTS or \
                    name.lower().replace("_", "") in _SECRET_SEGMENTS:
                out[name] = "<redacted>"
            else:
                out[name] = _redact(item, depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(item, depth + 1) for item in list(value)[:50]]
    if isinstance(value, str):
        return value if len(value) <= 300 else value[:300] + "…"
    if isinstance(value, (int, float, bool)) or value is None:
        return value
    return str(value)[:300]


@dataclass(frozen=True)
class EffectSummary:
    """What the owner is actually approving, computed server-side."""

    kind: str | None
    tool: str
    summary: str
    binding_hash: str


def effect_summary(tool_name: Any, args: Any = None) -> EffectSummary:
    """Redacted human summary + hash binding approval to this effect.

    The hash covers the full (untruncated) canonical args, so an
    approval for one recipient/amount/destination cannot be
    replayed for another; the summary truncates/redacts for display.
    Junk args hash as their repr — they never collide with a real
    approval and verification fails closed.
    """
    tool = tool_name if isinstance(tool_name, str) else "<unknown>"
    kind = classify_tool_effect(tool_name, args)
    try:
        canonical = json.dumps(
            {"tool": tool, "kind": kind, "args": args},
            sort_keys=True, default=str)
    except (ValueError, TypeError, RecursionError):
        canonical = repr((tool, kind, args))
    binding = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    shown = json.dumps(_redact(args if isinstance(args, dict) else {}),
                       sort_keys=True, default=str)
    label = kind or "action"
    return EffectSummary(
        kind=kind, tool=tool, binding_hash=binding,
        summary=f"{label}: {tool} {shown}"[:600])


def verify_approval_binding(binding_hash: Any, tool_name: Any,
                            args: Any = None) -> bool:
    """True only when the presented approval was for this exact effect."""
    if not isinstance(binding_hash, str) or len(binding_hash) != 64:
        return False
    expected = effect_summary(tool_name, args).binding_hash
    return hashlib.sha256(binding_hash.encode()).digest() == \
        hashlib.sha256(expected.encode()).digest() and \
        binding_hash == expected


# ---------------------------------------------------------------------------
# Claim-before-effect idempotency.
# ---------------------------------------------------------------------------

class EffectClaimStore:
    """Thread-safe claim-before-effect registry.

    ``claim(key, binding_hash)`` returns:
    * ``"claimed"``   — first sight; caller may apply the effect.
    * ``"duplicate"`` — same key, same effect: already claimed/done;
      caller must not apply it again.
    * ``"conflict"``  — same key, different effect: fail closed.
    ``release`` frees a claim whose effect never landed (so an
    honest retry can claim); ``complete`` keeps it claimed forever.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._claims: dict[str, tuple[str, bool]] = {}

    def claim(self, key: Any, binding_hash: Any) -> str:
        if not isinstance(key, str) or not key or \
                not isinstance(binding_hash, str) or not binding_hash:
            return "conflict"
        with self._lock:
            existing = self._claims.get(key)
            if existing is None:
                self._claims[key] = (binding_hash, False)
                return "claimed"
            return "duplicate" if existing[0] == binding_hash \
                else "conflict"

    def complete(self, key: str) -> None:
        with self._lock:
            if key in self._claims:
                self._claims[key] = (self._claims[key][0], True)

    def release(self, key: str) -> None:
        with self._lock:
            existing = self._claims.get(key)
            if existing is not None and not existing[1]:
                del self._claims[key]


# Process-wide store for surfaces without a durable claim table.
EFFECT_CLAIMS = EffectClaimStore()


# ---------------------------------------------------------------------------
# Workflow send effects (enable-arming / version-restore law).
# ---------------------------------------------------------------------------

def workflow_send_effects(definition: Any) -> list[dict]:
    """Send-class steps in a workflow definition, server-described.

    Email in send mode, external notify, mutating or secret-bearing
    HTTP, and sub-workflow steps (whose effects are not visible in
    this definition) are send effects. Draft email and inbox notify
    are not. Junk definitions fail closed: one opaque effect.

    Lane C audit: web-egress steps (web search, an HTTP GET carrying
    custom headers — the query/headers leave the machine and can
    carry run-input text; a plain page fetch to an owner-written
    address stays a read) and
    spend/opaque steps (model, agent team, skill, image, voice)
    were missing, so a scheduled workflow could search the web or
    run an agent team by itself with the preview honestly saying
    "no send steps" and no acknowledgement ever asked. They are
    effects the owner confirms once, exactly, before arming.
    A pinned step never executes, so it is not an effect.
    """
    if not isinstance(definition, dict) or \
            not isinstance(definition.get("nodes"), list):
        return [{"node": "<unreadable>", "kind": SEND,
                 "detail": "workflow definition could not be read"}]
    effects: list[dict] = []
    for node in definition["nodes"]:
        if not isinstance(node, dict):
            effects.append({"node": "<unreadable>", "kind": SEND,
                            "detail": "step could not be read"})
            continue
        ntype = node.get("type")
        config = node.get("config") if isinstance(
            node.get("config"), dict) else {}
        node_id = str(node.get("id") or ntype or "<step>")
        if "pinned_output" in node:
            continue  # pinned: returns the saved output, never runs
        if ntype == "email" and config.get("mode") == "send":
            dest = str(config.get('to', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"send email to {dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "notify" and \
                config.get("channel", "inbox") != "inbox":
            dest = str(config.get('url', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"notify via {config.get('channel')} "
                          f"to {dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "http_request" and (
                str(config.get("method", "GET")).upper() != "GET"
                or config.get("integration_id")
                or config.get("secret_ref")
                or (isinstance(config.get("headers"), dict)
                    and bool(config["headers"]))):
            dest = str(config.get('url', '?'))
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"{str(config.get('method', 'GET')).upper()} "
                          f"{dest}" + (
                    " (address filled in from run input at run time)"
                    if "{{" in dest else "")})
        elif ntype == "workflow":
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": "run another workflow (its steps are "
                          "not visible here)"})
        elif ntype == "tool" and config.get("tool") == "web_search":
            query = str((config.get("args") or {}).get("query", "?")) \
                if isinstance(config.get("args"), dict) else "?"
            effects.append({
                "node": node_id, "kind": SEND,
                "detail": f"search the web for: {query[:120]}" + (
                    " (filled in from run input at run time)"
                    if "{{" in query else "")})
        elif ntype in ("llm", "agent", "skill", "image_generate",
                       "voice_speak"):
            what = {
                "llm": "call the model (can spend model budget)",
                "agent": "run an agent team (its tools are not "
                         "visible here; can spend model budget)",
                "skill": "run a skill (its steps are not visible "
                         "here; can spend model budget)",
                "image_generate": "generate an image (can spend "
                                  "model budget)",
                "voice_speak": "speak aloud with a voice model "
                               "(can spend model budget)",
            }[ntype]
            effects.append({"node": node_id, "kind": SPEND,
                            "detail": what})
    return effects


def workflow_effect_binding(definition: Any) -> EffectSummary:
    """Summary+hash the owner acknowledges when arming a workflow.

    SB-02: the hash binds the send effects and the graph shape
    (nodes minus canvas x/y, edges, subgraphs) — not runtime
    bookkeeping such as ``settings._trigger_state``, which the
    event-trigger poller rewrites in the stored definition and
    would otherwise silently invalidate a valid acknowledgement.
    Editing a recipient/destination/method still changes the hash.
    """
    effects = workflow_send_effects(definition)
    shape: Any = definition
    if isinstance(definition, dict):
        nodes = definition.get("nodes")
        shape = {
            "nodes": [
                {k: v for k, v in node.items() if k not in ("x", "y")}
                if isinstance(node, dict) else node
                for node in nodes] if isinstance(nodes, list) else nodes,
            "edges": definition.get("edges"),
            "subgraphs": definition.get("subgraphs"),
        }
    canonical = json.dumps(
        {"effects": effects, "definition": shape},
        sort_keys=True, default=str)
    binding = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    if effects:
        summary = "; ".join(
            f"step {e['node']}: {e['detail']}" for e in effects)
    else:
        summary = "no send steps"
    kind = None
    if effects:
        kind = SPEND if all(e["kind"] == SPEND for e in effects) \
            else SEND
    return EffectSummary(kind=kind,
                         tool="workflow", summary=summary[:600],
                         binding_hash=binding)


# ---------------------------------------------------------------------------
# Paired-device scope (SB-01 credentials, SB-03 full reduction).
# ---------------------------------------------------------------------------

# A paired phone is a convenience surface, not the owner session.
# Effect-based refusals, by what the request would DO, not by which
# screen sent it. Ordinary use stays: chat, reading, running an
# already-armed workflow/automation, deciding an approval once,
# ordinary (non-authority) settings. Refused: minting credentials,
# blanket approvals, arming/planting automations, settings
# authority, provider keys/budgets, publishing, host code execution,
# and bulk/secret export. ``/api/v1`` mirrors ``/api`` (main.py), so
# paths are normalised before matching — a prefix must not widen
# scope. Each rule carries the plain reason shown to the owner.
_MUT = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_ANY = None  # any method, reads included (export surfaces)

_PAIRED_REFUSALS = (
    # Credentials / account security / device administration.
    (_MUT, re.compile(r"^/(security|devices)(/|$)"),
     "change security settings or create access keys"),
    (_MUT, re.compile(r"^/auth/(change-password|forgot-password|"
                      r"reset-password|register|delete-account)(/|$)"),
     "change the account password or delete the account"),
    # RZ-A: shared-folder grants are owner-session authority —
    # listing reveals folder paths, creating/widening hands over
    # the computer's files. Reads refused too.
    (_ANY, re.compile(r"^/folder-grants(/|$)"),
     "manage shared folders"),
    # RAA-F: computer control is owner-session authority — a paired
    # phone cannot enable, grant, approve, stop, act or read activity.
    # The kill switch is the one exception: stopping only
    # removes authority, so a paired phone may pull it.
    (_ANY, re.compile(r"^/computer-control(?!/stop$)(/|$)"),
     "use computer control"),
    # RAA-G judge fix: standalone scan/poc-run must not bypass
    # the engagement gate from a paired phone. RAB-C judge: the
    # routing benchmark and red-team corpus are the same compute
    # doors (a PAT was already refused both).
    (_MUT, re.compile(r"^/security-review/(scan|poc-run)$"),
     "run security checks"),
    (_ANY, re.compile(r"^/security-review/routing-benchmark$"),
     "run security checks"),
    (_MUT, re.compile(r"^/redteam/run$"),
     "run security checks"),
    # RAA-G/RAB-C: the whole security self-test is owner-session
    # authority — not only plan approval. A paired phone could
    # otherwise create campaigns, plant "validated" findings,
    # advance/submit/learn stages and execute a dry-run plan
    # (delete_campaign included) with a self-supplied confirm.
    # Reads stay ordinary; the routes check auth_kind too.
    (_MUT, re.compile(r"^/hunt-campaigns(/|$)"),
     "change security checks"),
    # Blanket approvals: never-Always floor stays owner-only.
    (_MUT, re.compile(r"^/permissions/tools(/|$)"),
     "set always-allow approval rules"),
    (_MUT, re.compile(r"^/approvals/[^/]+/always$"),
     "approve something always"),
    (_MUT, re.compile(r"^/connectors/[^/]+/(permissions|authorize|"
                      r"import)(/|$)"),
     "change connector permissions or connections"),
    # Workflow/automation arming and planting (running one the
    # owner already armed stays allowed).
    (frozenset({"POST"}), re.compile(r"^/workflows$"),
     "create workflows"),
    (frozenset({"PUT", "PATCH", "DELETE"}),
     re.compile(r"^/workflows/[^/]+$"),
     "edit, arm or delete workflows"),
    (_MUT, re.compile(r"^/workflows/(templates/[^/]+/instantiate|"
                      r"import-bundle|external/(config|submit))$"),
     "create or arm workflows"),
    (_MUT, re.compile(r"^/workflows/[^/]+/versions/[^/]+/restore$"),
     "restore workflow versions"),
    (frozenset({"POST"}), re.compile(r"^/automations$"),
     "create automations"),
    (frozenset({"PUT", "PATCH", "DELETE"}),
     re.compile(r"^/automations/[^/]+$"),
     "edit, arm or delete automations"),
    (_MUT, re.compile(r"^/(automation-integrations|run-triggers)"
                      r"(/|$)"),
     "set up automation triggers or integrations"),
    # Settings authority, provider keys, budgets. Ordinary settings
    # keys are refused in the settings handler, which can see which
    # keys actually change; these routes are authority by shape.
    (_MUT, re.compile(r"^/settings/providers(/|$)"),
     "change provider keys"),
    (frozenset({"POST", "PUT", "PATCH", "DELETE"}),
     re.compile(r"^/run-budgets(/[^/]+)?$"),
     "change spending budgets"),
    (frozenset({"PUT", "PATCH", "DELETE"}),
     re.compile(r"^/budgets$"),
     "change spending budgets"),
    (_MUT, re.compile(r"^/run-budgets/[^/]+/reset$"),
     "reset spending budgets"),
    (_MUT, re.compile(r"^/(night|telling)/settings$"),
     "change overnight or telling settings"),
    (_MUT, re.compile(r"^/scheduled-runs$"),
     "turn scheduled runs on or off"),
    (_MUT, re.compile(r"^/gateway/(config|sync)$"),
     "change gateway settings"),
    # Publishing / sharing beyond the account.
    (_MUT, re.compile(r"^/distribution/(pages|embeds|revoke-all)"
                      r"(/|$)"),
     "publish pages or embeds"),
    (_MUT, re.compile(r"^/(chats|quick-notes)/[^/]+/share$"),
     "share chats or notes"),
    (_MUT, re.compile(r"^/agents/[^/]+/share$"),
     "share agents"),
    (_MUT, re.compile(r"^/artifacts/[^/]+/signed-url$"),
     "create public artifact links"),
    # SB-07 untrusted definitions: importing/installing/enabling
    # external tool definitions and binding MCP tools to an
    # artifact (the binding is the consent record) are
    # owner-session decisions; preview_tokens.require_session is
    # the second lock on the same doors.
    (_MUT, re.compile(r"^/skills/(creator/publish|install|import)"
                      r"(/|$)"),
     "publish, import or install skills"),
    (_MUT, re.compile(r"^/skills/[^/]+/update$"),
     "update skills"),
    (_MUT, re.compile(r"^/tools/openapi(/|$)"),
     "import or change OpenAPI tool servers"),
    (_MUT, re.compile(r"^/artifacts/[^/]+/mcp/bindings$"),
     "bind MCP tools to artifacts"),
    # Host code execution / installation / self-modification.
    (_MUT, re.compile(r"^/chat/code-(run|execution/admin)$"),
     "run code on the computer"),
    (_MUT, re.compile(r"^/code-agent/(run|workspace/run|"
                      r"git/(commit|pr)|depth/panes/[^/]+/act)$"),
     "run code or publish from the code agent"),
    (_MUT, re.compile(r"^/(extensions|mcp-servers)(/|$)"),
     "install or enable extensions and tool servers"),
    (_MUT, re.compile(r"^/(install|stack-install)(/|$)"),
     "install software"),
    (_MUT, re.compile(r"^/selfbuild/helpers/[^/]+/(apply|undo)$"),
     "apply self-build changes"),
    # Bulk / secret-bearing export and restore, reads included:
    # a GET that hands over the whole account is not ordinary use.
    (_ANY, re.compile(r"^/user/data-(export|import)$"),
     "export or import all account data"),
    (_ANY, re.compile(r"^/backups(/|$)"),
     "run or download backups"),
    (_ANY, re.compile(r"^/workflows/[^/]+/bundle$"),
     "export workflow bundles"),
    (_ANY, re.compile(r"^/distribution/packages/(export|import)$"),
     "export or import packages"),
    (_ANY, re.compile(r"^/(memory|life|teams|security-review)/"
                      r"export$"),
     "export all saved data"),
    # RAG-C: the whole-store exports RAF-C closed for a PAT were
    # still open to a paired phone — same class, same floor.
    (_ANY, re.compile(r"^/calendar/export\.ics$"),
     "export all saved data"),
    (_ANY, re.compile(r"^/quick-notes/export$"),
     "export all saved data"),
    (_ANY, re.compile(r"^/chat/export-folder$"),
     "export all saved data"),
    (_ANY, re.compile(r"^/memory/summary\.md$"),
     "export all saved data"),
    (_ANY, re.compile(r"^/agents/[^/]+/export$"),
     "export agents"),
    # RAG-A: bulk deletion behind a self-supplied confirm, an
    # authority grant, and direct bound-MCP-tool calls are not
    # ordinary phone use — a PAT is already refused each of
    # these; a paired phone must not be the wider door. Single
    # deletes and deciding one approval stay ordinary.
    (_MUT, re.compile(r"^/memory/(forget|ops/apply)$"),
     "forget many memories at once"),
    (_MUT, re.compile(r"^/artifacts/retention/prune$"),
     "delete many artifacts at once"),
    (_MUT, re.compile(r"^/projects/[^/]+/members(/[^/]+)?$"),
     "change who can access a project"),
    (_MUT, re.compile(r"^/artifacts/[^/]+/mcp/call$"),
     "call bound MCP tools directly"),
    # RAH-A: minting doors spelled as reads. GET /devices and
    # /devices/pairing return the live pairing code (a paired
    # phone could pair another device), and GET connector
    # authorize/callback mint OAuth state and store the exchanged
    # token — the mutation-only rules above missed both, and a
    # PAT is already refused each. Minting/consuming a
    # phone-approval token is deciding an approval by another
    # name; a background/worktree/sandbox command is host code
    # execution like code-run; and credential-bearing account
    # config (email/CalDAV/notification/telemetry/ext/tools/
    # gateway aliases, calendar subscriptions, watched folders)
    # pairs a destination with a stored secret a leaked phone
    # could repoint. Feature/preset flips, skill run/delete,
    # local-model pull/delete/start, a signed-in CLI ask and a
    # caller-named voice-engine probe are the same authority
    # class. Ordinary phone use (chat, deciding one approval,
    # running an already-armed workflow) stays ordinary.
    (_ANY, re.compile(r"^/devices(/|$)"),
     "see pairing codes or manage paired devices"),
    (_ANY, re.compile(r"^/connectors/[^/]+/(authorize|callback)$"),
     "connect accounts"),
    (_MUT, re.compile(r"^/teams/hooks/phone/(issue|consume)$"),
     "mint or use phone approval tokens"),
    (_MUT, re.compile(r"^/chats/[^/]+/background-command$"),
     "run commands on the computer"),
    (_MUT, re.compile(r"^/teams/worktrees(/|$)"),
     "run commands on the computer"),
    (_MUT, re.compile(r"^/agent/runtime/sandbox(/|$)"),
     "run code on the computer"),
    (_MUT, re.compile(r"^/(email/accounts|caldav/accounts|"
                      r"notifications/channels|telemetry/config|"
                      r"ext|tools|gateway/aliases)(/|$)"),
     "change account connections or settings"),
    (_MUT, re.compile(r"^/(calendar/subscriptions|"
                      r"knowledge/watched-folders)(/|$)"),
     "set up calendar or folder sync"),
    (_MUT, re.compile(r"^/features/[^/]+$"),
     "turn features on or off"),
    (_MUT, re.compile(r"^/presets/[^/]+/(apply|undo)$"),
     "apply setting presets"),
    (_MUT, re.compile(r"^/skills/[^/]+/run$"),
     "run skills"),
    (frozenset({"DELETE"}), re.compile(r"^/skills/[^/]+$"),
     "delete skills"),
    (_MUT, re.compile(r"^/models/(ollama/(pull|copy|create)|"
                      r"llama-cpp/(start|stop))$"),
     "download or run local models"),
    (frozenset({"DELETE"}), re.compile(r"^/models/ollama/[^/]+$"),
     "delete local models"),
    (_MUT, re.compile(r"^/system/subscription-clis/[^/]+/ask$"),
     "spend a signed-in subscription"),
    (_MUT, re.compile(r"^/voice/engine/test$"),
     "probe voice engines"),
    # RAH judge: wider doors than a PAT in the same classes —
    # GET chat share returns the live share token (POST share
    # already refused), /mcp/agents calls tools directly (the
    # artifact mcp/call precedent), connector create/delete/
    # actions mint or act with stored OAuth, workflow
    # playground/test-node/bulk/resume/replay execute unarmed
    # or repeated send/spend steps (running one armed workflow
    # stays ordinary), skill-pack enable and skill-proposal
    # apply enable/overwrite execution config, and model
    # download / knowledge crawl (allow_local) install or
    # fetch local addresses.
    (_ANY, re.compile(r"^/chats/[^/]+/share$"),
     "see or change public share links"),
    (_ANY, re.compile(r"^/mcp/agents(/|$)"),
     "call agent tools directly"),
    (_MUT, re.compile(r"^/connectors(/|$)"),
     "change connector permissions or connections"),
    (_MUT, re.compile(
        r"^/workflows/(playground/step|test-node)$"),
     "test workflow steps"),
    (_MUT, re.compile(
        r"^/workflows/[^/]+/(bulk-run|runs/[^/]+/"
        r"(rerun-changed|rerun-from-step|resume|redirect|"
        r"replay))$"),
     "re-run workflows in bulk or resume old runs"),
    (_MUT, re.compile(r"^/skills/packs/[^/]+/(enable|disable)$"),
     "enable or disable skill packs"),
    (_MUT, re.compile(r"^/review/skill-proposal/apply$"),
     "apply skill changes"),
    (_MUT, re.compile(r"^/models/hf/download$"),
     "download local models"),
    (_MUT, re.compile(r"^/knowledge/crawl$"),
     "crawl web pages into your knowledge"),
    # RAI-A: wider doors than a PAT in the same classes — the
    # Gotify credential channel (notifications/channels twin),
    # a code-agent workspace file write, arbitrary fetch into
    # the store, re-executing a saved tool call, queued
    # night/durable execution, serving a model, telemetry
    # export, devqa webhook/share, eval proposal apply and
    # trained-model activation, engineering chain subprocess
    # runs, crew/team worker restarts, agent steer/resume,
    # reminder fan-out sends, planted approval questions, and
    # bulk memory/knowledge rewrites. Ordinary phone use
    # (chat, one approval, an armed workflow, sending its own
    # email draft) stays ordinary.
    (_MUT, re.compile(r"^/notifications/gotify(/|$)"),
     "change notification channels"),
    (_MUT, re.compile(r"^/code-agent/workspace/file$"),
     "write workspace files"),
    (_MUT, re.compile(
        r"^/(artifacts/import-external|knowledge/ingest-url|"
        r"research/pixel-read)$"),
     "fetch arbitrary addresses into your data"),
    (_MUT, re.compile(r"^/artifacts/[^/]+/render-check$"),
     "run artifact code in a browser"),
    (_MUT, re.compile(
        r"^/chats/[^/]+/messages/[^/]+/tool-calls/[^/]+/retry$"),
     "re-run saved tool calls"),
    (_MUT, re.compile(r"^/night/(queue|run-due)(/|$)"),
     "queue overnight work"),
    (_MUT, re.compile(r"^/durable-tasks(/|$)"),
     "queue durable tasks"),
    (_MUT, re.compile(r"^/models/[^/]+/serve$"),
     "serve local models"),
    (_MUT, re.compile(r"^/telemetry/export$"),
     "export telemetry"),
    (_MUT, re.compile(
        r"^/devqa/(platform/notifications/webhook|"
        r"chat/presets/share)$"),
     "set notification webhooks or share presets"),
    (_MUT, re.compile(
        r"^/eval-suites/[^/]+/proposals/[^/]+/"
        r"(apply|rollback)$"),
     "apply eval changes"),
    (_MUT, re.compile(
        r"^/eval-depth/trained-models/[^/]+/activate$"),
     "activate trained models"),
    (_MUT, re.compile(
        r"^/engineering/[^/]+/chain/"
        r"(tasks/[^/]+/run|bugs/[^/]+/fix|review/[^/]+/fix)$"),
     "run engineering chain tasks"),
    (_MUT, re.compile(
        r"^/(crew/runs/[^/]+/monitor/[^/]+/restart|"
        r"teams/retry-agent|teams/[^/]+/monitor/[^/]+/restart)$"),
     "restart team workers"),
    (_MUT, re.compile(
        r"^/(agent/runtime/(branches/[^/]+/resume|"
        r"runs/[^/]+/steer)|background-turns/[^/]+/steer)$"),
     "steer or resume agent runs"),
    (_MUT, re.compile(
        r"^/(calendar/reminders/run|life/reminders/notify-due)$"),
     "fire reminder notifications"),
    (_MUT, re.compile(r"^/approvals/questions$"),
     "plant approval questions"),
    (_MUT, re.compile(
        r"^/(memory/consolidate|knowledge/(seed|reindex))$"),
     "rewrite saved data in bulk"),
    # RAI-C: wider doors than a PAT in the same classes —
    # knowledge/extract fetches an arbitrary page and indexes
    # it (the crawl twin), skills/import/preview fetches a
    # repo server-side (the install twin), eval run/evaluate/
    # apply is attestation + bulk spend, and benchmark/batch-
    # inference/media-graph/podcast-render/chunked-TTS are
    # bulk engine spend in one request. Ordinary chat and
    # single reads stay ordinary.
    (_MUT, re.compile(r"^/knowledge/extract$"),
     "fetch web pages into your knowledge"),
    (_MUT, re.compile(r"^/skills/import/preview$"),
     "import or install skills"),
    (_MUT, re.compile(
        r"^/eval-suites/[^/]+/(run|proposals/[^/]+/"
        r"(evaluate|apply))$"),
     "run or apply evaluations"),
    (_MUT, re.compile(
        r"^/(models/(benchmark|batch-inference)|media/graph/run|"
        r"podcasts/[^/]+/render|voice/tts/chunked)$"),
     "run bulk model or media work"),
    # RAI judge: wider doors than a PAT in the same classes —
    # skills execute/chain is the skill-run twin, ledger
    # improvement apply/rollback and eval task/eval-loop
    # run/approve are the eval-apply twin, trained-model
    # training and visual benchmark are bulk spend, memory
    # sweep/re-embed and code-map refresh are bulk rewrites,
    # workflow external test probes an arbitrary address, run
    # resume/restore and media/data-analysis retry/rerun
    # re-execute saved work, notebook deep-research and voice
    # audiobook/dub are bulk engine spend, and agent/team/
    # memory import plants authority or bulk data. Ordinary
    # chat, one approval, an armed workflow and sending its
    # own email draft stay ordinary.
    (_MUT, re.compile(r"^/skills/(execute|chain)$"),
     "run skills"),
    (_MUT, re.compile(
        r"^/ledgers/improvement/proposals/[^/]+/"
        r"(apply|rollback)$"),
     "apply improvement changes"),
    (_MUT, re.compile(
        r"^/(evals/tasks/[^/]+/(run|approve)|"
        r"distribution/eval-loop/datasets/[^/]+/(run|approve))$"),
     "run or approve evaluations"),
    (_MUT, re.compile(
        r"^/eval-depth/(trained-models/train|visual-benchmark)$"),
     "train models or run bulk benchmarks"),
    (_MUT, re.compile(
        r"^/(memory/(sweep|embedding-reembed|import)|"
        r"knowledge/code-map/refresh)$"),
     "rewrite saved data in bulk"),
    (_MUT, re.compile(r"^/workflows/external/test$"),
     "probe arbitrary addresses"),
    (_MUT, re.compile(r"^/runs/[^/]+/(resume|restore)$"),
     "resume or restore old runs"),
    (_MUT, re.compile(
        r"^/(media-jobs/[^/]+/retry|"
        r"data-analysis/runs/[^/]+/rerun)$"),
     "re-run saved work"),
    (_MUT, re.compile(
        r"^/(notebooks/[^/]+/deep-research|"
        r"voice/(audiobook|dub))$"),
     "run bulk research or voice work"),
    (_MUT, re.compile(r"^/(agents|teams)/import$"),
     "import agents or teams"),
    # RAJ-A: wider doors than a PAT in the same classes —
    # credential listing spelled as a read, stored-key
    # refresh/probe GETs, bulk imports (the agent/team/memory
    # import twin), agent-version restore, proposal
    # approve/reject attestation, trained-model delete/patch,
    # media rerun, notebook seed, routing/model-skill
    # authority, skill stack-install/verify/audit/pin, devqa
    # service checks and workflow resume, engineering
    # converge/verify, code-graph builds, skill-registry
    # refresh, HF inspect, quota refresh and run verify.
    # Ordinary chat, one approval, an armed workflow, undo
    # and sending its own email draft stay ordinary.
    (_ANY, re.compile(r"^/security/(api-tokens|totp)(/|$)"),
     "see access keys or sign-in security"),
    (_ANY, re.compile(
        r"^/settings/providers/[^/]+/models/refresh$"),
     "refresh provider models with a saved key"),
    (_ANY, re.compile(
        r"^/(gateway/status|workflows/external/status)$"),
     "probe configured services"),
    (_ANY, re.compile(
        r"^/(knowledge/graph/check|code-graph/files)$"),
     "rebuild the code graph"),
    (_ANY, re.compile(r"^/agent/runtime/drivers(/|$)"),
     "probe programs on this computer"),
    (_MUT, re.compile(
        r"^/(calendar|life|chats|projects|quick-notes|"
        r"diagrams|media)/import$"),
     "import saved data in bulk"),
    (_MUT, re.compile(
        r"^/(eval-depth/corpus/import|"
        r"eval-suites/[^/]+/import-jsonl|"
        r"eval-suites/presets/[^/]+/import|"
        r"design-systems/import-markdown|"
        r"artifacts/import-sheet)$"),
     "import saved data in bulk"),
    (_MUT, re.compile(
        r"^/agents/[^/]+/versions/[^/]+/restore$"),
     "restore agent versions"),
    (_MUT, re.compile(
        r"^/(eval-suites/[^/]+/approve|"
        r"eval-suites/[^/]+/proposals/[^/]+/(approve|reject)|"
        r"ledgers/improvement/proposals/[^/]+/(approve|reject)|"
        r"teams/pipeline/skill-proposals/[^/]+/approve)$"),
     "approve or reject proposals"),
    (_MUT, re.compile(r"^/eval-depth/trained-models/[^/]+$"),
     "change trained models"),
    (_MUT, re.compile(r"^/media/[^/]+/rerun$"),
     "re-run saved work"),
    (_MUT, re.compile(
        r"^/notebooks/[^/]+/transform-library/seed$"),
     "rewrite saved data in bulk"),
    (_MUT, re.compile(
        r"^/routing/(fallback-chain|quota/refresh)$"),
     "change model routing or refresh quota"),
    (_MUT, re.compile(r"^/agents/model-skills(/|$)"),
     "assign skills to models"),
    (_MUT, re.compile(
        r"^/skills/(stack-install|verify|registry-audit)$"),
     "install or verify skills"),
    (_MUT, re.compile(r"^/skills/[^/]+/pin$"),
     "pin skill versions"),
    (_MUT, re.compile(
        r"^/devqa/(platform/services(/[^/]+/check)?|"
        r"workflows/[^/]+/runs/[^/]+/resume)$"),
     "probe services or resume old runs"),
    (_MUT, re.compile(
        r"^/engineering/[^/]+/chain/"
        r"(converge|bugs/[^/]+/verify)$"),
     "run engineering chain checks"),
    (_MUT, re.compile(
        r"^/(code-agent/code-map|knowledge/(packs|"
        r"graph/enrich|code-map/(analysis|change-impact)))$"),
     "rebuild the code graph"),
    (_MUT, re.compile(r"^/agents/registry-freshness/refresh$"),
     "reload skill definitions"),
    (_MUT, re.compile(r"^/models/hf/inspect$"),
     "inspect model downloads"),
    (_MUT, re.compile(r"^/runs/[^/]+/verify$"),
     "verify runs"),
    # RAK-A: account/password doors spelled without /auth,
    # bulk-import and proposal-review twins, trained-model
    # registration and eval-dataset writes, and security/audit
    # reads (runs, downloads, screenshots, allowlist, egress/
    # proof ledgers, chat-share privacy) — a paired phone
    # stops a runaway run (above) but does not read its
    # findings or end the account. Ordinary chat/export of
    # its own chat stays ordinary.
    (_MUT, re.compile(
        r"^/(delete-account|change-password|"
        r"everyday/password|forgot-password|"
        r"reset-password)$"),
     "change the account or password"),
    (_MUT, re.compile(
        r"^/(diagrams/import-ir|"
        r"teams/pipeline/goals/import)$"),
     "import saved data in bulk"),
    (_MUT, re.compile(r"^/review/skill-proposal$"),
     "approve or reject proposals"),
    (_MUT, re.compile(r"^/eval-depth/trained-models$"),
     "change trained models"),
    (_MUT, re.compile(
        r"^/distribution/eval-loop/datasets/[^/]+"
        r"(/cases/[^/]+)?$"),
     "change evaluation datasets"),
    (_ANY, re.compile(r"^/security/(runs|allowlist)(/|$)"),
     "read security runs or findings"),
    (_ANY, re.compile(
        r"^/ledgers/(egress|proof)(/|$)"),
     "read egress or proof records"),
    (_ANY, re.compile(r"^/privacy/chat-shares$"),
     "see shared-chat privacy"),
    # RAK-C: wider doors than a PAT in the same classes —
    # decision confirm / abstention verdict / memory review
    # are attestation twins of proposal approve, and a
    # research-job run is bulk engine spend like
    # deep-research. Ordinary chat stays ordinary.
    (_MUT, re.compile(
        r"^/(decisions/[^/]+/confirm|"
        r"ledgers/abstention/[^/]+/verdict|"
        r"memory/[^/]+/review)$"),
     "confirm decisions or record verdicts"),
    (_MUT, re.compile(r"^/research/jobs/[^/]+/run$"),
     "run bulk research work"),
    # RAL-C: wider doors than a PAT in the same classes —
    # an eval result label / baseline pin / gate verdict
    # and a research plan decide are attestation twins of
    # the verdict/approve doors above (the approved plan
    # is authoritative at run time), and GET voice/egress
    # names configured hosts like the egress ledger.
    # Ordinary chat and single reads stay ordinary.
    (_MUT, re.compile(
        r"^/eval-suites/[^/]+/(baseline|gate|"
        r"results/[^/]+/label)$"),
     "record evaluation verdicts"),
    (_MUT, re.compile(r"^/research/jobs/[^/]+/plan/decide$"),
     "approve research plans"),
    (_ANY, re.compile(r"^/voice/egress$"),
     "read egress records"),
    # RAL judge: minting an offline score run and running
    # the skill gate are attestation twins of the label/
    # gate doors above. Read-only transforms (temperature-
    # fit, research report/slides) stay ordinary.
    (_MUT, re.compile(
        r"^/(eval-suites/[^/]+/score-offline|"
        r"eval-depth/skill-gate)$"),
     "record evaluation verdicts"),
    # RAN-C: editing/deleting the suite itself rewrites/removes
    # the attestation record the doors above protect; reading
    # and creating stay ordinary.
    (frozenset({"PATCH", "DELETE"}), re.compile(
        r"^/eval-suites/[^/]+$"),
     "edit or delete evaluation suites"),
    # RAN judge: deleting a case removes the same record.
    (frozenset({"DELETE"}), re.compile(
        r"^/eval-suites/[^/]+/cases/[^/]+$"),
     "delete evaluation cases"),
    # RAO-C: adding cases (direct or from feedback) and
    # creating/drafting proposals rewrite the same
    # attestation record; reading and creating a suite
    # stay ordinary.
    (_MUT, re.compile(
        r"^/eval-suites/[^/]+/(cases(/from-feedback)?|"
        r"proposals(/draft-from-failures)?)$"),
     "add evaluation cases or proposals"),
    # RAO judge: editing/deleting one case or proposal
    # rewrites/removes the same attestation record.
    (frozenset({"PUT", "PATCH", "DELETE"}), re.compile(
        r"^/eval-suites/[^/]+/(cases|proposals)/[^/]+$"),
     "edit or delete evaluation cases or proposals"),
    # RAP-C: exporting a whole suite/run (prompts + expected
    # answers) is the export twin every other export door
    # refuses; single reads and creating a suite stay
    # ordinary.
    (_ANY, re.compile(
        r"^/eval-suites/[^/]+/(export|runs/[^/]+/export)$"),
     "export evaluation suites or runs"),
    # RAQ-C: exporting the whole code graph is the same
    # whole-store export twin, and the phone spelling also
    # triggers the graph build the code-graph/files door
    # already refuses; ordinary code-graph reads stay.
    (_ANY, re.compile(r"^/code-graph/export$"),
     "export the whole code graph"),
    # RAR-C: exporting a whole project or a workflow run
    # with its audit trail is the same whole-store export
    # twin; single chat/media/design exports stay ordinary.
    (_ANY, re.compile(
        r"^/(projects/[^/]+/export|"
        r"workflows/[^/]+/runs/[^/]+/export)$"),
     "export a whole project or workflow run"),
    # RAS-A: personalization PUT plants custom CSS, prompts
    # and location — the settings-blob sensitive-keys twin a
    # PAT already could not use; a paired phone could.
    (frozenset({"PUT"}), re.compile(r"^/user/personalization$"),
     "change custom CSS, prompts or location settings"),
    # RAS-C: wider doors than a PAT in the same classes —
    # the config audit, the provider list (stored-key
    # presence) and advisor providers, and the abstention/
    # improvement ledgers (reads, mining and creating
    # proposals; apply/verdict were already refused).
    # Ordinary search/chat/single exports stay ordinary.
    (_ANY, re.compile(r"^/config-audit$"),
     "read the config audit"),
    (_ANY, re.compile(r"^/(providers|models/advisor/providers)$"),
     "see provider and saved-key status"),
    (_ANY, re.compile(r"^/ledgers/(abstention|improvement)(/|$)"),
     "read or change audit ledgers"),
    # RAS judge: wider doors than a PAT in the same classes
    # — voice/image status probes, skill scans/audits,
    # archive-review, ollama modelfile probe, security-
    # review scan/poc-run, voice engine test, motion
    # engines. Ordinary chat/search/single exports stay.
    # RAT-C: wider doors than a PAT in the same classes —
    # connector health and decision/llama/local/voice engine
    # status probes (the voice/status twin above).
    (_ANY, re.compile(
        r"^/(connectors/[^/]+/health|decisions/engines|"
        r"models/(llama-cpp/status|local-engines)|"
        r"voice/engine)$"),
     "probe configured services or engines"),
    (_ANY, re.compile(
        r"^/(voice/status|image/status|skills/(checks|lock|"
        r"config-audit|registry-audit|discover)|"
        r"privacy/archive-review|models/ollama/.+/modelfile|"
        r"security-review/(scan|poc-run)|voice/engine/test|"
        r"motion/engines)$"),
     "probe engines, scan skills or read audit records"),
    # RAT-A: creating an eval dataset from feedback, opening
    # a code-agent browser pane, planting an SSH machine
    # (host+key path), mining improvement proposals and
    # clearing inaccessible-model flags are owner-session
    # authority like the doors above; reads, dry-run plans
    # and ordinary chat stay ordinary.
    (_MUT, re.compile(
        r"^/(distribution/eval-loop/datasets|"
        r"code-agent/depth/(panes|machines)|"
        r"ledgers/improvement/mine|"
        r"models/inaccessible/clear)$"),
     "create eval datasets, browser panes or SSH machines, "
     "mine proposals or clear model flags"),
    # RAU-A: pinning/unpinning a skill pack is the skill-pin
    # execution-config door in pack spelling, and a skill
    # bootstrap runs its declared command once approved — a
    # paired phone could create and decide its own approval,
    # so host code execution by another name. Deciding one
    # ordinary approval stays ordinary.
    (_MUT, re.compile(r"^/skills/packs/[^/]+/pin$"),
     "pin skill pack versions"),
    (_MUT, re.compile(r"^/skills/[^/]+/bootstrap$"),
     "run skill bootstrap commands"),
)


def _normalise_api_path(path: str) -> str:
    """Strip the /api or /api/v1 mount prefix; keep the route path.

    RAB-C judge: decide on the canonical spelling, like the PAT
    floor (FIX11-SEC). ``/api/./hunt-campaigns/...`` and
    ``/api//devices/...`` read as different paths here than at
    a resolving router/proxy, so every paired refusal could be
    spelled around. Dot segments resolved, duplicate slashes
    collapsed (posixpath, stdlib only — no backend import)."""
    # RAV-A: unreserved percent-escapes are the same
    # character to a resolving router (the http_path twin);
    # reserved %2F stays one literal segment.
    raw = re.sub(
        r"%([0-9A-Fa-f]{2})",
        lambda m: chr(int(m.group(1), 16))
        if chr(int(m.group(1), 16)).isalnum()
        or chr(int(m.group(1), 16)) in "-._~"
        else m.group(0), path.split("?", 1)[0])
    clean = posixpath.normpath(raw or "/")
    while clean.startswith("//"):
        clean = clean[1:]
    if not clean.startswith("/"):
        clean = "/" + clean
    for prefix in ("/api/v1", "/api"):
        if clean == prefix:
            return "/"
        if clean.startswith(prefix + "/"):
            return clean[len(prefix):]
    return clean


def paired_device_refusal(method: Any, path: Any) -> str | None:
    """Plain reason a paired device is refused, or None if allowed.

    Fail closed on junk input. The reason completes the sentence
    "A paired phone cannot …".
    """
    if not isinstance(method, str) or not isinstance(path, str) \
            or not path:
        return "do that"
    verb = method.upper()
    route = _normalise_api_path(path)
    # RAD-C: cancelling/pausing a security browser run only
    # removes authority (the computer-control stop precedent; a
    # PAT already could) — a paired phone must be able to stop
    # a runaway run. Resume/run/approve stay refused below.
    if verb == "POST" and re.match(
            r"^/security/runs/[^/]+/browser/(cancel|pause)$", route):
        return None
    for methods, pattern, reason in _PAIRED_REFUSALS:
        if methods is not None and verb not in methods:
            continue
        if pattern.search(route):
            return reason
    return None


def paired_device_allows(method: Any, path: Any) -> bool:
    """False when a paired-device token must be refused this request."""
    return paired_device_refusal(method, path) is None


def workflow_send_authorized(definition: Any, ack: Any) -> bool:
    """SB-02 execution-time law: send steps may fire only under an
    acknowledgement bound to the exact current send effects.

    No send effects -> nothing to authorize. Missing/wrong/stale
    ack (definition edited since arming, legacy armed row with no
    stored ack, agent-armed without the owner's effect ack) fails
    closed. ``definition`` must already be subgraph-expanded by the
    caller so nested send steps are visible."""
    if not workflow_send_effects(definition):
        return True
    if not isinstance(ack, str) or len(ack) != 64:
        return False
    return ack == workflow_effect_binding(definition).binding_hash


def workflow_send_refusal(definition: Any) -> str:
    """Plain-language refusal naming the exact send effects."""
    binding = workflow_effect_binding(definition)
    return (
        "This workflow can send things by itself: "
        f"{binding.summary}. It has no owner approval for exactly "
        "those steps, so nothing was sent. Open the workflow, "
        "switch it on, and confirm those exact steps first "
        f"(effect_ack_hash: {binding.binding_hash}).")
