# RecoverIQ

**One case. One trail. Full visibility.**

RecoverIQ is an AI-powered fintech debt-collections platform for banks and NBFCs (QUASAR 5.0 hackathon, Team OBSEDIAN SQUAD).

## Tech Stack
- **Backend:** Python FastAPI, SQLAlchemy, SQLite for demo (PostgreSQL-ready)
- **Frontend:** Mobile-first Progressive Web App (PWA)
- **Auth & Compliance:** JWT (4 roles: Agent, L2 Manager, L1 Manager, Executive; borrower uses a secure one-time payment link with no login), hash-chained audit log, role-based masking, quiet hours (8 PM to 8 AM)

## Setup & Run

When `DATABASE_URL` is unset, RecoverIQ defaults to the absolute SQLite path `backend/recoveriq.db` (resolved relative to the codebase, so commands work identically from any working directory).

1. Copy `.env.example` to `.env` and set a strong `SECRET_KEY` (16+ chars) and optional `DEMO_SEED_PASSWORD`.
2. Create a Python virtual environment and install `backend/requirements.txt`:
   ```bash
   python -m venv .venv
   pip install -r backend/requirements.txt
   ```
3. Initialize the database and seed the DEMO-ONLY staff users (from the project root):
   ```bash
   python backend/init_db.py
   python backend/seed/seed_users.py
   ```
4. Run the FastAPI server (from the project root, or from `backend/` without `--app-dir backend`):
   ```bash
   uvicorn app.main:app --app-dir backend --reload
   ```
   Open interactive API docs at `http://127.0.0.1:8000/docs`.
5. Run all backend tests from the project root:
   ```bash
   python -m pytest backend/tests -v
   ```

See [docs/SKILLS.md](docs/SKILLS.md) for the agent skills used as references during development.
