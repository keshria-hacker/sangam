"""Phase 10 P10-PERF: shared field-adapter + typed-signature caches.

Profile (base 93237838): route registration was ~46% of the ~5.1 s
CPU ``import backend.main``; 2,836 ModelFields were built for only
817 distinct field definitions (the auth header field alone 1,179
times). ``backend.field_adapter_cache`` shares one pydantic
TypeAdapter per distinct definition and caches typed signatures per
dependency callable. These tests pin that behaviour is identical:
validation, defaults, aliases, constraints, serialization, OpenAPI,
dependency invocation, and the stock fallback for unfreezable
fields. Import CPU median 5.35 s -> 4.32 s, RSS 149.1 -> 144.3 MB,
spawn-to-health 6.34 s -> 5.52 s (interleaved A/B, 5 pairs;
see RESUME.md P10-PERF).
"""
import os
import subprocess
import sys
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

import pytest

os.environ.setdefault("TEST_MODE", "1")

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT / "mainfiles") not in sys.path:
    sys.path.insert(0, str(_ROOT / "mainfiles"))


@pytest.fixture(scope="module")
def client():
    from backend.field_adapter_cache import install_field_caches
    from fastapi import Depends, FastAPI, Header, Query
    from fastapi.testclient import TestClient
    from pydantic import BaseModel

    assert install_field_caches() is True
    assert install_field_caches() is True  # idempotent

    calls = {"dep": 0}

    def dep(authorization: str | None = Header(default=None)):
        calls["dep"] += 1
        return authorization

    class Colour(StrEnum):
        red = "red"
        blue = "blue"

    class Body(BaseModel):
        name: str
        count: int = 3

    app = FastAPI()

    @app.get("/a/{item_id}")
    def a(item_id: str, limit: int = 50, user=Depends(dep)):
        return {"item": item_id, "limit": limit, "user": user}

    @app.get("/b/{item_id}")
    def b(item_id: str, limit: int = 20, user=Depends(dep)):
        return {"item": item_id, "limit": limit, "user": user}

    @app.get("/c")
    def c(
        q: Annotated[int, Query(ge=1, le=10)] = 5,
        colour: Colour = Colour.red,
        tags: list[str] = Query(default=[]),
        x_token: str | None = Header(default=None),
    ):
        return {"q": q, "colour": colour, "tags": tags, "tok": x_token}

    @app.post("/d", response_model=Body)
    def d(body: Body):
        return body

    with TestClient(app) as test_client:
        test_client.calls = calls  # type: ignore[attr-defined]
        yield test_client


def test_defaults_stay_distinct_per_route(client):
    # Same annotation/name, different defaults: adapters must not merge.
    assert client.get("/a/x").json() == {"item": "x", "limit": 50, "user": None}
    assert client.get("/b/x").json() == {"item": "x", "limit": 20, "user": None}
    assert client.get("/a/x", params={"limit": "7"}).json()["limit"] == 7


def test_dependency_runs_every_request_and_header_flows(client):
    before = client.calls["dep"]
    resp = client.get("/a/x", headers={"authorization": "Bearer t"})
    assert resp.json()["user"] == "Bearer t"
    client.get("/b/y")
    # Signature/adapter caching never caches the dependency result.
    assert client.calls["dep"] == before + 2


def test_validation_constraints_alias_and_enum(client):
    assert client.get("/c").json() == {
        "q": 5, "colour": "red", "tags": [], "tok": None}
    ok = client.get(
        "/c", params={"q": 10, "colour": "blue", "tags": ["u", "v"]},
        headers={"x-token": "abc"})
    assert ok.json() == {"q": 10, "colour": "blue",
                         "tags": ["u", "v"], "tok": "abc"}
    assert client.get("/c", params={"q": 0}).status_code == 422
    assert client.get("/c", params={"q": 11}).status_code == 422
    assert client.get("/c", params={"q": "nope"}).status_code == 422
    assert client.get("/c", params={"colour": "green"}).status_code == 422


