# RecoverIQ

**One case. One trail. Full visibility.**

RecoverIQ is an AI-powered fintech debt-collections platform for banks and NBFCs (QUASAR 5.0 hackathon, Team OBSEDIAN SQUAD).

## Tech Stack
- **Backend:** Python FastAPI, SQLAlchemy, SQLite for demo (PostgreSQL-ready)
- **Frontend:** Mobile-first Progressive Web App (PWA)
- **Auth & Compliance:** JWT (4 roles: Agent, L2 Manager, L1 Manager, Executive; borrower uses a secure one-time payment link with no login), hash-chained audit log, role-based masking, quiet hours (8 PM to 8 AM)

## Setup & Run (Placeholder)
> Module 0 creates the project folder structure only. Implementation starts in Module 1.

1. Copy `.env.example` to `.env` and set local configuration values.
2. Create a Python virtual environment and install `backend/requirements.txt`:
   ```bash
   python -m venv .venv
   pip install -r backend/requirements.txt
   ```
3. Run the FastAPI server from `backend/`:
   ```bash
   uvicorn app.main:app --reload
   ```
4. Run tests from `backend/`:
   ```bash
   pytest
   ```
