"""RecoverIQ FastAPI application entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.database import init_db
from app.routers import agent_actions, allocation, auth, cases, nudges, payments


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Ensure database tables and default configuration rows exist at startup."""
    init_db()
    yield


def _configured_cors_origins() -> list[str]:
    try:
        return get_settings().cors_origins_list
    except Exception:
        # Allow schema-only test imports when SECRET_KEY is intentionally unset.
        return ["http://localhost:5173", "http://127.0.0.1:5173"]


app = FastAPI(title="RecoverIQ", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.include_router(auth.router)
app.include_router(cases.router)
app.include_router(allocation.router)
app.include_router(agent_actions.router)
app.include_router(nudges.router)
app.include_router(payments.router)
