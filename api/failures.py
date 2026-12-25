"""Failures shared by the two APIs: a 503 with its code instead of a crash."""

import logging
import socket

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError

INDEX_HINT = "No index yet: run uv run python -m course.add <course>."
DATABASE_HINT = "The database does not answer: check DATABASE_URL in .env."
UNDEFINED_TABLE = "42P01"  # PostgreSQL: the chunks table was never created
UNREACHABLE = (ConnectionError, socket.gaierror, TimeoutError)  # refused, no such host


def problem(status: int, code: str, detail: str) -> JSONResponse:
    """An error body: "code" for the web page, "detail" for people."""
    return JSONResponse(status_code=status, content={"code": code, "detail": detail})


async def known_failure(request: Request, error: RuntimeError) -> JSONResponse:
    """LLM or index not ready (errors.py): a clear 503 with its code, not a crash."""
    logging.error("%s: %s", request.url.path, error)
    return problem(503, getattr(error, "code", "unknown"), str(error))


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


def add_failure_handlers(app: FastAPI) -> None:
    """Register the three handlers on an API."""
    app.add_exception_handler(RuntimeError, known_failure)
    app.add_exception_handler(DBAPIError, database_failure)
    for error_type in UNREACHABLE:
        app.add_exception_handler(error_type, database_unreachable)
