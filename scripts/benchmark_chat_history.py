"""Measure conversation load and search using generated data in an in-memory database."""

import argparse
import asyncio
import json
import math
import platform
import re
import statistics
import sys
import tracemalloc
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from urllib.parse import urlencode

from fastapi import APIRouter, FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mainfiles"))

from backend.api_routes import chats_routes
from backend.auth import get_current_user
from backend.database import Base, get_db
from backend.models import Chat, Message


async def measure(client, path, verify, repeats, *, timing_only=False):
    warm = await client.get(path)
    warm.raise_for_status()
    verify(warm.json())
    response_bytes = len(warm.content)
    del warm
    elapsed = []
    for _ in range(repeats):
        start = perf_counter()
        response = await client.get(path)
        elapsed.append((perf_counter() - start) * 1000)
        response.raise_for_status()
        del response
    peak_mib = None
    if not timing_only:
        tracemalloc.start()
        try:
            response = await client.get(path)
            response.raise_for_status()
            _, peak_bytes = tracemalloc.get_traced_memory()
            peak_mib = round(peak_bytes / (1024 * 1024), 2)
        finally:
            tracemalloc.stop()
    return {
        "p50_ms": round(statistics.median(elapsed), 1),
        "p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * 0.95) - 1], 1),
        "response_bytes": response_bytes,
        "python_allocation_peak_mib": peak_mib,
    }


async def measure_streaming_history(app, path, verify_tail, repeats):
    """Count original ASGI body bytes while keeping only a bounded validation tail."""
    async def read_stream(keep_tail=False):
        response_bytes = largest_chunk = 0
        tail = b""

        async def measured_app(scope, receive, send):
            successful = False

            async def measure_event(event):
                nonlocal successful, response_bytes, largest_chunk, tail
                if event["type"] == "http.response.start":
                    successful = event["status"] == 200
                elif successful and event["type"] == "http.response.body":
                    chunk = event.get("body", b"")
                    response_bytes += len(chunk)
                    largest_chunk = max(largest_chunk, len(chunk))
                    if keep_tail:
                        tail = tail[-16_384:] + chunk[-16_384:]
                    if event.get("more_body", False):
                        return
                    event = {**event, "body": b""}
                await send(event)

            await app(scope, receive, measure_event)

        async with AsyncClient(transport=ASGITransport(app=measured_app), base_url="http://fixture") as client:
            start = perf_counter()
            response = await client.get(path)
            elapsed = (perf_counter() - start) * 1000
            response.raise_for_status()
        return elapsed, response_bytes, largest_chunk, tail

    _, response_bytes, largest_chunk, tail = await read_stream(keep_tail=True)
    verify_tail(tail)
    elapsed = []
    for _ in range(repeats):
        duration, size, chunk_size, _ = await read_stream()
        if size != response_bytes:
            raise ValueError("Conversation response size changed across repetitions")
        elapsed.append(duration)
        largest_chunk = max(largest_chunk, chunk_size)
    return {
        "p50_ms": round(statistics.median(elapsed), 1),
        "p95_ms": round(sorted(elapsed)[math.ceil(len(elapsed) * 0.95) - 1], 1),
        "response_bytes": response_bytes,
        "max_asgi_body_bytes": largest_chunk,
        "python_allocation_peak_mib": None,
    }


