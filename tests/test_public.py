"""Tests of the public API: open model, light e5, limits, routes (no network)."""

import asyncio
import hashlib
import json
import os
from datetime import date
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from langchain_openai import ChatOpenAI
from sqlalchemy.exc import DBAPIError

from agent.llm import get_llm, invoke_structured
from agent.router import Route
from api import limits, public
from course.courses import load_registry, notions_path
from course.notions import load_catalog
from errors import AppError
from rag import fetch_model as fetcher
from rag.embeddings import load_model
from rag.onnx_model import OnnxModel, mean_pooling, model_dir
from rag.store import get_engine

SECRET = "a-shared-secret-for-the-tests"
ROUTE = {"route": "answer", "lang": "en", "search_query": "What is k-means?"}


# --- Open model on Cloudflare -------------------------------------------------


@pytest.fixture
def open_model(monkeypatch):
    """The real client, whose network is replaced: open_model(respond) -> llm, sent."""
    monkeypatch.setenv("LLM_PROVIDER", "cloudflare")
    monkeypatch.setenv("LLM_MODEL", "@cf/openai/gpt-oss-120b")
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-token")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "my-account")
    monkeypatch.setenv("LLM_OFFLINE", "0")
    monkeypatch.setenv("LLM_MAX_WAIT_S", "10")

    def build(respond) -> tuple[ChatOpenAI, list[httpx.Request]]:
        sent = []

        def handler(request: httpx.Request) -> httpx.Response:
            sent.append(request)
            return respond(request)

        llm = get_llm()
        http = httpx.Client(transport=httpx.MockTransport(handler))
        llm.root_client = llm.root_client.with_options(http_client=http)
        llm.client = llm.root_client.chat.completions
        return llm, sent

    return build


def completion(content: dict) -> httpx.Response:
    """A successful answer of the chat completions route."""
    message = {"role": "assistant", "content": json.dumps(content)}
    choice = {"index": 0, "message": message, "finish_reason": "stop"}
    usage = {"prompt_tokens": 200, "completion_tokens": 20, "total_tokens": 220}
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m"}
    return httpx.Response(200, json={**body, "choices": [choice], "usage": usage})


def test_the_missing_key_is_named(open_model, monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "")
    with pytest.raises(AppError, match="CLOUDFLARE_API_TOKEN") as caught:
        get_llm()
    assert caught.value.code == "llm_key"


def test_the_open_model_gets_a_strict_schema(open_model, tmp_path):
    llm, sent = open_model(lambda request: completion(ROUTE))
    assert invoke_structured(Route, "q", llm=llm, cache_dir=tmp_path) == Route(**ROUTE)
    assert sent[0].url.path == "/client/v4/accounts/my-account/ai/v1/chat/completions"
    body = json.loads(sent[0].content)
    assert body["model"] == "@cf/openai/gpt-oss-120b"
    assert body["reasoning_effort"] == "low"
    schema = body["response_format"]["json_schema"]
    assert schema["strict"] is True
    assert schema["schema"]["additionalProperties"] is False


@pytest.mark.parametrize(
    ("status", "code"),
    [(429, "quota"), (503, "overload"), (401, "llm_key"), (404, "llm")],
)
def test_a_refusal_has_its_code_and_nobody_waits(open_model, tmp_path, status, code):
    error = {"error": {"message": "refused", "code": status}}
    llm, sent = open_model(lambda request: httpx.Response(status, json=error))
    slept = []
    with pytest.raises(AppError) as caught:
        invoke_structured(Route, "q", llm=llm, cache_dir=tmp_path, sleep=slept.append)
    assert caught.value.code == code
    assert slept == [] and len(sent) == 1  # a minute is too long for a visitor


def test_the_open_model_is_unreachable(open_model, tmp_path):
    def no_network(request):
        raise httpx.ConnectError("no network")

    llm, _ = open_model(no_network)
    with pytest.raises(AppError) as caught:
        invoke_structured(Route, "q", llm=llm, cache_dir=tmp_path)
    assert caught.value.code == "llm_network"


# --- Light e5 -----------------------------------------------------------------


