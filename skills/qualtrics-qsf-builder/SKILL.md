---
name: qualtrics-qsf-builder
description: "Build, validate, and debug Qualtrics .qsf surveys with screeners, branching, concept batching, randomization, MaxDiff, Loop & Merge, or UX scales. Use when creating or fixing a Qualtrics survey."
license: Apache-2.0
---

# Qualtrics QSF Builder

> **Runtime path note:** Resolve all `scripts/` and `references/` paths relative to this `SKILL.md`'s folder (whether installed in Claude.ai, `~/.claude/skills/qualtrics-qsf-builder/`, or `~/.gemini/config/skills/qualtrics-qsf-builder/`), not the user's working directory. All Python scripts use Python 3.9+ standard library only (zero pip dependencies; `.yaml` input is optional if PyYAML is installed).

Turn a UX or quantitative research study design into a verified, import-ready Qualtrics `.qsf` file—plus a Mermaid flow diagram and variable codebook—or audit and debug an existing `.qsf`.

**Core rule: Never hand-write raw Qualtrics `.qsf` JSON.** Always author a symbolic Study Spec (`.json` or `.yaml`) and compile it with `scripts/qsf_compiler.py`. Raw `.qsf` contains silent import and runtime traps—four mixed boolean encodings in `SO`, a mandatory `"Conjuction"` typo, keyed-object `BL.Payload`, `InPageDisplayLogic` vs. `DisplayLogic`, and monotonic high-water counters—that routinely pass casual visual inspection yet fail import or break silently in Qualtrics Preview.

## Workflow: Build a New Survey

1. **Confirm study design, account tier, and layout.** Ask only for details missing from the user's brief:
   - Target tier: default to `tier: "free"` (portable across Free, Trial, and Enterprise accounts). Use `tier: "enterprise"` only when the researcher confirms a paid license that permits `QuestionJS`, End-of-Survey `Redirect` URLs (e.g., Prolific/CloudResearch), or Quotas.
   - Layout: default to `layout: "classic"` (`*base`, Classic/Flat). Use `layout: "simple"` (`*simple`) only if requested; Simple Layout disables several advanced research question types.
   - Core design: screener criteria, stimuli/concepts and batching strategy, question types, validation, piping, and any standardized scales (`SUS`, `UMUX_LITE`, `CSAT`, `NPS`, `HEART`).

2. **Author the symbolic Study Spec (`.json` preferred for zero-dependency portability).**
   - Use readable slugs (`q_role`, `choice: "none"`, `block: "screener"`) and high-level macros (`concept_batcher`, `maxdiff`, `ab_factorial`, `ux_scale`) instead of raw `QID`/`BL_`/`FL_` IDs.
   - Consult `references/spec-format.md` for exact schema keys and `references/study-patterns.md` for methodological designs. Start from `references/examples/` when a template fits closely.

3. **Compile and pass the hard-gate static linter:**
   ```bash
   python3 scripts/qsf_compiler.py study_spec.json -o study.qsf \
     --tier free --layout classic \
     --codebook study_codebook.md --flow study_flow.mmd
   ```
   The compiler automatically runs `scripts/qsf_linter.py` and exits non-zero (without writing `.qsf`) if any `FATAL` rule fails. Fix all fatal issues and review every methodological `WARNING` before proceeding.

4. **Dry-run simulate paths and balance:**
   ```bash
   python3 scripts/qsf_simulator.py study.qsf --runs 200 --seed 42
   ```
   Verify zero unreachable blocks or questions, accurate screen-out routing, balanced randomizer/batch/version counts, valid Loop & Merge bounds, and zero unresolved piped-text warnings.

5. **Run an independent methodological and logic review (fresh-context subagent when available):**
   - Spawn a fresh subagent (in Claude Code, Antigravity, or any multi-agent surface; otherwise perform an explicit adversarial self-review pass) given ONLY the original user brief, `study_codebook.md`, `study_flow.mmd`, and simulator output.
   - Have it audit for research flaws that pass technical linting: leading or double-barreled question wording, unbalanced scales, screener loopholes (blank or edge selections bypassing exclusion), missing `SelectedChoicesCount >= 2` guards before ranking carry-forwards, missing `EmbeddedData` tags needed for analysis (`assigned_batch`, `concept_order`, `screenout_reason`), and mobile matrix fatigue.
   - Fix any blocking finding, re-compile, re-lint, and re-simulate before delivery.

6. **Deliver outputs with clear Qualtrics upload steps.** Hand back:
   - The compiled `.qsf` file, the Mermaid flow diagram (`study_flow.mmd`), the codebook (`study_codebook.md`), and a 3-bullet summary of what the review pass caught or confirmed.
   - Upload instructions: in Qualtrics, open **Create new project > Survey > Get started > Import a QSF file**, select the `.qsf`, and click **Create project** (or **Tools > Import/Export > Import Survey** inside an open survey).
   - Remind the researcher to click **Preview** to smoke-test logic on desktop and mobile, and to enable **"Export viewing order data for randomized surveys"** when exporting CSV data so `_DO` columns are included.

