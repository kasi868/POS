"""FastAPI lifespan wiring."""
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from app.core.config import settings
from app.db.init import DatabaseInitializer
from app.db.session import engine


def create_lifespan(database_initializer: DatabaseInitializer | None = None):
    initializer = database_initializer or DatabaseInitializer(
        engine,
        settings.DATABASE_URL,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await initializer.initialize()
        try:
            yield
        finally:
            await initializer.shutdown()

    return lifespan
