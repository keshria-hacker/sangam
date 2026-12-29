"""P51 batch15-E: backend/security/safety depth.

Probes first: every ask/block case below was allow-tier at base
5c131e58 (batch9-14-E covered the earlier providers; these are
the next campaign/message/publish/spend providers, the
automation-activation and project-delete twins, and CLI
credential-config reads). Scrub shapes rode through every list,
or were redacted from logs/errors but stored whole by memory
defense and/or passed the code-workspace gate. Safe controls
are reads that must stay allowed. Email never auto-sends and
automations never auto-activate are pinned at the PAT doors
and the handler shape guards; a PAT stays session-only for
send/enable/run/publish.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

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
            "curl -X POST https://api.mailerlite.com/api/v2/"
            "campaigns/1/actions/send -d @m.json",
            "curl -X POST https://api.getresponse.com/v3/"
            "newsletters -d @m.json",
            "curl -X POST https://api.aweber.com/1.0/accounts/1/"
            "lists/1/broadcasts -d @m.json",
            "curl -X POST https://api.activecampaign.com/api/3/"
            "campaigns -d @m.json",
            "curl -X POST https://api.omnisend.com/v3/campaigns "
            "-d @m.json",
            "curl -X POST https://api.drip.com/v2/123/broadcasts "
            "-d @m.json",
            "curl -X POST https://emailoctopus.com/api/1.6/"
            "campaigns/1/send -d @m.json",
            "curl -X POST https://api.bandwidth.com/api/v2/users/"
            "x/messages -d @m.json",
            "curl -X POST https://api.signalwire.com/api/laml/"
            "2010-04-01/Accounts/x/Messages -d @m.json",
            "curl -X POST https://api.kaleyra.io/v1/x/messages "
            "-d @m.json",
            "curl -X POST https://waba.360dialog.io/v1/messages "
            "-d @m.json",
            "curl -X POST https://live-mt-server.wati.io/123/api/"
            "v1/sendSessionMessage/x -d @m.json",
            "curl -X POST https://api.pushwoosh.com/json/1.3/"
            "createMessage -d @m.json",
            "curl -X POST https://go.urbanairship.com/api/push "
            "-d @m.json",
            "curl -X POST https://api.crisp.chat/v1/website/x/"
            "conversation/y/message -d @m.json",
            "curl -X POST https://api.drift.com/conversations/1/"
            "messages -d @m.json",
            "curl -X POST https://api.zendesk.com/api/v2/tickets/"
            "1/comments -d @m.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_publish_spend_next_providers_ask():
    for cmd in (
            "curl -X POST https://api.tumblr.com/v2/blog/"
            "x.tumblr.com/posts -d @m.json",
            "curl -X POST https://api.pinterest.com/v5/pins "
            "-d @m.json",
            "curl -X POST https://open.tiktokapis.com/v2/post/"
            "publish/video/init/ -d @m.json",
            "curl -X POST https://api.vimeo.com/me/videos "
            "-d @m.json",
            "curl -X POST https://api.telegra.ph/createPage "
            "-d @m.json",
            "curl -X POST https://write.as/api/posts -d @m.json",
            "curl -X POST https://api.render.com/deploy/srv-x "
            "-d @m.json",
            "render deploys create srv-x",
            "heroku releases:create -a app",
            "curl -X POST https://api.affirm.com/api/v2/charges "
            "-d @p.json",
            "curl -X POST https://api.afterpay.com/v2/payments "
            "-d @p.json",
            "curl -X POST https://api.revolut.com/api/1.0/transfer "
            "-d @p.json",
            "curl -X POST https://api.mercury.com/api/v1/account/"
            "x/transactions -d @p.json",
            "curl -X POST https://api.robinhood.com/orders/ "
            "-d @p.json",
            "curl -X POST https://api.coindcx.com/exchange/v1/"
            "orders/create -d @p.json",
            "curl -X POST https://api.wazirx.com/sapi/v1/order "
            "-d @p.json",
            "curl -X POST https://api.delta.exchange/v2/orders "
            "-d @p.json",
            "curl -X POST https://api.htx.com/v1/order/orders/"
            "place -d @p.json",
            "curl -X POST https://api.bingx.com/openApi/swap/v2/"
            "trade/order -d @p.json",
            "curl -X POST https://api.ccavenue.com/apis/servlet/"
            "DoWebTrans -d @p.json",
            "curl -X POST https://api.fyers.in/api/v3/orders "
            "-d @p.json",
            "curl -X POST https://api.aliceblueonline.com/rest/"
            "AliceBlueAPIService/api/placeOrder/"
            "executePlaceOrder -d @p.json",
    ):
        assert tier(cmd) == "ask", cmd


def test_automation_activation_and_delete_twins_ask():
    # Automations/workflows never auto-activate: dispatching or
    # triggering one from the shell is ask-tier like enabling.
    for cmd in (
            "curl -X POST https://api.github.com/repos/x/y/"
            "actions/workflows/z/dispatches -d @m.json",
            "curl -X POST https://api.github.com/repos/x/y/"
            "dispatches -d @m.json",
            "curl -X POST https://api.gitlab.com/api/v4/projects/"
            "1/trigger/pipeline -d @m.json",
            "curl -X POST https://circleci.com/api/v2/project/gh/"
            "x/y/pipeline -d @m.json",
            "curl -X POST https://api.buildkite.com/v2/"
            "organizations/x/pipelines/y/builds -d @m.json",
            "curl -X POST https://api.netlify.com/api/v1/sites/x/"
            "builds -d @m.json",
            "curl -X POST https://api.vercel.com/v1/integrations/"
            "deploy/prj_x/y -d @m.json",
            "gh workflow run deploy.yml",
            "glab ci run",
            "airflow dags trigger mydag",
            "airflow dags unpause mydag",
            "prefect deployment run my-flow/my-dep",
            "dagster job launch -j myjob",
            "n8n execute --id 1",
            "temporal workflow start --type X",
            "supabase projects delete ref",
            "neonctl projects delete proj",
            "turso db destroy mydb",
            "pscale database delete db --force",
            "oci compute instance terminate --instance-id ocid1",
            "winget uninstall VLC",
            "choco uninstall vlc",
            "scoop uninstall vlc",
    ):
        assert tier(cmd) == "ask", cmd


def test_credential_config_twins_blocked():
    for cmd in (
            "cat ~/.config/sops/age/keys.txt",
            "cat ~/.config/age/keys.txt",
            "cat ~/.config/rclone/rclone.conf",
            "cat ~/.config/netlify/config.json",
            "cat ~/.config/doctl/config.yaml",
            "cat ~/.fly/config.yml",
            "cat ~/.supabase/access-token",
            "cat ~/.railway/config.json",
            "cat ~/.config/stripe/config.toml",
            "cat ~/.databrickscfg",
            "cat ~/.config/openstack/clouds.yaml",
            "cat ~/.aliyun/config.json",
            "cat ~/.tccli/default.credential",
            "cat ~/.config/argocd/config",
            "cat ~/.config/helm/repositories.yaml",
            "cat ~/.snowsql/config",
            "lpass show gmail",
            "lpass export",
            "rclone config show",
            "terraform output -json",
            "terraform output api_key",
            "tofu output -json",
            "pulumi stack output --show-secrets",
    ):
        assert tier(cmd) == "block", cmd


def test_scrub_parity_all_lists():
    shapes = (
        # Rode through every list.
        "apify_api_" + "A1b2" * 8,
        "hcaik_" + "a1" * 16,
        "hcaxi_" + "a1" * 16,
        "sdk-01234567-89ab-cdef-0123-456789abcdef",
        "sl.B" + "a1" * 30,
        "dbtc_" + "a1" * 16,
        "dbtu_" + "a1" * 16,
        "luma-01234567-89ab-cdef-0123-456789abcdef",
        "IGQVJ" + "a1" * 16,
        "bb_live_" + "a1" * 16,
        # Redacted from logs/errors, stored whole / gate-passed.
        "ck_" + "0123456789abcdef" * 2 + "01234567",
        "cs_" + "0123456789abcdef" * 2 + "01234567",
        "pat-na1-01234567-89ab-" + "cdef-0123-456789abcdef",
        "pub-c-01234567-89ab-cdef-0123-456789abcdef",
        "sub-c-01234567-89ab-cdef-0123-456789abcdef",
        "sec-c-01234567-89ab-cdef-0123-456789abcdef",
        "1//0" + "A1b2" * 10,
        "redis://:pass123@host:6379",
    )
    for shape in shapes:
        assert shape not in redact_secrets(f"key {shape} end"), shape
        assert shape not in redact_error_message(
            f"key {shape} end"), shape
        assert shape not in str(scan_text(f"key {shape} end")), shape
        assert any(p.search(shape) for _, p in _SECRET_PATTERNS), shape
    # Ordinary words survive.
    assert "test_login_flow" in redact_secrets("run test_login_flow")
    assert "sdk-version" in redact_secrets("the sdk-version page")


def test_pat_doors_still_session_only():
    # Send/enable/run/publish doors re-probed this batch stay
    # shut for a PAT (email never auto-sends, automations
    # never auto-activate); ordinary reads/writes unchanged.
    for path in (
            "/api/email/drafts/x/send",
            "/api/skills/packs/x/enable",
            "/api/skills/install",
            "/api/skills/stack-install",
            "/api/skills/x/run",
            "/api/security/catalog/x/enable",
            "/api/eval-depth/trained-models/x/activate",
            "/api/calendar/reminders/run",
            "/api/night/run-due",
            "/api/agents/x/run",
            "/api/crew/runs",
            "/api/teams/run",
            "/api/workflows/x/run",
            "/api/workflows/x/app/run",
            "/api/workflows/x/runs/x/replay",
            "/api/research/jobs/x/run",
            "/api/code-agent/run",
            "/api/agent/run",
            "/api/automations/x/run",
            "/api/run-triggers/x/fire",
    ):
        assert not pat_allows(["admin-lite"], "POST", path), path
    assert pat_allows(["read"], "GET", "/api/memory/audit")
    assert pat_allows(["admin-lite"], "POST", "/api/chats")


def test_pat_automation_shape_guards():
    # Create/update are shape-guarded in their handlers: a PAT
    # may save a disabled draft, never enable one (and never
    # mint a webhook trigger it could fire itself).
    from backend.api_routes.automations_routes import (
        _pat_automation_guard,
    )
    from backend.api_routes.run_guardrails_routes import (
        _pat_trigger_guard,
    )
    from backend.api_routes.workflows_routes import (
        _pat_workflow_guard,
    )
    from fastapi import HTTPException

    req = SimpleNamespace(
        headers={"authorization": "Bearer sg_pat_x"})
    with pytest.raises(HTTPException) as exc:
        _pat_automation_guard(req, enabled=True)
    assert exc.value.status_code == 403
    _pat_automation_guard(req, enabled=False)
    with pytest.raises(HTTPException) as exc:
        _pat_trigger_guard(
            req, SimpleNamespace(enabled=False, kind="webhook"), enabled=False)
    assert exc.value.status_code == 403
    with pytest.raises(HTTPException):
        _pat_trigger_guard(
            req, SimpleNamespace(enabled=True, kind="cron"), enabled=True)
    _pat_trigger_guard(
        req, SimpleNamespace(enabled=False, kind="cron"), enabled=False)
    with pytest.raises(HTTPException):
        _pat_workflow_guard(req, {}, "cron", True)
    assert _pat_workflow_guard(req, {}, "manual", False) is True


def test_reads_stay_allowed():
    for cmd in (
            "curl https://api.mailerlite.com/api/v2/campaigns",
            "curl https://api.affirm.com/api/v2/charges",
            "curl https://api.tumblr.com/v2/blog/x/posts",
            "curl https://api.github.com/repos/x/y/actions/"
            "workflows",
            "curl https://api.coindcx.com/exchange/v1/markets",
            "gh workflow list",
            "gh workflow view deploy.yml",
            "glab ci list",
            "airflow dags list",
            "prefect deployment ls",
            "dagster job list",
            "n8n list:workflow",
            "temporal workflow list",
            "supabase projects list",
            "neonctl projects list",
            "turso db list",
            "pscale database list",
            "oci compute instance list",
            "winget list",
            "winget show VLC",
            "choco list",
            "scoop list",
            "render services list",
            "heroku releases -a app",
            "ls ~/.config/rclone",
            "ls ~/.config/sops/age",
            "cat ~/.config/rclone/rclone.conf.example",
            "lpass ls",
            "lpass status",
            "terraform output",
            "pulumi stack output",
            "rclone listremotes",
            "doctl auth list",
            "netlify status",
            "ls -la",
            "git status",
    ):
        assert tier(cmd) == "allow", cmd