## Workflow: Inspect, Lint, or Debug an Existing `.qsf`

When a user brings an existing `.qsf` that fails to import or behaves unexpectedly:

```bash
python3 scripts/qsf_inspect.py existing.qsf --mermaid --codebook --lint --tier free
python3 scripts/qsf_linter.py existing.qsf --tier free --strict
```

- Use `qsf_inspect.py` to map blocks, flow logic, and variable tags (supports both keyed-object and legacy array `BL.Payload`).
- Consult `references/qsf-quirks-and-tiers.md` to translate linter codes (`A`–`F`) and opaque Qualtrics import errors (including inspecting `POST /survey-projects/v1/projects/import` in browser DevTools).

## Researcher Judgment (Why These Defaults Exist)

Apply these methodological standards proactively and explain trade-offs briefly when the user's draft conflicts with them:

- **Prefer `BlockRandomizer` + reused blocks over `Loop & Merge` for concept batching.** Qualtrics exports viewing-order columns (`FL_<id>_DO`) and supports `EvenPresentation` for `BlockRandomizer`, avoids $L \times Q$ sparse CSV column explosion, and allows Survey Flow branches or `EmbeddedData` between stimuli. Reserve `Loop & Merge` for simple follow-ups driven dynamically by a respondent's prior multi-select choices when order export isn't needed.
- **Enforce screener hygiene.** Every screener question must use `required: "force"` (unforced screeners let respondents skip past exclusion logic). Inside every screen-out `Branch`, set an explicit `EmbeddedData` tag (`screenout_reason`) before `EndSurvey`, and set `count_quotas: false` so disqualified respondents do not consume target quotas or disappear without an audit trail.
- **Anchor "Other" and "None" choices and mark "None" exclusive.** When randomizing choices, pin "Other (please specify)" and "None of the above" to the bottom (`anchor_last`), set `exclusive: true` (`ExclusiveAnswer: true`) on "None", and set `text_entry_required: true` on "Other" if a write-in is required. Otherwise respondents can select both "None" and a real option, corrupting multi-select counts.
- **Use Williams Latin Squares or BIBD instead of bare `EvenPresentation`.** Qualtrics's `EvenPresentation` only equalizes *marginal* block counts; it does not balance stimulus pair co-occurrence ($\lambda$) or immediate carryover order. The `concept_batcher` (`williams_latin_square`, `bibd`) and `maxdiff` macros precompute mathematically balanced versions and compile them into versioned `Group`s inside a single `BlockRandomizer`.
- **Keep Classic/Flat (`*base`) for advanced research.** Simple Layout (`*simple`) hides `Matrix/Profile`, non-drag-and-drop `Rank Order`, `HeatMap`/`HotSpot`, and `MC` text-entry width settings.
- **Guard Free/Trial accounts from silent permission traps.** On free/trial accounts, `QuestionJS` causes an immediate `HTTP 403` import failure, and `EndSurvey` with `SurveyTermination: "Redirect"` imports cleanly at first but causes later Qualtrics UI edits to throw `HTTP 500`. Keep `tier: "free"` unless an Enterprise license is confirmed.
- **Use `in_page_if` for same-page follow-ups, never across a page break.** Qualtrics silently ignores `"inPage": true` if placed under `DisplayLogic`; the compiler emits top-level `InPageDisplayLogic` for `in_page_if` and warns if a `page_break` sits between trigger and target.

## Reference Routing

Load only the file needed for the current task:

| Reference | When to read |
|---|---|
| `references/spec-format.md` | Authoring a Study Spec: full JSON/YAML schema, question types, Logic AST, pipes, flow nodes, and all 4 macros |
| `references/study-patterns.md` | Choosing or configuring research methods: screeners, concept batching (Monadic/Williams/BIBD), MaxDiff, A/B factorials, Card Sort (`PGR`), Carry Forward, UX scales, and `i18n` |
| `references/qsf-quirks-and-tiers.md` | Troubleshooting import failures, reading linter codes (`A`–`F`), checking Free vs. Enterprise or Classic vs. Simple limits |
| `references/examples/concept-batching-study.json` | Complete working example: screener + `InPageDisplayLogic` + Williams Latin Square concept batching + Likert & Bipolar matrices + Carry Forward (`SelectedChoicesTextEntry` + static option) + Question-driven Loop & Merge |
| `references/examples/maxdiff-ux-study.json` | Complete working example: screener (`ValidNumber` + `SkipLogic`) + 8-item BIBD MaxDiff + SUS with `SCO` scoring + PGR card sort + NPS + `EN`/`ES` multi-language translations |
