"""Scoped state, city, and case sentiment aggregation backed by pin-code CSV lookup."""

from __future__ import annotations

import csv
from collections import defaultdict
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_visible_user_ids
from app.models.cases import Case
from app.models.engagement import BorrowerNote
from app.models.enums import NoteSentiment, UserRole
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting
from app.models.users import LoanAccount, User

PINCODE_CSV_PATH = Path(__file__).resolve().parents[2] / "seed" / "pincode_coords.csv"
DEFAULT_TIMEZONE = "Asia/Kolkata"
PRIVACY_SUPPRESSION_MESSAGE = "Not enough notes to show (privacy minimum)"
MOOD_RULE_DESCRIPTION = (
    "POSITIVE when >= 50% of notes are POSITIVE and positive share exceeds negative share; "
    "NEGATIVE when >= 50% are NEGATIVE and negative share exceeds positive share; "
    "MIXED otherwise."
)
SENTIMENT_DISCLAIMER = (
    "Rule-based sentiment from agents' notes. Starter lexicon, drafted for demo, "
    "to be reviewed by native speakers before real use. Not a verdict about a person. "
    "Groups under the privacy minimum are hidden."
)

_PIN_META_CACHE: dict[str, Any] = {"mtime": None, "data": {}}


def load_pincode_metadata(path: Path = PINCODE_CSV_PATH) -> dict[str, dict[str, Any]]:
    """Load pin_code -> {city, state, lat, lng} (optional Redis cache for public data)."""
    from app.core.cache import get_public_json, set_public_json

    if not path.exists():
        return {}
    mtime = path.stat().st_mtime
    if path == PINCODE_CSV_PATH and _PIN_META_CACHE["mtime"] == mtime:
        return _PIN_META_CACHE["data"]

    cache_key = f"pincode_meta:{int(mtime)}"
    if path == PINCODE_CSV_PATH:
        cached = get_public_json(cache_key)
        if isinstance(cached, dict):
            _PIN_META_CACHE["mtime"] = mtime
            _PIN_META_CACHE["data"] = cached
            return cached

    meta: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            pin = (row.get("pin_code") or "").strip()
            city = (row.get("city") or "").strip()
            state = (row.get("state") or "").strip()
            if not pin or not city or not state:
                continue
            try:
                lat = float((row.get("lat") or "").strip())
                lng = float((row.get("lng") or "").strip())
            except ValueError:
                continue
            meta[pin] = {"city": city, "state": state, "lat": lat, "lng": lng}

    if path == PINCODE_CSV_PATH:
        set_public_json(cache_key, meta)
        _PIN_META_CACHE["mtime"] = mtime
        _PIN_META_CACHE["data"] = meta
    return meta


def _get_timezone(session: Session) -> ZoneInfo:
    row = session.query(ConfigSetting.value).filter(ConfigSetting.key == "timezone").first()
    tz_name = str(row[0]).strip() if row and row[0] else DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(DEFAULT_TIMEZONE)


def get_sentiment_min_notes(session: Session) -> int:
    """Read privacy floor sentiment_min_notes from config_settings (default 3)."""
    fallback = int(DEFAULT_CONFIG_SETTINGS["sentiment_min_notes"])
    row = (
        session.query(ConfigSetting.value)
        .filter(ConfigSetting.key == "sentiment_min_notes")
        .first()
    )
    if row is None or not str(row[0]).strip():
        return fallback
    try:
        return max(1, int(str(row[0]).strip()))
    except ValueError:
        return fallback


def _first_name(full_name: str | None) -> str:
    cleaned = (full_name or "").strip()
    return cleaned.split()[0] if cleaned else "Borrower"


