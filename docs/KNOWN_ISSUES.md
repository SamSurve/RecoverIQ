# Known Issues (Minor / Deferred)

Minor issues and honest caveats found during the Module 11 final quality pass. Blockers and major visual/accessibility bugs found in QA were fixed immediately (`PayPage` `<html lang>` sync, `EscalationsPage` clipped `Acknowledge` button, and `AgentsPage` clipped `Recovery ratio` column at `1280px`).

## Minor UI & Layout Issues (Not Fixed in Module 11)
1. **Allocation table scroll at `1024px` (`en`/`mr`):** On `AllocationPage`, the `Unassigned field queue` table stays inside `.table-scroll` (`document.documentElement.scrollWidth === 1024`), so the rightmost `History` button sits `4–17px` outside the initial visible edge at `1024px` tablet width until scrolled horizontally.
2. **Cases reference wrapping at `1024px`:** On `CasesPage` at `1024px` tablet width, `CASE-0029` wraps across two lines (`CASE-` / `0029`).
3. **Zoomed-out map marker overlap:** On `LiveMapPage` at India-wide default zoom, closely located Maharashtra agents (`agent1`, `agent2`, `agent3`) overlap zoomed-out `[H]` case markers until zoomed in or selected from the side list.
4. **Sub-rupee cost-per-recovery rounding:** On `OverviewPage`, `Cost per recovery` rounds values below `₹1` (e.g., `₹68 / ₹75,000 = ₹0.0009` on the fresh demo DB) to `₹0`. Displaying 2 decimals when `< ₹1` would be clearer.
5. **Residual dynamic English strings in `hi`/`mr` mode:**
   - `81 total cases` (`OverviewPage` KPI subtitle and `CasesPage` card header)
   - `0 open promises, 6 broken, 1 dispute` (`OverviewPage` KPI subtitle)
   - `Just now` (`CasesPage` last activity)
   - `Location permission was denied. Allow location access in your browser settings and tap Retry.` (`useShiftLocation.js`)
   - `ReceiptBox` inner labels (`Payment receipt`, `MOCK RECEIPT - Demo payment, no real money`, `Receipt number`, `Account`, `Amount paid`, `Confirmed at`, `Case status`) when `/pay/:token` renders in Hindi/Marathi.
   - `PayPage` uses the server/URL language (`mr`/`hi`) without persisting across reload (intentional for no-login borrower links).

## Tooling, Build & Test Advisories
1. **Transient Vitest jsdom timing:** During one full Vitest run (`21` parallel jsdom environments), `CaseDetailPromisesDisputes.test.jsx` hit a single `findByText` timeout (>1s under CPU contention). Re-running both standalone (`339ms`) and the full suite passed `21/21` files (`73/73` tests). Switching Vitest pool to `vmThreads` (as Vitest suggests) would reduce jsdom startup overhead.
2. **Hallmark `sloplint.mjs` warnings (3 `WARN`, 0 `FAIL`, 1 `DISMISSED`):** Pre-existing style advisories in `frontend/src/styles/app.css` (`F4`: `.btn` + `.pay-lang-btn[aria-pressed="true"]`; `F7`: shared container recipe across 8 selectors; `F7`: pill radius on 7 non-control selectors).
3. **Vite bundle advisory:** `dist/assets/index-*.js` exceeds `500 kB` after bundling Leaflet (functional build succeeds in ~0.3s; route code-splitting is future polish).
4. **Python deprecation warnings:** Starlette warns about `httpx` in `TestClient` (`httpx2` suggested) and Alembic warns about missing `path_separator` in `alembic.ini`. Both are harmless.

## Product, Environment & Review Limitations
1. **Draft translations & lexicon:** Hindi and Marathi UI strings (`hi.json`, `mr.json`), message templates (`nudge_templates.json`), and starter sentiment lexicon (`sentiment_lexicon.json`) are AI-drafted pending native-speaker and legal/compliance review.
2. **Local demo-login password matching:** Dev-only quick-login buttons return HTTP `401` if local `VITE_DEMO_PASSWORD` in `frontend/.env` does not match the `DEMO_SEED_PASSWORD` hashed into the local DB.
3. **Plain HTTP GPS restriction:** Mobile browsers require HTTPS (or `localhost`) for `navigator.geolocation`.
4. **Voice dictation dependency:** Browser `SpeechRecognition` works in Chrome/Edge online (and may stream audio to the browser vendor's speech service). Unsupported browsers fall back cleanly to typing. Audio is never recorded or stored by RecoverIQ.
5. **External map tiles offline:** When offline or DNS-blocked, OpenStreetMap tiles do not load; RecoverIQ shows a clear fallback banner and keeps marker counts, side lists, and tabular summaries readable.
6. **Plaintext columns by design:** `full_name`, `city`, `state`, `pin_code`, `preferred_language`, and `loan_accounts.account_number` stay unencrypted for search/routing/uniqueness (`account_number` is stripped from all API responses). See [security.md](security.md).
