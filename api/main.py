"""FastAPI service: agent, course library, Feynman, quiz and relays to Spring.

Run: uv run uvicorn api.main:app --reload --port 8000
Next.js is the only client of this API; this API is the only client of Spring.
Every endpoint takes an optional course id (course/courses.json); none = default.
"""

import asyncio
import logging
import socket
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from agent.feynman import evaluate_explanation
from agent.graph import build_graph, to_response
from agent.llm import has_llm_key, is_offline
from agent.plan import PLAN_SIZE, build_plan
from agent.quiz import answer_status, build_quiz, notion_scores
from agent.review import review_schedule
from agent.spring import (
    fetch_history,
    fetch_mastery,
    fetch_weak_notions,
    make_client,
    post_quiz_answers,
    post_score,
    relay,
    spring_alive,
)
from agent.tracing import set_attributes, setup, span
from api.schemas import (
    AuthRequest,
    ChatRequest,
    ChatResponse,
    CourseOut,
    FeynmanRequest,
    FeynmanResponse,
    Lang,
    NotionOut,
    QuizRequest,
    QuizResultRequest,
    QuizResultResponse,
    StudyGoal,
    StudyStart,
    StudyUpdate,
)
from api.uploads import job_state
from api.uploads import router as uploads_router
from course.courses import (
    COURSE_ID_PATTERN,
    Course,
    Registry,
    get_course,
    load_registry,
    notions_path,
    pdf_path,
)
from course.notions import Catalog, Notion, load_catalog
from rag.embeddings import load_model, model_name
from rag.store import chunk_counts, get_engine

logging.basicConfig(level=logging.INFO)
CourseQuery = Annotated[str | None, Query(pattern=COURSE_ID_PATTERN)]
INDEX_HINT = "No index yet: run uv run python -m course.add <course>."
DATABASE_HINT = "The database does not answer: check DATABASE_URL in .env."
UNDEFINED_TABLE = "42P01"  # PostgreSQL: the chunks table was never created
UNREACHABLE = (ConnectionError, socket.gaierror, TimeoutError)  # refused, no such host


