# Credits & Attributions

## Engineering Skills & Workflows
- **mattpocock/skills** (`reference/skills/mattpocock-skills`): Planning, codebase design, domain modeling, TDD, and code-review workflow skills.
- **gstack** (`reference/skills/gstack`): Builder ethos, review checklist, and QA verification patterns.
- **hallmark** (`reference/skills/hallmark`): UI design craft and anti-generic quality gates (to be applied in frontend modules).
- **elephant-goldfish-model** (referenced in `RULES.md`): Design-note-first workflow pattern (not currently stored in `reference/skills`).
- See [docs/SKILLS.md](docs/SKILLS.md) for setup instructions and how these skills are used as references.

## Third-Party Frameworks & Libraries
- **FastAPI** & **Uvicorn**: High-performance Python web API framework and ASGI server.
- **SQLAlchemy** & **Pydantic**: ORM/database layer and data validation.
- **python-jose**, **passlib**, **python-multipart**: Originally planned auth/upload libraries (`python-multipart` used for file uploads).
- **PyJWT**: Actively maintained HS256 JWT encoding/decoding library (replaced `python-jose` in Module 2).
- **Python stdlib `hashlib.pbkdf2_hmac` + `hmac`**: Used for salted `pbkdf2_sha256` password hashing (avoids `passlib`/`bcrypt` version conflicts).
- **pytest** & **httpx**: Automated backend test runner and FastAPI `TestClient` transport.
- **Python stdlib `csv`, `decimal`, `re`, `io`**: Used for strict CSV intake validation and currency parsing (zero extra dependencies).
- **Module 4 routing & workload balancing**: Implemented directly with SQLAlchemy aggregations, FastAPI, Pydantic v2, and Python stdlib (no extra packages installed).
- **Frontend stack (Module 5)**: `react`, `react-dom`, `react-router-dom`, `vite`, `@vitejs/plugin-react` (UI, routing, dev server, and production build); `vitest`, `@testing-library/react`, `@testing-library/jest-dom`, `jsdom` (frontend unit tests). Plain CSS with OKLCH tokens (no UI kit or Tailwind). Original geometric PWA icons generated with Python stdlib (`zlib`/`struct`).
- **Module 6 nudges & mock payments**: Implemented using Python stdlib (`zoneinfo`, `hmac`, `hashlib`, `secrets`, `logging`, `decimal`, `uuid`) and `httpx.ASGITransport` for exercising the real signed `/webhooks/gateway` path from the non-production mock gateway (zero extra packages installed). UI verified with Hallmark `sloplint.mjs`.
- **Module 7 promises, escalations & disputes**: Periodic promise evaluation uses Python stdlib `asyncio` (`create_task` + `to_thread`) inside FastAPI lifespan outside `ENVIRONMENT=test`, with no extra packages installed.
- **Module 8A manager web app**: Built with existing React, React Router, Vite, plain CSS OKLCH tokens (Hallmark Cobalt daylight `app screen` scope), Pydantic v2 `StrictInt`/`ConfigDict(extra="forbid")`, and SQLAlchemy batched queries — zero new dependencies added. Verified with Hallmark `sloplint.mjs`.
- **Module 8B dashboards & live map**: Uses **[Leaflet](https://leafletjs.com/)** (plain JS wrapper, no `react-leaflet`, BSD-2-Clause) with **© [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors** raster tiles (attribution kept visible on the map). Charts are hand-written plain SVG and CSS bars with tabular data fallbacks (no charting library). Approximate case pin-code centres are illustrative local CSV data (`backend/seed/pincode_coords.csv`).
- **Module 9A security & privacy**: Approved new package **[cryptography](https://cryptography.io/)** (`>=42.0,<47.0`, installed `46.0.7`, Apache-2.0 / BSD-3-Clause) used for `Fernet` / `MultiFernet` authenticated encryption at rest of borrower contact fields (`phone`, `email`, `address`). Blind indexing (`HMAC-SHA256`), tamper verification, and CSV export use Python stdlib (`hmac`, `hashlib`, `csv`, `tempfile`, `shutil`).
- **Module 10 voice notes, sentiment & multilingual reminders**: Zero new packages added. Voice transcription uses the browser-native **Web Speech API** (`SpeechRecognition` / `webkitSpeechRecognition`) with no audio recording or storage. Sentiment scoring and multilingual reminders (`en`, `hi`, `mr`) use editable JSON files (`backend/app/data/sentiment_lexicon.json`, `backend/app/data/nudge_templates.json`) and Python stdlib (`json`, `re`, `unicodedata`). Devanagari rendering uses OS system font fallbacks (`Noto Sans Devanagari`, `Nirmala UI`, `Mangal`) with no external font download.
- **Module 5B offline mode & safe sync**: Zero new packages added. Uses a hand-written production-only service worker (`frontend/public/sw.js`) with a small Vite `writeBundle` precache injector (`node:crypto`/`fs`/`path`), a hand-written browser `IndexedDB` wrapper (`frontend/src/offline/idb.js`), Web Crypto `crypto.randomUUID()`, and Python stdlib `uuid`/SQLite unique indexes for idempotent syncing.
- **Module 9B learning loop, manager override, sync token & hardening**: Zero new packages added. Uses Python stdlib (`json`, `math`, `re`, `threading`, `time`, `collections.deque`), an editable JSON rules file (`backend/app/data/next_actions.json`), and browser-native Web Crypto `crypto.subtle` (`AES-GCM` non-extractable keys) for encrypted `sync_token` persistence in IndexedDB.
