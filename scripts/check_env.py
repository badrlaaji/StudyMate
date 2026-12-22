"""Is this computer ready? torch CPU, e5, Postgres, course index, Gemini, Spring.

Usage: uv run python -m scripts.check_env [torch|e5|db|index|gemini|spring|all]
Every check runs even if another one fails; the exit code is 1 if one failed.
"""

import asyncio
import sys
from collections.abc import Callable
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from pydantic import BaseModel

from config import get_env

E5_MODEL = "intfloat/multilingual-e5-small"
E5_QUERY = "query: What is overfitting in machine learning?"
E5_PASSAGES = [
    "passage: Overfitting happens when a model learns the noise of the training data "
    "and performs poorly on new data.",
    "passage: A bar chart displays categorical data with rectangular bars.",
]
GEMINI_PROMPT = "Give the capital city of Morocco and one short fact about it."


class CapitalFact(BaseModel):
    """Expected shape of the Gemini check answer."""

    country: str
    capital: str
    fact: str


def asyncpg_args(url: str) -> tuple[str, str | None]:
    """Split a SQLAlchemy URL into a plain asyncpg DSN and its ssl mode."""
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    dsn = urlunsplit(("postgresql", parts.netloc, parts.path, "", ""))
    return dsn, query.get("ssl")


def check_torch() -> None:
    """Print torch version and confirm the CPU-only build."""
    import torch

    print("torch", torch.__version__, "| cuda available:", torch.cuda.is_available())


def check_e5() -> None:
    """Embed one query and two passages with e5, print cosine similarities."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(E5_MODEL, device="cpu")
    query = model.encode([E5_QUERY], normalize_embeddings=True)
    passages = model.encode(E5_PASSAGES, normalize_embeddings=True)
    scores = (query @ passages.T)[0]
    print("e5 dim:", query.shape[1])
    for text, score in zip(E5_PASSAGES, scores, strict=True):
        print(f"  {score:.4f}  {text[:60]}")


async def db_check(url: str) -> None:
    """Connect with asyncpg, enable pgvector, print versions."""
    import asyncpg

    dsn, ssl = asyncpg_args(url)
    conn = await asyncpg.connect(dsn, ssl=ssl)
    try:
        print(await conn.fetchval("SELECT version()"))
        await conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        version = await conn.fetchval(
            "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
        )
        print("CREATE EXTENSION vector: OK | pgvector", version)
        ssl_on = await conn.fetchval(
            "SELECT ssl FROM pg_stat_ssl WHERE pid = pg_backend_pid()"
        )
        print("ssl in use:", ssl_on)
    finally:
        await conn.close()


def check_db() -> None:
    """Run the database check (Neon or local) in an event loop."""
    asyncio.run(db_check(get_env("DATABASE_URL")))


def check_gemini() -> None:
    """Ask Gemini for a Pydantic-validated answer; fall back to another method."""
    from agent.llm import get_llm

    llm = get_llm()
    for method in ("json_schema", "function_calling"):
        try:
            result = llm.with_structured_output(CapitalFact, method=method).invoke(
                GEMINI_PROMPT
            )
            print(f"method={method} -> {type(result).__name__}: {result.model_dump()}")
            return
        except Exception as error:  # report and try the next method
            print(f"method={method} failed: {type(error).__name__}: {error}")
    raise RuntimeError("Structured output failed with every method.")


async def count_indexed() -> dict[str, int]:
    """Stored chunks per course for the embedding model of .env."""
    from rag.embeddings import model_name
    from rag.store import chunk_counts, get_engine

    engine = get_engine()
    try:
        return await chunk_counts(engine, model_name())
    finally:
        await engine.dispose()


def check_index() -> None:
    """Say which courses can be searched, and how to index the others."""
    from course.courses import load_registry

    counts = asyncio.run(count_indexed())
    for course in load_registry().courses:
        command = f"not indexed: run uv run python -m course.add {course.id}"
        found = counts.get(course.id, 0)
        print(f"  {course.id}: {f'{found} passages' if found else command}")
    if not counts:
        raise RuntimeError("No course is indexed: the agent cannot answer.")


def check_spring() -> None:
    """Call the public health route of the account service (Spring Boot)."""
    import httpx

    url = get_env("SPRING_URL", "http://localhost:8080")
    print(url, httpx.get(f"{url}/api/health", timeout=5.0).raise_for_status().json())


CHECKS = {
    "torch": check_torch,
    "e5": check_e5,
    "db": check_db,
    "index": check_index,
    "gemini": check_gemini,
    "spring": check_spring,
}


def main(names: list[str], checks: dict[str, Callable[[], None]] = CHECKS) -> int:
    """Run the requested checks (all by default); return how many failed."""
    selected = list(checks) if not names or names == ["all"] else names
    failed = []
    for name in selected:
        print(f"== {name}")
        try:
            checks[name]()
        except Exception as error:  # report it, then go on with the other checks
            print(f"FAILED: {type(error).__name__}: {error}")
            failed.append(name)
    done = len(selected) - len(failed)
    to_fix = f", to fix: {', '.join(failed)}" if failed else ""
    print(f"== {done}/{len(selected)} checks passed{to_fix}")
    return len(failed)


if __name__ == "__main__":
    sys.exit(1 if main(sys.argv[1:]) else 0)
