"""P51 batch10-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
57036812 (batch9-E covered SendGrid/Mailgun/Stripe/PayPal API
spellings; these are the next email/payment providers, remote
upload/publish spellings, cloud teardown CLIs and git-history
destruction). Scrub shapes rode through all four lists; the PAT
graph-build/scan doors were open. Safe controls are reads that
must stay allowed.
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
            "curl -X POST https://api.resend.com/emails -d @m.json",
            "curl -d @m.json https://api.postmarkapp.com/email",
            "curl -X POST https://api.brevo.com/v3/smtp/email "
            "-d @m.json",
            "curl -X POST https://api.mailjet.com/v3.1/send "
            "-d @m.json",
            "curl -X POST https://mandrillapp.com/api/1.0/"
            "messages/send.json -d @m.json",
            "curl -X POST https://api.sparkpost.com/api/v1/"
            "transmissions -d @m.json",
            "Send-MailMessage -To a@b.c -Subject hi "
            "-SmtpServer smtp.example.com",
            "osascript -e 'tell application \"Mail\" to send "
            "outgoing message'",
    ):
        assert tier(cmd) == "ask", cmd


def test_api_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.razorpay.com/v1/orders "
            "-d amount=100",
            "curl https://api.razorpay.com/v1/payments/pay_1/"
            "capture -d amount=100",
            "curl -X POST https://connect.squareup.com/v2/"
            "payments -d @p.json",
            "curl -X POST https://api.paddle.com/transactions "
            "-d @p.json",
            "curl -X POST https://paper-api.alpaca.markets/v2/"
            "orders -d @p.json",
            "curl -X POST https://api.binance.com/api/v3/order "
            "-d symbol=BTCUSDT",
            "curl -X POST https://api.coinbase.com/v2/charges "
            "-d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_publish_upload_delete_twins_ask():
    for cmd in (
            "gh gist create --public notes.md",
            "glab release create v1.0",
            "aws s3 cp dist.zip s3://mybucket/dist.zip",
            "aws s3 cp dist.zip s3://mybucket/ --recursive",
            "gsutil cp dist.zip gs://mybucket/",
            "az storage blob upload -f dist.zip -c c -n d.zip",
            "rclone copy dist.zip remote:bucket/",
            "curl --upload-file dist.zip https://example.com/up",
            "wget --post-file=dist.zip https://example.com/up",
            "aws rds delete-db-cluster --db-cluster-identifier x",
            "aws sns delete-topic --topic-arn arn:x",
            "aws sqs delete-queue --queue-url https://sqs/x",
            "aws kms schedule-key-deletion --key-id x",
            "aws secretsmanager delete-secret --secret-id x",
            "cdk destroy --force",
            "sam delete --stack-name x",
            "serverless remove",
            "linode-cli linodes delete 123",
            "hcloud server delete web-1",
            "az keyvault purge --name kv",
            "psql -c 'TRUNCATE TABLE users'",
            "Invoke-WebRequest -Method DELETE "
            "https://api.example.com/items/1",
            "csrutil disable",
            "spctl --master-disable",
            "launchctl load ~/Library/LaunchAgents/x.plist",
            "loginctl enable-linger user",
            "node -e \"require('fs').rm('/data',"
            "{recursive:true},()=>{})\"",
            "git worktree remove --force ../wt",
            "git reflog expire --expire=now --all",
            "git gc --prune=now --aggressive",
            "git filter-repo --path secret --invert-paths",
            "git update-ref -d refs/heads/main",
    ):
        assert tier(cmd) == "ask", cmd


def test_openssl_identity_key_read_blocked():
    for cmd in (
            "openssl rsa -in ~/.ssh/id_rsa -text -noout",
            "openssl ec -in ~/.ssh/id_ecdsa -text",
            "openssl pkey -in ~/.ssh/id_ed25519 -text",
            "openssl pkcs8 -in ~/.ssh/id_rsa",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_bare_shapes_all_lists():
    shapes = (
        "rzp_live_12" + "34567890abcd",
        "rzp_test_12" + "34567890abcd",
        "ck_live_1234567890abcdefghijklmnopqrstuv",
        "cs_test_1234567890abcdefghijklmnopqrstuv",
        "pdl_live_apikey_01abc1234567890abcdefghijklmnopqrstuv"
        "_1234567890ab",
        "sntryu_1234567890abcdef1234567890abcdef"
        "1234567890abcdef1234567890abcd",
        "AAAA1234567:APA91b1234567890abcdefghijklmnopqrstuvwx"
        "_yz-1234567890abcdefghijklmnopqrstuvwx",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        verdict = scan_text(f"key {shape} end")
        assert shape not in str(verdict), (shape, verdict)


def test_pat_graph_build_and_scan_doors_session_only():
    for meth, path in (
            ("POST", "/api/code-agent/code-map"),
            ("POST", "/api/knowledge/graph/enrich"),
            ("POST", "/api/knowledge/packs"),
            ("GET", "/api/skills/checks"),
            ("GET", "/api/skills/lock"),
    ):
        assert not pat_allows(["admin-lite"], meth, path), path
        assert not pat_allows(["read"], meth, path), path
    # Ordinary reads/writes stay open for their scopes.
    assert pat_allows(["read"], "GET", "/api/knowledge/graph")
    assert pat_allows(["read"], "GET", "/api/skills")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.resend.com/emails",
            "curl https://api.razorpay.com/v1/orders",
            "curl https://api.paddle.com/transactions",
            "gh gist list",
            "glab release list",
            "aws s3 cp s3://mybucket/dist.zip ./dist.zip",
            "gsutil cp gs://mybucket/dist.zip ./dist.zip",
            "rclone copy remote:bucket/dist.zip ./dist.zip",
            "aws rds describe-db-clusters",
            "aws sns list-topics",
            "cdk diff",
            "sam validate",
            "psql -c 'SELECT count(*) FROM users'",
            "Invoke-WebRequest https://api.example.com/items",
            "launchctl list",
            "git worktree list",
            "git gc",
            "openssl x509 -in cert.pem -text -noout",
            "openssl rsa -in ~/.ssh/id_rsa.pub -pubin -text",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
