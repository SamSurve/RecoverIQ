"""RecoverIQ FastAPI application entry point (schema startup only; no routes yet)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Ensure database tables and default configuration rows exist at startup."""
    init_db()
    yield


app = FastAPI(title="RecoverIQ", lifespan=lifespan)
