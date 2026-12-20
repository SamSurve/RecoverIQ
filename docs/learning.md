# RecoverIQ Learning Loop & Manager Override Guide

This document explains RecoverIQ's **rule-weight tuning from outcomes**, read-only **next-best-action hints**, and **manager score overrides** in plain language for bank and NBFC reviewers.

## What the learning loop does (and does not do)

- **Only suggests:** The learning loop never changes a scoring weight, case score, route, or allocation on its own. Every proposed adjustment stays `PENDING` until an `L1_MANAGER` or `EXECUTIVE` approves or rejects it with a written note.
- **Transparent rule-weight tuning:** RecoverIQ does **not** use a black-box machine learning model and makes **no accuracy claims**. Scoring remains a weighted sum of five financial/behavioural rules (`rules-v1`, `rules-v2`, ...).
- **Never closes or settles cases:** Nothing in the learning loop, next-best-action hints, or score override flow can mark a case `PAID` or `CLOSED`. Only a gateway-confirmed payment does that.
- **Zero personal data:** Outcome tables, suggestion evidence JSON, next-action reasons, and audit rows contain counts, rates, factor keys, IDs, and masked case references (`CASE-XXXX`) only — never borrower names, phone numbers, emails, street addresses, account numbers, or raw note text.

## 1. Confirmed Outcome Classification

Each case receives one deterministic outcome built strictly from **confirmed** database records (unconfirmed `INITIATED` payments never count as paid):

1. `PAID_IN_FULL`: Confirmed payments are greater than `0` and cover `overdue_amount`.
2. `DISPUTED`: Case status is `DISPUTED` or an `OPEN` / `IN_REVIEW` dispute exists.
3. `PROMISE_KEPT`: Most recently resolved promise is `KEPT` (note: case still remains open unless fully paid).
4. `PARTIAL_PAID`: Confirmed payments exist (`> 0`) below `overdue_amount`.
5. `PROMISE_BROKEN`: At least one promise is `BROKEN` (and no newer `KEPT` promise).
6. `NO_CONTACT`: No active/resolved non-cancelled promises, and either all calls/visits were unanswered/unreachable or 2+ digital reminders were sent with no call/visit response.
7. `STILL_OPEN`: Everything else (for example, brand-new cases or cases with only unconfirmed payments).

Outcomes are grouped into positive (`PAID_IN_FULL`, `PARTIAL_PAID`, `PROMISE_KEPT`) and negative (`PROMISE_BROKEN`, `NO_CONTACT`) decided outcomes for comparing factor exposure. `DISPUTED` and `STILL_OPEN` are displayed in the outcome table with sample sizes but excluded from bad-rate separation math.

## 2. Minimum Sample Rule & Change Caps

- **Minimum sample (`learning_min_cases`, default `20`):** No suggestion is created unless at least `learning_min_cases` decided cases exist. Below that threshold, the API and UI honestly display **"Not enough data yet"** along with the current count (for example, `0 of 20 decided cases required`).
- **Minimum bucket contrast:** Even when overall decided cases meet the minimum, each factor is split into high exposure (`>= 50%` of factor cap) and low exposure (`< 50%` of factor cap). Both buckets need at least `3` decided cases before separation is computed.
- **Separation threshold:** A suggestion is proposed only when the high-vs-low bad-rate separation is at least `0.15` (`15` percentage points).
- **±20% step cap and hard bounds:** Every proposed weight change is clamped to at most `±20%` of the current weight and within `[0, factor_cap]`. Rounding moves *inward* (floor upward, ceil downward to `0.1`) so rounding can never overshoot the cap. The cap is re-verified inside `decide_suggestion()` at approval time to block tampered database rows.
- **Version bump without auto-rescoring:** Approving a suggestion updates `config_settings.scoring_weight_<factor>`, bumps `scoring_model_version` (`rules-v1` → `rules-v2`), and logs `LEARNING_WEIGHT_APPROVED`. Existing open cases are **not** rescored until a manager explicitly runs **Rescore open cases** (`POST /learning/rescore`), which appends new `risk_scores` rows (preserving history) and skips `PAID`/`CLOSED` cases.
- **No config bypass:** `scoring_weight_*` and `scoring_model_version` are intentionally excluded from `PUT /config/settings` (`422` rejected) so weights can only change through the reviewed suggestion flow.

