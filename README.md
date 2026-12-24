# 🏦 RecoverIQ

### Intelligent Debt Recovery. Complete Visibility.

RecoverIQ is a fintech debt-collection and recovery management platform built for **banks and NBFCs**. It streamlines overdue account management through explainable risk scoring, intelligent case allocation, field-agent workflows, digital payment reminders, and secure audit trails — all in one platform.

### ✨ Features
- 📊 **Explainable Risk Scoring** — Score overdue accounts from 0–100 using transparent, configurable rules.
- 🧑‍💼 **Agent Management** — Assign cases, track field activities, and manage agent workloads.
- 📱 **Mobile-First PWA** — Access case details, log visits, record notes, and work offline with background sync.
- 🔔 **Smart Digital Nudges** — Manage payment reminders with quiet hours, frequency limits, and borrower opt-out.
- 💳 **Payment Tracking** — Secure payment-link workflows with HMAC-verified webhook confirmation and idempotency.
- 📋 **Promise & Dispute Management** — Track repayment commitments, detect broken promises, and escalate cases.
- 🗺️ **Manager Dashboard** — Monitor recovery KPIs, case ageing, field-agent activity, and operational performance.
- 🔐 **Security & Auditability** — Role-based access, encrypted sensitive fields, data masking, and SHA-256 hash-chained audit logs.
- 🌐 **Multilingual Support** — Interface support for English, Hindi, and Marathi.
- 🐳 **Deployment Ready** — Docker Compose stack with PostgreSQL, Redis, FastAPI, background workers, and Nginx.

### 🛠️ Built With
`Python` · `FastAPI` · `React` · `JavaScript` · `SQLAlchemy` · `PostgreSQL` · `SQLite` · `Redis` · `JWT` · `Docker` · `Nginx`

### 🚧 Project Status
**Hackathon Prototype — QUASAR 5.0 (Fintech Track)**

Core workflows are implemented and locally verified, including case intake, risk scoring, agent allocation, offline synchronization, payment confirmation, promise tracking, manager dashboards, and audit logging.

Payment gateway checkout and SMS, WhatsApp, and Email delivery currently use mock integrations. Risk scoring is rule-based, not powered by a trained ML model. Suggested visit routes use straight-line pin-code distances only (not road routing or traffic aware, with no fuel/time/cost savings claims). Hindi and Marathi translations require native-speaker and compliance review.

### 🧪 Local Verification

Backend tests (SQLite and Docker PostgreSQL):
```powershell
python scripts/run_tests_both_dbs.py --docker-pg
```

Frontend tests and production build:
```powershell
npm --prefix frontend test
npm --prefix frontend run build
```

Translation consistency:
```powershell
npm --prefix frontend run i18n:check
```

### 📖 Documentation
- [Architecture & System Design](docs/architecture.md)
- [API Reference](docs/api-endpoints.md)
- [Suggested Visit Route](docs/route-planning.md)
- [Security & Privacy](docs/security.md)
- [Documentation Index](docs/README.md)
- [Final Verification Report](docs/FINAL_REPORT.md)

### ⚖️ Disclaimer
RecoverIQ is a hackathon prototype developed for demonstration and evaluation purposes. It is not a production-ready debt collection or payment processing service. Real-world deployment requires regulatory and legal review, production integrations, security assessments, and appropriate infrastructure hardening.

---

<p align="center">Built with ❤️ by <strong>OBSEDIAN SQUAD</strong></p>
<p align="center">QUASAR 5.0 · Thakur Shyamnarayan Engineering College</p>
