"""tools/computer_tools.py — RAA-F agent tools for computer control.

Thin wrappers over backend.computer_control.perform_action, which
enforces every floor in the handler (born off, owner-session
context only, per-action/session approval, never-Always floor,
step cap, password/banking/terminal refusal, audit). The generic
tool gate asking first is a second lock, never the only one:
automatic policy or a stored allow_always cannot skip the
handler's approval.

When approval is needed the handler returns needs_approval with
an approval_id; the owner approves that exact action in
Settings → Agents & Safety → Computer control, then the agent
retries the identical call with approval_id.
"""
from __future__ import annotations

from typing import Any

from .schemas import ToolDefinition

_SAFETY = (
    " Computer control is off unless the owner turned it on in "
    "Settings; clicking/typing asks the owner first (per action "
    "or per short session), delete/send/post/publish/buy always "
    "ask, and password/banking/terminal windows are refused. "
    "If the result says needs_approval, tell the owner to "
    "approve that exact action in Settings, then retry the "
    "identical call with approval_id. Never retry with changed "
    "arguments under an approval.")


async def _perform(action: str, args: dict,
                   approval_id: str | None = None) -> dict[str, Any]:
    from backend.auth import tool_auth_kind, tool_owner_id
    from backend.computer_control import perform_action

    clean = {k: v for k, v in args.items() if v is not None}
    return await perform_action(
        tool_owner_id.get(), action, clean,
        auth_kind=tool_auth_kind.get(), approval_id=approval_id)


async def _screen(approval_id: str | None = None) -> dict[str, Any]:
    # RAB-A: reads count toward the 8-step cap, so a keep-going
    # approval must be retryable on the screen tool too.
    return await _perform("screen", {}, approval_id)


async def _screenshot(approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("screenshot", {}, approval_id)


async def _move(x: int, y: int,
                approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("move", {"x": x, "y": y}, approval_id)


async def _click(x: int, y: int, target_label: str,
                 button: str = "left", clicks: int = 1,
                 approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("click", {
        "x": x, "y": y, "target_label": target_label,
        "button": button, "clicks": clicks}, approval_id)


async def _scroll(x: int, y: int, delta: int,
                  approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("scroll", {"x": x, "y": y, "delta": delta},
                          approval_id)


async def _drag(x: int, y: int, to_x: int, to_y: int,
                target_label: str,
                approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("drag", {
        "x": x, "y": y, "to_x": to_x, "to_y": to_y,
        "target_label": target_label}, approval_id)


async def _type(text: str,
                approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("type", {"text": text}, approval_id)


async def _keys(keys: list[str],
                approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("keys", {"keys": keys}, approval_id)


async def _open_app(app: str,
                    approval_id: str | None = None) -> dict[str, Any]:
    return await _perform("open_app", {"app": app}, approval_id)


async def _focus_window(window_id: str,
                        approval_id: str | None = None
                        ) -> dict[str, Any]:
    return await _perform("focus_window", {"window_id": window_id},
                          approval_id)


async def _stop() -> dict[str, Any]:
    return await _perform("stop", {})


def _tool(name, description, properties, required, handler,
          read_only=False):
    return ToolDefinition(
        name=name,
        description=description + _SAFETY,
        parameters={
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        },
        handler=handler,
        capabilities=["computer_control"],
        category="computer",
        safety_level="caution",
        read_only=read_only,
        requires_confirmation=not read_only,
    )


_APPROVAL = {"type": "string",
             "description": "Approval id from a needs_approval "
                            "result, after the owner approved "
                            "that exact action in Settings."}
_X = {"type": "integer", "description": "Screen x position"}
_Y = {"type": "integer", "description": "Screen y position"}
_LABEL = {"type": "string",
          "description": "Exact name of the button/thing being "
                         "clicked, from computer_screen. Required: "
                         "Sangam asks every time for delete/send/"
                         "post/publish/buy labels."}

computer_screen_tool = _tool(
    "computer_screen",
    "Look at this computer's screen as text first: open windows, "
    "the front window, and button/field names. Use this before "
    "any screenshot; screenshot only when a button has no name.",
    {"approval_id": _APPROVAL}, [], _screen, read_only=True)
computer_screenshot_tool = _tool(
    "computer_screenshot",
    "Take a picture of this computer's screen. Privacy: it can "
    "show private things; prefer computer_screen text first.",
    {"approval_id": _APPROVAL}, [], _screenshot)
computer_move_tool = _tool(
    "computer_move", "Move this computer's mouse.",
    {"x": _X, "y": _Y, "approval_id": _APPROVAL},
    ["x", "y"], _move)
computer_click_tool = _tool(
    "computer_click", "Click this computer's mouse at a position.",
    {"x": _X, "y": _Y, "target_label": _LABEL,
     "button": {"type": "string", "enum": ["left", "right", "middle"]},
     "clicks": {"type": "integer", "enum": [1, 2]},
     "approval_id": _APPROVAL},
    ["x", "y", "target_label"], _click)
computer_scroll_tool = _tool(
    "computer_scroll",
    "Scroll this computer's mouse wheel at a position "
    "(delta 120 = one notch up, -120 = down).",
    {"x": _X, "y": _Y,
     "delta": {"type": "integer"},
     "approval_id": _APPROVAL},
    ["x", "y", "delta"], _scroll)
computer_drag_tool = _tool(
    "computer_drag", "Drag with this computer's mouse.",
    {"x": _X, "y": _Y,
     "to_x": {"type": "integer"}, "to_y": {"type": "integer"},
     "target_label": _LABEL, "approval_id": _APPROVAL},
    ["x", "y", "to_x", "to_y", "target_label"], _drag)
computer_type_tool = _tool(
    "computer_type",
    "Type exact text on this computer's keyboard. A newline "
    "can send/submit, so it always asks. Never type passwords.",
    {"text": {"type": "string"}, "approval_id": _APPROVAL},
    ["text"], _type)
computer_keys_tool = _tool(
    "computer_keys",
    "Press keys on this computer, e.g. [\"ctrl\",\"s\"]. Enter "
    "and Delete/Backspace always ask.",
    {"keys": {"type": "array", "items": {"type": "string"}},
     "approval_id": _APPROVAL},
    ["keys"], _keys)
computer_open_app_tool = _tool(
    "computer_open_app",
    "Open an app on this computer by name, e.g. \"notepad\". "
    "Terminals, banking and password apps are refused.",
    {"app": {"type": "string"}, "approval_id": _APPROVAL},
    ["app"], _open_app)
computer_focus_window_tool = _tool(
    "computer_focus_window",
    "Bring an open window to the front (window_id from "
    "computer_screen).",
    {"window_id": {"type": "string"}, "approval_id": _APPROVAL},
    ["window_id"], _focus_window)
computer_stop_tool = ToolDefinition(
    name="computer_stop",
    description=("Stop computer control immediately: turns it "
                 "off, ends any session, cancels queued actions. "
                 "Use whenever the owner says stop."),
    parameters={"type": "object", "properties": {},
                "required": [], "additionalProperties": False},
    handler=_stop,
    capabilities=["computer_control"],
    category="computer",
    safety_level="safe",
    read_only=False,
    requires_confirmation=False,
)

COMPUTER_TOOLS = (
    computer_screen_tool,
    computer_screenshot_tool,
    computer_move_tool,
    computer_click_tool,
    computer_scroll_tool,
    computer_drag_tool,
    computer_type_tool,
    computer_keys_tool,
    computer_open_app_tool,
    computer_focus_window_tool,
    computer_stop_tool,
)
