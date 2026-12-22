"""P16-REF: gaps from the 9-project skills-post audit.

Discussion ranking (engagement + recency), generated-page AI tells,
CLI-help draft skills, and the three missing engineering skills.
"""
from datetime import UTC, datetime, timedelta

NOW = datetime(2026, 12, 14, tzinfo=UTC)


def _item(title, url, source, engagement, days_ago, comments=0):  # noqa: PLR0917 — test fixture builder
    return {"title": title, "url": url, "source": source,
            "engagement": engagement, "comments": comments,
            "published_at": (NOW - timedelta(days=days_ago)).isoformat()}


def test_discussion_rank_engagement_recency_window_and_dedupe():
    from backend.research.discussion_rank import rank_discussions
    items = [
        _item("Old viral", "https://example.com/a", "hn", 5000, 90),
        _item("Fresh discussed", "https://example.com/b", "hn", 300, 2, 120),
        _item("Fresh discussed!", "https://www.reddit.com/r/x/comments/1",
              "reddit", 900, 3, 40),
        _item("Fresh quiet", "https://example.com/c", "hn", 5, 1),
    ]
    ranked = rank_discussions(items, now=NOW, window_days=30)
    titles = [r["title"] for r in ranked]
    assert "Old viral" not in titles  # outside the window, honestly dropped
    assert titles[0].startswith("Fresh discussed")  # cross-source merged, top
    assert ranked[0]["sources"] == ["hn", "reddit"]
    assert ranked[0]["engagement"] == 1200
    assert ranked[0]["momentum"] in ("rising", "hot", "steady")
    assert titles[-1] == "Fresh quiet"
    assert all(r["score"] > 0 for r in ranked)


def test_discussion_parsers_hn_and_reddit():
    from backend.research.discussion_rank import parse_hn_hits, parse_reddit_listing
    hn = parse_hn_hits({"hits": [{"title": "T", "url": "https://x.dev",
                                  "points": 42, "num_comments": 7,
                                  "created_at": "2026-12-13T00:00:00Z",
                                  "objectID": "1"}]})
    assert hn[0]["engagement"] == 42 and hn[0]["source"] == "hn"
    rd = parse_reddit_listing({"data": {"children": [{"data": {
        "title": "R", "permalink": "/r/a/comments/9/x/", "score": 99,
        "num_comments": 3, "created_utc": NOW.timestamp()}}]}})
    assert rd[0]["url"].startswith("https://www.reddit.com/r/a/")
    assert rd[0]["engagement"] == 99
    assert parse_hn_hits({}) == [] and parse_reddit_listing(None) == []


def test_render_tells_warn_never_fail():
    from backend.render_check import check_render
    snap = {"width": 1440, "text": "Hello", "visuals": [], "shaders": [],
            "text_samples": [], "content_column": None, "stats": [],
            "headings": [{"el": f"H2.{i}", "eyebrow_before": True,
                          "accent_words": 1} for i in range(4)],
            "forms": [{"el": "FORM.news", "has_action": False,
                       "has_handler": False, "button": "Subscribe"}]}
    report = check_render([snap])
    rules = {f["rule"] for f in report["findings"]}
    assert {"EYEBROW-OVERUSE", "ACCENT-WORD", "FAKE-FORM"} <= rules
    assert all(f["severity"] == "WARN" for f in report["findings"])
    assert report["verdict"] == "passed"  # reflex tier warns, never gates


def test_render_tells_quiet_page_is_clean():
    from backend.render_check import check_render
    snap = {"width": 1440, "text": "Hello", "headings": [
        {"el": "H1", "eyebrow_before": False, "accent_words": 0}],
        "forms": [{"el": "FORM", "has_action": True, "has_handler": False}]}
    assert check_render([snap])["findings"] == []


def test_cli_help_draft_parses_commands_and_flags_safely():
    from backend.skills.cli_draft import body_from_cli_help, parse_cli_help
    help_text = """Usage: widget [OPTIONS] COMMAND [ARGS]...

  Make widgets.

Options:
  --verbose  Chatty output.
  --help     Show this message and exit.

Commands:
  build   Build a widget from a file.
  list    List widgets.
"""
    parsed = parse_cli_help(help_text)
    assert [c["name"] for c in parsed["commands"]] == ["build", "list"]
    assert "--verbose" in [f["flag"] for f in parsed["flags"]]
    body = body_from_cli_help("widget", help_text)
    assert "widget build" in body
    assert "never run" in body.lower()  # draft instructs approval first
    assert parse_cli_help("")["commands"] == []


def test_new_engineering_skills_discoverable():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    pack = root / "mainfiles/backend/skills/packs/engineering/skills"
    for skill in ("verify-before-done", "doubt-check", "source-check"):
        text = (pack / skill / "SKILL.md").read_text(encoding="utf-8")
        assert f"id: {skill}" in text
    pack_yaml = (pack.parent / "pack.yaml").read_text(encoding="utf-8")
    for skill in ("verify-before-done", "doubt-check", "source-check"):
        assert skill in pack_yaml