def test_body_and_response_serialization(client):
    assert client.post("/d", json={"name": "n"}).json() == {
        "name": "n", "count": 3}
    assert client.post(
        "/d", json={"name": "n", "count": "4"}).json()["count"] == 4
    assert client.post("/d", json={}).status_code == 422


def test_openapi_schema_unchanged(client):
    schema = client.get("/openapi.json").json()
    a_params = {p["name"]: p for p in schema["paths"]["/a/{item_id}"]["get"]["parameters"]}
    b_params = {p["name"]: p for p in schema["paths"]["/b/{item_id}"]["get"]["parameters"]}
    assert a_params["limit"]["schema"]["default"] == 50
    assert b_params["limit"]["schema"]["default"] == 20
    assert a_params["authorization"]["in"] == "header"
    assert a_params["authorization"]["required"] is False
    c_params = {p["name"]: p for p in schema["paths"]["/c"]["get"]["parameters"]}
    assert c_params["q"]["schema"]["minimum"] == 1
    assert c_params["q"]["schema"]["maximum"] == 10
    assert c_params["x-token"]["in"] == "header"


def test_identical_fields_share_one_adapter():
    from backend.field_adapter_cache import install_field_caches
    from fastapi import FastAPI

    assert install_field_caches() is True
    app = FastAPI()

    @app.get("/one/{run_id}")
    def one(run_id: str, limit: int = 50):
        return {}

    @app.get("/two/{run_id}")
    def two(run_id: str, limit: int = 50):
        return {}

    @app.get("/three/{run_id}")
    def three(run_id: str, limit: int = 51):
        return {}

    fields = {}
    for route in app.routes:
        dependant = getattr(route, "dependant", None)
        if dependant is None:
            continue
        for param in dependant.path_params + dependant.query_params:
            fields.setdefault(route.path, {})[param.name] = param
    # Identical definitions share the compiled adapter...
    assert (fields["/one/{run_id}"]["run_id"]._type_adapter
            is fields["/two/{run_id}"]["run_id"]._type_adapter)
    assert (fields["/one/{run_id}"]["limit"]._type_adapter
            is fields["/two/{run_id}"]["limit"]._type_adapter)
    # ...different defaults do not.
    assert (fields["/one/{run_id}"]["limit"]._type_adapter
            is not fields["/three/{run_id}"]["limit"]._type_adapter)


def test_unfreezable_field_falls_back_to_stock():
    from backend.field_adapter_cache import install_field_caches
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    assert install_field_caches() is True

    class Unhashable:
        __hash__ = None  # type: ignore[assignment]

    marker = Unhashable()
    # Direct field construction: the unhashable default cannot be
    # frozen into a cache key, so stock construction must run and
    # still validate/return defaults correctly.
    from fastapi.utils import create_model_field

    field = create_model_field(name="value", type_=Any, default=marker)
    # Pydantic smart-deepcopies defaults; identity is not stock
    # semantics, type + validation are.
    assert isinstance(field.get_default(), Unhashable)
    assert field.validate(123) == (123, [])
    app = FastAPI()

    @app.get("/u")
    def u(limit: int = 3):
        return {"limit": limit}

    with TestClient(app) as test_client:
        assert test_client.get("/u").json() == {"limit": 3}


def test_backend_main_import_uses_cache_and_keeps_routes(tmp_path):
    env = dict(
        os.environ,
        DATABASE_URL=f"sqlite:///{tmp_path}/p10perf.db",
        TEST_MODE="1",
    )
    code = (
        "from backend.field_adapter_cache import cache_stats\n"
        "import backend.main\n"
        "print(cache_stats())\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=_ROOT / "mainfiles",
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    stats = eval(result.stdout.strip().splitlines()[-1])  # noqa: S307 - own output
    # Distinct definitions cached (50 at Phase 35 lazy slice 11; 78 at slice 10; was 817 eager),
    # far fewer than the 2,836 fields constructed.
    assert 30 < stats["adapters"] < 1500
    assert stats["signatures"] > 50  # 83 at lazy slice 11