## 3. Fairness Rule (Strict Input Ban)

Scoring uses **only** five allowed factors (`ALLOWED_SCORING_FACTORS`):

| Factor | Default Weight | Cap |
|--------|----------------|-----|
| `dpd` (Days past due) | `35` | `60` |
| `missed_emis` | `20` | `45` |
| `overdue_amount` | `15` | `40` |
| `broken_promises` | `15` | `40` |
| `days_since_last_payment` | `15` | `40` |

Protected attributes and proxies — including `language`, `preferred_language`, `state`, `city`, `pin_code`, `region_of_origin`, `religion`, `caste`, and `gender` (`FORBIDDEN_SCORING_INPUTS`) — are strictly banned from scoring inputs. Automated tests (`test_scoring_fairness_rejects_protected_attributes`) fail if any forbidden input is accepted by `calculate_risk_score()`, added to `ALLOWED_SCORING_FACTORS`, or configured under `scoring_weight_*`.

## 4. Next-Best-Action Suggestions

Editable rules live in `backend/app/data/next_actions.json` (mtime-cached, no code edit needed). Examples include:
- Active dispute → pause collection nudges until resolved.
- Broken promise twice or more → suggest a manager visit or reassignment.
- Hardship note (English, Hindi, or Marathi keywords or reason code) → suggest a re-visit with a payment plan discussion.
- 3+ unanswered digital nudges → suggest a field visit.
- Borrower opted out → use field visit or phone call only.

Suggestions are computed read-only on `GET /cases/{id}/next-actions`, never echo raw note text, and never trigger automated messages, visits, or assignments.

## 5. Manager Score Overrides

Managers can temporarily override queue priority without erasing computed history:
- Stored separately in `case_score_overrides` (`cases.risk_score` and `risk_scores` history are **never** overwritten).
- While active (`revoked_at IS NULL AND expires_at > now`), queue ordering (`GET /cases`), band filtering, routing (`POST /allocation/run`), and allocation use the effective score, and the UI displays **Manager override** with who, why, computed score, override score, and expiry.
- **Role limits:** `L2_MANAGER` can override only cases in their team and by at most **±30 points**. `L1_MANAGER` and `EXECUTIVE` can override across `0`–`100`. `AGENT` users get `403` and see the badge read-only.
- **Closed guard:** `PAID` and `CLOSED` cases cannot be overridden or revoked (`409`).
- **Audit privacy:** `SCORE_OVERRIDDEN`, `SCORE_OVERRIDE_REVOKED`, and `SCORE_OVERRIDE_EXPIRED` log IDs and numeric values only — never borrower PII and never freeform override reason text (reason text is phone/email-scrubbed and kept only on `case_score_overrides.reason`).
- **Expiry & retention:** Expired overrides stop applying immediately via SQL predicates and are audited once as `SCORE_OVERRIDE_EXPIRED`. Retention cleanup (`learning_retention_days`, default `365`) deletes expired/revoked overrides, old `REJECTED` suggestions, and expired `revoked_tokens`, while retaining `APPROVED` and `PENDING` suggestions.

## 6. Known Limitations

- **Small demo dataset:** Without running `backend/seed/demo_outcomes.py`, the database has fewer than `20` decided cases and produces zero suggestions.
- **Confounded demo factors:** In `demo_outcomes.py`, high-risk accounts tend to be high across all five factors together, so all five factors surface `+20%` suggestions. In real portfolios, review each factor alongside business judgement and regulatory rules before approving.
- **Single-variable bucket comparison:** High/low exposure splits measure marginal association, not causality. Managers must review sample sizes (`n`), seasonal effects, and collection-policy changes before approving any change.
- **No automated fairness drift audit yet:** Protected attributes are banned as scoring inputs; statistical disparate-impact monitoring across post-hoc outcomes is future work.
