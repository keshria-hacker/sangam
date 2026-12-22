"""P51 batch13-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
3b83c2ff (batch9-12-E covered SendGrid/Stripe/ZeptoMail/
Checkout/Mailtrap API spellings; these are the next campaign/
message and payment/trading providers, library email spellings,
host network/password twins, and credential-store reads).
Scrub shapes were redacted from logs/errors but stored whole by
memory defense and/or passed the code-workspace review gate.
Safe controls are reads that must stay allowed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("TEST_MODE", "1")
os.environ.setdefault("SANGAM_MOCK_PROVIDER", "1")
_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))

from backend.account_security import pat_allows  # noqa: E402
from backend.code_workspace import _SECRET_PATTERNS  # noqa: E402
from backend.contracts import redact_error_message  # noqa: E402
from backend.memory.defense import scan_text  # noqa: E402
from backend.response_events import redact_secrets  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402


def tier(cmd: str) -> str:
    return classify_shell_command(cmd).tier


def test_campaign_message_next_providers_ask():
    for cmd in (
            "curl -X POST https://us1.api.mailchimp.com/3.0/"
            "campaigns/abc/actions/send -d @m.json",
            "curl -X POST https://api.klaviyo.com/api/"
            "campaign-send-jobs/ -d @m.json",
            "curl -X POST https://api.convertkit.com/v3/"
            "broadcasts/1/send -d @m.json",
            "curl -X POST https://rest.messagebird.com/messages "
            "-d @m.json",
            "curl -X POST https://api.sinch.com/conversation/v1/"
            "projects/x/messages:send -d @m.json",
            "curl -X POST https://api.infobip.com/sms/2/text/"
            "advanced -d @m.json",
            "curl -X POST https://rest.clicksend.com/v3/sms/send "
            "-d @m.json",
            "curl -X POST https://example.zulipchat.com/api/v1/"
            "messages -d @m.json",
            "curl -X POST https://api.line.me/v2/bot/message/push "
            "-d @m.json",
            "curl -X POST https://api.courier.com/send -d @m.json",
            "curl -X POST https://api.knock.app/v1/workflows/x/"
            "trigger -d @m.json",
            "python3 -c \"import smtplib; s=smtplib.SMTP('h'); "
            "s.sendmail('a','b','x')\"",
            "node -e \"transporter.sendMail({to:'a@b.c'})\"",
    ):
        assert tier(cmd) == "ask", cmd


def test_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.gocardless.com/payments "
            "-d @p.json",
            "curl -X POST https://api.lemonsqueezy.com/v1/checkouts "
            "-d @p.json",
            "curl -X POST https://api.polar.sh/v1/checkouts/ "
            "-d @p.json",
            "curl -X POST https://api.bitstamp.net/api/v2/buy/"
            "btcusd/ -d @p.json",
            "curl -X POST https://api.huobi.pro/v1/order/orders/"
            "place -d @p.json",
            "curl -X POST https://api.mexc.com/api/v3/order "
            "-d @p.json",
            "curl -X POST https://api.bitget.com/api/v2/spot/trade/"
            "place-order -d @p.json",
            "curl -X POST https://api.gemini.com/v1/order/new "
            "-d @p.json",
            "curl -X POST https://api-pub.bitfinex.com/v2/auth/w/"
            "order/submit -d @p.json",
            "curl -X POST https://api.worldpay.com/v1/orders "
            "-d @p.json",
            "curl -X POST https://api.phonepe.com/apis/hermes/pg/"
            "v1/pay -d @p.json",
            "curl -X POST https://api.easebuzz.in/payment/"
            "initiateLink -d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_host_network_password_twins_ask():
    for cmd in (
            "pfctl -d",
            "route delete default",
            "ifconfig en0 down",
            "ip link set eth0 down",
            "net user admin newpass123",
            "dscl . -passwd /Users/bob newpass",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_and_disk_twins_blocked():
    for cmd in (
            "cat ~/.cargo/credentials.toml",
            "cat ~/.cargo/credentials",
            "doppler secrets get API_KEY --plain",
            "doppler secrets download --no-file",
            "infisical secrets get API_KEY",
            "infisical export",
            "glab auth status --show-token",
            "heroku auth:token",
            "fly auth token",
            "docker-credential-desktop get",
            "diskutil eraseDisk JHFS+ Empty /dev/disk2",
            "diskutil eraseVolume JHFS+ Empty disk2s1",
            "diskutil secureErase 1 /dev/disk2",
            "tmutil delete /Volumes/Backup",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        # Stored whole by memory defense, passed the gate.
        "lsv2_pt_" + "0123456789abcdef" * 2 + "_0123456789abcdef",
        "dp.st.heroku." + "a1" * 22,
        "FlyV1 fm1_" + "a1" * 20,
        "gldt-" + "a1" * 10,
        "0123456789abcdef" * 2 + "-us14",
        # Canonical shapes that never reached the gate.
        "123456789:AA" + "a1_-" * 8 + "ab",
        "SG." + "a1_-" * 6 + "." + "b2_-" * 11,
        "SK" + "0123456789abcdef" * 2,
        "npm_" + "a1" * 18,
        "pypi-AgEIcHlwaS5vcmc" + "a1_-" * 10,
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0."
        "signaturepart123456",
        "https://discord.com/api/webhooks/123456789/" + "a1_-" * 16,
        "https://hooks.slack.com/se" + "rvices/T00000000/B00000000/"
        + "a1" * 12,
        "AGE-SECRET-KEY-1" + "QPZRY9X8GF2TVDW0S3JN54KHCE6MUA7L" * 2,
        "hvs." + "a1" * 12,
        "tskey-api-" + "a1" * 20,
        "postgres://user:secretpass123@db.example.com:5432/app",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words/URLs are not keys.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "https://example.com/path" in redact_secrets(
        "see https://example.com/path")


def test_pat_doors_still_session_only():
    # Approval/send/enable doors re-probed this batch stay shut:
    # skill-proposal apply (self-supplied approved=true), crawl
    # (self-supplied approved/allow_local), email send
    # (self-supplied confirm=true), automation run, trigger fire.
    for path in (
            "/api/review/skill-proposal/apply",
            "/api/knowledge/crawl",
            "/api/email/drafts/x/send",
            "/api/automations/x/run",
            "/api/run-triggers/x/fire",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    # Ordinary reads/writes stay open for their scopes.
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://us1.api.mailchimp.com/3.0/campaigns",
            "curl https://api.gocardless.com/payments",
            "curl https://api.bitstamp.net/api/v2/ticker/btcusd/",
            "curl https://api.mexc.com/api/v3/ticker/price",
            "pfctl -s rules",
            "route get default",
            "ifconfig en0",
            "ip link show eth0",
            "net user",
            "net user admin",
            "doppler secrets",
            "glab auth status",
            "diskutil list",
            "diskutil info /dev/disk2",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
