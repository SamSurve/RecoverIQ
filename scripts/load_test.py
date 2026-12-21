"""Stdlib-only load test script for RecoverIQ's main read and write endpoints.

Measures real requests/second, p50, p95, p99 latency (ms), and error rate (%) across:
  - login
  - GET /cases (ranked queue)
  - GET /cases/{id} (case detail)
  - POST /cases/{id}/visits
  - POST /sync/batch
  - GET /pay/{token} (public pay page)
  - POST /webhooks/gateway (HMAC-SHA256 signed webhook)

Never reports fabricated numbers or prints secrets/tokens.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import hmac
import json
import os
import platform
import statistics
import sys
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import dataclass, field


@dataclass
class EndpointStats:
    name: str
    latencies_ms: list[float] = field(default_factory=list)
    errors: int = 0
    total: int = 0
    status_counts: dict[int, int] = field(default_factory=dict)
    elapsed_s: float = 0.0

    def record(self, status: int, latency_ms: float, ok: bool) -> None:
        self.total += 1
        self.latencies_ms.append(latency_ms)
        self.status_counts[status] = self.status_counts.get(status, 0) + 1
        if not ok:
            self.errors += 1

    def percentile(self, p: float) -> float:
        if not self.latencies_ms:
            return 0.0
        ordered = sorted(self.latencies_ms)
        idx = min(len(ordered) - 1, max(0, int(round((p / 100.0) * (len(ordered) - 1)))))
        return ordered[idx]

    def as_dict(self) -> dict[str, object]:
        rps = (self.total / self.elapsed_s) if self.elapsed_s > 0 else 0.0
        err_pct = (self.errors / self.total * 100.0) if self.total > 0 else 0.0
        return {
            "endpoint": self.name,
            "requests": self.total,
            "rps": round(rps, 2),
            "p50_ms": round(self.percentile(50), 2),
            "p95_ms": round(self.percentile(95), 2),
            "p99_ms": round(self.percentile(99), 2),
            "avg_ms": round(statistics.mean(self.latencies_ms), 2) if self.latencies_ms else 0.0,
            "error_rate_pct": round(err_pct, 2),
            "status_counts": self.status_counts,
        }


def _request(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> tuple[int, float, str]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            text = resp.read().decode("utf-8", errors="replace")
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            return resp.status, elapsed_ms, text
    except urllib.error.HTTPError as exc:
        text = exc.read().decode("utf-8", errors="replace")
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return exc.code, elapsed_ms, text
    except Exception as exc:
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return 0, elapsed_ms, type(exc).__name__


def _run_benchmark(
    name: str,
    *,
    total_requests: int,
    concurrency: int,
    fn,
    expected_statuses: tuple[int, ...] = (200,),
) -> EndpointStats:
    stats = EndpointStats(name=name)
    start = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
        futures = [pool.submit(fn, i) for i in range(total_requests)]
        for fut in concurrent.futures.as_completed(futures):
            code, latency_ms, _ = fut.result()
            stats.record(code, latency_ms, code in expected_statuses)
    stats.elapsed_s = time.perf_counter() - start
    return stats


def _login(base_url: str, username: str, password: str) -> tuple[str, str]:
    payload = json.dumps({"username": username, "password": password}).encode("utf-8")
    code, _, body = _request(
        f"{base_url}/auth/login",
        method="POST",
        body=payload,
        headers={"Content-Type": "application/json"},
    )
    if code != 200:
        raise RuntimeError(f"Login failed for {username}: HTTP {code}")
    data = json.loads(body)
    return data.get("access_token", ""), data.get("sync_token", "") or ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run RecoverIQ stdlib load tests.")
    parser.add_argument("--base-url", default="http://localhost:8080/api")
    parser.add_argument("--requests", type=int, default=60, help="Requests per endpoint.")
    parser.add_argument("--concurrency", type=int, default=10)
    parser.add_argument("--login-requests", type=int, default=10, help="Kept below 20/min login cap.")
    parser.add_argument("--manager-user", default="l1manager")
    parser.add_argument("--agent-user", default="agent1")
    parser.add_argument("--pay-token", default="", help="Existing payment link token for GET /pay/{token}.")
    parser.add_argument("--label", default="run")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args(argv)

    base = args.base_url.rstrip("/")
    password = os.getenv("LOAD_TEST_PASSWORD") or os.getenv("DEMO_SEED_PASSWORD", "")
    if not password:
        print("ERROR: Set LOAD_TEST_PASSWORD or DEMO_SEED_PASSWORD env var.", file=sys.stderr)
        return 1
    webhook_secret = os.getenv("GATEWAY_WEBHOOK_SECRET", "").strip()

    mgr_token, _ = _login(base, args.manager_user, password)
    agent_token, sync_token = _login(base, args.agent_user, password)
    mgr_headers = {"Authorization": f"Bearer {mgr_token}"}
    agent_headers = {"Authorization": f"Bearer {agent_token}"}

    # Discover sample case IDs from manager queue and agent worklist.
    code, _, body = _request(f"{base}/cases?page=1&page_size=20", headers=mgr_headers)
    if code != 200:
        print(f"ERROR: Could not list manager cases: HTTP {code}", file=sys.stderr)
        return 1
    mgr_items = json.loads(body).get("items", [])
    mgr_case_id = mgr_items[0]["id"] if mgr_items else 1

    code, _, body = _request(f"{base}/cases?page=1&page_size=20", headers=agent_headers)
    agent_items = json.loads(body).get("items", []) if code == 200 else []
    agent_case_id = agent_items[0]["id"] if agent_items else mgr_case_id

    # Try creating a payment link for a digital/open case via nudges? Or accept --pay-token.
    pay_token = args.pay_token.strip()

    results: list[dict[str, object]] = []

    # 1. Login (kept small unless LOGIN_RATE_LIMIT_PER_MINUTE is raised in non-prod)
    def _do_login(_i: int):
        payload = json.dumps({"username": args.manager_user, "password": password}).encode("utf-8")
        return _request(
            f"{base}/auth/login",
            method="POST",
            body=payload,
            headers={"Content-Type": "application/json"},
        )

    results.append(
        _run_benchmark(
            "POST /auth/login",
            total_requests=max(1, args.login_requests),
            concurrency=min(args.concurrency, max(1, args.login_requests)),
            fn=_do_login,
            expected_statuses=(200,),
        ).as_dict()
    )

    # 2. Ranked queue GET /cases
    results.append(
        _run_benchmark(
            "GET /cases (ranked queue)",
            total_requests=args.requests,
            concurrency=args.concurrency,
            fn=lambda _i: _request(f"{base}/cases?page=1&page_size=20", headers=mgr_headers),
            expected_statuses=(200,),
        ).as_dict()
    )

    # 3. Case detail GET /cases/{id}
    results.append(
        _run_benchmark(
            "GET /cases/{id}",
            total_requests=args.requests,
            concurrency=args.concurrency,
            fn=lambda _i: _request(f"{base}/cases/{mgr_case_id}", headers=mgr_headers),
            expected_statuses=(200,),
        ).as_dict()
    )

    # 4. POST visit (uses unique client_action_id per request)
    def _do_visit(i: int):
        payload = json.dumps(
            {
                "latitude": 18.5204 + (i % 5) * 0.0001,
                "longitude": 73.8567,
                "outcome": "Borrower met",
                "notes": f"Load test visit {i}",
                "client_action_id": str(uuid.uuid4()),
            }
        ).encode("utf-8")
        return _request(
            f"{base}/cases/{agent_case_id}/visits",
            method="POST",
            body=payload,
            headers={**agent_headers, "Content-Type": "application/json"},
        )

    results.append(
        _run_benchmark(
            "POST /cases/{id}/visits",
            total_requests=args.requests,
            concurrency=args.concurrency,
            fn=_do_visit,
            expected_statuses=(200, 201),
        ).as_dict()
    )

    # 5. POST /sync/batch (sync token preferred, fallback to access token)
    sync_hdr = {"Authorization": f"Bearer {sync_token or agent_token}", "Content-Type": "application/json"}

    def _do_sync(i: int):
        payload = json.dumps(
            {
                "actions": [
                    {
                        "client_action_id": str(uuid.uuid4()),
                        "type": "CALL",
                        "case_id": agent_case_id,
                        "payload": {"outcome": "No answer", "notes": f"Load test call {i}"},
                    }
                ]
            }
        ).encode("utf-8")
        code, ms, text = _request(f"{base}/sync/batch", method="POST", body=payload, headers=sync_hdr)
        if code == 200:
            try:
                if json.loads(text).get("applied", 0) < 1:
                    code = 422  # Mark per-item rejection as error so load test never hides rejects.
            except json.JSONDecodeError:
                code = 500
        return code, ms, text

    results.append(
        _run_benchmark(
            "POST /sync/batch",
            total_requests=args.requests,
            concurrency=args.concurrency,
            fn=_do_sync,
            expected_statuses=(200,),
        ).as_dict()
    )

    # 6. Public pay page GET /pay/{token}
    if pay_token:
        results.append(
            _run_benchmark(
                "GET /pay/{token}",
                total_requests=args.requests,
                concurrency=args.concurrency,
                fn=lambda _i: _request(f"{base}/pay/{pay_token}"),
                expected_statuses=(200,),
            ).as_dict()
        )
    else:
        results.append(
            {
                "endpoint": "GET /pay/{token}",
                "requests": 0,
                "rps": 0,
                "p50_ms": 0,
                "p95_ms": 0,
                "p99_ms": 0,
                "avg_ms": 0,
                "error_rate_pct": 0,
                "status_counts": {"skipped": "no --pay-token provided"},
            }
        )

    # 7. Signed webhook POST /webhooks/gateway (valid HMAC-signed FAILED webhook using real contract)
    if webhook_secret:
        def _do_webhook(i: int):
            payload = json.dumps(
                {
                    "gateway_reference": f"LT-WH-{uuid.uuid4().hex[:12]}-{i}",
                    "outcome": "FAILED",
                    "amount": "1.00",
                },
                separators=(",", ":"),
            ).encode("utf-8")
            sig = hmac.new(webhook_secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
            return _request(
                f"{base}/webhooks/gateway",
                method="POST",
                body=payload,
                headers={"Content-Type": "application/json", "X-Gateway-Signature": sig},
            )

        results.append(
            _run_benchmark(
                "POST /webhooks/gateway (signed)",
                total_requests=args.requests,
                concurrency=args.concurrency,
                fn=_do_webhook,
                expected_statuses=(200, 404),
            ).as_dict()
        )
    else:
        results.append(
            {
                "endpoint": "POST /webhooks/gateway (signed)",
                "requests": 0,
                "rps": 0,
                "p50_ms": 0,
                "p95_ms": 0,
                "p99_ms": 0,
                "avg_ms": 0,
                "error_rate_pct": 0,
                "status_counts": {"skipped": "GATEWAY_WEBHOOK_SECRET unset"},
            }
        )

    report = {
        "label": args.label,
        "base_url": base,
        "concurrency": args.concurrency,
        "requests_per_endpoint": args.requests,
        "machine": {
            "os": f"{platform.system()} {platform.release()}",
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
        "results": results,
    }

    print(f"\n=== Load test: {args.label} (concurrency={args.concurrency}) ===")
    print(f"{'Endpoint':<34} {'Reqs':>5} {'RPS':>8} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'Err%':>6}")
    for row in results:
        print(
            f"{row['endpoint']:<34} {row['requests']:>5} {row['rps']:>8} "
            f"{row['p50_ms']:>8} {row['p95_ms']:>8} {row['p99_ms']:>8} {row['error_rate_pct']:>6}"
        )

    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
