# FIX28-D — security / Jarvis / reliability (worker D)

Base `cae3ac40`, branch `fix28-d`. No new features, no push.
5 defect groups found by probing the FIX27-hardened surfaces for
the sibling shapes each rule had not learned; all fixed with
regression pins in `tests/test_fix28_security.py`.

1. **PAT/session doors** — `pixelRagEnabled` (document-image
   indexing; the `webSearchEnabled` privacy twin) and
   `voiceAutoSpeak` / `voiceAutoSend` / `browserVoiceOutput`
   (Jarvis speaks aloud / auto-sends voice transcripts; telling
   spoken-rules and send precedents) were admin-lite PAT-writable
   in the settings blob; `browser_voice_output` was the same side
   door on the personalization route (input was already
   session-only). `POST /life/reminders/notify-due` was the
   unblocked twin of the FIX27-blocked calendar reminders/run.
2. **Destructive bash** — `rm -rf /.*`, `/etc/.*`, `~/.*`,
   `$HOME/.*`, `/home/<user>/.*` (every dotfile under a protected
   root, `.ssh`/`.config` included), any deep path ending in
   `/..` (`/home/<user>/Documents/..` is the home directory;
   only single-segment `sub/..` was known), `chmod -R` on
   `/home/<user>/.`, `find <root> -exec rm` (the `-delete`
   spelling), `truncate` onto a device, and `mke2fs`/`mkswap`
   were only ask-tier (automatic policy allowed them). Scoped
   paths (`./build`, `/tmp/x`, `find ./build -exec rm`) unchanged.
3. **Secret scrub (both mirrored lists)** — mfa/totp/
   authentication/sms/whatsapp/email code, lock code (door/gate/
   alarm were known), session cookie in "is" form,
   recovery/security/license/activation/product/serial key
   labels, and magic/reset/verify/auth link path tokens (the
   invite/share precedent) rode through `redact_secrets_and_pii`
   and `redact_error_message`. Benign sentences ("mfa code is
   required", "recovery key is stored safely") survive.
4. **Approval preview keys** — `access_key`, `recovery_key`,
   `mfa_code`, `lock_code`, `pem`, `seed`, `driving_license`,
   `date_of_birth` and siblings rode through the tray/hook/
   journal scrubber (their text labels were scrubbed in
   FIX27/FIX28; the key list had not learned them).
   `author`/`monkey`/`client_id`/`public_key` stay readable.
5. **Voice approval** — `generate_key`/`recovery_key`/`ssh_key`
   and other `*_key` compounds, plus 2fa/totp/mfa/ssh/gpg nouns
   and trust/enroll/owner verbs (`turn_off_2fa`, `add_totp`,
   `trust_device`, `make_owner`), were voice-approvable.
   Ordinary creates/reads stay voice-approvable.

Checked and held (no change): SSRF guard (IPv4-mapped IPv6,
hex/decimal loopback spellings all refused; pinned fetch),
undo-journal exactly-once CAS claim, tool-call retry
(read-only gate), workflow/agent version restore PAT guards,
run-trigger enable/webhook PAT guard, chat-share nonce without
signature, debate/media-graph/research run doors (spend-only;
admin-lite already spends via chat).
