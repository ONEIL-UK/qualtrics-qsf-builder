---
name: qualtrics-qsf-builder
description: "Build, validate, and debug Qualtrics .qsf surveys with screeners, branching, concept batching, randomization, MaxDiff, Loop & Merge, or UX scales. Use when creating or fixing a Qualtrics survey."
license: Apache-2.0
---

# Qualtrics QSF Builder (Directory Edition)

Build import-ready, live-calibrated Qualtrics `.qsf` surveys for UX and quantitative research without wrestling Qualtrics's Survey Builder UI. Every schema rule and guard below was verified against live Qualtrics 2026 imports, Preview walkthroughs, round-trip re-exports, and Data & Analysis CSV exports (`_DO` viewing-order columns).

> **Zero-script edition:** This Directory plugin contains pure instructions, live-verified JSON schemas, and worked study blueprints (no executable binaries). When Claude's code execution sandbox is available, write a short inline script to assemble and self-validate the `.qsf` JSON deterministically from your structured spec—never hand-type 500 lines of raw `.qsf` JSON by hand. For an offline CLI compiler, linter, and Monte Carlo simulator, users can also visit `https://github.com/mrmoo-jpg/qualtrics-qsf-builder`.

---

## Workflow

### 1. Clarify Design & Account Tier
Before authoring, confirm or state defaults for:
- **Account tier:** Default to **portable / free-trial-safe mode** (Classic/Flat `*base` layout, screen-outs via `DefaultMessage` + `Screenout: "Yes"`, no `QuestionJS`, no `EOSRedirectURL` redirects, no `QO`/`QG`/`QGO` quotas). Only enable `QuestionJS`, panel `Redirect` URLs, or Quotas when the user explicitly confirms an Enterprise/paid Qualtrics brand.
- **Layout:** Default to **Classic / Flat** (`SkinType: "templated"`, `templateId: "*base"`), which supports all research question types (`PGR`, `Matrix/Profile`, `Matrix/MaxDiff`, `Matrix/Bipolar`, `SBS`). Only use Simple Layout (`SkinType: "component"`, `templateId: "*simple"`) if explicitly requested, and warn about hidden question types.
- **Research design:** Screener criteria, stimulus/concept list & batching design (monadic, K-of-N, grouped batches, Williams Balanced Latin Square, or BIBD), MaxDiff parameters, scales (`SUS`, `UMUX-Lite`, `CSAT`, `NPS`, `HEART`), and any languages beyond `EN`.

### 2. Design with Researcher Judgment (Why These Defaults Matter)
- **Use `BlockRandomizer` + reused blocks over `Loop & Merge` for concept batching:** Qualtrics's *"Export viewing order data for randomized surveys"* exports `FL_<id>_DO` for `BlockRandomizer`, but **never** exports randomized Loop & Merge order—and Loop & Merge has no native `EvenPresentation` and causes $L \times Q$ sparse column explosion. Use Loop & Merge mainly for large static pools or question-driven follow-ups (`Looping: "Question"`).
- **Use Williams Latin Squares or BIBD when carryover or pair balance matters:** `EvenPresentation: true` only balances *marginal* block counts, not sequential carryover or pairwise co-occurrence. Pre-compute balanced rows/versions and place each row as a `Group` (with `EmbeddedData` tagging batch + order + reused `BL_` block IDs under unique `FlowID`s) inside a `BlockRandomizer(SubSet: 1, EvenPresentation: true)`.
- **Force screener & routing questions and always tag `screenout_reason`:** Unforced screeners let blank respondents slip past branch logic; setting an explicit `EmbeddedData` field (`screenout_reason`) inside every screen-out branch makes analysis clean regardless of disposition flags.
- **Anchor `"Other"` and `"None of the above"` with `Randomization.Type: "Advanced"`:** Shuffle substantive items via `{~Randomized~}` slots while locking `"Other"` (`"TextEntry": "true"`, `"TextEntryForceResponse": true`) and `"None of the above"` (`"ExclusiveAnswer": true`) at the bottom.
- **Prefer native validations over `CustomValidation`:** Native `ValidNumber`, `ValidEmail`, `MinChar`, `ChoiceRange`, and `ChoicesTotal` render clean localized error text automatically. If `CustomValidation` is required, use `"subMessageID": "VE_FORCE_RESPONSE"` with `libraryID: null, messageID: null`—never `"VE_CUSTOM_VALIDATION_0"`, which renders raw `#ValidationErrorCodes, VE_CUSTOM_VALIDATION_0#` to respondents.