def _compute_mood(share_pos: float, share_neg: float) -> str:
    if share_pos >= 0.5 and share_pos > share_neg:
        return "POSITIVE"
    if share_neg >= 0.5 and share_neg > share_pos:
        return "NEGATIVE"
    return "MIXED"


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_sentiment_dashboard(
    session: Session,
    *,
    caller: User,
    level: str = "state",
    from_date: date | None = None,
    to_date: date | None = None,
) -> dict[str, Any]:
    """Aggregate scoped borrower note sentiment by state, city, or latest-per-case."""
    tz = _get_timezone(session)
    min_notes = get_sentiment_min_notes(session)
    pin_meta = load_pincode_metadata()

    query = (
        session.query(BorrowerNote)
        .join(Case, BorrowerNote.case_id == Case.id)
        .join(LoanAccount, Case.account_id == LoanAccount.id)
        .options(
            joinedload(BorrowerNote.case)
            .joinedload(Case.account)
            .joinedload(LoanAccount.borrower)
        )
    )

    if caller.role != UserRole.EXECUTIVE:
        visible_ids = get_visible_user_ids(session, caller)
        query = query.filter(
            or_(
                Case.assigned_agent_id.in_(visible_ids),
                Case.assigned_agent_id.is_(None),
            )
        )

    if from_date is not None:
        start_local = datetime.combine(from_date, time.min, tzinfo=tz)
        query = query.filter(BorrowerNote.created_at >= start_local.astimezone(timezone.utc))
    if to_date is not None:
        end_local = datetime.combine(to_date, time.max, tzinfo=tz)
        query = query.filter(BorrowerNote.created_at <= end_local.astimezone(timezone.utc))

    notes = query.order_by(BorrowerNote.created_at.desc(), BorrowerNote.id.desc()).all()

    if level == "case":
        latest_by_case: dict[int, BorrowerNote] = {}
        for note in notes:
            if note.case_id not in latest_by_case:
                latest_by_case[note.case_id] = note

        case_items: list[dict[str, Any]] = []
        unmapped = 0
        for case_id, note in sorted(
            latest_by_case.items(),
            key=lambda kv: (_as_utc(kv[1].created_at) or datetime.min.replace(tzinfo=timezone.utc), kv[0]),
            reverse=True,
        ):
            borrower = note.case.account.borrower
            geo = pin_meta.get((borrower.pin_code or "").strip())
            if geo is None:
                unmapped += 1
            case_items.append(
                {
                    "case_id": case_id,
                    "case_reference": f"CASE-{case_id:04d}",
                    "borrower_first_name": _first_name(borrower.full_name),
                    "city": geo["city"] if geo else None,
                    "state": geo["state"] if geo else None,
                    "latest_sentiment": note.sentiment.value if note.sentiment else NoteSentiment.NEUTRAL.value,
                    "latest_language": note.language,
                    "latest_source": note.source.value,
                    "latest_note_at": note.created_at,
                }
            )

        return {
            "level": "case",
            "from_date": from_date,
            "to_date": to_date,
            "min_notes": min_notes,
            "mood_rule": MOOD_RULE_DESCRIPTION,
            "disclaimer": SENTIMENT_DISCLAIMER,
            "coord_source_note": "State and city derive strictly from pin-code CSV lookup, never free text.",
            "unmapped_count": unmapped,
            "groups": [],
            "cases": case_items,
        }

    # Aggregate state or city strictly using pincode_coords.csv lookup (never borrower free text).
    buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {
            "pins": {},
            "state": None,
            "city": None,
            "scores": [],
            "counts": {"POSITIVE": 0, "NEUTRAL": 0, "NEGATIVE": 0},
        }
    )
    unmapped_count = 0

    for note in notes:
        pin = (note.case.account.borrower.pin_code or "").strip()
        geo = pin_meta.get(pin)
        if geo is None:
            unmapped_count += 1
            continue

        if level == "city":
            group_key = f"{geo['city']}, {geo['state']}"
            bucket = buckets[group_key]
            bucket["city"] = geo["city"]
            bucket["state"] = geo["state"]
        else:
            group_key = geo["state"]
            bucket = buckets[group_key]
            bucket["state"] = geo["state"]

        bucket["pins"][pin] = (geo["lat"], geo["lng"])
        label = note.sentiment.value if note.sentiment else NoteSentiment.NEUTRAL.value
        if label not in bucket["counts"]:
            label = NoteSentiment.NEUTRAL.value
        bucket["counts"][label] += 1
        bucket["scores"].append(float(note.sentiment_score if note.sentiment_score is not None else 0.0))

    groups: list[dict[str, Any]] = []
    for label in sorted(buckets.keys()):
        bucket = buckets[label]
        total = len(bucket["scores"])
        if total < min_notes:
            # Privacy floor: suppress counts, shares, scores, mood, and map coordinates.
            groups.append(
                {
                    "label": label,
                    "state": bucket["state"],
                    "city": bucket["city"],
                    "suppressed": True,
                    "privacy_message": PRIVACY_SUPPRESSION_MESSAGE,
                    "note_count": None,
                    "share_positive": None,
                    "share_neutral": None,
                    "share_negative": None,
                    "average_score": None,
                    "mood": None,
                    "lat": None,
                    "lng": None,
                }
            )
            continue

        coords = list(bucket["pins"].values())
        avg_lat = round(sum(lat for lat, _lng in coords) / len(coords), 5)
        avg_lng = round(sum(lng for _lat, lng in coords) / len(coords), 5)
        share_pos = round(bucket["counts"]["POSITIVE"] / total, 4)
        share_neu = round(bucket["counts"]["NEUTRAL"] / total, 4)
        share_neg = round(bucket["counts"]["NEGATIVE"] / total, 4)
        avg_score = round(sum(bucket["scores"]) / total, 3)

        groups.append(
            {
                "label": label,
                "state": bucket["state"],
                "city": bucket["city"],
                "suppressed": False,
                "privacy_message": None,
                "note_count": total,
                "share_positive": share_pos,
                "share_neutral": share_neu,
                "share_negative": share_neg,
                "average_score": avg_score,
                "mood": _compute_mood(share_pos, share_neg),
                "lat": avg_lat,
                "lng": avg_lng,
            }
        )

    # Sort visible groups first (largest note count first), then suppressed alphabetically.
    groups.sort(key=lambda item: (1 if item["suppressed"] else 0, -(item["note_count"] or 0), item["label"]))

    return {
        "level": level,
        "from_date": from_date,
        "to_date": to_date,
        "min_notes": min_notes,
        "mood_rule": MOOD_RULE_DESCRIPTION,
        "disclaimer": SENTIMENT_DISCLAIMER,
        "coord_source_note": (
            "Bubble coordinates are the mean of matching pin-code centres from pincode_coords.csv "
            "(no external GeoJSON or geocoding)."
        ),
        "unmapped_count": unmapped_count,
        "groups": groups,
        "cases": [],
    }
