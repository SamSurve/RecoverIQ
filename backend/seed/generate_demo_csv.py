"""Deterministic DEMO-ONLY CSV generator for RecoverIQ intake testing and demos.

All generated records are completely fictional: invented names, sequential test
phone numbers (9000000001+), @demo.invalid emails, placeholder addresses, and
DEMO-ACC-* account numbers. Never run against production data.
"""

from __future__ import annotations

import argparse
import csv
import random
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

SEED_DIR = Path(__file__).resolve().parent
SAMPLE_CSV_PATH = SEED_DIR / "sample_cases.csv"
PINCODE_COORDS_PATH = SEED_DIR / "pincode_coords.csv"

# Core anchor demo cases matching backend/seed/sample_cases.csv exactly.
ANCHOR_CASES: tuple[dict[str, object], ...] = (
    {
        "account_number": "DEMO-ACC-0001",
        "full_name": "Ramesh Patil",
        "phone": "9876543210",
        "email": "ramesh.patil@demo.invalid",
        "address": "12 Sadashiv Peth",
        "city": "Pune",
        "state": "Maharashtra",
        "pin_code": "411030",
        "preferred_language": "mr",
        "loan_amount": 250000,
        "emi_amount": 16000,
        "overdue_amount": 48000,
        "missed_emis": 3,
        "dpd": 92,
        "last_payment_date": "2026-08-21",
        "broken_promises": 1,
    },
    {
        "account_number": "DEMO-ACC-0002",
        "full_name": "Sneha Kulkarni",
        "phone": "9822011223",
        "email": "sneha.kulkarni@demo.invalid",
        "address": "45 College Road",
        "city": "Nashik",
        "state": "Maharashtra",
        "pin_code": "422001",
        "preferred_language": "mr",
        "loan_amount": 90000,
        "emi_amount": 6500,
        "overdue_amount": 6500,
        "missed_emis": 1,
        "dpd": 12,
        "last_payment_date": "2026-11-04",
        "broken_promises": 0,
    },
)

FIRST_NAMES: tuple[str, ...] = (
    "Aarav",
    "Aditi",
    "Akash",
    "Ananya",
    "Arjun",
    "Bhavna",
    "Chetan",
    "Deepika",
    "Dev",
    "Divya",
    "Gaurav",
    "Harsha",
    "Isha",
    "Jatin",
    "Kiran",
    "Komal",
    "Lakshmi",
    "Manish",
    "Meenal",
    "Nikhil",
    "Nisha",
    "Omkar",
    "Pallavi",
    "Pranav",
    "Pooja",
    "Raghav",
    "Rashmi",
    "Rohan",
    "Sakshi",
    "Sameer",
    "Sanjay",
    "Seema",
    "Shruti",
    "Siddharth",
    "Sonal",
    "Tanvi",
    "Tarun",
    "Uday",
    "Varsha",
    "Yash",
)

LAST_NAMES: tuple[str, ...] = (
    "Bhat",
    "Chavan",
    "Desai",
    "Dubey",
    "Garg",
    "Hegde",
    "Jadhav",
    "Jain",
    "Kadam",
    "Kamath",
    "Khanna",
    "Kulkarni",
    "Malhotra",
    "Mehta",
    "Mishra",
    "Naik",
    "Pandey",
    "Parekh",
    "Pawar",
    "Rao",
    "Sable",
    "Saxena",
    "Shah",
    "Sharma",
    "Shetty",
    "Shukla",
    "Solanki",
    "Tiwari",
    "Trivedi",
    "Wagh",
)

STREET_NAMES: tuple[str, ...] = (
    "Demo Street",
    "Sample Road",
    "Test Avenue",
    "Example Lane",
    "Mock Residency",
    "Demo Nagar",
)

# Language weights chosen per state (language NEVER affects risk scoring).
STATE_LANGUAGE_WEIGHTS: dict[str, tuple[tuple[str, float], ...]] = {
    "Maharashtra": (("mr", 0.55), ("hi", 0.20), ("en", 0.25)),
    "Karnataka": (("en", 0.65), ("hi", 0.25), ("mr", 0.10)),
    "Gujarat": (("hi", 0.50), ("en", 0.40), ("mr", 0.10)),
    "Delhi": (("hi", 0.60), ("en", 0.40)),
    "Madhya Pradesh": (("hi", 0.70), ("en", 0.30)),
}

