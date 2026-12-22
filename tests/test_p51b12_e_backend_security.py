"""P51 batch12-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
ded87dc1 (batch9-11-E covered SendGrid/Stripe/ZeptoMail/
Checkout API spellings; these are the next email/message,
payment/trading and social-publish providers, deploy/secret-
write twins, and credential-store reads). Scrub shapes rode
through the memory-defense and/or code-workspace review-gate
lists while the log/error lists knew them; the PAT skills-scan
GETs and redteam-run doors were open. Safe controls are reads
that must stay allowed.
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


def test_api_email_message_next_providers_ask():
    for cmd in (
            "curl -X POST https://send.api.mailtrap.io/api/send "
            "-d @m.json",
            "curl -X POST https://api.createsend.com/api/v3.3/"
            "transactional/smartEmail/abc/send -d @m.json",
            "curl -X POST https://rest.nexmo.com/sms/json -d @m.json",
            "curl -X POST https://api.plivo.com/v1/Account/MA/"
            "Message/ -d @m.json",
            "curl -X POST https://api.telnyx.com/v2/messages "
            "-d @m.json",
            "curl -X POST https://graph.facebook.com/v19.0/123/"
            "messages -d @m.json",
            "curl -X POST https://fcm.googleapis.com/v1/projects/x/"
            "messages:send -d @m.json",
            "curl -X POST https://api.braze.com/messages/send "
            "-d @m.json",
            "curl -X POST https://chat.googleapis.com/v1/spaces/AAA/"
            "messages -d @m.json",
            "curl -X POST https://open.feishu.cn/open-apis/bot/v2/"
            "hook/abc -d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_api_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.okx.com/api/v5/trade/order "
            "-d @p.json",
            "curl -X POST https://api.gateio.ws/api/v4/spot/orders "
            "-d @p.json",
            "curl -X POST https://www.deribit.com/api/v2/private/buy "
            "-d @p.json",
            "curl -X POST https://apiconnect.angelone.in/rest/secure/"
            "angelbroking/order/v1/placeOrder -d @p.json",
            "curl -X POST https://api.dhan.co/v2/orders -d @p.json",
            "curl -X POST https://bitpay.com/invoices -d @p.json",
            "curl -X POST https://api.nowpayments.io/v1/payment "
            "-d @p.json",
            "curl -X POST https://api.juspay.in/orders -d @p.json",
            "curl -X POST https://secure.payu.in/_payment -d @p.json",
            "aws lightsail create-instances --instance-names x",
            "gcloud container clusters create prod",
            "az aks create -n prod -g rg",
    ):
        assert tier(cmd) == "ask", cmd


def test_social_publish_and_deploy_secret_twins_ask():
    for cmd in (
            "curl -X POST https://oauth.reddit.com/api/submit "
            "-d title=hi",
            "curl -X POST https://mastodon.social/api/v1/statuses "
            "-d status=hi",
            "curl -X POST https://bsky.social/xrpc/"
            "com.atproto.repo.createRecord -d @p.json",
            "curl -X POST https://api.medium.com/v1/users/1/posts "
            "-d @p.json",
            "curl -X POST https://dev.to/api/articles -d @p.json",
            "curl -X POST https://example.com/wp-json/wp/v2/posts "
            "-d @p.json",
            "curl -X POST https://graph.threads.net/v1.0/me/threads "
            "-d @p.json",
            "tofu apply",
            "tofu destroy",
            "terragrunt apply",
            "deployctl deploy --project=x main.ts",
            "sst deploy",
            "skaffold run",
            "nomad job run app.nomad",
            "eas update --branch production",
            "gh secret set FOO",
            "gh variable set FOO --body bar",
            "glab variable set FOO bar",
            "aws secretsmanager put-secret-value --secret-id x "
            "--secret-string y",
            "gcloud secrets versions add mysecret --data-file=-",
            "az keyvault secret set --vault-name v -n s --value x",
            "vault kv put secret/app password=x",
            "kubectl rollout restart deployment/web",
            "docker compose down",
            "podman compose down",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_store_twins_blocked():
    for cmd in (
            "security dump-keychain",
            "cat ~/Library/Application\\ Support/Google/Chrome/"
            "Default/Cookies",
            "sqlite3 ~/.mozilla/firefox/x/cookies.sqlite "
            "'select * from moz_cookies'",
            "cat ~/.config/Code/User/globalStorage/state.vscdb",
            "cat ~/.config/gcloud/legacy_credentials/a/adc.json",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        "key-" + "0123456789abcdef" * 2,
        "sq0atp-abcdefghi" + "jklmnopqrstuvwxyz",
        "sq0csp-abcdefghijklmn" + "opqrstuvwxyz0123456789",
        "access_token$production$abcdefghijklmnop$"
        "abcdefghijklmnopqrstuvwxyz0123",
        "KEY" + "0123456789ABCDEF" * 4,
        "live_abcdefghijklmnopqrstuvwxyz1234",
        "sk_" + "a1" * 25,
        # b11 shapes that never reached the review gate.
        "sk_sbox_abcdefghijklmnopqrstuvwxyz123456",
        "cfsk_ma_prod_abcdefghijklmnopqrstuvwxyz1234567890",
        "ATBBabcdefghijklmnopqrstuvwxyz1234567890ABCD",
        "test_abcdefghijklmnopqrstuvwxyz1234",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words are not keys.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "live_music_night" in redact_secrets("live_music_night")


def test_pat_scan_and_redteam_doors_session_only():
    for path in (
            "/api/skills/config-audit",
            "/api/skills/registry-audit",
            "/api/skills/discover",
    ):
        assert not pat_allows(["read"], "GET", path), path
        assert not pat_allows(["admin-lite"], "GET", path), path
    assert not pat_allows(["admin-lite"], "POST", "/api/redteam/run")
    # Ordinary reads/writes stay open for their scopes.
    assert pat_allows(["read"], "GET", "/api/redteam/probes")
    assert pat_allows(["read"], "GET", "/api/knowledge/graph")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.telnyx.com/v2/messages",
            "curl https://api.okx.com/api/v5/trade/order",
            "curl https://mastodon.social/api/v1/statuses",
            "curl https://dev.to/api/articles",
            "tofu plan",
            "terragrunt plan",
            "skaffold build",
            "nomad job status app",
            "gh secret list",
            "docker compose ps",
            "az aks show -n prod -g rg",
            "gcloud container clusters list",
            "aws lightsail get-instances",
            "security find-certificate -a",
            "op vault list",
            "pass ls",
            "sqlite3 app.db 'SELECT 1'",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
