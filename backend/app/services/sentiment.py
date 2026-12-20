"""Transparent rule-based sentiment scoring using starter_lexicon JSON (en, hi, mr).

NOTE: The lexicon in backend/app/data/sentiment_lexicon.json is a starter lexicon,
drafted for demo, to be reviewed by native speakers before real use. Sentiment is a
transparent rule-based label, not a verdict about a person.
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.models.enums import NoteSentiment
from app.models.governance import DEFAULT_CONFIG_SETTINGS, ConfigSetting

LEXICON_PATH = Path(__file__).resolve().parents[1] / "data" / "sentiment_lexicon.json"
STARTER_LEXICON_NOTICE = (
    "starter lexicon, drafted for demo, to be reviewed by native speakers before real use"
)

_LEXICON_CACHE: dict[str, Any] = {"mtime": None, "data": None}
_CLAUSE_PUNCT_RE = re.compile(r"[,.!?;:\n\r।॥]+")
_STRIP_TOKEN_RE = re.compile(r"^[\s\"'()\[\]{}\-_/\\]+|[\s\"'()\[\]{}\-_/\\]+$")
_NON_WORD_PUNCT_RE = re.compile(r"[\"()\[\]{}<>/\\|@#$%^&*_+=~`]+")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")


def load_lexicon(path: Path = LEXICON_PATH) -> dict[str, Any]:
    """Load sentiment lexicon JSON from disk with mtime-based reload for code-free edits."""
    mtime = path.stat().st_mtime
    if _LEXICON_CACHE["mtime"] == mtime and _LEXICON_CACHE["data"] is not None:
        return _LEXICON_CACHE["data"]
    data = json.loads(path.read_text(encoding="utf-8"))
    _LEXICON_CACHE["mtime"] = mtime
    _LEXICON_CACHE["data"] = data
    return data


def get_sentiment_thresholds(session: Session | None = None) -> tuple[float, float]:
    """Read positive and negative sentiment thresholds from config_settings."""
    pos_default = float(DEFAULT_CONFIG_SETTINGS["sentiment_positive_threshold"])
    neg_default = float(DEFAULT_CONFIG_SETTINGS["sentiment_negative_threshold"])
    if session is None:
        return pos_default, neg_default
    rows = (
        session.query(ConfigSetting.key, ConfigSetting.value)
        .filter(
            ConfigSetting.key.in_(
                ("sentiment_positive_threshold", "sentiment_negative_threshold")
            )
        )
        .all()
    )
    values = {str(k): str(v).strip() for k, v in rows}
    try:
        pos = float(values.get("sentiment_positive_threshold", pos_default))
    except ValueError:
        pos = pos_default
    try:
        neg = float(values.get("sentiment_negative_threshold", neg_default))
    except ValueError:
        neg = neg_default
    return pos, neg


def _normalize_text(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").lower()


def _split_clauses(text: str, clause_breakers: set[str]) -> list[list[str]]:
    """Split text into token lists per clause while keeping Devanagari matras intact."""
    normalized = _normalize_text(text)
    raw_segments = _CLAUSE_PUNCT_RE.split(normalized)
    clauses: list[list[str]] = []

    for segment in raw_segments:
        cleaned = _NON_WORD_PUNCT_RE.sub(" ", segment)
        # Keep hyphenated words split cleanly while keeping apostrophes inside contractions.
        cleaned = cleaned.replace("-", " ")
        tokens: list[str] = []
        for raw in cleaned.split():
            tok = _STRIP_TOKEN_RE.sub("", raw)
            if not tok:
                continue
            if tok in clause_breakers:
                if tokens:
                    clauses.append(tokens)
                    tokens = []
                continue
            tokens.append(tok)
        if tokens:
            clauses.append(tokens)
    return clauses


def _compile_terms(raw_terms: list[str]) -> list[tuple[tuple[str, ...], str]]:
    compiled: list[tuple[tuple[str, ...], str]] = []
    seen: set[tuple[str, ...]] = set()
    for entry in raw_terms:
        norm = _normalize_text(entry)
        norm = _NON_WORD_PUNCT_RE.sub(" ", norm).replace("-", " ")
        toks = tuple(_STRIP_TOKEN_RE.sub("", t) for t in norm.split() if _STRIP_TOKEN_RE.sub("", t))
        if not toks or toks in seen:
            continue
        seen.add(toks)
        compiled.append((toks, entry))
    # Match multi-word phrases before single words so phrases like "no problem" win cleanly.
    compiled.sort(key=lambda item: (-len(item[0]), item[1]))
    return compiled


def _resolve_language_lexicon(lexicon: dict[str, Any], language: str | None) -> tuple[str, dict[str, Any]]:
    languages: dict[str, Any] = lexicon.get("languages", {})
    code = (language or "en").strip().lower()
    if code in languages:
        return code, languages[code]
    return "en", languages["en"]


def score_text_sentiment(
    text: str,
    *,
    language: str = "en",
    positive_threshold: float | None = None,
    negative_threshold: float | None = None,
    session: Session | None = None,
) -> dict[str, Any]:
    """Score text into POSITIVE | NEUTRAL | NEGATIVE with numeric score and transparent matches."""
    lexicon = load_lexicon()
    if positive_threshold is None or negative_threshold is None:
        cfg_pos, cfg_neg = get_sentiment_thresholds(session)
        pos_thresh = cfg_pos if positive_threshold is None else positive_threshold
        neg_thresh = cfg_neg if negative_threshold is None else negative_threshold
    else:
        pos_thresh = positive_threshold
        neg_thresh = negative_threshold

    lang_key, lang_data = _resolve_language_lexicon(lexicon, language)
    clause_breakers = {_normalize_text(w) for w in lexicon.get("clause_breakers", [])}
    clauses = _split_clauses(text, clause_breakers)

    positive_terms = _compile_terms(lang_data.get("positive", []))
    negative_terms = _compile_terms(lang_data.get("negative", []))
    negations = {_normalize_text(w) for w in lang_data.get("negations", [])}
    intensifiers = {_normalize_text(w) for w in lang_data.get("intensifiers", [])}

    # Pre-sort combined polarity list longest-first so e.g. "no problem" beats "problem".
    combined_terms: list[tuple[tuple[str, ...], str, float]] = [
        (toks, label, 1.0) for toks, label in positive_terms
    ] + [
        (toks, label, -1.0) for toks, label in negative_terms
    ]
    combined_terms.sort(key=lambda item: (-len(item[0]), item[1]))

    # Hindi and Marathi are SOV languages where negations commonly appear before OR after the verb.
    is_sov = lang_key in ("hi", "mr") or bool(_DEVANAGARI_RE.search(text or ""))
    pre_neg_window = 3 if not is_sov else 2
    post_neg_window = 2 if is_sov else 0

    matches: list[dict[str, Any]] = []
    weighted_sum = 0.0
    total_weight = 0.0

    for tokens in clauses:
        n = len(tokens)
        consumed = [False] * n
        clause_hits: list[tuple[int, int, str, float]] = []

        for term_toks, display_term, base_polarity in combined_terms:
            m = len(term_toks)
            if m > n:
                continue
            for start in range(n - m + 1):
                if any(consumed[idx] for idx in range(start, start + m)):
                    continue
                if tuple(tokens[start : start + m]) == term_toks:
                    for idx in range(start, start + m):
                        consumed[idx] = True
                    clause_hits.append((start, start + m, display_term, base_polarity))

        clause_hits.sort(key=lambda item: item[0])
        for start, end, display_term, base_polarity in clause_hits:
            # Multi-word phrases already containing an explicit negation token (e.g. "no problem")
            # must not be negated a second time.
            phrase_tokens = set(tokens[start:end])
            has_internal_neg = bool(phrase_tokens & negations)

            negated = False
            if not has_internal_neg:
                pre_start = max(0, start - pre_neg_window)
                if any(tokens[i] in negations for i in range(pre_start, start)):
                    negated = True
                elif post_neg_window > 0:
                    post_end = min(n, end + post_neg_window)
                    if any(tokens[i] in negations for i in range(end, post_end)):
                        negated = True

            intensified = False
            int_pre_start = max(0, start - 2)
            if any(tokens[i] in intensifiers for i in range(int_pre_start, start)):
                intensified = True
            elif is_sov and end < n and tokens[end] in intensifiers:
                intensified = True

            applied_polarity = -base_polarity if negated else base_polarity
            weight = 1.5 if intensified else 1.0
            contribution = applied_polarity * weight

            weighted_sum += contribution
            total_weight += weight
            matches.append(
                {
                    "term": display_term,
                    "polarity": "positive" if applied_polarity > 0 else "negative",
                    "base": "positive" if base_polarity > 0 else "negative",
                    "negated": negated,
                    "intensified": intensified,
                    "weight": round(weight, 2),
                }
            )

    if total_weight <= 0:
        score = 0.0
    else:
        score = max(-1.0, min(1.0, round(weighted_sum / total_weight, 3)))

    if score >= pos_thresh:
        label = NoteSentiment.POSITIVE
    elif score <= neg_thresh:
        label = NoteSentiment.NEGATIVE
    else:
        label = NoteSentiment.NEUTRAL

    return {
        "label": label,
        "score": score,
        "matches": matches,
        "language_used": lang_key,
    }
