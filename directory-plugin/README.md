# Qualtrics QSF Builder

Build, validate, and debug import-ready Qualtrics `.qsf` surveys for UX and quantitative research without wrestling Qualtrics's Survey Builder UI.

## What It Supports
- **Screeners & Branching:** Force-response screeners, explicit `screenout_reason` Embedded Data tagging, native `Screenout: "Yes"` + `SC` elements, and optional paid/enterprise panel redirects.
- **Concept Testing & Batching:** Monadic, Sequential Monadic (K-of-N), pre-grouped batches, **Williams Balanced Latin Squares** (position + carryover balance), and **BIBD** subsets using `BlockRandomizer` (`EvenPresentation: true`) with reused blocks for clean CSV viewing-order (`_DO`) exports.
- **MaxDiff Without the XM Add-On:** Versioned balanced `Matrix/MaxDiff` tasks enforcing row and column mutual exclusion.
- **Logic, Carry Forward & Loop & Merge:** Cross-page `DisplayLogic`, same-page `InPageDisplayLogic`, multi-set `AndIf`/`ElseIf`, `SkipLogic`, `SelectedChoicesTextEntry` Carry Forward (including mixed static + dynamic options), and Static / Question-driven Loop & Merge subsets.
- **Standardized UX Scales & Multi-Language (`i18n`):** `SUS` (with reverse-coding and native `SCO` scoring), `UMUX-Lite`, `CSAT`, `NPS`, 5-dimension `HEART`, and multi-language translations (`EN`, `ES`, etc.).
- **Live-Calibrated Guardrails:** Guards against every common Qualtrics `.qsf` import (`ESDEF10`) and silent runtime trap (`InPageDisplayLogic` vs `DisplayLogic`, `"Conjuction"`, `SelectedChoicesTextEntry`, `SkipLogic.QuestionID`, `VE_FORCE_RESPONSE`, `"Language": []`, `TE` without `SubSelector`, and free-trial vs enterprise limits).

## Example Prompts
- *"Build a Qualtrics `.qsf` concept test for 3 onboarding prototypes using a Williams Balanced Latin Square, with a forced screener, page timing, and an in-page follow-up if clarity is 2 or lower."*
- *"Create an 8-feature MaxDiff study with 4 balanced versions, a SUS benchmark with Qualtrics scoring, and Spanish translations."*
- *"Audit this `.qsf` file that failed to upload to Qualtrics with 'Something went wrong and the project wasn't created' and fix every schema issue."*

## Standalone Python CLI (Optional)
An offline, zero-dependency Python compiler, hard-gate linter, and Monte Carlo simulator are also open-sourced at [github.com/mrmoo-jpg/qualtrics-qsf-builder](https://github.com/mrmoo-jpg/qualtrics-qsf-builder).

## License
Apache License 2.0
