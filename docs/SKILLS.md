# Agent skills used in this project

RecoverIQ uses three third-party agent skill repositories as local reference guides during development. They are **not** bundled into this repo and are **not** auto-loaded by the coding agent — they are checked for patterns and workflow discipline.

## Skills

- **[mattpocock/skills](https://github.com/mattpocock/skills)** (`reference/skills/mattpocock-skills`)
  - *What it is:* Small, composable engineering and productivity skill files (such as `to-spec`, `domain-modeling`, `codebase-design`, `tdd`, `diagnosing-bugs`, `code-review`, and `grill-with-docs`) designed to reduce misalignment and improve code design and test feedback loops.
  - *How we used it:* Followed its planning, domain-modeling, small-step engineering, TDD/testing, and code-review workflow across backend Modules 1–4.

- **[garrytan/gstack](https://github.com/garrytan/gstack)** (`reference/skills/gstack`)
  - *What it is:* A workflow and review suite (`MIT` licensed) with role-based checklists and commands such as `/office-hours`, `/autoplan`, `/plan-eng-review`, `/review`, `/qa`, `/careful`, and `/gstack-ship` to catch bugs, guard against destructive commands, and verify diffs before shipping.
  - *How we used it:* Applied its review checklist and QA verification mindset after each module, plus safe-command discipline (`git status` checks, no destructive git/DB commands).

- **[Nutlope/hallmark](https://github.com/Nutlope/hallmark)** (`reference/skills/hallmark`)
  - *What it is:* A `MIT`-licensed frontend design skill (50 material themes, custom-design direction, Floor/Reflex/Finish quality gates, and `sloplint.mjs` checks) built to avoid generic AI-generated layouts.
  - *How we used it:* Not yet applied to code in backend-only Modules 0–4; reserved as our UI design reference starting from Module 5 onward (clear hierarchy, consistent spacing, contrast/focus/phone-layout floor checks, no invented stats).

*(Note: `RULES.md` also mentions `elephant-goldfish-model` for a design-note-first workflow; it is not stored in `reference/skills/`, though we still write a short design note before coding each module.)*

## How to set them up locally

1. Create the folder `reference/skills/` at the project root.
2. For each repository above, either download the GitHub ZIP and extract it, or clone a shallow copy:
   ```bash
   git clone --depth 1 https://github.com/mattpocock/skills.git reference/skills/mattpocock-skills
   git clone --depth 1 https://github.com/garrytan/gstack.git reference/skills/gstack
   git clone --depth 1 https://github.com/Nutlope/hallmark.git reference/skills/hallmark
   ```
3. If you downloaded ZIP files, extract them and rename the folders inside `reference/skills/` to `mattpocock-skills`, `gstack`, and `hallmark` (for example, the local archive may contain an inner `gstack-main/` or `hallmark-main/` folder).

`reference/` is listed in `.gitignore` and is **not committed** to this repository because these are third-party repositories with their own licenses and release histories.

## How the agent uses them

`RULES.md` instructs the agent to read `RULES.md`, `PROJECT_CONTEXT.md`, and the skills under `reference/skills/` before each module. In practice, these repositories are **read as plain markdown references and are not auto-loaded** (they are not installed as active plugins or slash commands inside this project). We take structure, checklists, and design principles from them and credit them in [CREDITS.md](../CREDITS.md).
