"""
memory/defense.py — Batch 9: retain-time PII/secret scan (the observation ledger
"Memory Defense" pattern, Sangam-native).

Runs BEFORE a fact, observation, or markdown note is stored. It never
calls a model and never invents content:

- ``allow``  — no sensitive pattern found; store as-is.
- ``redact`` — a low-severity pattern (e.g. an e-mail address) was
  found; the caller stores the redacted text and the finding list.
- ``block``  — a high-severity pattern (private key, token-like
  credential) was found; the caller must refuse the write.

Patterns reuse the vocabulary of ``contracts.redact_error_message``
(API-key/token/password shapes) plus private-key and bearer-token
shapes. This is a heuristic guard, not a guarantee: it catches
common accidental pastes, it does not prove text secret-free.
"""
from __future__ import annotations

import fnmatch
import re

# (name, pattern, severity) — severity "block" refuses the write,
# "redact" replaces the match with [REDACTED] and lets it through.
_PATTERNS: list[tuple[str, re.Pattern, str]] = [
    # P51B3-C: PGP's header ends "PRIVATE KEY BLOCK-----" — the
    # bare form never matched it, so a PGP private key was stored.
    ("private_key", re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----"), "block"),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/=]{20,}"), "block"),
    ("api_key_assignment", re.compile(
        r"(?i)(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*"
        r"['\"]?[A-Za-z0-9\-._~+/=]{16,}['\"]?"), "block"),
    ("aws_key", re.compile(r"AKIA[0-9A-Z]{16}"), "block"),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "block"),
    # D-STAB3-1/D-STAB3-2: same coverage as the canonical response_events
    # set (this list stays separate — it needs (name, severity) metadata
    # and block-vs-redact semantics the canonical list does not carry).
    ("openai_key", re.compile(r"sk-[A-Za-z0-9\-_]{20,}"), "block"),
    ("anthropic_key", re.compile(r"sk-ant-[A-Za-z0-9\-_]{20,}"), "block"),
    ("google_key", re.compile(r"AIza[A-Za-z0-9\-_]{35,}"), "block"),
    # P51B2-C: Sangam's own enc:v1: stored-secret form.
    ("stored_secret", re.compile(r"enc:v1:[A-Za-z0-9_\-]{40,}={0,2}"),
     "block"),
    ("nvidia_key", re.compile(r"nvapi-[A-Za-z0-9\-_]{20,}"), "block"),
    ("together_key", re.compile(r"tgp_v1_[A-Za-z0-9\-_]{20,}"), "block"),
    ("groq_key", re.compile(r"gsk_[A-Za-z0-9\-_]{20,}"), "block"),
    ("openrouter_key", re.compile(r"sk-or-v1-[A-Za-z0-9\-_]{20,}"), "block"),
    ("github_fine_token", re.compile(r"github_pat_[A-Za-z0-9_]{20,}"), "block"),
    ("slack_token", re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "block"),
    ("huggingface_token", re.compile(r"hf_[A-Za-z0-9]{20,}"), "block"),
    ("gitlab_token", re.compile(r"glpat-[A-Za-z0-9\-_]{20,}"), "block"),
    ("jwt", re.compile(r"eyJ[a-zA-Z0-9\-_]{10,}\.eyJ[a-zA-Z0-9\-_]{10,}\.[a-zA-Z0-9\-_]{10,}"), "block"),
    # P17-PERF: lookbehind anchors at the local-part run start;
    # without it a 50k-char run with no @ took ~3.1 s to scan.
    ("email", re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
     "redact"),
    # P8-MEM-1 expansion: more token shapes (block) and common PII
    # shapes (redact). Still heuristic — see module docstring.
    ("stripe_key", re.compile(r"[sr]k_(live|test)_[A-Za-z0-9]{16,}"), "block"),
    ("sendgrid_key", re.compile(r"SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}"), "block"),
    ("npm_token", re.compile(r"npm_[A-Za-z0-9]{30,}"), "block"),
    ("pypi_token", re.compile(r"pypi-[A-Za-z0-9_-]{30,}"), "block"),
    ("discord_token", re.compile(r"[MN][A-Za-z0-9_-]{23,}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}"), "block"),
    # P51B3-C: canonical telegram shape is AA + 30ish; the exact
    # {35} here missed real-length bot tokens.
    ("telegram_token", re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"),
     "block"),
    # P51B3-C parity with the canonical scrub list: these shapes
    # were redacted from logs/errors but stored whole in memory —
    # labelled secrets (colon/JSON/"is" forms; the value must
    # contain a digit so "password is required" survives), URL
    # userinfo passwords, Basic auth, session cookies, OTPs and
    # the provider prefixes added to the canonical list since
    # this one was written.
    ("labelled_secret", re.compile(
        r"(?i)(?<![A-Za-z0-9_])[\"']?(?:[a-z]{1,24}[_-])?"
        r"(?:api[_-]?key|secret[_-]?access[_-]?key|secret[_-]?key|"
        r"access[_-]?key|accountkey|password|passwd|passphrase|"
        r"secret|token|credential)[\"']?\s*[:=]\s*[\"']?"
        # 16-char floor: D-OPT9-10 pinned decision (short human
        # passwords in notes are a deliberate storage choice).
        r"(?=[^\s,'\";]*\d)[^\s,'\";]{16,}"), "block"),
    ("labelled_secret_prose", re.compile(
        r"(?i)\b(?:password|passwd|passphrase|api[ _-]?key|"
        r"access[ _-]?token|client[ _-]?secret|secret|token)"
        r"\s+is\s*[:=]?\s+(?=[^\s]*\d)[^\s]{16,}"), "block"),
    ("url_userinfo_password", re.compile(
        r"://[^/\s:@]+:[^/\s@]+@|://:[^/\s@]+@"), "block"),
    ("basic_auth", re.compile(r"(?i)\bbasic\s+[A-Za-z0-9+/=]{8,}"),
     "block"),
    ("session_cookie", re.compile(
        r"(?i)\b(?:sangam_session|sangam_csrf|session_id|sessionid|"
        r"connect\.sid|laravel_session|flask_session|PHPSESSID)"
        r"\s*=\s*[^\s;,]{8,}"), "block"),
    ("otp_code", re.compile(
        r"(?i)\b(?:otp|totp|pin|passcode|verification code|"
        r"one[- ]time code)\s+(?:is\s*[:=]?\s+)?\d{4,8}\b"), "block"),
    ("slack_app_token", re.compile(r"xapp-[A-Za-z0-9-]{10,}"), "block"),
    ("stripe_webhook_secret", re.compile(r"whsec_[A-Za-z0-9]{16,}"),
     "block"),
    ("notion_token", re.compile(
        r"\bntn_[A-Za-z0-9]{20,}\b|\bsecret_[A-Za-z0-9]{32,}\b"),
     "block"),
    ("supabase_token", re.compile(r"\bsbp_[A-Za-z0-9]{20,}\b"), "block"),
    ("linear_token", re.compile(r"\blin_(?:api|oauth)_[A-Za-z0-9]{20,}\b"),
     "block"),
    ("vault_token", re.compile(r"\bhv[sb]\.[A-Za-z0-9_-]{20,}"), "block"),
    ("xai_key", re.compile(r"\bxai-[A-Za-z0-9_-]{20,}"), "block"),
    ("sangam_token", re.compile(
        r"\bsg_(?:pat|page|embed)_[A-Za-z0-9_-]{16,}"), "block"),
    ("twilio_key", re.compile(r"\bSK[0-9a-f]{32}\b"), "block"),
    ("mailgun_key", re.compile(r"\bkey-[0-9a-f]{32}\b"), "block"),
    # P51B4-C parity with the canonical scrub list: these bare
    # shapes were redacted from logs/errors but stored whole in
    # memory (the P51B3-C labelled/provider sweep's next twins).
    # High-confidence prefixes/URLs only — the D-OPT9-10
    # 16-char floor for human passwords above is unchanged.
    ("google_oauth_token", re.compile(
        r"\bya29\.[A-Za-z0-9_-]{10,}|\bGOCSPX-[A-Za-z0-9_-]{10,}"
        r"|\b1//[A-Za-z0-9_-]{20,}"), "block"),
    ("docker_pat", re.compile(r"\bdckr_pat_[A-Za-z0-9_-]{10,}"),
     "block"),
    ("shopify_token", re.compile(
        r"\bshp(?:at|pa|ss|ca)_[A-Fa-f0-9]{16,}"), "block"),
    ("aws_session_key", re.compile(
        r"\b(?:ASIA|ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|"
        r"ASCA)[0-9A-Z]{16}\b"), "block"),
    ("replicate_token", re.compile(r"\br8_[A-Za-z0-9]{20,}"),
     "block"),
    ("perplexity_key", re.compile(r"\bpplx-[A-Za-z0-9_-]{20,}"),
     "block"),
    ("age_secret_key", re.compile(r"AGE-SECRET-KEY-1[A-Z0-9]{20,}"),
     "block"),
    ("tailscale_key", re.compile(
        r"\btskey-(?:api|auth|client)-[A-Za-z0-9_-]{10,}"), "block"),
    ("nostr_secret", re.compile(r"\bnsec1[023456789acdefghjklmnpqrstuvwxyz]{20,}"),
     "block"),
    ("bip32_xprv", re.compile(r"\bxprv[1-9A-HJ-NP-Za-km-z]{50,}"),
     "block"),
    ("password_hash", re.compile(
        r"\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}"
        r"|\$argon2(?:id|i|d)\$[^\s]{10,}"
        r"|\$(?:1|5|6|y|apr1|sha1)\$[^\s:$]{1,64}\$"
        r"[./A-Za-z0-9]{10,}"), "block"),
    ("webhook_url", re.compile(
        r"hooks\.slack\.com/(?:services|triggers)/"
        r"[A-Za-z0-9/-]{10,}"
        r"|discord(?:app)?\.com/api/webhooks/\d+/"
        r"[A-Za-z0-9_-]{10,}"), "block"),
    ("cookie_header", re.compile(
        r"(?i)(?:set-)?cookie\s*:\s*[^\r\n]{8,}"), "block"),
    ("share_link_token", re.compile(r"/shared/[A-Za-z0-9_-]{16,}"),
     "block"),
    # P51B5-C parity with the canonical scrub list: the next
    # slice of bare provider shapes redacted from logs/errors
    # but stored whole in memory. High-confidence prefixes
    # only, same lengths as the canonical patterns.
    ("canonical_provider_token", re.compile(
        r"\bsb_secret_[A-Za-z0-9_-]{20,}"
        r"|\bre_[A-Za-z0-9_-]{24,}"
        r"|\bfigd_[A-Za-z0-9_-]{20,}"
        r"|\bdo[por]_v1_[A-Za-z0-9]{32,}"
        r"|\b(?:fo1|rnd|nfp|cfat)_[A-Za-z0-9_-]{20,}"
        r"|\btvly-(?:dev-)?[A-Za-z0-9_-]{20,}"
        r"|\bjina_[A-Za-z0-9_-]{20,}"
        r"|\bfc-[0-9a-f]{32}\b"
        r"|\bfw_[A-Za-z0-9]{20,}"
        r"|\bpcsk_[A-Za-z0-9_-]{20,}"
        r"|\bsk_car_[A-Za-z0-9_-]{16,}"
        r"|\bglsa_[A-Za-z0-9_-]{20,}"
        r"|\bAT(?:ATT|CTT)3xFfG[A-Za-z0-9][A-Za-z0-9_-]{20,}"
        r"|\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|\bAQ\.[A-Za-z0-9_-]{20,}"
        r"|\bdapi[0-9a-f]{32}\b"
        r"|\bxkeysib-[A-Za-z0-9_-]{20,}"
        r"|\bphx_[A-Za-z0-9_-]{20,}"
        r"|\bsdk-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        r"|\bsecret-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        # P51B8-C parity: Neon/Cloudflare-user/Square/Spaces/
        # Alibaba/Tencent shapes and the telegram bot<id>:
        # form were redacted from logs/errors but stored whole.
        r"|\bnapi_[A-Za-z0-9_-]{20,}"
        r"|\bcf(?:ut|oat)_[A-Za-z0-9_-]{20,}"
        r"|\bEAAA(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{30,}"
        r"|\bDO00[A-Z0-9]{16,}"
        r"|\bLTAI[A-Za-z0-9]{12,}"
        r"|\bAKID[A-Za-z0-9]{16,}"
        r"|\bbot\d{8,10}:AA[A-Za-z0-9_-]{30,}"
        r"|\bEAA(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}"
        # P51B10-E parity: Razorpay/WooCommerce/Paddle/
        # Sentry/FCM shapes were stored whole.
        r"|\brzp_(?:live|test)_[A-Za-z0-9]{10,}"
        r"|\b(?:ck|cs)_(?:live|test)_[A-Za-z0-9]{16,}"
        r"|\bpdl_(?:live|sdbx)_apikey_[A-Za-z0-9_-]{20,}"
        r"|\bsntry[us]_[A-Za-z0-9_-]{32,}"
        r"|\bAAAA[A-Za-z0-9_-]{7}:APA91b[A-Za-z0-9_-]{20,}"
        # P51B11-E parity: Checkout/Cashfree/Mollie-test/
        # Bitbucket shapes were stored whole.
        r"|\bsk_sbox_[A-Za-z0-9]{16,}"
        r"|\bcfsk_ma_(?:prod|test)_[A-Za-z0-9]{16,}"
        r"|\btest_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|\bATBB[A-Za-z0-9]{20,}"
        # P51B12-E parity: Square sq0atp/sq0csp, Braintree
        # access_token$production$, Telnyx KEY<hex>, Mollie
        # live_ and bare sk_<40> were redacted from
        # logs/errors but stored whole in memory.
        r"|sq0(?:atp|csp)-[A-Za-z0-9_\-]{16,}"
        r"|access_token\$[A-Za-z0-9$._\-]{10,}"
        r"|\bKEY[0-9A-Fa-f]{48,}"
        r"|\blive_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|\bsk_[A-Za-z0-9]{40,}"
        # P51B13-E parity: LangSmith lsv2_, Doppler dp.*,
        # Fly macaroon, GitLab gldt- and Mailchimp
        # <32hex>-us<dc> were redacted from logs/errors
        # but stored whole in memory.
        r"|\blsv2_(?:pt|sk)_[0-9a-f_]{20,}"
        r"|\bdp\.(?:st|sa|pt|ct|scim|audit)\.[A-Za-z0-9._\-]{20,}"
        r"|\bFlyV1\s+fm[12]_[A-Za-z0-9_\-]{16,}"
        r"|\bgldt-[A-Za-z0-9_\-]{16,}"
        r"|\b[0-9a-f]{32}-us\d{1,2}\b"
        # P51B14-E parity: Adyen AQE, Alpaca PK, Brave BSA,
        # OneSignal os_v2_app_ and Flagsmith ser. rode
        # through every list; Ghost id:secret, Voyage pa-,
        # PlanetScale pscale_ and New Relic NRAK- were
        # redacted from logs/errors but stored whole here.
        r"|\bAQE(?=[A-Za-z0-9+/=_-]*\d)[A-Za-z0-9+/=_-]{40,}"
        r"|\bPK(?=[A-Z0-9]*\d)[A-Z0-9]{16,}\b"
        r"|\bBSA(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"
        r"|\bos_v2_app_[A-Za-z0-9_-]{20,}"
        r"|\bser\.(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{24,}"
        r"|\b[0-9a-f]{24}:[0-9a-f]{64}\b"
        r"|\bpa-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        r"|\bpscale_(?:tkn|pw|oauth)_[A-Za-z0-9_-]{20,}"
        r"|\bNR(?:AK|AA)-[A-Z0-9]{20,}"
        # P51B15-E parity: Apify/Honeycomb/LaunchDarkly
        # sdk-<uuid>/Dropbox sl./dbt/Luma/Instagram/
        # Browserbase rode through every list; WooCommerce
        # ck_/cs_<40hex>, HubSpot pat-na and PubNub
        # pub/sub/sec-c were redacted from logs/errors but
        # stored whole here.
        r"|\bapify_api_[A-Za-z0-9_-]{20,}"
        r"|\bhc(?:aik|axi)_[A-Za-z0-9_-]{20,}"
        r"|\bsdk-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bsl\.(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{40,}"
        r"|\bdbt[cu]_[A-Za-z0-9_-]{20,}"
        r"|\bluma-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bIGQVJ[A-Za-z0-9_-]{20,}"
        r"|\bbb_live_[A-Za-z0-9_-]{16,}"
        r"|\b(?:ck|cs)_[0-9a-f]{40}\b"
        r"|\bpat-(?:na|eu|ap)\d-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        # P51B16-E parity: the b16 shapes (Klaviyo pk_,
        # Airtable, MailerSend, Trello, Typeform, Zoho,
        # Intercom, Square, PayPal, Discord) rode through
        # every list; Matrix syt_, Heroku HRKU-, Asana 1/,
        # GitLab glrt/glsoat and Modal ak-/as- were redacted
        # from logs/errors but stored whole / gate-passed.
        r"|\bpk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32,}"
        r"|\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|\bkey(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])[A-Za-z0-9]{14}\b"
        r"|\bmlsn\.[0-9a-f]{64}\b"
        r"|\bATTA[0-9a-f]{64}\b"
        r"|\btfp_[A-Za-z0-9_\-]{20,}"
        r"|\b1000\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}"
        r"|\bdG9rOi0[A-Za-z0-9_\-]{20,}"
        r"|\bsq0atp-[A-Za-z0-9_\-]{20,}"
        r"|\bE21AA[A-Za-z0-9_\-]{20,}"
        r"|\b(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,28}\.[A-Za-z0-9_\-]{6}\.[A-Za-z0-9_\-]{27,}"
        r"|\bsyt_[A-Za-z0-9_\-]{20,}"
        r"|HRKU-[0-9a-fA-F\-]{20,}"
        r"|\b1/\d{10,}:[0-9a-f]{32}\b"
        r"|\bgl(?:pat|dt|soat|rt|cbt|agent|wt|oas)-[A-Za-z0-9_\-]{16,}"
        r"|\b(?:ak|as)-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{24,}"
        # P51B17-E parity: the b17 shapes (Grafana eyJr,
        # crates cio, NuGet oy2, X AAAA..%3D, LinkedIn
        # AQV/AQW, api-<hex>, Infisical st., Buildkite
        # bkua_, CircleCI CCIPAT_, Sonar sq[apu]_, Okta
        # 00<40>, Stytch secret-token-, Courier pk_prod_,
        # OneSignal os_v2_org_, SignalWire PT<hex>, legacy
        # FCM, key_<hex>, Appwrite standard_, Sanity
        # sk<100+>, Wix IST.eyJ, WakaTime waka-, Asana
        # 0//2/, Ably, fal, Unleash, sk_<32 mixed>,
        # Evernote) rode through every list or were stored
        # whole here.
        r"|\b(?:pub|sub|sec)-c-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\beyJrIjoi[A-Za-z0-9_\-]{20,}"
        r"|\bcio(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{32}\b"
        r"|\boy2(?=[a-z0-9]*\d)[a-z0-9]{43}\b"
        r"|\bAAAA[A-Za-z0-9_\-]{20,}%3D[A-Za-z0-9_\-]{4,}"
        r"|\bAQ[VW](?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40,}"
        r"|\bapi-[0-9a-f]{32,}\b"
        r"|\bst\.[0-9a-f]{32}\.[0-9a-f]{16}\.[0-9a-f]{32}\b"
        r"|\bbkua_[0-9a-f]{32,}\b"
        r"|\bCCIPAT_[A-Za-z0-9_\-]{20,}"
        r"|\bsq[apu]_[0-9a-f]{32,}\b"
        r"|\b00(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{40}\b"
        r"|\bsecret-token-(?:test|live)-[A-Za-z0-9_\-]{16,}"
        r"|\bpk_(?:prod|test)_[A-Za-z0-9]{24,}"
        r"|\bos_v2_org_[A-Za-z0-9_\-]{20,}"
        r"|\bPT[0-9a-f]{32}\b"
        r"|\bAAAA[A-Za-z0-9_\-]{7,}:APA91b[A-Za-z0-9_\-]{20,}"
        r"|\bkey_[0-9a-f]{32,}\b"
        r"|\bstandard_[0-9a-f]{64}\b"
        r"|\bsk(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{100,}\b"
        r"|\bIST\.eyJ[A-Za-z0-9_\-]{20,}"
        r"|\bwaka_[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b[0-2]/\d{10,}:[0-9a-f]{32}\b"
        r"|\b[A-Za-z0-9]{6}\.[A-Za-z0-9]{6}:[A-Za-z0-9_\-]{20,}"
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:[0-9a-f]{32,}\b"
        r"|\b[\w\-]+:(?:production|development)\.[0-9a-f]{32,}\b"
        r"|\bsk_(?=[A-Za-z0-9]*\d)(?=[A-Za-z0-9]*[A-Z])(?=[A-Za-z0-9]*[a-z])[A-Za-z0-9]{32,}\b"
        r"|\bS=s\d+:U=[A-Za-z0-9]+:E=[0-9a-f]+:C=[0-9a-f]+:P=\d+:A=[\w\-]+:V=\d+:H=[0-9a-f]{32,}\b"
        # P51B18-E parity: the b18 shapes (Scaleway
        # SCWSECRET-, New Relic NRAK-, Dynatrace dt0c01.,
        # Airtable pat, WooCommerce ck_/cs_, Sourcegraph
        # sgp_, Harness pat., Cloudflare v1.0-) rode
        # through every list; Contentful CFPAT-, Pulumi
        # pul-, 1Password ops_eyJ, Salesforce 00D..!..
        # and Ghost <hex24>:<hex64> were redacted from
        # logs/errors but stored whole / gate-passed here.
        r"|\bSCWSECRET-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bNRAK-[A-Za-z0-9]{20,}\b"
        r"|\bdt0c01\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{32,}\b"
        r"|\bpat[A-Za-z0-9]{14}\.[0-9a-f]{64}\b"
        r"|\b(?:ck|cs)_[0-9a-f]{32,}\b"
        r"|\bsgp_[0-9a-f]{32,}\b"
        r"|\bpat\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\.[0-9a-f]{16,}\.[0-9a-f]{16,}\b"
        r"|\bv1\.0-[0-9a-f]{32,}-[0-9a-f]{32,}\b"
        r"|\bCFPAT-[A-Za-z0-9_\-]{20,}"
        r"|\bpul-[0-9a-f]{40}\b"
        r"|\bops_eyJ[A-Za-z0-9_\-]{20,}"
        r"|\b00D[A-Za-z0-9]{12,15}![A-Za-z0-9._\-]{20,}"
        r"|\b[0-9a-f]{24}:[0-9a-f]{64}\b"
        # P51B19-E parity: Flutterwave FLWSECK-, Xendit
        # xnd_ secret, Omise skey_, New Relic NRJS-,
        # Mercury mercury_production_, Ably
        # app.key:secret, Azure AccountKey=.
        r"|\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}-X\b"
        r"|\bxnd_(?:development|public)_[A-Za-z0-9]{20,}\b"
        r"|\bskey_(?:live|test)_[A-Za-z0-9]{16,}\b"
        r"|\bNRJS-[0-9a-f]{32,}\b"
        r"|\bmercury_production_[0-9a-f]{32,}\b"
        r"|\b[A-Za-z0-9]{6,}\.[A-Za-z0-9_\-]{4,}:(?=[A-Za-z0-9_\-]*\d)(?=[A-Za-z0-9_\-]*[A-Za-z])[A-Za-z0-9_\-]{16,}\b"
        r"|\bAccountKey=[A-Za-z0-9+/=]{20,}\b"
        # P51B20-E parity: the b20 shapes (PayPal A21AA,
        # MercadoPago APP_USR-, Mercury sandbox, Grafana
        # glc_eyJ, bare Fly fm1_/fm2_, Brevo xsmtpsib-,
        # Amazon amzn/Atza|/Atzr|, Axiom xaat-, tpuf_,
        # pnu_, FLWSECK without -X, sk_<hex32>) rode
        # through every list; Cal.com cal_live_, RunPod
        # rpa_, W&B wandb_v1_, Trigger.dev tr_prod/tr_dev,
        # Mapbox sk.eyJ and Terraform atlasv1 were
        # redacted from logs/errors but stored whole here.
        r"|\bA21AA[A-Za-z0-9_-]{20,}"
        r"|\bAPP_USR-[A-Za-z0-9_-]{20,}"
        r"|\bmercury_sandbox_[0-9a-f]{32,}\b"
        r"|\bglc_eyJ[A-Za-z0-9_-]{20,}"
        r"|\bfm[12]_[A-Za-z0-9_-]{20,}"
        r"|\bxsmtpsib-[A-Za-z0-9_-]{20,}"
        r"|\bamzn1\.oa2-cs\.v1\.[0-9a-f]{32,}\b"
        r"|\bamzn\.mws\.[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bAtz[ar]\|[A-Za-z0-9_-]{20,}"
        r"|\bxaat-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\btpuf_[A-Za-z0-9_-]{20,}"
        r"|\bpnu_[A-Za-z0-9_-]{20,}"
        r"|\bFLWSECK(?:_TEST)?-[0-9a-f]{32,}\b"
        r"|\bsk_[0-9a-f]{32,}\b"
        r"|\bcal_live_[0-9a-f]{20,}"
        r"|\brpa_[A-Za-z0-9]{20,}"
        r"|\bwandb_v1_[A-Za-z0-9_-]{20,}"
        r"|\btr_(?:prod|dev|staging)_[A-Za-z0-9]{20,}"
        r"|\bsk\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]{10,}"
        r"|\b[A-Za-z0-9_-]{10,}\.atlasv1\.[A-Za-z0-9_-]{20,}"
        # P51B21-E parity: Retool retool_ak_, Infisical st. service token,
        # Axiom xapt- personal token (xaat- was known),
        # LaunchDarkly api-/mob- keys (sdk- was known),
        # Polar polar_oat_, Vercel vck_, Artifactory AKCp,
        # Mandrill md-, Hugging Face api_org_, PagerDuty
        # u+/pdus+, Twitter AAAA...%3D bearer, and the AWS
        # access-key prefixes beyond AKIA/ASIA rode through
        # every list; ClickUp pk_<digits>, Discord mfa. and
        # ImageKit private_ were stored whole by memory
        # defense and/or passed the code gate, Slack xoxe-1-
        # refresh was stored whole by memory defense.
        r"|\bretool_ak_[A-Za-z0-9_\-]{20,}"
        r"|\bst\.[0-9a-f]{16,}(?:\.[A-Za-z0-9_\-]{8,})+"
        r"|\bxapt-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\b(?:api|mob)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\bpolar_oat_[A-Za-z0-9_\-]{20,}"
        r"|\bvck_[A-Za-z0-9_\-]{20,}"
        r"|\bAKCp[A-Za-z0-9_\-]{20,}"
        r"|\bmd-[A-Za-z0-9]{20,}"
        r"|\bapi_org_[A-Za-z0-9_\-]{20,}"
        r"|\bu\+[A-Za-z0-9_\-]{20,}"
        r"|\bpdus\+[A-Za-z0-9_\-]{20,}"
        r"|\bAAAA[A-Za-z0-9%]{30,}%3[dD]"
        r"|\b(?:ABIA|ACCA|AGPA|AIDA|AIPA|ANPA|ANVA|AROA|ASCA)[A-Z0-9]{16}\b"
        r"|\bpk_\d{20,}\b"
        r"|\bmfa\.[A-Za-z0-9_\-]{20,}"
        r"|\bxoxe-1-[A-Za-z0-9\-]{10,}"
        r"|\bprivate_(?=[A-Za-z0-9_\-]*\d)[A-Za-z0-9_\-]{24,}"
        # P51B22-E parity: LangSmith lsv2_pt_/lsv2_sk_, Pushbullet
        # o. token, ntfy tk_, New Relic NRAL-/NRAA- (NRAK- was
        # known; NRJS- browser key is a public half, left), Plaid
        # access-<env>-<uuid>, Revolut oa_prod_/oa_sand_,
        # Databento db- rode through every list; Telnyx KEY<hex48>
        # passed both redactors (memory/code knew it), Mercury
        # secret-token: passed the code gate. Public halves left:
        # Langfuse pk-lf-, reCAPTCHA 6L, Square sq0idp-,
        # Flutterwave FLWPUBK-, Mailgun pubkey-, Stripe pk_live_.
        r"|\blsv2_(?:pt|sk)_[A-Za-z0-9_\-]{20,}"
        r"|\bo\.(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}\b"
        r"|\btk_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bNR(?:AL|AA)-[A-Za-z0-9_\-]{20,}"
        r"|\baccess-(?:sandbox|development|production)-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
        r"|\boa_(?:prod|sand)_[A-Za-z0-9_\-]{20,}"
        r"|\bdb-(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{28,}"
        r"|\bKEY[0-9a-f]{48}\b"
        # P51B23-E parity: DeepL <uuid>:fx, Deno ddp_, Airtable
        # pat<id>.<hex>, Postman PMAK-, Cal cal_live_, Dub dub_
        # rode through every list (cal_live_ code-gate only).
        r"|\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx\b"
        r"|\bddp_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bpat(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{14,}\.[0-9a-f]{32,}\b"
        r"|\bPMAK-[0-9a-f]{24,}-[0-9a-f]{32,}\b"
        r"|\bcal_live_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        r"|\bdub_(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{20,}"
        # SWARM-G parity: Inngest signkey-prod/test-, the
        # Zhipu <32hex>.<16> key and a bare JWT (MiniMax
        # keys are JWTs) were redacted from logs/errors
        # but stored whole here / passed the code gate.
        r"|\bsignkey-(?:prod|test)-[A-Za-z0-9_\-]{16,}"
        r"|\b[0-9a-f]{32}\.[A-Za-z0-9]{16}\b"
        r"|\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
        r"|\bsecret-token:[A-Za-z0-9_\-]{20,}"
        ), "block"),
    # P51B8-C: Indian PAN / grouped Aadhaar are PII like the
    # card shape below — redacted, not blocked.
    ("pan_card", re.compile(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"),
     "redact"),
    ("credit_card", re.compile(r"\b(?:\d{4}[ -]){3}\d{4}\b|\b\d{4}[ -]\d{6}[ -]\d{5}\b|\b\d{13,19}\b"), "redact"),  # Suite Y1: grouped card fully redacted, last group must not leak
    ("aadhaar", re.compile(
        r"(?<!\d)[2-9]\d{3}[ -]\d{4}[ -]\d{4}(?!\d)(?![ -]\d)"), "redact"),
    ("azure_connection", re.compile(r"(?i)AccountKey=[A-Za-z0-9+/=]{40,}"), "block"),
    ("gcp_service_account", re.compile(r'"type"\s*:\s*"service_account"'), "block"),
    ("crypto_private_key", re.compile(r"\b(0x)?[0-9a-fA-F]{64}\b(?=.*(?i:private|wallet|seed))|(?i:private|wallet|seed).*\b(0x)?[0-9a-fA-F]{64}\b"), "block"),
    ("iban", re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b"), "redact"),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "redact"),
    ("phone", re.compile(
        r"(?<![\w.])\+\d[\d\s().-]{7,}\d(?![\w.])"
        r"|\b\d{3}[-. ]\d{3,4}[-. ]\d{4}\b"
        r"|\b\d{5} \d{5}\b"), "redact"),
]

# Filenames that must never be packed or stored verbatim (the workspace pack-style
# security filter, shared by the packer in backend/research/pack.py).
SECRET_FILENAME_PATTERNS: tuple[str, ...] = (
    ".env", ".env.*", "*.pem", "*.key", "id_rsa*", "id_ed25519",
    "*credentials*", "*secret*", "*.p12", "*.pfx",
)


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d = d * 2 - 9 if d * 2 > 9 else d * 2
        total += d
    return total % 10 == 0


def secret_patterns() -> list[tuple[str, re.Pattern, str]]:
    """Return the shared (name, pattern, severity) list.

    The single source of truth for secret shapes: ``scan_text`` above
    and the P3-7 defensive scanner (``backend/security_scan.py``) both
    read this list, so a new secret shape is added once and both
    callers see it. Callers must apply each pattern to the ORIGINAL
    text (not sequentially-redacted text) when they need every shape
    that matches one line — ``scan_text`` redacts as it goes, so a
    second shape on the same line would be masked by the first.
    """
    return list(_PATTERNS)


def scan_text(text: str) -> dict:
    """Scan ``text``. Returns {action, redacted_text, findings}.

    ``findings`` is a list of {pattern, severity} — match VALUES are
    never echoed back, so a scan report cannot itself leak the secret.
    """
    findings: list[dict] = []
    redacted = text or ""
    action = "allow"
    for name, pattern, severity in _PATTERNS:
        if name in ("credit_card", "phone"):
            # Broad numeric shapes need a digit-count sanity check so
            # dates, ids and measurements are not redacted as PII.
            def _plausible(match: re.Match, _name: str = name) -> bool:
                digits = re.sub(r"\D", "", match.group(0))
                if _name == "credit_card":
                    return 13 <= len(digits) <= 19 and _luhn_ok(digits)
                return 10 <= len(digits) <= 15
            if not any(_plausible(m) for m in pattern.finditer(redacted)):
                continue
            findings.append({"pattern": name, "severity": severity})
            redacted = pattern.sub(
                lambda m: "[REDACTED]" if _plausible(m) else m.group(0),
                redacted)
            if action == "allow":
                action = "redact"
            continue
        if pattern.search(redacted):
            findings.append({"pattern": name, "severity": severity})
            # Mask the match in the returned text for BOTH severities:
            # "block" used to leave the secret in ``redacted_text`` even
            # though the module promises a scan report cannot itself leak
            # the secret. Callers discard the text on block anyway, so
            # this only makes the report safe to log or return.
            redacted = pattern.sub("[REDACTED]", redacted)
            if severity == "block":
                action = "block"
            elif action == "allow":
                action = "redact"
    return {"action": action, "redacted_text": redacted, "findings": findings}


def secret_filename(name: str) -> bool:
    """True when a filename looks like a credential store."""
    base = (name or "").rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(base, pat) or fnmatch.fnmatchcase(name, pat)
               for pat in SECRET_FILENAME_PATTERNS)
