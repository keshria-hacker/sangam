"""P51 batch9-E: backend/security/safety depth.

Probes first: every ask case below was allow-tier at base
9f6d0fee (batch8-C covered the CLI spellings of email/publish/
spend/delete; these are the HTTPS-API spellings of the same
acts plus the next cloud-teardown CLIs). Safe controls are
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

from backend.run_guardrails import classify_shell_command  # noqa: E402


def tier(cmd: str) -> str:
    return classify_shell_command(cmd).tier


def test_api_email_never_auto_sends_ask():
    for cmd in (
            "curl -X POST https://api.sendgrid.com/v3/mail/send "
            "-d @mail.json",
            "curl https://api.mailgun.net/v3/x/messages "
            "-F to=a@b.c -F subject=hi",
            "curl -F to=a@b.c https://api.mailgun.net/v3/x/messages",
            "python3 -c \"import aiosmtplib; "
            "await aiosmtplib.send_message(msg)\"",
            "python3 -c \"from django.core.mail import send_mail; "
            "send_mail('s','b','f@x',['t@y'])\"",
    ):
        assert tier(cmd) == "ask", cmd


def test_api_spend_publish_message_ask():
    for cmd in (
            "curl -X POST https://api.stripe.com/v1/charges "
            "-d amount=100",
            "curl https://api.stripe.com/v1/subscriptions "
            "-d customer=cus_1",
            "curl -X POST https://api-m.paypal.com/v2/checkout/"
            "orders -d '{}'",
            "stripe subscriptions create --customer cus_1",
            "stripe invoices pay in_123",
            "curl -X POST https://hooks.slack.com/services/T/B/x "
            "-d '{}'",
            "curl https://api.telegram.org/bot123/sendMessage "
            "-d chat_id=1 -d text=hi",
            "twilio api:core:messages:create --to +1555 --body hi",
            "curl -X POST https://api.github.com/repos/o/r/"
            "releases -d '{}'",
            "gh api -X POST repos/o/r/releases",
    ):
        assert tier(cmd) == "ask", cmd


def test_cloud_delete_twins_ask():
    for cmd in (
            "aws cloudformation delete-stack --stack-name x",
            "aws dynamodb delete-table --table-name t",
            "aws iam delete-user --user-name bob",
            "aws eks delete-cluster --name x",
            "firebase functions:delete fn --force",
            "firebase firestore:delete --all-collections",
            "wrangler delete",
            "argocd app delete app",
            "vault kv delete secret/foo",
            "consul kv delete -recurse foo",
            "etcdctl del --prefix /",
            "npm owner rm user pkg",
            "npm deprecate pkg@1 'old'",
    ):
        assert tier(cmd) == "ask", cmd


def test_interpreter_recursive_delete_and_key_overwrite_ask():
    for cmd in (
            "python3 -c \"import shutil; shutil.rmtree('/data')\"",
            "node -e \"require('fs').rmSync('/data',"
            "{recursive:true})\"",
            "ruby -e \"require 'fileutils'; "
            "FileUtils.rm_rf('/data')\"",
            "ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ''",
    ):
        assert tier(cmd) == "ask", cmd


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.stripe.com/v1/charges",
            "curl https://api.github.com/repos/o/r/releases",
            "curl https://api.sendgrid.com/v3/templates",
            "aws cloudformation describe-stacks",
            "aws dynamodb list-tables",
            "firebase functions:list",
            "wrangler dev",
            "argocd app list",
            "npm owner ls pkg",
            "ssh-keygen -t ed25519 -f /tmp/new_key -N ''",
            "ssh-keygen -y -f ~/.ssh/id_rsa",
            "python3 -c \"import shutil; shutil.copy('a','b')\"",
            "echo 'curl -X POST https://api.sendgrid.com/v3/"
            "mail/send'",
            "grep -r sendgrid src",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
    # consul kv can hold secrets: block, not allow (hardening).
    assert tier("consul kv get foo") == "block"
    assert tier("etcdctl get --prefix /") == "block"
