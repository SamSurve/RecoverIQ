# Credits & Attributions

## Engineering & Design Reference Skills (not committed; `reference/` is gitignored)
- **[mattpocock/skills](https://github.com/mattpocock/skills)** (`reference/skills/mattpocock-skills`) — Planning, domain modeling, codebase design, TDD, and code-review workflow references.
- **[garrytan/gstack](https://github.com/garrytan/gstack)** (`reference/skills/gstack`, MIT) — Review checklists, QA verification discipline, and safe-command habits.
- **[Nutlope/hallmark](https://github.com/Nutlope/hallmark)** (`reference/skills/hallmark`, MIT) — UI design craft, Daylight Cobalt token approach, quality gates, and `sloplint.mjs` static audits.
- **elephant-goldfish-model** (mentioned in `RULES.md`) — Design-note-first pattern (not stored locally in `reference/skills`).
- See [docs/SKILLS.md](docs/SKILLS.md) for setup and usage details.

## Backend Python Packages (`backend/requirements.txt`)
- **[FastAPI](https://fastapi.tiangolo.com/)** & **[Uvicorn](https://www.uvicorn.org/)** — REST API framework and ASGI server.
- **[SQLAlchemy](https://www.sqlalchemy.org/)** (`>=2.0,<3.0`) — ORM and SQLite/PostgreSQL portability.
- **[Alembic](https://alembic.sqlalchemy.org/)** (`>=1.14,<2.0`) — Schema migrations (`0001_initial_schema`, `0002_add_org_fields`).
- **[psycopg](https://www.psycopg.org/)** (`psycopg[binary]>=3.2,<4.0`) — PostgreSQL v3 DB-API driver.
- **[redis-py](https://github.com/redis/redis-py)** (`redis>=5.0,<6.0`) — Distributed rate limits, periodic-job locks, and public pin-code cache.
- **[Pydantic](https://docs.pydantic.dev/)** & **pydantic-settings** — Request/response schemas and environment configuration validation.
- **[python-dotenv](https://github.com/theskumar/python-dotenv)** — Local `.env` loading without hardcoding secrets.
- **[PyJWT](https://pyjwt.readthedocs.io/)** — HS256 JWT signing and verification (replaced `python-jose` from early scaffolding).
- **[python-multipart](https://github.com/Kludex/python-multipart)** — Multipart CSV file uploads on `POST /cases/intake`.
- **[cryptography](https://cryptography.io/)** (`>=42.0,<47.0`, Apache-2.0 / BSD-3-Clause) — `Fernet` / `MultiFernet` field encryption at rest (`borrowers.phone`, `email`, `address`, `borrower_notes.text`).
- **[pytest](https://docs.pytest.org/)** & **[httpx](https://www.python-httpx.org/)** — Backend test suite and ASGI transport (including mock gateway -> `/webhooks/gateway` dispatch).
- **Python 3.12 standard library:** `hashlib.pbkdf2_hmac` + `hmac` (password hashing & blind index), `asyncio`, `zoneinfo`, `csv`, `decimal`, `json`, `re`, `sqlite3`, `tempfile`, `urllib`, `concurrent.futures`, `uuid`, `zlib`/`struct` (original geometric PWA icons).

## Frontend Packages (`frontend/package.json`)
- **[React](https://react.dev/)**, **react-dom** (`^19.3.1`), and **[React Router](https://reactrouter.com/)** (`react-router-dom ^7.18.8`) — UI and client routing.
- **[Leaflet](https://leafletjs.com/)** (`^1.9.4`, BSD-2-Clause) — Plain JS interactive maps (no `react-leaflet`) for live shifts, trails, and pin-code sentiment.
- **[Vite](https://vite.dev/)** (`^8.4.4`) & **@vitejs/plugin-react** (`^6.3.1`) — Dev server, production build, and `writeBundle` precache injection into `public/sw.js`.
- **[Vitest](https://vitest.dev/)** (`^5.1.2`), **@testing-library/react** (`^16.3.3`), **@testing-library/jest-dom** (`^8.0.0`), and **jsdom** (`^31.3.0`) — Frontend unit and component tests.
- **[puppeteer-core](https://pptr.dev/)** (`^26.3.0`, devDependency) — Headless browser QA verification and screenshot capture.

## Map Data, Browser APIs & Typography
- **© [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors** — Raster map tiles displayed in Leaflet with attribution kept visible.
- **Browser Web APIs:** Geolocation API (`navigator.geolocation`), Web Speech API (`SpeechRecognition` / `webkitSpeechRecognition`, no audio stored), IndexedDB, Service Worker API, Web Crypto API (`crypto.randomUUID()`, `AES-GCM`), and `Intl` (`PluralRules`, `NumberFormat`, `DateTimeFormat` with `numberingSystem: 'latn'`).
- **Fonts & data:** OS system Devanagari fallback stack (`Noto Sans Devanagari`, `Nirmala UI`, `Mangal`) with zero external font downloads. Local illustrative pin-code centroids (`backend/seed/pincode_coords.csv`), AI-drafted `en`/`hi`/`mr` catalogs & templates, and starter sentiment lexicon (`backend/app/data/`).

## Container Base Images (`docker-compose.yml` & Dockerfiles)
- **postgres:16-alpine**, **redis:7-alpine**, **python:3.12-slim**, **node:22-alpine**, and **nginx:1.27-alpine**.
