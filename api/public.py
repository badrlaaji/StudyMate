"""Public API: free questions and explanations, answered by an open model.

Run: uv run uvicorn api.public:app --port 8001
Much smaller than api/main.py: no upload, no account, no Spring. Only the Next.js server
calls it (shared secret), for what the prepared answers of the demo do not cover.
"""

import asyncio
import hmac
import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request

from agent.feynman import evaluate_explanation
from agent.graph import build_graph, to_response
from api.failures import add_failure_handlers
from api.limits import check_limits, prepare
from api.schemas import ChatRequest, ChatResponse, FeynmanRequest, FeynmanResponse
from config import get_env
from course.courses import get_course, load_registry, notions_path
from course.notions import Notion, load_catalog
from rag.embeddings import load_model, model_name
from rag.fetch_model import fetch_model
from rag.store import get_engine

# Default settings of this API; the keys and addresses come from the host's secrets.
SETTINGS = {
    "LLM_PROVIDER": "cloudflare",
    "LLM_MODEL": "@cf/openai/gpt-oss-120b",
    "LLM_MAX_WAIT_S": "10",  # a visitor does not wait a minute
    "LLM_CACHE_DIR": "/tmp/studymate-llm",  # the only writable folder on the host
    "ONNX_MODEL_DIR": "/tmp/studymate-e5",
    "EMBEDDING_BACKEND": "onnx",
}


def use_settings() -> None:
    """Apply the defaults, before .env is read; real variables win."""
    for name, value in SETTINGS.items():
        os.environ.setdefault(name, value)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the database, load the books' notions, warm up the embedding model."""
    use_settings()
    app.state.engine = get_engine()
    app.state.registry = load_registry()
    app.state.catalogs = {
        course.id: load_catalog(notions_path(course.id))
        for course in app.state.registry.courses
        if not course.uploaded
    }
    # No catalogue and no Spring client: the quiz and the plan never call the LLM here,
    # Next.js answers them from the prepared data.
    app.state.graph = build_graph(app.state.engine, None, app.state.registry, {})
    await prepare(app.state.engine)
    await asyncio.to_thread(fetch_model)  # a few seconds, at the first start only
    await asyncio.to_thread(load_model, model_name())
    yield
    await app.state.engine.dispose()


app = FastAPI(
    title="StudyMate public API", lifespan=lifespan, docs_url=None, openapi_url=None
)
add_failure_handlers(app)


async def count_visitor(
    request: Request, x_api_secret: str = Header(""), x_visitor: str = Header("")
) -> None:
    """Refuse anyone but our Next.js server, then count the visitor's question."""
    secret = get_env("PUBLIC_API_SECRET")
    if not hmac.compare_digest(x_api_secret.encode(), secret.encode()):
        raise HTTPException(status_code=403, detail="Forbidden")
    await check_limits(request.app.state.engine, x_visitor, secret)


def find_course(request: Request, course_id: str | None) -> str:
    """Return the id of a public course or a 404."""
    try:
        course = get_course(request.app.state.registry, course_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown course") from error
    if course.id not in request.app.state.catalogs:  # uploaded: private
        raise HTTPException(status_code=404, detail="Unknown course")
    return course.id


def find_notion(request: Request, course_id: str, notion_id: str) -> Notion:
    """Return a notion of a course or a 404."""
    for notion in request.app.state.catalogs[course_id].notions:
        if notion.id == notion_id:
            return notion
    raise HTTPException(status_code=404, detail="Unknown notion")


@app.get("/health")
async def health() -> dict:
    """The server is up (no database call: this route is open to everyone)."""
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse, dependencies=[Depends(count_visitor)])
async def chat(body: ChatRequest, request: Request) -> dict:
    """Answer a free question with verified citations."""
    course = find_course(request, body.course)
    state = {"message": body.message, "course": course}
    return to_response(await request.app.state.graph.ainvoke(state))


@app.post(
    "/feynman", response_model=FeynmanResponse, dependencies=[Depends(count_visitor)]
)
async def feynman(body: FeynmanRequest, request: Request) -> dict:
    """Judge an explanation; the score stays in the visitor's browser."""
    notion = find_notion(request, find_course(request, body.course), body.notion_id)
    result = await asyncio.to_thread(
        evaluate_explanation, notion, body.explanation, body.lang
    )
    return {**result, "recorded": False}
