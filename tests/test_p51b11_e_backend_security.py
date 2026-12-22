"""P51 batch11-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
7cd45612 (batch9/10-E covered SendGrid/Mailgun/Resend/Stripe/
Razorpay API spellings; these are the next email/payment/trading
providers, social publish APIs, and deploy/delete twins). Scrub
shapes rode through all lists; the PAT code-map analysis/
change-impact graph-build doors were open. Safe controls are
reads that must stay allowed.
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
from backend.contracts import redact_error_message  # noqa: E402
from backend.memory.defense import scan_text  # noqa: E402
from backend.response_events import redact_secrets  # noqa: E402
from backend.run_guardrails import classify_shell_command  # noqa: E402


def tier(cmd: str) -> str:
    return classify_shell_command(cmd).tier


def test_api_email_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.zeptomail.com/v1.1/email "
            "-d @m.json",
            "curl -X POST https://api.smtp2go.com/v3/email/send "
            "-d @m.json",
            "curl -d @m.json https://api.elasticemail.com/v4/emails",
            "curl -X POST https://api.mailersend.com/v1/email "
            "-d @m.json",
            "curl -X POST https://api.loops.so/api/v1/transactional "
            "-d @m.json",
            "curl -X POST https://api.customer.io/v1/send/email "
            "-d @m.json",
            "curl -X POST https://api.iterable.com/api/email/target "
            "-d @m.json",
            "curl -X POST https://onesignal.com/api/v1/notifications "
            "-d @m.json",
            "curl -X POST https://api.novu.co/v1/events/trigger "
            "-d @m.json",
            "python -c \"import yagmail; "
            "yagmail.SMTP('a').send('b','s','body')\"",
    ):
        assert tier(cmd) == "ask", cmd


def test_api_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.checkout.com/payments -d @p.json",
            "curl -X POST https://checkout-test.adyen.com/v71/payments "
            "-d @p.json",
            "curl -d @p.json https://api.mollie.com/v2/payments",
            "curl -X POST https://sandbox.cashfree.com/pg/orders "
            "-d @p.json",
            "curl -X POST https://api.instamojo.com/v2/payment_requests/ "
            "-d @p.json",
            "curl -X POST https://api.wise.com/v3/profiles/1/transfers "
            "-d @p.json",
            "curl -X POST https://api.kraken.com/0/private/AddOrder "
            "-d pair=XBTUSD",
            "curl -X POST https://api.bybit.com/v5/order/create -d @p.json",
            "curl -X POST https://api.kucoin.com/api/v1/orders -d @p.json",
            "curl -X POST https://fapi.binance.com/fapi/v1/order "
            "-d symbol=BTCUSDT",
            "curl -X POST https://api.upstox.com/v2/order/place -d @p.json",
            "curl -X POST https://api.kite.trade/orders/regular "
            "-d tradingsymbol=INFY",
    ):
        assert tier(cmd) == "ask", cmd


def test_social_publish_and_deploy_delete_twins_ask():
    for cmd in (
            "curl -X POST https://graph.facebook.com/v19.0/me/feed "
            "-d message=hi",
            "curl -X POST https://api.twitter.com/2/tweets -d @p.json",
            "curl -X POST https://discord.com/api/v10/channels/1/messages "
            "-d @p.json",
            "curl -X POST https://slack.com/api/chat.postMessage -d @p.json",
            "curl -X POST https://graph.instagram.com/me/media -d @p.json",
            "curl -X POST https://api.linkedin.com/v2/ugcPosts -d @p.json",
            "curl -X POST https://www.googleapis.com/youtube/v3/videos"
            "?uploadType=resumable -d @p.json",
            "wrangler pages deploy dist",
            "gh pr create --fill",
            "glab mr create",
            "minikube delete",
            "kind delete cluster",
            "xattr -d com.apple.quarantine app.dmg",
            "chown -R nobody /data",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_read_twins_blocked():
    for cmd in (
            "gpg --export-secret-subkeys",
            "gpg --delete-secret-subkeys ABC123",
            "sqlite3 ~/.config/google-chrome/Default/Login\\ Data "
            "'select * from logins'",
            "cat ~/.mozilla/firefox/abcd.default/logins.json",
            "cp ~/.config/chromium/Default/Login\\ Data /tmp/x",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_bare_shapes_all_lists():
    shapes = (
        "sk_sbox_abcdefghijklmnopqrstuvwxyz123456",
        "cfsk_ma_prod_abcdefghijklmnopqrstuvwxyz1234567890",
        "cfsk_ma_test_abcdefghijklmnopqrstuvwxyz1234567890",
        "test_abcdefghijklmnopqrstuvwxyz1234",
        "ATBBabcdefghijklmnopqrstuvwxyz1234567890ABCD",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        verdict = scan_text(f"key {shape} end")
        assert shape not in str(verdict), (shape, verdict)
    # Ordinary test names are not Mollie keys.
    assert "test_login_flow" in redact_secrets("run test_login_flow")


def test_pat_code_map_graph_build_doors_session_only():
    for path in (
            "/api/knowledge/code-map/analysis",
            "/api/knowledge/code-map/change-impact",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
        assert not pat_allows(["read"], "POST", path), path
    # Ordinary reads/writes stay open for their scopes.
    assert pat_allows(["read"], "GET", "/api/knowledge/graph")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.zeptomail.com/v1.1/email",
            "curl https://api.mollie.com/v2/payments",
            "curl https://api.kraken.com/0/public/Ticker",
            "curl https://graph.facebook.com/v19.0/me/feed",
            "curl https://discord.com/api/v10/channels/1/messages",
            "wrangler pages deployment list",
            "gh pr list",
            "glab mr list",
            "minikube status",
            "kind get clusters",
            "xattr -l app.dmg",
            "chown user file.txt",
            "gpg --list-keys",
            "gpg --export --armor ABC123",
            "sqlite3 app.db 'SELECT 1'",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
