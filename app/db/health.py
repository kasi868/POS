"""Database health checks."""
import asyncio

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine


async def check_database(engine: AsyncEngine) -> bool:
    try:
        async def _check() -> None:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))

        await asyncio.wait_for(_check(), timeout=1.5)
        return True
    except (Exception, asyncio.TimeoutError):
        return False
