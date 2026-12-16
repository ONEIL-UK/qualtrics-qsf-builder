# Build Manifest — qualtrics-qsf-builder

**Built:** 2026-12-16, with inq-skill-builder
**Package:** qualtrics-qsf-builder-v2.zip

## What it does
Compiles, lints, simulates, and debugs Qualtrics `.qsf` surveys—supporting screeners, branching, in-page and cross-page display logic, skip logic, carry-forward, concept batching (K-of-N, grouped batches, Williams Latin Square, BIBD), MaxDiff, A/B factorials, Loop & Merge, scoring, and multi-language translations—open-sourced for UX researchers on any platform with zero external Python dependencies.

## Built from
- Multi-source deep research synthesis cross-checked against 25+ real Qualtrics `.qsf` exports (2016–2026) and Qualtrics's official Survey Definitions OpenAPI schemas (`developer-docs.qualtrics.com`).
- Live two-pass calibration and round-trip re-export on a 2026 Qualtrics account across 5 native and imported surveys plus Data & Analysis CSV exports.
- User playback confirmation targeting open-source distribution to UX researchers, portable/free-trial-safe defaults (`tier=free`, `layout=classic`), and zero-dependency stdlib execution.

## Good-output criteria
- Imports cleanly into Qualtrics on the first try (`HTTP 201`) with zero UI/Preview errors and zero silent schema drops.
- Applies rigorous UX research defaults automatically: clean `DataExportTag`s, `RecodeValues`, `ChoiceDataExportTags`, anchored "Other" (`TextEntryForceResponse`) and "None of the above" (`ExclusiveAnswer: true`), forced screener/routing questions, explicit `EmbeddedData` tags for batch/arm/screenout analysis, and viewing-order (`_DO`) CSV readiness.
- Outputs a companion Markdown codebook and Mermaid flow diagram alongside the compiled `.qsf` so researchers can review routing and variables before uploading.
- Ships zero real company, personal, or tenant-specific data—pure invented examples suitable for open-source sharing.

## Known failure modes it guards against
- `ESDEF10` import rejections: missing `SkipLogic[i].QuestionID`, `TE` questions carrying `SubSelector`, `QuestionDescription > 80` chars, `"inPage"` inside `BranchLogic`, out-of-sync `FL.Properties.Count` / `QC.SecondaryAttribute` / `NextChoiceId` / `NextAnswerId`.
- Silent runtime bugs: using `"DisplayLogic"` with `"inPage": true` instead of top-level `"InPageDisplayLogic"`, spelling `"Conjunction"` instead of `"Conjuction"`, using `SelectedChoicesEnteredText` instead of `SelectedChoicesTextEntry`, `CustomValidation` `VE_CUSTOM_VALIDATION_0` raw error strings (uses `VE_FORCE_RESPONSE` / native `ContentType` instead), `"Language": {}` ghost-text bug, `"EmbeddedData"` instead of `"EmbeddedField"`, `"TextSet"`/`"Number"` instead of `"Nominal"`/`"Scale"`, and `"RandomAll"` instead of `"RandomWithXPerPage"`.
- Account-tier and layout traps: `QuestionJS` (`HTTP 403` on free/trial), `EndSurvey` `Redirect` (`HTTP 500` on later UI edits on free/trial), `SO.CustomStyles` stripped on `.qsf` import, and Simple Layout (`*simple`) hiding legacy/advanced question formats.

## Trigger phrases
"build a Qualtrics QSF", "create a Qualtrics survey with batching and randomization", "convert this research plan into a .qsf", "build a MaxDiff or Williams Latin Square study for Qualtrics", "lint / debug / fix my Qualtrics .qsf upload error"

## Tested
**QA tier:** Light (+ automated test suite & live Qualtrics import/Preview verification)
We tested this with: (1) an expanded automated stdlib `unittest` suite covering both open-source worked examples (`concept-batching-study.json` and `maxdiff-ux-study.json`), Williams Latin Square & MaxDiff math balance, all research macros (`concept_batcher`, `maxdiff`, `ab_factorial`, `ux_scale` including 5-dimension `HEART`), all supported question types, golden-fixture compatibility, security/boundary hardening, and exact-code adversarial linter mutation tests; (2) a fresh, isolated subagent following only `SKILL.md` and `references/` on a brand-new B2B SaaS onboarding study prompt (PulseBoard: screener, anchored pain points, conditional Carry Forward ranking, 3-concept Williams Latin Square with intra-concept `InPageDisplayLogic`, UMUX-Lite, NPS — compiled, passed `--strict` lint with 0 FATAL/0 WARNING, and passed 200-run simulation on the first try); and (3) a live end-to-end Qualtrics 2026 import (`HTTP 201`) and full Preview walkthrough of the compiler-generated Northstar Notes concept study (all 6 Williams groups, `InPageDisplayLogic`, Carry Forward `SelectedChoicesTextEntry`, Bipolar + Likert matrices, and 2-of-3 Question-driven Loop & Merge verified live). We didn't test: live upload on an Enterprise-tier Qualtrics brand (for `QuestionJS`, panel `Redirect` URLs, and `QO`/`QG`/`QGO` quota imports), manual upload of the `.zip` into Claude.ai web UI, or a formal multi-prompt trigger-precision evaluation. That's strong confidence for immediate personal and early open-source use—before a wide public release to other UX researchers, running a formal trigger-precision eval and one Enterprise-brand round-trip test would lock down trigger precision and Enterprise-only flags.

## Tactics referenced at build time
| Tactic | Last verified (at build time) |
|---|---|
| Frontmatter & portable metadata (`inq-skill-builder`) | August 2026 |
| Triggering & description craft (`inq-skill-builder`) | August 2026 |
| Cross-environment portability (`inq-skill-builder`) | August 2026 |
| Packaging & installation (`inq-skill-builder`) | August 2026 |

## Open assumptions
None — every slot was confirmed (including open-source UX researcher audience, `qualtrics-qsf-builder` name, and portable free-trial-safe default tier).
