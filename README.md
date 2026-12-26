

<div align="center">

# RecoverIQ

### One case. One trail. Full visibility.

**Intelligent Debt Recovery & Case Management Platform**

A unified recovery management platform for banks and NBFCs — bringing risk assessment, case allocation, field operations, borrower engagement and payment tracking into one place.

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React](https://img.shields.io/badge/React-Frontend-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Database-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker](https://img.shields.io/badge/Docker-Containerized-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)

</div>

---

## Overview

RecoverIQ streamlines the debt recovery lifecycle — from account intake and risk assessment to case allocation, field visits, borrower communication, payment tracking and management oversight.

It combines explainable rule-based scoring, intelligent workflows, offline-capable field operations and auditable actions to give recovery teams better visibility and control.

## Product Preview

### Manager Dashboard
Monitor recovery performance, case activity and operational insights.

![RecoverIQ Manager Dashboard](docs/qa-screenshots/modp-mgr-overview-1280.png)

### Agent Worklist
Give field agents a focused view of their assigned cases and daily tasks.

![RecoverIQ Agent Worklist](docs/qa-screenshots/modp-agent-worklist-390.png)

### Field Visit & Agent Actions
Record visits, update case progress and manage borrower interactions.

![RecoverIQ Field Visit](docs/qa-screenshots/03-agent1-ramesh-actions.png)

### Live Location Map
Visualize field operations and location-related activity.

![RecoverIQ Live Location Map](docs/qa-screenshots/05b-mgr-live-map.png)

### Location & Route Planning
View geographically organized recovery operations and suggested visit routes.

![RecoverIQ Location and Route Planning](docs/qa-screenshots/final-map-en-1280.png)

### Borrower Payment Experience
A simple borrower-facing interface for payment-link workflows.

![RecoverIQ Borrower Payment](docs/qa-screenshots/modp-pay-390.png)

## How It Works

```mermaid
flowchart TD
    A[Account Intake] --> B[Risk Assessment]
    B --> C{Recovery Strategy}
    C -->|High Risk| D[Field Agent Allocation]
    C -->|Low Risk| E[Digital Reminder]
    D --> F[Field Visit and Follow-up]
    E --> G[Borrower Response]
    F --> H[Payment Tracking]
    G --> H
    H --> I{Payment Confirmed?}
    I -->|Yes| J[Case Resolved]
    I -->|No| K[Continue Recovery]
    K --> C
    J --> L[Manager Dashboard and Audit Trail]
```

## ✨ Core Capabilities

| **Feature** | **What it delivers** |
|---|---|
| Explainable Risk Scoring | Transparent, configurable risk scores for overdue accounts. |
| Smart Case Allocation | Intelligent assignment based on rules and agent workloads. |
| Field Operations | Agent worklists, field visits and follow-up management. |
| Location & Route Planning | Location-aware operations and suggested field routes. |
| Offline-First PWA | Local data access and background synchronization. |
| Digital Nudges | Controlled borrower reminders with opt-out support. |
| Payment Tracking | Payment links and verified payment confirmation. |
| Promise Management | Repayment commitments and broken-promise tracking. |
| Dispute Management | Dispute recording and escalation workflows. |
| Manager Dashboard | Recovery KPIs and operational insights. |
| Audit Trail | Traceable records of critical system actions. |
| Multilingual UI | English, Hindi and Marathi support. |

## 🧰 Technology Stack

| **Layer** | **Technologies** |
|---|---|
| Backend | Python 3.12 · FastAPI · SQLAlchemy · Alembic |
| Frontend | React · Vite · JavaScript · CSS |
| Database | PostgreSQL · SQLite |
| Infrastructure | Redis · Docker · Docker Compose · Nginx |
| Mapping | Leaflet · OpenStreetMap |

## 🔐 Security & Privacy

Built with security and accountability in mind:

- **Access Control** — Role-based permissions across user levels.
- **Data Protection** — Encryption of sensitive fields and data masking.
- **Auditability** — Traceable records of sensitive operations.
- **Location Privacy** — Controlled access to location-related information.
- **Governance** — Controlled risk-scoring configuration changes.
- **Borrower Protection** — Communication frequency limits and opt-out support.

## 👥 User Roles

| **Role** | **Responsibility** |
|---|---|
| Agent | Assigned cases, field visits and borrower follow-ups. |
| L2 Manager | Team operations and workflow oversight. |
| L1 Manager | Higher-level recovery supervision and decisions. |
| Executive | Management visibility and reporting. |

## 🚀 Getting Started

### Prerequisites

- Python 3.12
- Node.js and npm
- Docker Desktop
- Git

### Clone the Repository

```bash
git clone https://github.com/SamSurve/RecoverIQ.git
cd RecoverIQ
```

### Configure Environment

```bash
cp .env.example .env
```

Configure the required environment variables and secrets in `.env`.

### Start with Docker

```bash
docker compose up --build
```

Open the frontend:

**http://localhost:5173**

For detailed configuration and deployment instructions, refer to the project documentation.

## 🧪 Testing & Verification

Run the project's verification commands:

| **Check** | **Command** |
|---|---|
| Backend — SQLite & PostgreSQL | `python scripts/run_tests_both_dbs.py --docker-pg` |
| Frontend Tests | `npm --prefix frontend test` |
| Production Build | `npm --prefix frontend run build` |
| Translation Check | `npm --prefix frontend run i18n:check` |

## 🚧 Project Status

**Hackathon Prototype · QUASAR 5.0**

RecoverIQ demonstrates an end-to-end recovery management workflow. Some integrations and capabilities remain at prototype level.

**Current limitations**

- Payment gateway checkout and SMS, WhatsApp and email delivery use mock integrations.
- Risk scoring is rule-based, not powered by a trained machine-learning model.
- Suggested routes use straight-line distance estimates, not road routing or live traffic.
- Hindi and Marathi translations require native-speaker and compliance review.
- Production use requires regulatory review, production integrations, security assessment and infrastructure hardening.

## 📚 Documentation

- [Documentation Index](docs/README.md)
- [Architecture & System Design](docs/architecture.md)
- [API Reference](docs/api-endpoints.md)
- [Route Planning](docs/route-planning.md)
- [Security & Privacy](docs/security.md)
- [Final Verification Report](docs/FINAL_REPORT.md)

## ⚖️ Disclaimer

RecoverIQ is a hackathon prototype developed for demonstration and evaluation purposes. It is not a production-ready debt collection or payment processing service. Real-world deployment requires appropriate regulatory and legal review, production integrations, security assessments and infrastructure hardening.

---

<div align="center">

**Built with ❤️ by OBSEDIAN SQUAD**

Thakur Shyamnarayan Engineering College

**QUASAR 5.0**

</div>

