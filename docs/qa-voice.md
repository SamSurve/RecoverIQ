# Module 10 Manual QA Checklist — Voice Notes, Sentiment & Multilingual Reminders

Use this checklist to verify browser speech input, Devanagari rendering, privacy suppression, and multilingual templates before the demo.

## 1. Chrome or Edge (with microphone)
- [ ] Run `python backend/seed/demo_notes.py` (non-production only) to populate sample notes across Pune, Nashik, Mumbai, Nagpur, Bengaluru (Karnataka), and Ahmedabad (Gujarat).
- [ ] Sign in as `agent1` at `http://localhost:5173/login` and resize DevTools to **390px** mobile width.
- [ ] Open **Ramesh Patil** (`CASE-0001`). Confirm **Borrower note** language selector defaults to **Marathi (`मराठी`)**.
- [ ] Verify help text states:
  - Audio is never recorded or stored; only the confirmed text is saved.
  - Chrome or Edge may send speech to its own speech service (internet connection required).
  - Sentiment is a transparent rule-based label from a starter lexicon, not a verdict about a person.
- [ ] Click **Voice**, allow microphone permission, and speak a short Marathi phrase (e.g. `"पैसे शुक्रवारी नक्की देईन"`).
- [ ] Confirm listening state (`Listening (mr-IN)…`), interim preview text, and **Stop** button all appear.
- [ ] Click **Stop** and verify the transcript is placed inside the editable textarea (edit a word to confirm editing works).
- [ ] Confirm the source badge reads **Voice transcript** (not **Typed**).
- [ ] Optionally select a **Reason** (`MEDICAL`) and a **Stated promised date** (informational only), then click **Save note**.
- [ ] Confirm the button disables while saving (double-click does not submit twice).
- [ ] After saving, verify the saved note displays sentiment chip (icon + text), timestamp, `VOICE` badge, and **Create promise from this note** button.
- [ ] Confirm **no promise was created automatically** in **Promise to pay**.
- [ ] Click **Create promise from this note** and verify the **Promise to pay** form is prefilled (and still requires clicking **Record promise**).
- [ ] Clear the textarea completely, type a fresh note, and verify source resets to **Typed**.

## 2. Brave or Firefox (no SpeechRecognition support / blocked speech)
- [ ] Open Ramesh Patil (`CASE-0001`) in **Brave** (or Firefox) at 390px width.
- [ ] Click **Voice**.
- [ ] Confirm clear message appears: `"Voice input is not available in this browser. Type the note instead."`
- [ ] Confirm typing into the textarea, picking language/reason/date, and saving still work completely without errors.
- [ ] Repeat in Chrome with microphone permission **denied** -> verify the unavailable + microphone-denied message appears and typing still works.

## 3. Hindi & Marathi Rendering (no external font download)
- [ ] Verify DevTools **Network** tab shows no external Devanagari font download (uses system fallback stack `"Noto Sans Devanagari", "Nirmala UI", "Mangal"`).
- [ ] At **390px** width, inspect Devanagari notes in:
  - Agent **Borrower note** textarea & **Borrower notes** list
  - Manager **Case drawer** (`CASE-0001` -> **Borrower notes**)
  - Public payment link `/pay/{token}` switched to **हिन्दी** and **मराठी**
- [ ] Confirm upper/lower vowel marks (matras like `ि`, `ी`, `ु`, `ू`, `े`, `ै`, `ो`, `ौ`, `्`) have zero vertical clipping and zero horizontal overflow (`scrollWidth <= clientWidth`).

## 4. Sentiment View, Privacy Minimum & Manager Override
- [ ] Sign in as `l2manager` (1280px laptop view) and open **Sentiment** (`/sentiment`).
- [ ] Verify the disclaimer banner appears: `"Rule-based sentiment from agents' notes. Starter lexicon. Groups under the privacy minimum are hidden."`
- [ ] On **State** view:
  - Maharashtra and Karnataka display bubbles sized by note count with **both shape/symbol AND text** (`+` circle Positive, `~` rounded square Mixed, `−` square Negative).
  - Gujarat shows **`Not enough notes to show (privacy minimum)`** instead of any count, share, score, or map bubble.
- [ ] Switch to **City** view: Pune, Nashik, and Mumbai display bubbles/metrics; Nagpur and Ahmedabad show **`Not enough notes to show (privacy minimum)`**.
- [ ] Switch to **Case** view: shows masked `CASE-XXXX`, first name only, location, latest sentiment chip, language, source, and timestamp — **zero note text**.
- [ ] Test date-range filter (`from` > `to` shows clear error; empty date window shows clean empty state).
- [ ] Open **Cases** -> **Ramesh (`CASE-0001`)** drawer -> verify **Borrower notes** list, latest sentiment chip, matched terms, and **Correct label** override (preserves original rule label and writes `NOTE_SENTIMENT_OVERRIDDEN` audit row without note text).
- [ ] Confirm `agent1` cannot visit `/sentiment` or call `GET /dashboard/sentiment` (`403`) or `POST /notes/{id}/sentiment-override` (`403`).

## 5. Multilingual Reminders & Public Payment Link
- [ ] Send a mock nudge to **Sneha Kulkarni** (`CASE-0002`, `preferred_language: mr`) during allowed hours (`at: "2026-12-19T10:00:00+05:30"`).
- [ ] Confirm `Contact history` in the manager drawer labels the attempt language **Marathi**.
- [ ] Open `/pay/{token}` -> confirm it defaults to **मराठी**, showing Marathi demo banner, amount due, pay button, and opt-out button.
- [ ] Switch between **English**, **हिन्दी**, and **मराठी** and confirm strings swap immediately with no API re-fetch and zero extra personal data shown.
- [ ] Verify encryption at rest via SQLite query:
  ```powershell
  python -c "import sqlite3; c=sqlite3.connect('backend/recoveriq.db'); print(c.execute('select id, substr(text,1,24) from borrower_notes limit 5').fetchall())"
  ```
  Every row must start with `enc:v1:`.
