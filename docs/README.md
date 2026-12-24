# RecoverIQ Documentation Index

## Demo Day Pack (`docs/demo/`)
- [DEMO_SCRIPT_3MIN.md](demo/DEMO_SCRIPT_3MIN.md) — Minute-by-minute 3-minute stage script with failure recovery
- [DEMO_SCRIPT_7MIN.md](demo/DEMO_SCRIPT_7MIN.md) — Extended 7-minute walkthrough (adds tamper demo, offline mode, language switch, learning loop)
- [QA_SHEET.md](demo/QA_SHEET.md) — 29 likely judge questions with honest, code-grounded answers
- [PS_TRACEABILITY.md](demo/PS_TRACEABILITY.md) — QUASAR Fintech problem statement requirement-to-proof matrix
- [TECH_TRUTH_SHEET.md](demo/TECH_TRUTH_SHEET.md) — One-page deck vs actually built comparison
- [PITCH_NOTES.md](demo/PITCH_NOTES.md) — 3-minute pitch skeleton as bullet cues
- [CHECKLIST_DEMO_DAY.md](demo/CHECKLIST_DEMO_DAY.md) — Before-event and 10-minutes-before checklists

## Core Architecture, API & Operations
- [architecture.md](architecture.md) — Deployment diagram, module design, and payment sequence diagram
- [api-endpoints.md](api-endpoints.md) — Complete human-readable REST API reference
- [openapi.json](openapi.json) — Machine-readable OpenAPI specification (`78` paths)
- [security.md](security.md) — Masking, audited reveal, Fernet encryption, audit chain, opt-out, sync token, Redis limits
- [learning.md](learning.md) — Rule-weight tuning, fairness rule, next-best actions, and manager score overrides
- [route-planning.md](route-planning.md) — Suggested visit route algorithm (straight-line haversine, not road routing), limits, and roadmap
- [BANK_ONBOARDING.md](BANK_ONBOARDING.md) — Bank IT deployment, backups, key rotation, CSV intake, webhook integration, pilot checklist
- [load-test.md](load-test.md) — Measured laptop Docker load-test results (explicitly not a production benchmark)
- [demo-script.md](demo-script.md) — Original detailed per-module manual verification walkthrough

## Internationalisation & Reference Skills
- [i18n.md](i18n.md) — Translation architecture (`en`, `hi`, `mr`), formatting, and `i18n:check`
- [i18n-glossary.md](i18n-glossary.md) — Terminology glossary for English, Hindi, and Marathi reviewers
- [SKILLS.md](SKILLS.md) — Reference engineering/design skills (`mattpocock/skills`, `gstack`, `hallmark`)

## Quality Assurance, Decisions & Final Report
- [FINAL_REPORT.md](FINAL_REPORT.md) — Module 11 commits, test/build/lint results on both DBs, browser QA, verified vs unverified list
- [DECISIONS.md](DECISIONS.md) — Unattended-mode design note and safety decisions log
- [KNOWN_ISSUES.md](KNOWN_ISSUES.md) — Minor issues deferred after final QA (created in Section 4)
- [qa-report.md](qa-report.md) — Early end-to-end smoke QA report
- [qa-manager.md](qa-manager.md) — Module 8A manager console QA checklist
- [qa-dashboard.md](qa-dashboard.md) — Module 8B dashboards & live map QA checklist
- [qa-security.md](qa-security.md) — Module 9A security & privacy QA checklist
- [qa-voice.md](qa-voice.md) — Module 10 voice notes & sentiment QA checklist
- [qa-offline.md](qa-offline.md) — Module 5B offline mode QA checklist
- [qa-learning.md](qa-learning.md) — Module 9B learning loop & overrides QA checklist
- [qa-i18n.md](qa-i18n.md) — Module 12 multilingual UI QA checklist
- [qa-deploy.md](qa-deploy.md) — Module P deployment QA checklist
- [qa-screenshots/](qa-screenshots/) — Real browser QA screenshots captured across modules
