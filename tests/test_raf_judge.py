"""RAF independent judge: stranger spellings of the merged seams.

Each case is the same effect/address the RAF lanes claimed to
judge, written the other natural way: exec/invoke tools, an
"Order items" checkout button beside the order-history view,
a LAN gateway pasted without a scheme, a lowercase env key
line, a Windows timezone name for an automation, and system
apps asked for by their display names.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "mainfiles"))


def test_execute_spellings_ask_every_time():
    from backend.effect_kernel import classify_tool_effect as c

    for name in ("exec_command", "shell_exec", "invoke_function",
                 "launch_process", "start_process",
                 "command_runner", "script_runner"):
        assert c(name, {}) == "execute", name
    # Ordinary neighbours stay ordinary.
    for name in ("run_report", "get_shared_file", "list_orders",
                 "search_bookings", "view_invites"):
        assert c(name, {}) is None, name


def test_delete_spend_publish_spellings_ask():
    from backend.effect_kernel import classify_tool_effect as c

    assert c("clear_all_data", {}) == "delete"
    assert c("void_payment", {}) == "spend"
    assert c("wire_money", {}) == "spend"
    assert c("make_public", {}) == "publish"
    assert c("set_visibility_public", {}) == "publish"
    # Reading a public thing is still a read.
    assert c("get_public_file", {}) is None


def test_order_items_button_is_not_order_history_view():
    from backend.browser_agent import consequential_action as c

    def click(selector, name):
        return c({"action": "click", "selector": selector,
                  "a11y": {"name": name}})

    # The seam noun-view guard stripped order/book whenever a
    # view word rode anywhere in selector+name, so a checkout
    # button named "Order items" clicked unreviewed.
    assert click("#orderItems", "Order items")
    assert click("#bookDetails", "Book")
    assert click("#orderList", "Order")
    assert click("#plans", "Book a plan")
    # Genuine noun views stay ordinary.
    assert click("#order-history", "Order history") is None
    assert click("#booking-details", "Booking details") is None
    assert click("#order-history", "Order history") is None


def test_browser_grant_bid_rent_post_feed_ask():
    from backend.browser_agent import consequential_action as c

    def click(selector, name):
        return c({"action": "click", "selector": selector,
                  "a11y": {"name": name}})

    assert click("#grantAccess", "Grant access")
    assert click("#placeBid", "Place bid")
    assert click("#rentNow", "Rent now")
    assert click("#postToFeed", "Post to feed")
    assert click("#blogPost", "Blog post") is None


def test_gateway_lan_and_ipv6_paste_shapes():
    from backend.gateway_config import clean_gateway_endpoint as g

    # A home-network gateway is http like localhost; forcing
    # https made the plain paste fail as "not reachable".
    assert g("192.168.1.5:8080/v1") == "http://192.168.1.5:8080/v1"
    assert g("10.0.0.5:11434/v1") == "http://10.0.0.5:11434/v1"
    assert g("[::1]:8080/v1") == "http://[::1]:8080/v1"
    assert g("my-pc:8080/v1") == "http://my-pc:8080/v1"
    # A public address still defaults to https.
    assert g("api.example.com/v1") == "https://api.example.com/v1"


def test_provider_key_lowercase_assignment():
    from backend.provider_keys import clean_pasted_api_key as k

    assert k("openai_api_key=sk-abc123") == "sk-abc123"
    assert k("api_key: sk-abc123") == "sk-abc123"
    # A bare key containing '=' padding stays whole.
    assert k("sk-abc=def") == "sk-abc=def"


def test_automation_timezone_windows_and_lowercase_names():
    from backend.automations import canonical_automation_timezone as a

    # The calendar reads these; automations refused them, so a
    # 9am India schedule could not be written the Windows way.
    assert a("India Standard Time") == "Asia/Kolkata"
    assert a("asia/kolkata") == "Asia/Kolkata"
    assert a("London") == "Europe/London"
    assert a("IST") == "Asia/Kolkata"
    assert a("not a zone") is None


def test_computer_system_apps_by_display_name():
    from backend.computer_control import detect_refusal

    for app in ("Task Scheduler", "Registry Editor",
                "Windows Security", "Remote Desktop",
                "Disk Cleanup", "Event Viewer", "Device Manager",
                "Computer Management", "wt", "wt.exe"):
        assert detect_refusal("open_app", {"app": app}), app
    for app in ("notepad", "calculator", "file explorer"):
        assert detect_refusal("open_app", {"app": app}) is None, app
