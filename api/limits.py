"""Daily limits of the public API, counted in PostgreSQL (servers share no memory).

A visitor is a keyed hash of the day and the IP address: the address itself is never
stored, the hash changes every day, and the counts of past days are deleted.
"""

import hashlib
import hmac
from datetime import UTC, date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from errors import AppError

VISITOR_LIMIT = 8  # questions and explanations per visitor and day
DAILY_LIMIT = 50  # for everybody: stays under the free tokens per day of the LLM
EVERYBODY = "everybody"

CREATE_SQL = text(
    "CREATE TABLE IF NOT EXISTS public_usage (day DATE NOT NULL, visitor TEXT NOT NULL,"
    " used INTEGER NOT NULL, PRIMARY KEY (day, visitor))"
)
FORGET_SQL = text("DELETE FROM public_usage WHERE day < :day")
# One statement, so two simultaneous questions cannot read the same count.
COUNT_SQL = text(
    "INSERT INTO public_usage (day, visitor, used) VALUES (:day, :visitor, 1) "
    "ON CONFLICT (day, visitor) DO UPDATE SET used = public_usage.used + 1 "
    "RETURNING used"
)


def today() -> date:
    """The current day in UTC."""
    return datetime.now(UTC).date()


def visitor_id(address: str, day: date, secret: str) -> str:
    """An identifier that cannot be turned back into the IP address."""
    message = f"{day.isoformat()}:{address}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


async def prepare(engine: AsyncEngine) -> None:
    """Create the table and forget the past days."""
    async with engine.begin() as conn:
        await conn.execute(CREATE_SQL)
        await conn.execute(FORGET_SQL, {"day": today()})


async def add_one(engine: AsyncEngine, day: date, visitor: str) -> int:
    """Count one more question; return the new total of the day."""
    async with engine.begin() as conn:
        result = await conn.execute(COUNT_SQL, {"day": day, "visitor": visitor})
        return result.scalar_one()


async def check_limits(engine: AsyncEngine, address: str, secret: str) -> None:
    """Count this question, or refuse it. A blocked visitor uses no shared quota."""
    day = today()
    if await add_one(engine, day, visitor_id(address, day, secret)) > VISITOR_LIMIT:
        raise AppError("visitor_limit", f"More than {VISITOR_LIMIT} questions today.")
    if await add_one(engine, day, EVERYBODY) > DAILY_LIMIT:
        raise AppError("daily_limit", f"More than {DAILY_LIMIT} questions today.")