def load_catalogs(registry: Registry) -> dict[str, Catalog]:
    """Notion catalogues of the courses that already have one."""
    return {
        course.id: load_catalog(notions_path(course.id, course.uploaded))
        for course in registry.courses
        if notions_path(course.id, course.uploaded).exists()
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Open the database pool and the Spring client, warm up the embedding model."""
    app.state.tracing = setup()  # MLflow traces only when MLFLOW_TRACKING_URI is set
    app.state.engine = get_engine()
    app.state.http = make_client()
    app.state.registry = load_registry()
    app.state.catalogs = load_catalogs(app.state.registry)
    app.state.graph = build_graph(
        app.state.engine, app.state.http, app.state.registry, app.state.catalogs
    )
    app.state.jobs = {}  # processing of uploaded courses
    app.state.job_lock = asyncio.Lock()
    app.state.tasks = set()
    await asyncio.to_thread(load_model, model_name())
    yield
    await app.state.http.aclose()
    await app.state.engine.dispose()


app = FastAPI(title="StudyMate API", version="2.1.0", lifespan=lifespan)
app.include_router(uploads_router)


def problem(status: int, code: str, detail: str) -> JSONResponse:
    """An error body: "code" for the web page, "detail" for people."""
    return JSONResponse(status_code=status, content={"code": code, "detail": detail})


@app.exception_handler(RuntimeError)
async def known_failure(request: Request, error: RuntimeError) -> JSONResponse:
    """LLM or index not ready (errors.py): a clear 503 with its code, not a crash."""
    logging.error("%s: %s", request.url.path, error)
    return problem(503, getattr(error, "code", "unknown"), str(error))


@app.exception_handler(DBAPIError)
async def database_failure(request: Request, error: DBAPIError) -> JSONResponse:
    """SQL error: the index is missing (no table), or the database refuses us."""
    logging.error("SQL error: %s", error.orig)
    if getattr(error.orig, "sqlstate", None) == UNDEFINED_TABLE:
        return problem(503, "not_indexed", INDEX_HINT)
    return problem(503, "database", DATABASE_HINT)


async def database_unreachable(request: Request, error: Exception) -> JSONResponse:
    """No connection at all: asyncpg raises plain system errors, not SQL ones."""
    logging.error("Database unreachable: %s", error)
    return problem(503, "database", DATABASE_HINT)


for error_type in UNREACHABLE:
    app.add_exception_handler(error_type, database_unreachable)


def bearer(request: Request) -> str | None:
    """The user's JWT from "Authorization: Bearer <token>", relayed to Spring as is."""
    header = request.headers.get("authorization", "")
    token = header.removeprefix("Bearer ").strip()
    return token if header.startswith("Bearer ") and token else None


def find_course(request: Request, course_id: str | None) -> Course:
    """Return a course of the registry or a 404."""
    try:
        return get_course(request.app.state.registry, course_id)
    except KeyError as error:
        detail = f"Unknown course: {course_id}"
        raise HTTPException(status_code=404, detail=detail) from error


def find_catalog(request: Request, course: Course) -> Catalog:
    """Return the notion catalogue of a course or a 404 with the command to run."""
    catalog = request.app.state.catalogs.get(course.id)
    if catalog is None:
        detail = f"No notions yet for {course.id}: run python -m course.add {course.id}"
        raise HTTPException(status_code=404, detail=detail)
    return catalog


def find_notion(catalog: Catalog, notion_id: str) -> Notion:
    """Return a notion of the catalogue or a 404."""
    for notion in catalog.notions:
        if notion.id == notion_id:
            return notion
    raise HTTPException(status_code=404, detail=f"Unknown notion: {notion_id}")


async def indexed_chunks(request: Request) -> dict[str, int] | None:
    """Chunks stored per course; None if the database cannot tell."""
    try:
        return await chunk_counts(request.app.state.engine, model_name())
    except DBAPIError as error:
        missing = getattr(error.orig, "sqlstate", None) == UNDEFINED_TABLE
        return {} if missing else None  # no table yet = nothing indexed
    except Exception:  # database down: the library still lists the courses
        return None


@app.get("/health")
async def health(request: Request) -> dict:
    """Wake the database (Neon sleeps when idle) and report the dependencies."""
    try:
        async with request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        database = True
    except Exception:  # any connection problem means "down"
        database = False
    spring = await spring_alive(request.app.state.http)
    return {
        "status": "ok" if database else "degraded",
        "database": database,
        "spring": spring,
        "llm": has_llm_key() or is_offline(),
    }


@app.get("/courses", response_model=list[CourseOut])
async def courses(request: Request, lang: Lang = "en") -> list[dict]:
    """The course library, with what is ready for each course."""
    registry = request.app.state.registry
    counts = await indexed_chunks(request)
    rows = []
    for course in registry.courses:
        catalog = request.app.state.catalogs.get(course.id)
        job = job_state(request.app, course)
        rows.append(
            {
                "id": course.id,
                "title": course.title,
                "scope": course.scope_fr if lang == "fr" else course.scope_en,
                "book_lang": course.book_lang,
                "license": course.license,
                "attribution": course.attribution,
                "book_url": course.book_url,
                "default": course.id == registry.default,
                "pdf": pdf_path(course.id).exists(),
                "chunks": None if counts is None else counts.get(course.id, 0),
                "notions": len(catalog.notions) if catalog else 0,
                "validated": bool(catalog and catalog.validated),
                "uploaded": course.uploaded,
                "job": job["state"] if course.uploaded else None,
                "job_detail": job["detail"] if course.uploaded else "",
            }
        )
    return rows


@app.post("/chat", response_model=ChatResponse)
async def chat(body: ChatRequest, request: Request) -> dict:
    """Route the message, then answer with verified citations, a quiz or a plan."""
    course = find_course(request, body.course)
    with span("POST /chat", "CHAIN", {"course": course.id}) as root:
        state = await request.app.state.graph.ainvoke(
            {"message": body.message, "course": course.id, "token": bearer(request)}
        )
        response = to_response(state)
        set_attributes(root, {"route": response["route"], "status": response["status"]})
    return response


@app.get("/notions", response_model=list[NotionOut])
async def notions(
    request: Request, lang: Lang = "en", course: CourseQuery = None
) -> list[dict]:
    """The notion catalogue of a course in English or French."""
    catalog = find_catalog(request, find_course(request, course))
    return [
        {
            "id": n.id,
            "name": n.name_fr if lang == "fr" else n.name_en,
            "chapter": n.chapter,
            "section": n.section,
            "pages": n.pages,
            "key_ideas": [k.fr if lang == "fr" else k.en for k in n.key_ideas],
        }
        for n in catalog.notions
    ]


@app.post("/feynman", response_model=FeynmanResponse)
async def feynman(body: FeynmanRequest, request: Request) -> dict:
    """Judge an explanation, compute the score by code, record it in Spring."""
    course = find_course(request, body.course)
    notion = find_notion(find_catalog(request, course), body.notion_id)
    with span("POST /feynman", "CHAIN", {"course": course.id, "notion": notion.id}):
        result = await asyncio.to_thread(
            evaluate_explanation, notion, body.explanation, body.lang
        )
    token = bearer(request)
    recorded = token is not None and await post_score(
        request.app.state.http, course.id, notion.id, "FEYNMAN", result["score"], token
    )
    return {**result, "recorded": recorded}


@app.post("/quiz")
async def quiz(body: QuizRequest, request: Request) -> dict:
    """Multiple-choice quiz on the weakest notions (random ones if Spring is down)."""
    course = find_course(request, body.course)
    catalog = find_catalog(request, course)
    state = request.app.state
    token = bearer(request)
    with span("POST /quiz", "CHAIN", {"course": course.id, "questions": body.n}):
        questions, degraded = await build_quiz(
            state.engine, state.http, course.id, catalog, body.n, body.lang, token=token
        )
    status = "signed_out" if token is None else "degraded" if degraded else "ok"
    return {"questions": [q.model_dump() for q in questions], "status": status}


@app.post("/quiz/result", response_model=QuizResultResponse)
async def quiz_result(body: QuizResultRequest, request: Request) -> dict:
    """Grade by code (no LLM); record the scores per notion and the quiz log."""
    course = find_course(request, body.course)
    http = request.app.state.http
    token = bearer(request)
    results = [
        (a.notion_id, a.chosen_index == a.answer_index)
        for a in body.answers
        if a.chosen_index is not None  # a skipped question is not graded
    ]
    scores = notion_scores(results)
    recorded = [token is not None]  # signed out: graded, not saved
    if token:
        recorded += [
            await post_score(http, course.id, notion_id, "QUIZ", score, token)
            for notion_id, score in scores.items()
        ]
    log = [
        {
            "notionId": a.notion_id,
            "status": answer_status(a.chosen_index, a.answer_index),
        }
        for a in body.answers
    ]
    if token:
        quiz_id = str(uuid.uuid4())
        recorded.append(await post_quiz_answers(http, course.id, quiz_id, log, token))
    skipped = sum(row["status"] == "SKIPPED" for row in log)
    return {"scores": scores, "recorded": all(recorded), "skipped": skipped}


@app.get("/mastery")
async def mastery(request: Request, course: CourseQuery = None) -> dict:
    """Relay the mastery of every scored notion of a course from Spring."""
    course_id = find_course(request, course).id
    token = bearer(request)
    if token is None:
        return {"notions": [], "status": "signed_out"}
    data = await fetch_mastery(request.app.state.http, course_id, token)
    return {"notions": data or [], "status": "degraded" if data is None else "ok"}


@app.get("/plan")
async def plan(request: Request, lang: Lang = "en", course: CourseQuery = None) -> dict:
    """Revision plan without LLM: weakest notions first, with pages to re-read."""
    found = find_course(request, course)
    catalog = find_catalog(request, found)
    token = bearer(request)
    if token is None:
        return {"plan": [], "status": "signed_out"}
    weak = await fetch_weak_notions(request.app.state.http, found.id, PLAN_SIZE, token)
    if weak is None:
        return {"plan": [], "status": "degraded"}
    return {"plan": build_plan(weak, catalog, lang), "status": "ok"}


@app.get("/review")
async def review(
    request: Request, lang: Lang = "en", course: CourseQuery = None
) -> dict:
    """Next review date (FSRS) of every scored notion, the most urgent first."""
    found = find_course(request, course)
    catalog = find_catalog(request, found)
    token = bearer(request)
    if token is None:
        return {"reviews": [], "status": "signed_out"}
    history = await fetch_history(request.app.state.http, found.id, token)
    if history is None:
        return {"reviews": [], "status": "degraded"}
    now = datetime.now(UTC)
    return {"reviews": review_schedule(history, catalog, lang, now), "status": "ok"}


@app.post("/auth/register")
async def register(body: AuthRequest, request: Request) -> JSONResponse:
    """Create an account (Spring hashes the password; FastAPI never stores it)."""
    status, data = await relay(
        request.app.state.http, "POST", "/api/auth/register", body.model_dump()
    )
    return JSONResponse(status_code=status, content=data)


@app.post("/auth/login")
async def login(body: AuthRequest, request: Request) -> JSONResponse:
    """Check the password in Spring and return its signed token (JWT)."""
    status, data = await relay(
        request.app.state.http, "POST", "/api/auth/login", body.model_dump()
    )
    return JSONResponse(status_code=status, content=data)


@app.get("/me")
async def me(request: Request) -> JSONResponse:
    """The signed-in account, as Spring sees the token (401 without one)."""
    token = bearer(request)
    if token is None:
        return JSONResponse(status_code=401, content={"detail": "Sign in first."})
    status, data = await relay(request.app.state.http, "GET", "/api/me", token=token)
    return JSONResponse(status_code=status, content=data)


async def relay_as_user(
    request: Request, method: str, path: str, body: dict | None = None
) -> JSONResponse:
    """Pass a presence, goal or trophy request to Spring with the user's token."""
    token = bearer(request)
    if token is None:
        return JSONResponse(status_code=401, content={"detail": "Sign in first."})
    status, data = await relay(request.app.state.http, method, path, body, token)
    return JSONResponse(status_code=status, content=data)


@app.post("/study/sessions")
async def study_start(body: StudyStart, request: Request) -> JSONResponse:
    """Start a study session (presence mode or manual timer)."""
    course = find_course(request, body.course)
    payload = {"courseId": course.id, "mode": body.mode}
    return await relay_as_user(request, "POST", "/api/study/sessions", payload)


@app.patch("/study/sessions/{session_id}")
async def study_update(
    session_id: int, body: StudyUpdate, request: Request
) -> JSONResponse:
    """Send the new total of active seconds; Spring refuses more than real time."""
    payload = {"activeSeconds": body.active_seconds}
    path = f"/api/study/sessions/{session_id}"
    return await relay_as_user(request, "PATCH", path, payload)


@app.put("/study/goal")
async def study_goal(body: StudyGoal, request: Request) -> JSONResponse:
    """Set the daily goal (5 to 480 minutes) and the time zone of "today"."""
    return await relay_as_user(request, "PUT", "/api/study/goal", body.model_dump())


@app.get("/study/summary")
async def study_summary(request: Request) -> JSONResponse:
    """Estimated study time today, goal, streak, total and the last 7 days."""
    return await relay_as_user(request, "GET", "/api/study/summary")


@app.get("/trophies")
async def trophies(request: Request) -> JSONResponse:
    """The 6 trophies, won or not; Spring computes them."""
    return await relay_as_user(request, "GET", "/api/trophies")


@app.get("/book.pdf")
async def book_pdf(request: Request, course: CourseQuery = None) -> FileResponse:
    """Serve the local PDF of a course to the PDF panel (never stored in Git)."""
    found = find_course(request, course)
    path = pdf_path(found.id)
    if not path.exists():
        detail = f"Run python -m scripts.download_book {found.id} first."
        raise HTTPException(status_code=404, detail=detail)
    return FileResponse(path, media_type="application/pdf")