BUCKET_TARGETS: tuple[tuple[str, float, int, int], ...] = (
    ("1-30", 0.35, 1, 30),
    ("31-60", 0.25, 31, 60),
    ("61-90", 0.20, 61, 90),
    ("90+", 0.20, 91, 145),
)


def load_csv_columns(sample_path: Path = SAMPLE_CSV_PATH) -> list[str]:
    """Read exact column names and order from backend/seed/sample_cases.csv."""
    with sample_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle)
        header = next(reader, None)
    if not header:
        raise ValueError(f"Sample CSV {sample_path} has no header row.")
    return [col.strip() for col in header]


def load_pincode_entries(coords_path: Path = PINCODE_COORDS_PATH) -> list[dict[str, str]]:
    """Load valid demo pin codes, cities, and states from pincode_coords.csv."""
    entries: list[dict[str, str]] = []
    with coords_path.open("r", encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            pin = (row.get("pin_code") or "").strip()
            city = (row.get("city") or "").strip()
            state = (row.get("state") or "").strip()
            if pin and city and state:
                entries.append({"pin_code": pin, "city": city, "state": state})
    if not entries:
        raise ValueError(f"No pin-code entries found in {coords_path}.")
    return entries


def get_dpd_bucket(dpd: int) -> str:
    """Map integer DPD to standard reporting bucket."""
    if dpd <= 30:
        return "1-30"
    if dpd <= 60:
        return "31-60"
    if dpd <= 90:
        return "61-90"
    return "90+"


def _pick_weighted(rng: random.Random, choices: tuple[tuple[str, float], ...]) -> str:
    roll = rng.random()
    acc = 0.0
    for value, weight in choices:
        acc += weight
        if roll <= acc:
            return value
    return choices[-1][0]


def _bucket_quota(total_count: int) -> list[str]:
    """Build deterministic list of DPD buckets matching 35/25/20/20 proportions."""
    raw = [(label, total_count * share) for label, share, _lo, _hi in BUCKET_TARGETS]
    counts: dict[str, int] = {label: int(val) for label, val in raw}
    remainder = total_count - sum(counts.values())
    for label, _val in sorted(raw, key=lambda pair: pair[1] - int(pair[1]), reverse=True)[:remainder]:
        counts[label] += 1

    # Anchor cases consume one 90+ slot (Ramesh) and one 1-30 slot (Sneha).
    for anchor in ANCHOR_CASES:
        b = get_dpd_bucket(int(anchor["dpd"]))
        if counts.get(b, 0) > 0:
            counts[b] -= 1

    pool: list[str] = []
    for label, _share, _lo, _hi in BUCKET_TARGETS:
        pool.extend([label] * counts[label])
    return pool


def _build_generated_row(
    *,
    rng: random.Random,
    seq_index: int,
    bucket_label: str,
    location: dict[str, str],
    used_names: set[str],
    reference_date: date,
) -> dict[str, object]:
    # Pick unique fictional full name.
    full_name = ""
    for _ in range(200):
        candidate = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
        if candidate.lower() not in used_names:
            full_name = candidate
            used_names.add(candidate.lower())
            break
    if not full_name:
        full_name = f"Demo Borrower {seq_index:02d}"

    state = location["state"]
    lang_weights = STATE_LANGUAGE_WEIGHTS.get(state, (("en", 0.50), ("hi", 0.50)))
    preferred_language = _pick_weighted(rng, lang_weights)

    if bucket_label == "1-30":
        dpd = rng.randint(2, 30)
        missed_emis = 1
        broken_promises = 1 if rng.random() < 0.08 else 0
        emi_amount = rng.randrange(2000, 18001, 500)
        tenure_months = rng.choice((12, 18, 24))
    elif bucket_label == "31-60":
        dpd = rng.randint(31, 60)
        missed_emis = 2
        broken_promises = rng.choices((0, 1), weights=(0.80, 0.20), k=1)[0]
        emi_amount = rng.randrange(2500, 22001, 500)
        tenure_months = rng.choice((12, 18, 24, 30))
    elif bucket_label == "61-90":
        dpd = rng.randint(61, 90)
        missed_emis = rng.choice((2, 3))
        broken_promises = rng.choices((0, 1, 2), weights=(0.45, 0.40, 0.15), k=1)[0]
        emi_amount = rng.randrange(5000, 26001, 500)
        tenure_months = rng.choice((18, 24, 36))
    else:
        dpd = rng.randint(91, 145)
        missed_emis = rng.choice((3, 4, 5))
        broken_promises = rng.choices((0, 1, 2), weights=(0.25, 0.45, 0.30), k=1)[0]
        emi_amount = rng.randrange(8000, 24001, 500)
        tenure_months = rng.choice((24, 36, 48))

    # Keep overdue_amount realistic (Rs 2,000 to Rs 90,000) and consistent with missed EMIs.
    overdue_amount = max(2000, min(90000, emi_amount * missed_emis))
    loan_amount = max(overdue_amount * 2, emi_amount * tenure_months)
    # Last payment occurred roughly dpd + 25..32 days ago (always <= reference_date).
    days_since_payment = max(dpd, dpd + rng.randint(1, 25))
    last_payment_date = (reference_date - timedelta(days=days_since_payment)).isoformat()

    slug = full_name.lower().replace(" ", ".")
    house_no = rng.randint(1, 140)
    street = rng.choice(STREET_NAMES)
    phone_number = str(9000000000 + (seq_index - len(ANCHOR_CASES)))

    return {
        "account_number": f"DEMO-ACC-{seq_index:04d}",
        "full_name": full_name,
        "phone": phone_number,
        "email": f"{slug}.{seq_index:02d}@demo.invalid",
        "address": f"{house_no} {street}",
        "city": location["city"],
        "state": state,
        "pin_code": location["pin_code"],
        "preferred_language": preferred_language,
        "loan_amount": loan_amount,
        "emi_amount": emi_amount,
        "overdue_amount": overdue_amount,
        "missed_emis": missed_emis,
        "dpd": dpd,
        "last_payment_date": last_payment_date,
        "broken_promises": broken_promises,
    }


def _build_error_rows(count: int, location: dict[str, str], reference_date: date) -> list[dict[str, object]]:
    """Build deliberately invalid rows cycling bad pin code, negative amount, and missing phone."""
    error_rows: list[dict[str, object]] = []
    valid_date = (reference_date - timedelta(days=20)).isoformat()
    for idx in range(1, count + 1):
        kind = (idx - 1) % 3
        row: dict[str, object] = {
            "account_number": f"DEMO-BAD-{idx:04d}",
            "full_name": f"Invalid Demo {idx}",
            "phone": str(9000009000 + idx),
            "email": f"bad.{idx}@demo.invalid",
            "address": f"{idx} Demo Street",
            "city": location["city"],
            "state": location["state"],
            "pin_code": location["pin_code"],
            "preferred_language": "en",
            "loan_amount": 100000,
            "emi_amount": 5000,
            "overdue_amount": 5000,
            "missed_emis": 1,
            "dpd": 15,
            "last_payment_date": valid_date,
            "broken_promises": 0,
        }
        if kind == 0:
            row["pin_code"] = "41103"  # Invalid 5-digit pin code
        elif kind == 1:
            row["overdue_amount"] = -500  # Negative amount
        else:
            row["phone"] = ""  # Missing phone
        error_rows.append(row)
    return error_rows


def generate_demo_rows(
    *,
    count: int = 50,
    seed: int = 42,
    with_errors: int = 0,
    reference_date: date | None = None,
    coords_path: Path = PINCODE_COORDS_PATH,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    """Generate deterministic valid demo rows plus optional invalid rows."""
    if count < len(ANCHOR_CASES):
        raise ValueError(f"--count must be at least {len(ANCHOR_CASES)} (to include Ramesh and Sneha).")
    if with_errors < 0:
        raise ValueError("--with-errors cannot be negative.")

    ref_date = reference_date or date.today()
    rng = random.Random(seed)
    pin_entries = load_pincode_entries(coords_path)

    rows: list[dict[str, object]] = [dict(anchor) for anchor in ANCHOR_CASES]
    used_names = {str(anchor["full_name"]).lower() for anchor in ANCHOR_CASES}

    bucket_pool = _bucket_quota(count)
    rng.shuffle(bucket_pool)

    # Guarantee every state and city appears before randomizing remaining slots.
    shuffled_pins = list(pin_entries)
    rng.shuffle(shuffled_pins)

    # Prefer picking at least one pin from each distinct city first.
    seen_cities: set[str] = {"Pune", "Nashik"}
    location_schedule: list[dict[str, str]] = []
    remaining_pins: list[dict[str, str]] = []
    for entry in shuffled_pins:
        if entry["city"] not in seen_cities:
            seen_cities.add(entry["city"])
            location_schedule.append(entry)
        else:
            remaining_pins.append(entry)

    needed = count - len(ANCHOR_CASES)
    while len(location_schedule) < needed:
        location_schedule.append(rng.choice(pin_entries))
    location_schedule = location_schedule[:needed]
    rng.shuffle(location_schedule)

    for idx, bucket_label in enumerate(bucket_pool, start=len(ANCHOR_CASES) + 1):
        row = _build_generated_row(
            rng=rng,
            seq_index=idx,
            bucket_label=bucket_label,
            location=location_schedule[idx - len(ANCHOR_CASES) - 1],
            used_names=used_names,
            reference_date=ref_date,
        )
        rows.append(row)

    error_rows = _build_error_rows(with_errors, pin_entries[0], ref_date) if with_errors else []
    return rows, error_rows


def write_demo_csv(
    *,
    out_path: Path,
    count: int = 50,
    seed: int = 42,
    with_errors: int = 0,
    force: bool = False,
    reference_date: date | None = None,
) -> dict[str, object]:
    """Write deterministic demo CSV to out_path and return summary counts."""
    if out_path.exists() and not force:
        raise FileExistsError(f"Refusing to overwrite existing file {out_path}. Pass --force to overwrite.")

    columns = load_csv_columns()
    valid_rows, error_rows = generate_demo_rows(
        count=count,
        seed=seed,
        with_errors=with_errors,
        reference_date=reference_date,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for row in valid_rows + error_rows:
            writer.writerow({col: row[col] for col in columns})

    state_counts = Counter(str(r["state"]) for r in valid_rows)
    city_counts = Counter(str(r["city"]) for r in valid_rows)
    bucket_counts = Counter(get_dpd_bucket(int(r["dpd"])) for r in valid_rows)
    lang_counts = Counter(str(r["preferred_language"]) for r in valid_rows)

    return {
        "out_path": str(out_path),
        "valid_count": len(valid_rows),
        "error_count": len(error_rows),
        "states": dict(sorted(state_counts.items())),
        "cities": dict(sorted(city_counts.items())),
        "dpd_buckets": {b: bucket_counts.get(b, 0) for b in ("1-30", "31-60", "61-90", "90+")},
        "languages": dict(sorted(lang_counts.items())),
    }


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate a deterministic DEMO-ONLY CSV for RecoverIQ.")
    parser.add_argument("--count", type=int, default=50, help="Number of valid cases to generate (default: 50).")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for reproducibility (default: 42).")
    parser.add_argument(
        "--out",
        type=Path,
        default=SEED_DIR / "demo_cases_50.csv",
        help="Output CSV path (default: backend/seed/demo_cases_50.csv).",
    )
    parser.add_argument(
        "--with-errors",
        type=int,
        default=0,
        help="Optional number of deliberately invalid rows to append (default: 0).",
    )
    parser.add_argument(
        "--reference-date",
        type=str,
        default=None,
        help="Optional YYYY-MM-DD reference date for last_payment_date (default: today).",
    )
    parser.add_argument("--force", action="store_true", help="Allow overwriting an existing output file.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    ref_date = date.fromisoformat(args.reference_date) if args.reference_date else None
    try:
        summary = write_demo_csv(
            out_path=args.out,
            count=args.count,
            seed=args.seed,
            with_errors=args.with_errors,
            force=args.force,
            reference_date=ref_date,
        )
    except (FileExistsError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(f"Generated DEMO-ONLY CSV: {summary['out_path']}")
    print(f"Valid rows: {summary['valid_count']} | Deliberate error rows: {summary['error_count']}")
    print(f"States ({len(summary['states'])}): {summary['states']}")
    print(f"Cities ({len(summary['cities'])}): {summary['cities']}")
    print(f"DPD buckets: {summary['dpd_buckets']}")
    print(f"Languages: {summary['languages']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
