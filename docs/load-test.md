# RecoverIQ Load Test Results (Laptop Evaluation)

> **Important disclaimer:** These numbers were measured on a **single developer laptop** running Docker Desktop (WSL 2). **A laptop load test is NOT a production benchmark.** Real bank sizing must be validated on target cloud/on-prem hardware with realistic data volume, network latency, TLS termination, and multi-AZ PostgreSQL/Redis.

## Test Environment

- **Host OS:** Microsoft Windows 11 Home Single Language
- **CPU:** 13th Gen Intel(R) Core(TM) i5-13450HX (16 logical CPUs visible to Docker Desktop)
- **RAM:** 15.7 GB host (8 GB allocated to Docker Desktop WSL 2 VM)
- **Runtime:** Docker Engine `29.10.2`, Docker Compose `v5.8.1`
- **Stack:** `postgres:16-alpine` + `redis:7-alpine` + `app` (`python:3.12-slim`, **2 Uvicorn workers**) + `worker` + `frontend` (`nginx:1.27-alpine` proxying `/api/`)
- **Database pooling:** `DB_POOL_SIZE=10`, `DB_MAX_OVERFLOW=20`, `DB_POOL_TIMEOUT=30`, `DB_POOL_RECYCLE=1800`, `pool_pre_ping=True`
- **Load generator:** `scripts/load_test.py` (Python stdlib `concurrent.futures` + `urllib.request`, concurrency `c=10`, `60` requests per endpoint, `10` requests for `POST /auth/login` to stay within rate limits)
- **Date measured:** 2026-12-21

## Measured Results — 50-Case Demo Dataset (`c=10`, 2 Uvicorn Workers)

| Endpoint | Requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `POST /auth/login` | 10 | 50.98 | 171.47 | 190.24 | 190.24 | 0.0% |
| `GET /cases` (ranked queue) | 60 | 114.89 | 91.28 | 129.89 | 132.45 | 0.0% |
| `GET /cases/{id}` | 60 | 200.58 | 48.13 | 74.24 | 80.47 | 0.0% |
| `POST /cases/{id}/visits` | 60 | 194.80 | 47.07 | 90.79 | 99.49 | 0.0% |
| `POST /sync/batch` (1 `CALL`/batch) | 60 | 154.52 | 59.84 | 106.56 | 107.15 | 0.0% |
| `GET /pay/{token}` | 60 | 323.89 | 28.79 | 49.13 | 54.71 | 0.0% |
| `POST /webhooks/gateway` (HMAC-signed) | 60 | 278.89 | 32.39 | 57.94 | 58.85 | 0.0% |

## Measured Results — 1,000-Case Dataset (`c=10`, 2 Uvicorn Workers)

Generated with `python backend/seed/generate_demo_csv.py --count 1000 --seed 99 --force` and ingested via `POST /cases/intake?auto_route=true` (**7.99s** total; `950 created, 50 updated, 0 skipped`, final DB size `1,002` cases including smoke-test rows).

| Endpoint | Requests | RPS | p50 (ms) | p95 (ms) | p99 (ms) | Error % |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `POST /auth/login` | 10 | 50.11 | 175.76 | 192.43 | 192.43 | 0.0% |
| `GET /cases` (ranked queue) | 60 | 96.54 | 99.74 | 134.62 | 140.53 | 0.0% |
| `GET /cases/{id}` | 60 | 193.42 | 48.67 | 76.37 | 78.51 | 0.0% |
| `POST /cases/{id}/visits` | 60 | 168.51 | 52.69 | 93.47 | 121.47 | 0.0% |
| `POST /sync/batch` (1 `CALL`/batch) | 60 | 150.57 | 64.40 | 81.73 | 94.37 | 0.0% |
| `GET /pay/{token}` | 60 | 344.86 | 27.13 | 38.71 | 45.06 | 0.0% |
| `POST /webhooks/gateway` (HMAC-signed) | 60 | 269.36 | 36.10 | 51.21 | 55.23 | 0.0% |

## Audit Hash-Chain Integrity Under Concurrency

After the 1,000-case intake and both concurrent load tests (`120` visits, `123` sync-batch calls, `120` signed webhooks across 2 Uvicorn worker processes), `GET /audit/verify` returned:

- `ok: true`
- `total_rows_checked: 4278`
- `first_broken_row_id: null`

This confirms PostgreSQL's transaction-scoped `pg_advisory_xact_lock` kept the SHA-256 hash chain fork-free across concurrent writers and multiple worker processes.

## Bottleneck Analysis (Honest Findings)

1. **`POST /auth/login` (~50 RPS, ~175 ms p50):** Dominated intentionally by `pbkdf2_sha256` with `600,000` iterations (security hardening against brute force), not by database latency.
2. **`GET /cases` (~96.5 RPS, ~99.7 ms p50 on 1,002 cases):** PostgreSQL `EXPLAIN ANALYZE` on the underlying ranked join + sort executed in **0.922 ms** (`top-N heapsort, 27 kB`). The remaining time at `c=10` comes from:
   - Queueing across 2 synchronous Python workers (approx. 20 ms CPU+DB per request × 5 queued requests).
   - 6 batched `GROUP BY` queries in `_get_last_activity_map()` (already batched, not N+1), `query.count()`, correlated `effective_score_sql_expr()` subquery, and Fernet decryption of `phone`, `email`, and `address` for the 20 returned page rows.
   - `GET /cases` is properly paginated (`page_size <= 100`). At 100k+ cases, adding a composite index on `case_score_overrides(case_id, revoked_at, expires_at)` and materializing `last_activity_at` on `cases` would reduce per-request SQL round trips.
3. **Issues caught and fixed while running the load test:**
   - Initial script passed non-UUID `client_action_id` strings (`lt-visit-...`), causing `POST /cases/{id}/visits` to fail with `422` (100% error rate) and `POST /sync/batch` to return per-item `REJECTED` inside HTTP `200`. Fixed `scripts/load_test.py` to generate valid UUIDv4 strings and flag `applied < 1` on `/sync/batch` as an error so rejects are never hidden.
   - Initial `scripts/smoke_test.py` and `docs/BANK_ONBOARDING.md` webhook examples used outdated field names; aligned both to the real `{gateway_reference, outcome, amount, timestamp}` contract verified against `POST /webhooks/gateway`.
