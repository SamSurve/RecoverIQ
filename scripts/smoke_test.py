"""Deployment smoke test against any RecoverIQ base URL (never prints secrets or tokens).

Checks:
  1. GET /health
  2. GET /ready
  3. POST /auth/login (reads credentials from env or args, never prints password/JWT)
  4. Optional CSV intake round-trip (POST /cases/intake with a synthetic smoke account)
  5. Optional signed payment webhook round-trip (verifies HMAC rejection & valid acceptance)

Usage:
    SMOKE_USERNAME=l1manager SMOKE_PASSWORD=... GATEWAY_WEBHOOK_SECRET=... \
        python scripts/smoke_test.py --base-url http://localhost:8080/api
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import hmac
import json
import os
import sys
import urllib.error
import urllib.request
import uuid


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 15,
) -> tuple[int, str]:
    req = urllib.request.Request(url, data=body, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", errors="replace")


def _build_multipart_csv(filename: str, csv_bytes: bytes) -> tuple[bytes, str]:
    boundary = f"----RecoverIQSmoke{uuid.uuid4().hex}"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: text/csv\r\n\r\n"
    ).encode("utf-8") + csv_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    return body, f"multipart/form-data; boundary={boundary}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run RecoverIQ deployment smoke tests.")
    parser.add_argument("--base-url", required=True, help="API base URL (e.g. http://localhost:8080/api).")
    parser.add_argument("--username", default=os.getenv("SMOKE_USERNAME", ""))
    parser.add_argument("--skip-intake", action="store_true")
    parser.add_argument("--skip-webhook", action="store_true")
    args = parser.parse_args(argv)

    base = args.base_url.rstrip("/")
    failures = 0

    def _report(name: str, ok: bool, detail: str) -> None:
        nonlocal failures
        marker = "PASS" if ok else "FAIL"
        print(f"[{marker}] {name}: {detail}")
        if not ok:
            failures += 1

    # 1. Liveness
    code, body = _http_json(f"{base}/health")
    _report("health", code == 200 and '"ok"' in body, f"HTTP {code}")

    # 2. Readiness
    code, body = _http_json(f"{base}/ready")
    _report("ready", code == 200 and '"ready"' in body, f"HTTP {code}")

    # 3. Login
    username = args.username.strip() or input("Username for smoke test: ").strip()
    password = os.getenv("SMOKE_PASSWORD", "") or getpass.getpass("Password (not echoed): ")
    login_payload = json.dumps({"username": username, "password": password}).encode("utf-8")
    code, body = _http_json(
        f"{base}/auth/login",
        method="POST",
        body=login_payload,
        headers={"Content-Type": "application/json"},
    )
    token = ""
    if code == 200:
        try:
            token = json.loads(body).get("access_token", "")
        except json.JSONDecodeError:
            token = ""
    _report("login", code == 200 and bool(token), f"HTTP {code}")
    if not token:
        print("Aborting remaining authenticated smoke checks due to failed login.")
        return 1

    auth_headers = {"Authorization": f"Bearer {token}"}

    # 4. CSV intake round-trip (synthetic smoke account)
    if not args.skip_intake:
        smoke_acc = f"SMOKE-{uuid.uuid4().hex[:8].upper()}"
        csv_text = (
            "account_number,full_name,phone,email,address,city,state,pin_code,"
            "preferred_language,loan_amount,emi_amount,overdue_amount,missed_emis,dpd,"
            "last_payment_date,broken_promises,branch,region,portfolio_code\n"
            f"{smoke_acc},Smoke Test Borrower,9000099999,smoke@demo.invalid,1 Smoke Rd,"
            "Pune,Maharashtra,411030,en,50000,5000,5000,1,15,2026-11-01,0,Pune-Main,West,SMOKE\n"
        )
        mp_body, content_type = _build_multipart_csv("smoke.csv", csv_text.encode("utf-8"))
        code, body = _http_json(
            f"{base}/cases/intake",
            method="POST",
            body=mp_body,
            headers={**auth_headers, "Content-Type": content_type},
        )
        ok = False
        if code == 200:
            try:
                parsed = json.loads(body)
                ok = parsed.get("created", 0) >= 1 or parsed.get("updated", 0) >= 1
            except json.JSONDecodeError:
                ok = False
        _report("intake", ok, f"HTTP {code} (account={smoke_acc})")

    # 5. Webhook signature enforcement check (+ optional signed round-trip)
    if not args.skip_webhook:
        bad_payload = json.dumps(
            {
                "gateway_reference": f"SMOKE-BAD-{uuid.uuid4().hex[:8]}",
                "outcome": "FAILED",
                "amount": "1.00",
            },
            separators=(",", ":"),
        ).encode("utf-8")
        code, _ = _http_json(
            f"{base}/webhooks/gateway",
            method="POST",
            body=bad_payload,
            headers={"Content-Type": "application/json", "X-Gateway-Signature": "invalid"},
        )
        _report("webhook_rejects_bad_sig", code in (400, 401, 403), f"HTTP {code}")

        webhook_secret = os.getenv("GATEWAY_WEBHOOK_SECRET", "").strip()
        if webhook_secret:
            # Valid HMAC-signed FAILED event for an unknown ref verifies signature auth
            # (server returns 404 reference not found, never 401) without mutating any case.
            signed_payload = json.dumps(
                {
                    "gateway_reference": f"SMOKE-SIG-{uuid.uuid4().hex[:8]}",
                    "outcome": "FAILED",
                    "amount": "1.00",
                },
                separators=(",", ":"),
            ).encode("utf-8")
            sig = hmac.new(webhook_secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
            code, _ = _http_json(
                f"{base}/webhooks/gateway",
                method="POST",
                body=signed_payload,
                headers={
                    "Content-Type": "application/json",
                    "X-Gateway-Signature": sig,
                },
            )
            _report("webhook_accepts_valid_sig", code in (200, 404), f"HTTP {code}")
        else:
            print("[SKIP] webhook_accepts_valid_sig: GATEWAY_WEBHOOK_SECRET not set in env.")

    # Clean logout (revokes token)
    _http_json(f"{base}/auth/logout", method="POST", headers=auth_headers)

    print(f"Smoke test finished: failures={failures}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