def test_mean_pooling_ignores_padding():
    hidden = np.array([[[1.0, 3.0], [3.0, 5.0], [100.0, 100.0]]])
    assert mean_pooling(hidden, np.array([[1, 1, 0]])).tolist() == [[2.0, 4.0]]


@pytest.fixture
def model_host(monkeypatch, tmp_path):
    """An empty model folder, and a fake Hugging Face that counts the downloads."""
    monkeypatch.setenv("ONNX_MODEL_DIR", str(tmp_path / "e5"))
    digest = hashlib.sha256(b"weights").hexdigest()
    monkeypatch.setattr(fetcher, "FILES", {"model.onnx": ("onnx/m.onnx", digest)})
    host = SimpleNamespace(content=b"weights", calls=0)

    def fake_get(url, **options):
        host.calls += 1
        request = httpx.Request("GET", url)
        return httpx.Response(200, content=host.content, request=request)

    monkeypatch.setattr(fetcher.httpx, "get", fake_get)
    return host


def test_the_model_is_downloaded_once(model_host):
    fetcher.fetch_model()
    fetcher.fetch_model()
    assert (model_dir() / "model.onnx").read_bytes() == b"weights"
    assert model_host.calls == 1


def test_a_modified_model_is_refused(model_host):
    model_host.content = b"something else"
    with pytest.raises(RuntimeError, match="SHA-256"):
        fetcher.fetch_model()
    assert not (model_dir() / "model.onnx").exists()


def test_onnx_model_encodes_in_batches():
    model = OnnxModel.__new__(OnnxModel)  # no file: fake tokenizer and network
    encoding = SimpleNamespace(ids=[5, 6], attention_mask=[1, 1])
    model.tokenizer = SimpleNamespace(
        encode_batch=lambda texts: [encoding for _ in texts]
    )
    model.session = SimpleNamespace(
        run=lambda _, feed: [np.full((*feed["input_ids"].shape, 4), 2.0)]
    )
    model.inputs = {"input_ids", "attention_mask"}
    vectors = model.encode(["a", "b", "c"], batch_size=2)
    assert vectors.shape == (3, 4)
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1)


def test_the_onnx_backend_is_chosen_by_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "onnx")
    monkeypatch.setattr("rag.onnx_model.OnnxModel", lambda: "light model")
    load_model.cache_clear()
    assert load_model("any") == "light model"
    load_model.cache_clear()


# --- Limits -------------------------------------------------------------------


@pytest.fixture
def counter(monkeypatch):
    """The usage table, replaced by a dictionary."""
    used = {}

    async def add_one(engine, day, visitor):
        used[visitor] = used.get(visitor, 0) + 1
        return used[visitor]

    monkeypatch.setattr(limits, "add_one", add_one)
    return used


def test_visitor_id_hides_the_address_and_changes_every_day():
    first = limits.visitor_id("203.0.113.7", date(2026, 12, 25), SECRET)
    assert "203" not in first and len(first) == 64
    assert first != limits.visitor_id("203.0.113.7", date(2026, 12, 26), SECRET)
    assert first != limits.visitor_id("203.0.113.8", date(2026, 12, 25), SECRET)


def test_a_blocked_visitor_uses_no_shared_quota(counter):
    for _ in range(limits.VISITOR_LIMIT):
        asyncio.run(limits.check_limits(None, "203.0.113.7", SECRET))
    with pytest.raises(AppError) as caught:
        asyncio.run(limits.check_limits(None, "203.0.113.7", SECRET))
    assert caught.value.code == "visitor_limit"
    assert counter[limits.EVERYBODY] == limits.VISITOR_LIMIT
    asyncio.run(limits.check_limits(None, "203.0.113.8", SECRET))  # someone else


def test_the_daily_limit_stops_everybody(counter):
    counter[limits.EVERYBODY] = limits.DAILY_LIMIT
    with pytest.raises(AppError) as caught:
        asyncio.run(limits.check_limits(None, "203.0.113.7", SECRET))
    assert caught.value.code == "daily_limit"


@pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL"), reason="TEST_DATABASE_URL not set"
)
def test_limits_in_postgres():
    async def scenario():
        engine = get_engine(os.environ["TEST_DATABASE_URL"])
        old, day = date(2000, 1, 1), limits.today()
        try:
            await limits.prepare(engine)
            await limits.add_one(engine, old, "test-visitor")
            both = [limits.add_one(engine, day, "test-visitor") for _ in range(5)]
            counts = await asyncio.gather(*both)  # simultaneous questions
            await limits.prepare(engine)  # forgets the old day
            return sorted(counts), await limits.add_one(engine, old, "test-visitor")
        finally:
            async with engine.begin() as conn:
                await conn.exec_driver_sql(
                    "DELETE FROM public_usage WHERE visitor = 'test-visitor'"
                )
            await engine.dispose()

    assert asyncio.run(scenario()) == ([1, 2, 3, 4, 5], 1)


# --- Routes -------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch, counter):
    """The public API without lifespan: fake graph, real notions."""

    async def ainvoke(state):
        return {**state, "route": "answer", "lang": "en", "answer": "A", "status": "ok"}

    monkeypatch.setenv("PUBLIC_API_SECRET", SECRET)
    state = public.app.state
    state.engine, state.registry = None, load_registry()
    state.catalogs = {
        c.id: load_catalog(notions_path(c.id)) for c in state.registry.courses
    }
    state.graph = SimpleNamespace(ainvoke=ainvoke)
    headers = {"X-Api-Secret": SECRET, "X-Visitor": "203.0.113.7"}
    return TestClient(public.app, headers=headers, raise_server_exceptions=False)


def test_public_chat_answers_and_counts(client, counter):
    reply = client.post("/chat", json={"message": "What is k-means?"})
    assert (reply.status_code, reply.json()["answer"]) == (200, "A")
    assert counter[limits.EVERYBODY] == 1


@pytest.mark.parametrize("path", ["/chat", "/feynman"])
def test_public_routes_need_the_secret(client, counter, path):
    reply = client.post(path, json={"message": "hi"}, headers={"X-Api-Secret": "no"})
    assert reply.status_code == 403
    assert counter == {}


def test_public_limit_has_its_code(client, counter):
    counter[limits.EVERYBODY] = limits.DAILY_LIMIT
    reply = client.post("/chat", json={"message": "What is k-means?"})
    assert (reply.status_code, reply.json()["code"]) == (503, "daily_limit")


def test_public_feynman_is_scored_by_code(client, monkeypatch):
    result = {"covered": [], "missing": ["x"], "errors": [], "score": 0}
    result |= {"follow_up": "Why?", "pages": [1]}
    monkeypatch.setattr(public, "evaluate_explanation", lambda *args: result)
    notion = public.app.state.catalogs["data-science"].notions[0].id
    body = {"notion_id": notion, "explanation": "An explanation long enough."}
    assert client.post("/feynman", json=body).json() == {**result, "recorded": False}
    missing = client.post("/feynman", json={**body, "notion_id": "nope"})
    assert missing.status_code == 404


def test_public_api_has_no_other_route(client):
    assert client.get("/health").json() == {"status": "ok"}
    for path in ("/courses", "/docs", "/openapi.json", "/auth/login", "/book.pdf"):
        assert client.get(path).status_code == 404


def test_public_database_failure_has_its_code(client, monkeypatch):
    async def broken(*args):
        raise DBAPIError("SELECT", {}, Exception("refused"))

    monkeypatch.setattr(public, "check_limits", broken)
    reply = client.post("/chat", json={"message": "hi"})
    assert (reply.status_code, reply.json()["code"]) == (503, "database")


def test_real_variables_win_over_the_defaults(monkeypatch):
    for name in public.SETTINGS:
        monkeypatch.setenv(name, "")  # so that monkeypatch restores them afterwards
        monkeypatch.delenv(name)
    monkeypatch.setenv("LLM_MODEL", "another/model")
    public.use_settings()
    assert os.environ["LLM_MODEL"] == "another/model"
    assert os.environ["EMBEDDING_BACKEND"] == "onnx"
