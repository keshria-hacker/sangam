"""
Track the sources included in a single answer's prompt.
"""
from __future__ import annotations

from typing import Any


class AnswerProvenance:
    """Own the evidence for one response, including during streaming."""

    def __init__(self):
        self.used_nodes: list[dict[str, Any]] = []
        self._message_origins: dict[str, int] = {}

    def mark_used(  # noqa: PLR0913
        self, node_id: str, node_type: str, label: str, reason: str = "", *,
        message: dict | None = None, url: str | None = None,
    ):
        """Record a source and the prompt message that contains it."""
        if not any(n["id"] == node_id for n in self.used_nodes):
            node = {
                "id": node_id,
                "type": node_type,
                "label": label[:200],
                "reason": reason,
            }
            if url:
                node["url"] = url
            self.used_nodes.append(node)
            if message is not None:
                self._message_origins[node_id] = id(message)

    def retain_messages(self, messages: list[dict]):
        """Drop records for prompt messages omitted by the context budget."""
        retained = {id(message) for message in messages}
        self.used_nodes = [
            node for node in self.used_nodes
            if node["id"] not in self._message_origins or self._message_origins[node["id"]] in retained
        ]

    def prompt_sources(self) -> list[dict]:
        return [
            {
                "title": node["label"] or node["id"],
                "source_id": node["id"],
                "source_type": node["type"],
                "reason": node["reason"],
                "purpose": "prompt_context",
                **({"url": node["url"]} if "url" in node else {}),
            }
            for node in self.used_nodes
        ]

    def to_dict(self) -> dict[str, Any]:
        return {
            "used_nodes": self.used_nodes,
            "count": len(self.used_nodes),
        }

    def clear(self):
        self.used_nodes.clear()
        self._message_origins.clear()
