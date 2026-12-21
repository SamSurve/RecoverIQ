"""Shared pytest fixtures for RecoverIQ backend tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.rate_limit import reset_rate_limiter  # noqa: E402
from tests.db_helper import cleanup_postgres_schemas  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_in_memory_rate_limiter() -> None:
    """Keep single-instance in-memory rate limiter isolated across tests."""
    reset_rate_limiter()


@pytest.fixture(scope="session", autouse=True)
def _cleanup_pg_test_schemas():
    """Drop temporary PostgreSQL schemas allocated during the test session."""
    yield
    cleanup_postgres_schemas()
