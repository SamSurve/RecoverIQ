# RULES.md (read this FIRST, every session, before doing anything)

## Who you are building for
RecoverIQ: Fintech debt-collections platform for banks and NBFCs (QUASAR 5.0 hackathon).
Motto: One case. One trail. Full visibility.

## Workflow rules (every task)
1. Read RULES.md, then PROJECT_CONTEXT.md, then the skills in /reference/skills.
2. Do ONLY the module I ask for. Do not build ahead.
3. Write a short design note (5-8 lines) before coding: files to touch, endpoints, DB fields.
4. After coding: run the app/tests, then do a QA checklist and fix issues.
5. The demo must work end to end after every module. Never leave it broken.
6. Update PROJECT_CONTEXT.md at the end of every module (status, decisions, known issues).
7. Show me a short summary: what was built, how to run it, what to test.

## Safety rules
- Never run destructive commands (rm -rf, DROP TABLE, force push, deleting data) without asking me first.
- Never overwrite existing files silently. If a file exists, edit it carefully.
- Never put real secrets or API keys in code. Use .env and keep .env.example updated.
- Do not touch /reference. It is read-only.
- Do not install new packages without telling me why.

## Skills to follow (files are in /reference/skills)
- reference/skills/mattpocock-skills: planning and clean engineering workflow
- reference/skills/gstack/gstack-main: review and QA after every module
- reference/skills/hallmark/hallmark-main: UI must look designed, not generic AI (clear hierarchy, consistent spacing, no default purple gradients, no random card grids)
Take patterns and structure. Do not copy code blindly. Credit them in CREDITS.md.

## Tech stack (do not change without asking)
- Backend: Python FastAPI, SQLAlchemy, SQLite for demo (PostgreSQL-ready)
- Frontend: mobile-first website (PWA), responsive. Phone layout for Agent, laptop layout for Manager and Executive
- Auth: JWT, 4 roles, auto-logout on idle, lock after 5 failed logins
- Payments, SMS, WhatsApp: MOCK services only (clearly labelled as mock)

## Non-negotiable product rules (from the problem statement)
- Exactly ONE case per account. Duplicates must be blocked.
- Every case gets a risk score 0-100 WITH reasons.
- High risk goes to a field agent, low risk goes to digital nudges.
- A case is marked PAID or CLOSED only after the payment gateway confirms. Use idempotency keys so there is no double posting.
- No customer contact outside allowed hours (quiet hours 8 PM to 8 AM) and respect frequency caps.
- Every action is written to the audit log (who, what, when). Audit log is hash-chained.
- Customer data is masked by role (phone 98XXXXX210, account XXXX-1234). Agents see only their own cases.
- Borrower has NO login. They only open a secure one-time payment link.
- Leaderboard uses real data only. No fabricated rankings or statistics.
- All demo numbers are labelled "illustrative". No invented real-world statistics.

## Code quality
- Small files, clear names, comments only where the logic is not obvious.
- Validate all inputs. Return clear error messages.
- Each module gets at least basic tests in /backend/tests.

## Done means
Runs without errors, matches the module goal, QA checklist passed, PROJECT_CONTEXT.md updated.
## Git commit rules
- Commit after every small logical step (one model, one endpoint, one screen, one test file). Aim for 10-25 commits per module.
- Use clear messages: feat(scope): ..., fix(scope): ..., test(scope): ..., docs: ..., refactor: ..., style: ...
- Never commit .env, secrets, reference/, *.db, node_modules or __pycache__. Run git status before every commit.
- Never use git push --force, git reset --hard, or delete branches without asking me.
- Never create empty or fake commits just to increase the count.
- Run the tests before committing code. Do not commit broken code.
- Push to origin main at the end of each module.
- Each commit must change one logical thing and its message must say what and why in plain words. No "update", "fix stuff", "wip" or "misc" messages.
- Do not split one tiny change into many commits just to increase the count, and do not combine unrelated changes in one commit.
