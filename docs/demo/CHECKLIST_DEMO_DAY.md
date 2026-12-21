# RecoverIQ — Demo Day Checklist

## Team Roles (Assign Names Before the Event)
- **Driver (Laptop — Window B Manager + Terminal):** `__________________`
- **Mobile Operator (Phone / Window A `390px` Agent + Tab C `/pay/:token`):** `__________________`
- **Speaker / Pitch Lead (3-min narrative + Q&A handoff):** `__________________`
- **Backup / Timer Keeper (signals at 1:30, 2:30, and 3:00; ready with backup video):** `__________________`

---

## Before the Event (Night Before / Morning Of)
- [ ] Pull latest `main` (`git status` clean, commit matches `docs/FINAL_REPORT.md`).
- [ ] Verify `.env` and `frontend/.env` are configured locally (never commit or share on screen; `ENVIRONMENT=development`, `VITE_DEMO_PASSWORD` matches `DEMO_SEED_PASSWORD`).
- [ ] Back up your existing `backend/recoveriq.db` somewhere safe and DO NOT run demos on it.
- [ ] Create a **fresh dedicated demo DB** using:
  ```powershell
  python scripts/demo_reset.py --target demo\stage_demo.db
  ```
- [ ] Keep a second **clean backup copy** of `demo\stage_demo.db` (e.g. `demo\stage_demo_backup.db`).
- [ ] Build the frontend once (`npm --prefix frontend run build`) if demonstrating **Offline Mode** via `vite preview`.
- [ ] Test **Docker Compose** (optional if pitching with Docker) or confirm local Python `.venv` + Node versions work without internet.
- [ ] Record a **full 3-minute backup demo video** (screen + quick voiceover) and save it locally on the desktop AND a USB drive / phone.
- [ ] Print **2 copies of a 1-pager** (`TECH_TRUTH_SHEET.md` + `PITCH_NOTES.md` cues + QR/URL notes if needed).
- [ ] Close noisy apps, Slack/WhatsApp Web, notifications, and personal browser tabs. Hide bookmarks bar.
- [ ] Test **audio/microphone** and **Chrome/Edge `SpeechRecognition`** for Marathi voice dictation (`"पुढच्या शुक्रवारी पैसे नक्की देईन"`).
- [ ] Test **location permission** on `http://localhost:5173`.
- [ ] Charge **laptop to 100%** + pack charger + power strip / adapter + HDMI/USB-C display dongle + phone charger + mobile hotspot backup.
- [ ] Set **laptop display scaling** cleanly (verify `1280px` layout fits projector resolution without cut-off) and switch browser to **100% zoom** (or test projector at `1024px`).

---

## 10 Minutes Before Pitch
- [ ] Connect charger, projector/HDMI, and mobile hotspot (keep venue Wi-Fi tested, switch if slow).
- [ ] Enable **Do Not Disturb** on laptop and phone.
- [ ] Run a fresh reset (optional if DB already dirty from practice):
  ```powershell
  python scripts/demo_reset.py --target demo\stage_demo.db --force
  ```
- [ ] Start **backend** pointed explicitly at `demo\stage_demo.db`:
  ```powershell
  $env:DATABASE_URL = "sqlite:///demo/stage_demo.db"
  $env:ENVIRONMENT = "development"
  uvicorn app.main:app --app-dir backend --port 8000
  ```
- [ ] Start **frontend** (either `npm --prefix frontend run dev` for 3-min script, or `npx --prefix frontend vite preview --host localhost --port 5173` for 7-min offline SW demo).
- [ ] Hit `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/ready` -> confirm `200`.
- [ ] Open **Window A (`390px`)** -> `/login` (verify `agent1` login works cleanly).
- [ ] Open **Window B (`1280px`)** -> `/login` -> sign in as `l1manager` (or `l2manager`) and land on `/overview` or `/cases`.
- [ ] Open **Tab C (`390px`, private)** blank/ready to paste Sneha's `/pay/{token}` URL.
- [ ] Confirm **Terminal** font size is large enough for judges to read, with `demo_step_ramesh_break_promise.py`, `demo_step_sneha_nudge.py`, and `tamper_demo.py` commands ready (no `.env` values visible!).
- [ ] Verify backup video opens immediately if needed.
- [ ] Confirm team roles and start timer!