### 3. Generate & Self-Audit Before Delivery
Read `references/qsf-schema-reference.md` for exact verified JSON payloads and `references/qsf-quirks-and-tiers.md` for all hard-gate rules. Before handing over the `.qsf` file, run **every check** below:
1. **Envelope & Counters:** Exact 17-key `SurveyEntry` (`SurveyBrandID: "qualtrics"`), canonical `SurveyElements` order (`BL`, `FL`, `PROJ`, `QC`, `RS`, optional `SC`, `SCO`, `SO`, all `SQ`s, **`STAT` LAST**), uniform `SurveyID`, `BL.Payload` as keyed object `{"0": ..., "1": ...}`, 1 `Default` block + 1 empty `Trash` block (never in `FL`), `QC.SecondaryAttribute == str(max_qid)`, `FL.Payload.Properties.Count == max(FL_n)`, `NextChoiceId > max(choice keys)`, `NextAnswerId > max(answer keys)`.
2. **Qualtrics Spelling & Type Quirks:**
   - `"Conjuction"` (missing `n`) on conditions `"1"+`; multi-set joins use `"Type": "ElseIf"` (`Or`) / `"AndIf"` (`And`).
   - Same-page logic uses top-level **`"InPageDisplayLogic"`** (`"inPage": true`), NEVER `"DisplayLogic"` with `"inPage": true` (which silently paginates at runtime!).
   - Never put `"inPage"` inside `BranchLogic`.
   - `"LogicType": "EmbeddedField"` (NOT `"EmbeddedData"`) with bare field name in `LeftOperand`.
   - `EmbeddedData.VariableType` uses official enum: `"String"`, `"Nominal"` (NOT `"TextSet"`), `"MultiValueNominal"`, `"Ordinal"`, `"Scale"` (NOT `"Number"`), `"Date"`, `"FilterOnly"`.
   - `SkipLogic` lives in `BL.Payload[k].BlockElements[j].SkipLogic` (NOT `SQ.Payload`) and **must include `"QuestionID"` inside every rule** (omitting it triggers `ESDEF10`).
   - Carry Forward & Question Loop & Merge entered-text locator is **`SelectedChoicesTextEntry`** (NOT `SelectedChoicesEnteredText`).
   - `TE` questions must **omit `SubSelector`** and keep `QuestionDescription` ≤ 80 chars.
   - Untranslated questions must use `"Language": []` (empty list, NEVER `{}`).
   - `SO` preserves all 4 boolean encodings (`"true"`/`"false"`, `"Yes"`/`"No"`, JSON `true`/`false`, `NewScoring: 1`).
   - Screen-out `EndSurvey` nodes pair with a top-level `Element: "SC"` (`{"FL_<id>": 0, "ID": "Screen-Out"}`).
   - `RandomizeQuestions` uses `"false"`, `"RandomWithXPerPage"`, `"RandomWithOnlyX"`, or `"Advanced"` (NEVER `"RandomAll"` or `"None"`), with `EvenPresentation` as a **sibling** of `Advanced`.

### 4. Run an Independent Methodological & Logic Review
Before handing over the final `.qsf`, run a separate review pass (spawn a fresh-context review subagent where supported, or run an explicit adversarial self-audit in single-agent chat) checking the codebook, Mermaid flow, and `.qsf` against the original study brief for:
- Leading or double-barreled wording, unbalanced scale anchors, or mobile matrix fatigue.
- Screener loopholes (unforced routing items, missing `screenout_reason` tags, or unreachable branches).
- Missing `SelectedChoicesCount >= 2` guards before carry-forward Rank Order questions, unanchored `"Other"`/`"None of the above"` choices, or missing `EmbeddedData` batch/order columns needed for analysis.
- Fix any blocker and re-verify the self-audit checklist before delivery.

### 5. Deliver Complete Package
Always deliver:
1. The validated `.qsf` file (UTF-8, no BOM).
2. A **Mermaid `flowchart TD` diagram** of the Survey Flow (blocks, screen-outs, randomizers, batches).
3. A **Markdown Codebook** (Embedded Data, Scoring Categories, every `QID` / `DataExportTag`, recodes, validation, and logic summary) plus a brief summary of what the review pass caught or confirmed.
4. **Qualtrics Upload Steps:** *Create new project > Survey > Get started > Import a QSF file > Create project*, plus a reminder to check *"Export viewing order data for randomized surveys"* when exporting CSVs.

### 6. Debugging an Existing `.qsf`
When a user uploads a broken `.qsf` or gets *"Something went wrong and the project wasn't created"*:
1. Audit it against every rule in `references/qsf-quirks-and-tiers.md` (handling both dict and list `BL.Payload`).
2. Remind them that Chrome DevTools → **Network** → `POST /survey-projects/v1/projects/import` reveals the exact `ESDEF10` JSON path or `HTTP 403`/`500` permission message hidden behind the generic banner.

---

## Reference Routing

Read only what the current task needs:
- **`references/qsf-schema-reference.md`** — Exact live-verified JSON templates for `SurveyEntry`, `BL`, `FL`, `SO`, `SCO`, `SC`, all 25+ question types (`SQ`), logic trees, Skip Logic, Carry Forward, Loop & Merge, `$e{ }` math, and Piped Text.
- **`references/study-patterns.md`** — UX & quant methodology recipes (Screeners, Concept Batching, Williams Latin Square & BIBD construction, MaxDiff, A/B Factorials, Card Sort `PGR`, SUS/UMUX-Lite/CSAT/NPS/HEART, i18n).
- **`references/qsf-quirks-and-tiers.md`** — Complete catalog of all 14 live-verified Qualtrics traps, self-audit checklist codes (`A1`–`F7`), Free/Trial vs Enterprise matrix, and Classic vs Simple Layout matrix.
- **`references/examples/concept-batching-study.json`** — Worked example: Screener + `InPageDisplayLogic` + Williams Latin Square concept batching + Likert & Bipolar matrices + Carry Forward (`SelectedChoicesTextEntry` + static option) + Question-driven Loop & Merge.
- **`references/examples/maxdiff-ux-study.json`** — Worked example: Screener (`ValidNumber` + `SkipLogic`) + 8-item BIBD MaxDiff + SUS with `SCO` scoring + PGR card sort + NPS + `EN`/`ES` multi-language translations.
