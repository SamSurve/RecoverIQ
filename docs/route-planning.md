# Suggested Visit Route (Module R)

> **Honesty disclosure:** This feature computes a **suggested stop order** using **straight-line (haversine) distances between approximate pin-code centre points** (`backend/seed/pincode_coords.csv`). It is **NOT** road routing, **NOT** turn-by-turn navigation, and **NOT** traffic aware. It makes **no claim** about fuel, time, or cost savings — it only reports the measured straight-line distance of the current worklist order versus the suggested order for the exact same mapped cases.

## Endpoints

| Method | Path | Auth / Roles | Purpose |
| --- | --- | --- | --- |
| `GET` | `/agent/route-plan` | `AGENT` only | Returns the logged-in agent's suggested route plan for their own eligible open `FIELD` cases. |
| `GET` | `/manager/agents/{agent_id}/route-plan` | `L2_MANAGER`, `L1_MANAGER`, `EXECUTIVE` (`AGENT` -> `403`, out-of-scope or non-agent -> `404`) | Returns the same plan for one agent in scope so a manager can review it. Audits `ROUTE_PLAN_VIEWED` with IDs and counts only. |

Neither endpoint modifies case assignment, case status, or worklist order. The route is always a **suggestion only**.

## Start Point Resolution

The start anchor for the first straight-line leg is picked deterministically:

1. **`ACTIVE_SHIFT_PING`**: the agent's latest GPS ping from an active shift (`ended_at IS NULL`) if it is fresh (`<= STALE_AFTER_MINUTES`, default `10` minutes).
2. **`ASSIGNED_PIN_CODE`**: otherwise, the approximate centre of the agent's first assigned pin code that exists in `backend/seed/pincode_coords.csv`.
3. **`NONE`**: otherwise, no start anchor is added (stop #1 starts with `distance_from_prev_km: 0.0`).

The response field `start_point.source` states explicitly which source was used.

## Eligibility & Exclusions

- Includes only the agent's own assigned `FIELD` cases.
- Excludes cases with status `PAID`, `CLOSED`, or `DISPUTED` (counted in `totals.excluded_disputed`).
- Excludes cases with an `OPEN` promise whose `promised_date` is strictly after today in the configured timezone (`Asia/Kolkata`; counted in `totals.excluded_future_promises`). Promises due **today** remain included.
- Cases whose `pin_code` is missing from `backend/seed/pincode_coords.csv` are excluded from ordering and returned separately in `location_unknown` with reason `"Pin code missing from coordinate reference"`.
- Respects the configured visit window (`quiet_hours_end` to `quiet_hours_start`, default `08:00`–`20:00` in `Asia/Kolkata`): if the current time is outside that window, `outside_visit_window` is `true` and a warning is displayed, while the plan is still returned for planning.

## Algorithm (`backend/app/services/routing_plan.py`)

1. **Haversine distance:** Great-circle straight-line distance in kilometres (`EARTH_RADIUS_KM = 6371.0088`). Each leg is rounded to 2 decimal places (`distance_from_prev_km`), and `cumulative_km`, `suggested_total_km`, `current_order_total_km`, and `difference_km` sum those exact rounded values so numbers always reconcile on screen.
2. **Stop cap:** At most `route_max_stops` (default `25`, range `1..100`) mapped stops enter ordering (highest effective risk score first, tie-broken deterministically by `dpd DESC`, `case_id ASC`). Overflow is reported in `totals.truncated_count`.
3. **Priority-weighted nearest neighbour:** Normalizes distance by `d_scale = max(1.0, max_pairwise_or_start_dist)` and picks the next unvisited stop minimizing:

   $$\text{cost} = w_d \cdot \frac{d(\text{curr}, \text{next})}{d_{\text{scale}}} - w_r \cdot \frac{\text{risk}(\text{next})}{100}$$

   Ties break deterministically by `(-risk_score, -dpd, case_id)`.
4. **2-opt improvement pass:** Iteratively reverses contiguous sub-tours `(i..j)` while the exact same objective decreases strictly beyond a floating-point tolerance (`1e-9`), stopping early if the wall-clock time cap (`ROUTE_TIME_CAP_SECONDS = 1.0`) is reached (`time_capped: true`).
5. **Baseline comparison:** Measures the current worklist order (`effective_score DESC, dpd DESC, case_id ASC`) using the exact same start point and mapped stops, returning `current_order_total_km`, `suggested_total_km`, and `difference_km = suggested_total_km - current_order_total_km`.

## Configuration (`config_settings`)

Editable by `L1_MANAGER` and `EXECUTIVE` in **Settings** (`/settings`) -> **Route suggestions** (`L2_MANAGER` read-only):

| Key | Type & Bounds | Default | Meaning |
| --- | --- | --- | --- |
| `route_max_stops` | `StrictInt`, `1..100` | `25` | Hard cap on mapped stops included in one suggested route plan. |
| `route_risk_weight` | `Decimal`, `0..10` | `1.00` | Pulls higher-risk cases earlier when `> 0`. |
| `route_distance_weight` | `Decimal`, `0..10` | `1.00` | Favours shorter straight-line pin-code hops when `> 0`. |

## Privacy, Masking & Offline Safety

- All responses pass through `apply_masking()` and expose **first name only** (`first_name`), masked `case_reference`, `city`, `pin_code`, risk score/band, status, and approximate pin-code centre coordinates. No phone, email, street address, or account number is returned.
- `ROUTE_PLAN_VIEWED` audit events store IDs and summary counts only (`agent_id`, `stop_count`, `unknown_count`, `truncated_count`, `start_source`, `outside_visit_window`) — **zero coordinates, names, or PII**.
- The agent screen (`/agent/route`) caches the latest plan in the existing IndexedDB `meta` store (`route_plan:<user_id>`, sanitized via `stripSensitiveKeys`), displays `"Showing saved route"` when offline, and wipes it alongside worklist/case caches on logout or user switch.

## Known Limits & Roadmap

- **Pin-code centroids only:** Multiple cases in the same pin code share the exact same coordinates (`0.00 km` hop between them).
- **Straight-line only:** Rivers, highways, one-way streets, rail crossings, and traffic congestion are not modelled.
- **No fuel/time/cost savings estimates:** Only measured straight-line km differences are shown.
- **Roadmap (not built yet):**
  1. Real road-network distance matrix and turn-by-turn routing via an open-source engine such as **OSRM** or a bank-approved maps API.
  2. Real street-address geocoding (with privacy controls and consent).
  3. Live traffic awareness and realistic travel-time budgets.
  4. Per-borrower preferred visit time windows and promised-time constraints.
