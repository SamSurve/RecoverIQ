"""Tests for deterministic 50-case demo CSV generator (backend/seed/generate_demo_csv.py)."""

from __future__ import annotations

import csv
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy.orm import sessionmaker

BACKEND_DIR = Path(__file__).resolve().parents[1]
SEED_DIR = BACKEND_DIR / "seed"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(SEED_DIR) not in sys.path:
    sys.path.insert(0, str(SEED_DIR))

from app.core.database import create_engine_for_url, init_db  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.enums import UserRole  # noqa: E402
from app.models.users import User  # noqa: E402
from app.services.intake import process_case_intake_csv  # noqa: E402
from generate_demo_csv import (  # noqa: E402
    PINCODE_COORDS_PATH,
    SAMPLE_CSV_PATH,
    get_dpd_bucket,
    load_csv_columns,
    load_pincode_entries,
    main as generator_main,
    write_demo_csv,
)


def _read_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        assert reader.fieldnames is not None
        return list(reader.fieldnames), list(reader)


def test_generator_deterministic_and_matches_schema_and_anchors(tmp_path: Path) -> None:
    ref = date(2026, 12, 20)
    out1 = tmp_path / "run1.csv"
    out2 = tmp_path / "run2.csv"

    summary1 = write_demo_csv(out_path=out1, count=50, seed=42, reference_date=ref)
    summary2 = write_demo_csv(out_path=out2, count=50, seed=42, reference_date=ref)

    assert out1.read_bytes() == out2.read_bytes()
    assert summary1["valid_count"] == 50
    assert summary2["valid_count"] == 50

    expected_cols = load_csv_columns(SAMPLE_CSV_PATH)
    headers, rows = _read_rows(out1)
    assert headers == expected_cols
    assert len(rows) == 50

    # Anchor Case A (Ramesh Patil) & Case B (Sneha Kulkarni) exact match.
    ramesh = next(r for r in rows if r["account_number"] == "DEMO-ACC-0001")
    assert ramesh["full_name"] == "Ramesh Patil"
    assert ramesh["city"] == "Pune"
    assert ramesh["state"] == "Maharashtra"
    assert ramesh["pin_code"] == "411030"
    assert ramesh["overdue_amount"] == "48000"
    assert ramesh["dpd"] == "92"
    assert ramesh["missed_emis"] == "3"
    assert ramesh["broken_promises"] == "1"

    sneha = next(r for r in rows if r["account_number"] == "DEMO-ACC-0002")
    assert sneha["full_name"] == "Sneha Kulkarni"
    assert sneha["city"] == "Nashik"
    assert sneha["state"] == "Maharashtra"
    assert sneha["pin_code"] == "422001"
    assert sneha["overdue_amount"] == "6500"
    assert sneha["dpd"] == "12"
    assert sneha["missed_emis"] == "1"
    assert sneha["broken_promises"] == "0"

    # Pin codes exist in pincode_coords.csv; >= 5 states and >= 10 cities.
    valid_pins = {entry["pin_code"] for entry in load_pincode_entries(PINCODE_COORDS_PATH)}
    assert all(r["pin_code"] in valid_pins for r in rows)
    assert len({r["state"] for r in rows}) >= 5
    assert len({r["city"] for r in rows}) >= 10

    # All generated emails use @demo.invalid and sequential phones start at 9000000001.
    generated = rows[2:]
    assert all(r["email"].endswith("@demo.invalid") for r in generated)
    assert generated[0]["phone"] == "9000000001"
    assert all(2000 <= Decimal(r["overdue_amount"]) <= 90000 for r in rows)
    assert all(r["preferred_language"] in {"en", "hi", "mr"} for r in rows)
    assert all(0 <= int(r["broken_promises"]) <= 2 for r in rows)

    buckets = [get_dpd_bucket(int(r["dpd"])) for r in rows]
    assert buckets.count("1-30") == 18
    assert buckets.count("31-60") == 12
    assert buckets.count("61-90") == 10
    assert buckets.count("90+") == 10


