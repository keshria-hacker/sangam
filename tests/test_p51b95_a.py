"""P51B95-A: robots.txt parsing defects found re-auditing REQ-A #25.

Probed at base 682ce6525: multi-agent groups, ``*``/``$`` patterns
and duplicate groups were all ignored, so a crawl could fetch
pages the site's robots.txt disallows.
"""
from backend.crawl_job import robots_allowed


def test_multi_agent_group_applies_to_every_named_agent():
    robots = "User-agent: Sangam\nUser-agent: Other\nDisallow: /x\n"
    assert robots_allowed(robots, "/x") is False
    assert robots_allowed(robots, "/y") is True


def test_wildcard_and_dollar_anchor_patterns():
    robots = "User-agent: *\nDisallow: /*.pdf$\nDisallow: /exact$\n"
    assert robots_allowed(robots, "/a/b.pdf") is False
    assert robots_allowed(robots, "/a/b.pdfx") is True
    assert robots_allowed(robots, "/exact") is False
    assert robots_allowed(robots, "/exactly") is True


def test_duplicate_groups_for_same_agent_are_combined():
    robots = (
        "User-agent: *\nDisallow: /a\n\n"
        "User-agent: *\nDisallow: /b\n"
    )
    assert robots_allowed(robots, "/a") is False
    assert robots_allowed(robots, "/b") is False
    assert robots_allowed(robots, "/c") is True


def test_specific_group_wins_over_star_and_longest_match_wins():
    robots = (
        "User-agent: *\nDisallow: /\n\n"
        "User-agent: sangam\nDisallow: /private/\nAllow: /private/ok\n"
    )
    assert robots_allowed(robots, "/public") is True
    assert robots_allowed(robots, "/private/secret") is False
    assert robots_allowed(robots, "/private/ok/page") is True


def test_query_string_patterns_and_empty_disallow():
    robots = "User-agent: *\nDisallow: /*?sort=\nDisallow:\n"
    assert robots_allowed(robots, "/p?sort=1") is False
    assert robots_allowed(robots, "/p?page=2") is True
    assert robots_allowed(robots, "/anything") is True
