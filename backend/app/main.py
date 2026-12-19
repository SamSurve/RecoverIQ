"""RecoverIQ FastAPI application entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.database import init_db
from app.routers import allocation, auth, cases


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Ensure database tables and default configuration rows exist at startup."""
    init_db()
    yield


app = FastAPI(title="RecoverIQ", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(allocation.router)
