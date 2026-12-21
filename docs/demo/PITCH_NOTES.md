# RecoverIQ — 3-Minute Pitch Notes (Bullet Outline)

> Use these bullets to speak in your own words — do not read paragraphs aloud.

## One-Sentence Problem
Banks and NBFCs juggle overdue loans across disconnected spreadsheets, field visits, and reminder tools — leading to duplicate follow-ups, missed promises, compliance risks, and zero single audit trail.

## One-Sentence Solution
**RecoverIQ** puts every overdue account into **one case, one trail, with full visibility**: explainable risk scoring routes high-risk accounts to field agents on a phone-first PWA and low-risk accounts to compliant digital nudges, settling only on gateway-confirmed payment.

## 3-Minute Pitch Flow
- **0:00 – 0:25 | Hook & Problem**
  - Name team (**OBSEDIAN SQUAD**, Thakur Shyamnarayan Engineering College) & motto (*One case. One trail. Full visibility.*).
  - Pain: fragmented sheets, harassment/quiet-hour risk, agents working blind in low-signal areas, disputed payments.
- **0:25 – 0:50 | Solution & Architecture Snapshot**
  - Single account -> single case (duplicates blocked at CSV intake).
  - Explainable `rules-v1` score (0–100 + readable reasons) -> `FIELD` vs `DIGITAL`.
  - Shared backend powering 390px agent PWA, 1280px manager console, and no-login `/pay/:token` link.
- **0:50 – 2:10 | Live Demo (3 beats)**
  1. **Ramesh (Field, `CASE-0001`, Pune, `₹48,000`, score `92`):** GPS check-in, Marathi voice note (no audio stored), promise recorded -> checkpoint breaks promise -> score `92 -> 99`, escalates to `l2manager`, **still NOT Paid**.
  2. **Sneha (Digital, `CASE-0002`, Nashik, `₹6,500`, score `21`):** 9 PM IST nudge blocked by quiet hours -> 10 AM IST mock WhatsApp link (Marathi) -> borrower pays via mock gateway -> HMAC-signed webhook confirms -> `PAID` + mock receipt.
  3. **Manager Visibility:** Overview KPIs (confirmed payments only) + read-only hash-chained Audit trail (no PII).
- **2:10 – 2:40 | Three Real Proof Points**
  1. **Strict settlement & idempotency:** A case becomes `PAID` **only** via HMAC-SHA256 webhook confirmation; duplicate webhooks and double taps never double-post (tested in `test_nudges_payments.py`).
  2. **Tamper-evident trail & privacy:** SHA-256 hash-chained `audit_logs` verified across `4,278` rows under concurrent PostgreSQL load (`docs/load-test.md`), `Fernet` field encryption at rest, identical API masking across roles, and audited 30-second phone reveal.
  3. **Tested & production-structured:** Runs on SQLite or PostgreSQL + Redis + Docker (non-root, 5 services), automated test suites across backend and frontend, and `en`/`hi`/`mr` interface parity (with honest draft disclaimers).
- **2:40 – 2:55 | Honest Scope**
  - Clearly say: gateway/SMS/WhatsApp/email are **mock**, Hindi/Marathi and sentiment lexicon are **drafts pending native review**, scoring is **explainable rules** (not a black-box ML model), and SSO / route optimization / native wrapper are **roadmap items**.
- **2:55 – 3:00 | Closing Line**
  - *"RecoverIQ doesn't guess who owes money or chase people recklessly — it gives lenders one explainable case, one tamper-evident trail, and full visibility from intake to confirmed receipt."*
