"""Run the RecoverIQ backend pytest suite on BOTH SQLite and PostgreSQL and print a summary.

Usage:
    # With an already-running PostgreSQL server:
    TEST_DATABASE_URL=postgresql+psycopg://postgres:pass@127.0.0.1:5432/recoveriq_test \
        python scripts/run_tests_both_dbs.py

    # Or let the script launch a throwaway Docker postgres:16-alpine container:
    python scripts/run_tests_both_dbs.py --docker-pg
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import time
import uuid


def _wait_for_pg(url: str, timeout_s: int = 30) -> None:
    import psycopg

    # Convert SQLAlchemy URL to plain libpq URL for psycopg.connect.
    pg_url = url.replace("postgresql+psycopg://", "postgresql://")
    deadline = time.time() + timeout_s
    last_err: Exception | None = None
    while time.time() < deadline:
        try:
            with psycopg.connect(pg_url, connect_timeout=2) as conn:
                conn.execute("SELECT 1")
                return
        except Exception as exc:
            last_err = exc
            time.sleep(0.5)
    raise RuntimeError(f"PostgreSQL did not become ready within {timeout_s}s: {last_err}")


def _run_pytest(label: str, env: dict[str, str], extra_args: list[str]) -> tuple[int, str]:
    print(f"\n=== Running backend tests on {label} ===")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "backend/tests", "-q", *extra_args],
        env=env,
        capture_output=True,
        text=True,
    )
    print(proc.stdout)
    if proc.stderr:
        print(proc.stderr, file=sys.stderr)
    last_line = ""
    for line in reversed(proc.stdout.splitlines()):
        if line.strip():
            last_line = line.strip()
            break
    return proc.returncode, last_line


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run RecoverIQ pytest suite on SQLite and PostgreSQL.")
    parser.add_argument("--docker-pg", action="store_true", help="Start a throwaway postgres:16-alpine container.")
    parser.add_argument("--pg-port", type=int, default=55432)
    args, pytest_args = parser.parse_known_args(argv)

    base_env = os.environ.copy()
    sqlite_env = base_env.copy()
    sqlite_env.pop("TEST_DATABASE_URL", None)
    sqlite_code, sqlite_summary = _run_pytest("SQLite", sqlite_env, pytest_args)

    container_name = ""
    pg_url = base_env.get("TEST_DATABASE_URL", "").strip()
    try:
        if args.docker_pg:
            pg_password = secrets.token_urlsafe(18)
            container_name = f"recoveriq-test-pg-{uuid.uuid4().hex[:8]}"
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "-d",
                    "--name",
                    container_name,
                    "-e",
                    f"POSTGRES_PASSWORD={pg_password}",
                    "-e",
                    "POSTGRES_DB=recoveriq_test",
                    "-p",
                    f"127.0.0.1:{args.pg_port}:5432",
                    "postgres:16-alpine",
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            pg_url = f"postgresql+psycopg://postgres:{pg_password}@127.0.0.1:{args.pg_port}/recoveriq_test"
            _wait_for_pg(pg_url)

        if not pg_url:
            print("\nERROR: Provide TEST_DATABASE_URL or pass --docker-pg.", file=sys.stderr)
            return 1

        pg_env = base_env.copy()
        pg_env["TEST_DATABASE_URL"] = pg_url
        pg_code, pg_summary = _run_pytest("PostgreSQL", pg_env, pytest_args)
    finally:
        if container_name:
            subprocess.run(
                ["docker", "stop", container_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )

    print("\n=== Dual-DB test summary ===")
    print(f"SQLite    : exit={sqlite_code} | {sqlite_summary}")
    print(f"PostgreSQL: exit={pg_code} | {pg_summary}")
    return 0 if (sqlite_code == 0 and pg_code == 0) else 1


if __name__ == "__main__":
    sys.exit(main())
