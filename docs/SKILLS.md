# Agent skills used in this project

RecoverIQ uses three third-party agent skill repositories as local reference guides during development. They are **not** bundled into this repo and are **not** auto-loaded as plugins — they are read for engineering patterns, QA discipline, and UI quality gates.

## Skills

- **[mattpocock/skills](https://github.com/mattpocock/skills)** (`reference/skills/mattpocock-skills`)
  - *What it is:* Small, composable engineering and productivity skill files (such as `to-spec`, `domain-modeling`, `codebase-design`, `tdd`, `diagnosing-bugs`, `code-review`, and `grill-with-docs`) built to reduce misalignment and tighten test feedback loops.
  - *How we used it:* Guided short design notes, domain modeling, small-step commits, TDD/testing, and code reviews across Modules 1–12, Module P, and Module 11.

- **[garrytan/gstack](https://github.com/garrytan/gstack)** (`reference/skills/gstack`, MIT)
  - *What it is:* A workflow and QA suite with checklists and review habits (`/review`, `/qa`, `/careful`, `/gstack-ship`) to catch bugs, guard against destructive commands, and verify diffs before shipping.
  - *How we used it:* Applied its module QA verification checklists, safe-command rules (`git status` checks, throwaway test DBs, refusing destructive actions), and honest reporting across every module.

- **[Nutlope/hallmark](https://github.com/Nutlope/hallmark)** (`reference/skills/hallmark`, MIT)
  - *What it is:* A frontend design skill featuring Daylight/Cobalt OKLCH material tokens, Floor/Reflex/Finish quality gates, and the `sloplint.mjs` static audit tool to prevent generic AI-generated layouts.
  - *How we used it:* Applied its Daylight Cobalt adaptation (`app screen` scope, plain CSS OKLCH tokens, focus-visible states, no eyebrow caps, no purple gradients, no invented metrics) across Modules 5–12 and ran `sloplint.mjs` after UI changes (and in the Module 11 final quality pass).

*(Note: `RULES.md` also mentions `elephant-goldfish-model` for a design-note-first workflow; it is not stored locally in `reference/skills/`, though we still write a short design note before coding each module.)*

## How to set them up locally

1. Create `reference/skills/` at the project root.
2. Clone shallow copies (or extract ZIP archives):
   ```bash
   git clone --depth 1 https://github.com/mattpocock/skills.git reference/skills/mattpocock-skills
   git clone --depth 1 https://github.com/garrytan/gstack.git reference/skills/gstack
   git clone --depth 1 https://github.com/Nutlope/hallmark.git reference/skills/hallmark
   ```
3. If extracted from ZIP files, keep folder names `mattpocock-skills`, `gstack`, and `hallmark` under `reference/skills/` (archives may contain inner `gstack-main/` or `hallmark-main/` folders).

`reference/` is listed in `.gitignore` and is **never committed** to this repository. See [CREDITS.md](../CREDITS.md) for all third-party attributions.