async def benchmark(message_count, chat_count, repeats, *, with_sources=False, timing_only=False,
                    streaming_history=False):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    sessions = async_sessionmaker(engine)
    first_message = datetime(2026, 1, 1)
    needle = "benchmark end marker"
    chat_id = "000000000001"
    source_url = "https://example.test/evidence/last"

    def fixture_message(index):
        last = index == message_count - 1
        reply = index % 2 == 1 or (with_sources and last)
        sources = None
        if with_sources and reply:
            sources = json.dumps([
                {"index": 1, "title": "Model reference", "url": f"https://example.test/ref/{index}"},
                {"purpose": "prompt_context", "source_type": "document", "source_id": f"doc:{index}",
                 "title": "A file included in the prompt"},
                {"purpose": "prompt_context", "source_type": "web_search", "source_id": "web:0",
                 "title": "An external source included in the prompt",
                 "url": source_url if last else f"https://example.test/result/{index}"},
            ])
        return {
            "id": f"{index + 1:012x}",
            "chat_id": chat_id,
            "role": "assistant" if reply else "user",
            "content": ("Synthetic project discussion. " * 20) + (needle if last else f"Message {index}"),
            "created_at": first_message + timedelta(seconds=index),
            "citations_json": sources,
        }

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(insert(Chat), [
                {"id": f"{index + 1:012x}", "title": f"Fixture conversation {index + 1}"}
                for index in range(chat_count)
            ])
            if chat_count > 1:
                await conn.execute(insert(Message), [
                    {"id": f"{message_count + index:012x}", "chat_id": f"{index + 1:012x}",
                     "role": "user", "content": "Unrelated fixture discussion.", "created_at": first_message}
                    for index in range(1, chat_count)
                ])
            for offset in range(0, message_count, 500):
                await conn.execute(insert(Message), [
                    fixture_message(index)
                    for index in range(offset, min(offset + 500, message_count))
                ])

        async def fixture_db():
            async with sessions() as session:
                yield session

        app = FastAPI()
        app.dependency_overrides[get_db] = fixture_db
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id="benchmark-account")
        # Keep the real response models while excluding unrelated app routes and startup.
        history_routes = APIRouter()
        measured = {chats_routes.list_chats, chats_routes.get_chat}
        history_routes.routes.extend(
            route for route in chats_routes.router.routes if getattr(route, "endpoint", None) in measured
        )
        app.include_router(history_routes, prefix="/api")

        def verify_load(body):
            if len(body["messages"]) != message_count or not body["messages"][-1]["content"].endswith(needle):
                raise ValueError("Unexpected messages in the conversation response")
            if with_sources and not any(
                source.get("purpose") == "prompt_context" and source.get("url") == source_url
                for source in body["messages"][-1]["citations"]
            ):
                raise ValueError("Missing supplied context in the saved reply")

        def verify_search(body):
            if [chat["id"] for chat in body] != [chat_id]:
                raise ValueError("Search did not find the seeded message")

        def verify_tail(tail):
            count = re.search(rb'"message_count":(\d+)', tail)
            if count is None or int(count[1]) != message_count or needle.encode() not in tail:
                raise ValueError("Missing final seeded message or conversation count in the streamed response")
            if with_sources and source_url.encode() not in tail:
                raise ValueError("Missing supplied context in the streamed reply")

        history_path = f"/api/chats/{chat_id}"
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://fixture") as client:
            history = (
                await measure_streaming_history(app, history_path, verify_tail, repeats) if streaming_history else
                await measure(client, history_path, verify_load, repeats, timing_only=timing_only)
            )
            result = {
                "platform": platform.system(),
                "python": platform.python_version(),
                "messages": message_count,
                "conversations": chat_count,
                "iterations": repeats,
                "sources_per_reply": 3 if with_sources else 0,
                "history_client": "streaming_asgi" if streaming_history else "buffered_httpx",
                "load_conversation": history,
                "search_message_text": await measure(client, "/api/chats?q=benchmark%20end%20marker",
                                                     verify_search, repeats, timing_only=timing_only),
            }
            if with_sources:
                filter_query = urlencode({"source": source_url})
                result["search_source_url"] = await measure(client, f"/api/chats?{filter_query}", verify_search, repeats,
                                                            timing_only=timing_only)
            return result
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--messages", type=int, default=10_000)
    parser.add_argument("--chats", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=10)
    parser.add_argument("--with-sources", action="store_true", help="Include saved citations and context in each reply.")
    parser.add_argument("--timing-only", action="store_true", help="Skip the allocation profiler for capped processes.")
    parser.add_argument("--streaming-history", action="store_true",
                        help="Count History response chunks at the ASGI boundary without buffering the transcript.")
    args = parser.parse_args()
    if not 1 <= args.messages <= 100_000 or not 1 <= args.repeats <= 100:
        parser.error("use 1–100000 messages and 1–100 repeats")
    if not 1 <= args.chats <= 10_000:
        parser.error("use 1–10000 conversations")
    print(json.dumps(asyncio.run(benchmark(
        args.messages, args.chats, args.repeats, with_sources=args.with_sources, timing_only=args.timing_only,
        streaming_history=args.streaming_history,
    )), indent=2))


if __name__ == "__main__":
    main()
