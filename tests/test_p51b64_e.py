"""P51B64-E: Webflow/Ghost/Shopify/Contentful/Sanity POSTs ask
(probed allow). Reads ok."""
import os
import sys
from pathlib import Path

os.environ["TEST_MODE"]="1"
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"mainfiles"))
def test_publish_posts_ask():
    from backend.run_guardrails import classify_shell_command as c
    for u in ("https://api.webflow.com/v2/sites/abc/publish",
              "https://ghost.example.com/ghost/api/admin/posts/",
              "https://api.shopify.com/admin/api/2024-01/products.json",
              "https://api.contentful.com/spaces/x/entries",
              "https://api.sanity.io/v2021-06-07/data/mutate/x"):
        assert c(f"curl {u} -d x=1").tier=="ask",u
        assert c(f"curl -d x=1 {u}").tier=="ask",u
        assert c(f"curl {u}").tier=="allow",u
