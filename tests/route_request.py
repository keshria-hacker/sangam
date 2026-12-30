"""Minimal HTTP request for direct calls to routes that inspect query and body."""
from starlette.requests import Request


def empty_request() -> Request:
    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request({"type": "http", "query_string": b"", "headers": []}, receive)
