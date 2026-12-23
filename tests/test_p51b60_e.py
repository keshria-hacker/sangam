"""P51B60-E: Confluence/Bitbucket/Sentry/Datadog/PagerDuty/
Amplitude/Mixpanel/Segment/LaunchDarkly/AzureDevOps POSTs ask
(probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://your.atlassian.net/wiki/rest/api/content",
              "https://api.bitbucket.org/2.0/repositories/w/r/issues",
              "https://sentry.io/api/0/projects/o/p/releases/",
              "https://api.datadoghq.com/api/v1/events",
              "https://api.pagerduty.com/incidents",
              "https://api2.amplitude.com/2/httpapi",
              "https://api.mixpanel.com/track",
              "https://api.segment.io/v1/track",
              "https://app.launchdarkly.com/api/v2/flags/default",
              "https://dev.azure.com/org/proj/_apis/wit/workitems/$Task"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
