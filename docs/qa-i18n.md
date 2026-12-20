# Manual QA Checklist — Module 12 (i18n: English, Hindi, Marathi)

> **Draft notice:** Hindi and Marathi strings are AI-drafted for demo and must be reviewed by a native speaker before real use.

## Viewports to check
- **Agent app & Login & PayPage:** `390px` mobile width
- **Manager console:** `1280px` desktop width and `1024px` compact laptop width

## Checklist
- [ ] **Login page (`/login`):** Switcher visible, switches instantly across `English`, `हिन्दी`, `मराठी`, sets `<html lang>`, persists after refresh in `localStorage` (`recoveriq_lang` contains only `"en"`, `"hi"`, or `"mr"`).
- [ ] **Agent worklist (`/agent`):** Header, shift bar, summary tiles, filters, case cards, and bottom nav render cleanly at `390px` with no horizontal overflow or clipped matras.
- [ ] **Agent case detail (`/agent/cases/:id`):** Status chips, masked borrower fields, phone reveal modal, GPS check-in, call log, borrower note, promise, dispute, payment collection, timeline, and receipt all render cleanly in `en`, `hi`, and `mr`. Case references (`CASE-0001`), masked values, and numbers (`₹48,000`) stay unaltered.
- [ ] **Agent progress (`/agent/progress`), sync (`/agent/sync`), profile (`/agent/profile`):** Language switcher on Profile syncs with the header switcher.
- [ ] **Manager Cases (`/cases`) & Case drawer:** Sidebar, top bar switcher, filters, table headers, pagination, and drawer render cleanly at `1280px` and `1024px`.
- [ ] **Manager Overview (`/overview`), Intake (`/intake`), Allocation (`/allocation`), Escalations (`/escalations`), Disputes (`/disputes`), Agents (`/agents`), Live map (`/map`), Sentiment (`/sentiment`), Learning (`/learning`), Audit (`/audit`), Settings (`/settings`):** No clipped buttons, no overflowing sticky headers, all tap targets >= 44px.
- [ ] **Public PayPage (`/pay/:token`):** Keeps its own instant language switch (`English | हिन्दी | मराठी`), defaults to `preferred_language`, shares `pay.*` catalog.
- [ ] **Console & Network:** Zero console errors, zero unexpected 4xx/5xx responses, zero external font downloads for Devanagari.
- [ ] **Business logic unchanged:** Switching language never changes API payloads, permissions, masking, or payment settlement rules.