def test_generator_refuses_overwrite_without_force(tmp_path: Path) -> None:
    out = tmp_path / "demo.csv"
    write_demo_csv(out_path=out, count=50, seed=42, reference_date=date(2026, 12, 20))
    with pytest.raises(FileExistsError):
        write_demo_csv(out_path=out, count=50, seed=42, force=False, reference_date=date(2026, 12, 20))
    # Allowed with --force.
    exit_code = generator_main(
        ["--count", "50", "--seed", "42", "--out", str(out), "--reference-date", "2026-12-20", "--force"]
    )
    assert exit_code == 0


def test_intake_accepts_full_50_csv_and_skips_with_errors_rows(tmp_path: Path) -> None:
    db_file = tmp_path / "intake_demo50.db"
    engine = create_engine_for_url(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    clean_csv = tmp_path / "clean_50.csv"
    err_csv = tmp_path / "errors_50.csv"
    ref = date(2026, 12, 20)
    write_demo_csv(out_path=clean_csv, count=50, seed=42, with_errors=0, reference_date=ref)
    write_demo_csv(out_path=err_csv, count=50, seed=42, with_errors=3, reference_date=ref)

    try:
        with SessionLocal() as session:
            mgr = User(
                username="mgr_test",
                password_hash=hash_password("Pass123!"),
                full_name="Manager Test",
                role=UserRole.L2_MANAGER,
            )
            session.add(mgr)
            session.commit()

            clean_result = process_case_intake_csv(
                session,
                content=clean_csv.read_bytes(),
                actor=mgr,
                reference_date=ref,
            )
            assert clean_result["created"] == 50
            assert clean_result["updated"] == 0
            assert clean_result["skipped"] == []

        # Second DB verifies --with-errors rows are skipped with clear reasons.
        db_file2 = tmp_path / "intake_demo50_err.db"
        engine2 = create_engine_for_url(f"sqlite:///{db_file2.as_posix()}")
        init_db(engine2)
        SessionLocal2 = sessionmaker(bind=engine2, autoflush=False, autocommit=False)
        try:
            with SessionLocal2() as session2:
                mgr2 = User(
                    username="mgr_test2",
                    password_hash=hash_password("Pass123!"),
                    full_name="Manager Test 2",
                    role=UserRole.L2_MANAGER,
                )
                session2.add(mgr2)
                session2.commit()

                err_result = process_case_intake_csv(
                    session2,
                    content=err_csv.read_bytes(),
                    actor=mgr2,
                    reference_date=ref,
                )
                assert err_result["created"] == 50
                assert len(err_result["skipped"]) == 3
                reasons = " | ".join(item["reason"] for item in err_result["skipped"])
                assert "pin_code must be a 6-digit number" in reasons
                assert "overdue_amount cannot be negative" in reasons
                assert "phone is required" in reasons
        finally:
            engine2.dispose()
    finally:
        engine.dispose()


def test_committed_demo_cases_50_csv_passes_intake(tmp_path: Path) -> None:
    demo_csv = SEED_DIR / "demo_cases_50.csv"
    assert demo_csv.exists()
    db_file = tmp_path / "committed_demo50.db"
    engine = create_engine_for_url(f"sqlite:///{db_file.as_posix()}")
    init_db(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    try:
        with SessionLocal() as session:
            mgr = User(
                username="mgr_check",
                password_hash=hash_password("Pass123!"),
                full_name="Manager Check",
                role=UserRole.EXECUTIVE,
            )
            session.add(mgr)
            session.commit()

            result = process_case_intake_csv(
                session,
                content=demo_csv.read_bytes(),
                actor=mgr,
                reference_date=date(2026, 12, 20),
            )
            assert result["created"] == 50
            assert result["skipped"] == []
    finally:
        engine.dispose()
