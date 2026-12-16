# Qualtrics `.qsf` Quirks, Linter Codes & Tier Matrix (`qsf-quirks-and-tiers.md`)

Technical reference distilled from live Qualtrics `.qsf` import, Preview, re-export, and CSV data-export calibration. Use this when diagnosing an existing `.qsf`, interpreting linter output, or checking account/layout limits.

---

## 1. The 14 Live-Verified Qualtrics `.qsf` Traps

Every item below was observed failing or misbehaving in live Qualtrics imports or Preview and must be checked before delivering any `.qsf`.

| # | Trap | What Breaks in Qualtrics | How Compiler / Linter Prevents It |
|---|---|---|---|
| **1** | **Array `BL.Payload`** | Legacy tools sometimes emit `BL.Payload` as a JSON array `[...]`, which modern Qualtrics UI/API import rejects with `Error parsing file`. | Always emit a keyed object `{"0": {...}, "1": {...}}` for fresh `.qsf` files, while accepting both dict and list when reading existing exports. |
| **2** | **`SO` mixes 4 boolean encodings** | Normalizing `SO` values to JSON booleans silently breaks Survey Options: `BackButton`/`SaveAndContinue`/`RecaptchaV3` need `"true"`/`"false"`; `AnonymizeResponse`/`NoIndex` need `"Yes"`/`"No"`; `ProtectSelectionIds`/`PreferJFE` need JSON `true`/`false`; `NewScoring` needs integer `1`. | Compiler emits exact per-key encodings; linter verifies every `SO` boolean field against its expected type. |
| **3** | **Empty PHP maps as `{}` instead of `[]`** | `"Language": {}` triggers Qualtrics's ghost-text bug; `"GradingData": {}`, `"Labels": {}`, or carry-forward `"Choices": {}` break rendering. | Compiler emits `[]` for empty PHP associative arrays; linter flags `"Language": {}` as fatal. |
| **4** | **`TE` `SubSelector` & long `QuestionDescription`** | Including *any* `SubSelector` key on a `TE` question or exceeding 80 chars in `QuestionDescription` causes `Error calling service` / `ESDEF10`. | Compiler omits `SubSelector` on all `TE` types and truncates `QuestionDescription` to `<= 80` chars; linter checks both. |
| **5** | **Mandatory `"Conjuction"` typo** | Conditions `"1"`, `"2"`, … in `DisplayLogic`, `BranchLogic`, `CustomValidation.Logic`, and Quotas **must** spell `"Conjuction"` (missing second `n`). Correct spelling `"Conjunction"` is silently ignored or rejected (`HTTP 400`). | Compiler emits `"Conjuction"`; linter flags any `"Conjunction"` key as fatal. |
| **6** | **`"inPage"` inside `BranchLogic`** | `"inPage"` is valid on display logic only; putting it inside `FL` `BranchLogic` fails import (`ESDEF10`). | Compiler strips `"inPage"` from `BranchLogic`; linter flags it as fatal. |
| **7** | **`EmbeddedData` enum mismatch** | UI labels don't match JSON enums: use `VariableType: "String" | "Nominal" | "MultiValueNominal" | "Ordinal" | "Scale" | "Date" | "FilterOnly"` (NOT `"TextSet"` or `"Number"`), and `Type: "Recipient" | "Custom" | "EmbeddedData"` (NOT `"Default"`). | Compiler maps Study Spec types to official enums; linter validates every `EmbeddedData` entry. |
| **8** | **`LogicType: "EmbeddedField"` + bare name** | Using `"EmbeddedData"` as `LogicType` or prefixing `LeftOperand` with `"e://Field/"` causes branches to always evaluate false. | Compiler emits `LogicType: "EmbeddedField"` with bare `"field_name"`; linter catches both errors. |
| **9** | **`SkipLogic` lives in `BL` and requires `"QuestionID"`** | Putting `SkipLogic` inside `SQ` is ignored; omitting `"QuestionID"` inside a `BL.BlockElements[j].SkipLogic` entry fails import (`HTTP 400` / `ESDEF10: QuestionID is required`). Destinations must be `"ENDOFBLOCK"`, `"ENDOFSURVEY"`, or `"QID<N>"`, using `"Condition"` (not `"Operator"`). | Compiler attaches `SkipLogic` to `BL.BlockElements[j]` with `"QuestionID"`; linter validates location, required keys, and targets. |
| **10** | **Monotonic high-water counters** | `QC.SecondaryAttribute < max(QID)`, `FL.Payload.Properties.Count < max(FL_n)` across the full recursive tree (not just `len(Flow)`!), or `NextChoiceId <= max(choice_keys)` causes ID collisions or dropped edits in the Builder. | Compiler computes exact recursive high-water marks; linter enforces all four counters. |
| **11** | **Non-rewritten cross-account IDs** | Qualtrics rewrites `SV_`, `UR_`, `RS_`, and `PL` IDs on import, but **not** `MS_...` Library Message IDs, tenant `Skin.brandingId`, `SSOID`, or hardcoded `SV_` inside JS. Dangling IDs break messages or look-and-feel in other tenants. | Compiler emits `SkinLibrary: "qualtrics"`, `templateId: "*base"`, `brandingId: null`, and `libraryID: null, messageID: null`; linter flags dangling `MS_` / `brandingId`. |
| **12** | **`SO.CustomStyles` stripped & `SO.Footer` truncated** | Qualtrics's `.qsf` importer silently strips `SO.CustomStyles` on import (even though the UI writes it), and very long JS in `SO.Footer` can truncate on export. | Avoid relying on `SO.CustomStyles` in `.qsf` (apply custom CSS in Look & Feel after import if needed); keep `SO.Header`/`SO.Footer` concise. |
| **13** | **Same-page display logic MUST use `"InPageDisplayLogic"`** | Putting `"inPage": true` under `"DisplayLogic"` checks the "In page" box in the Builder UI, **yet runtime silently ignores it and pushes the question onto a new page!** | Spec `in_page_if` compiles to top-level `"InPageDisplayLogic"` (`"inPage": true`); cross-page `display_if` uses `"DisplayLogic"` (`"inPage": false`). Linter flags `DisplayLogic.inPage == true`. |
| **14** | **`SelectedChoicesTextEntry` & `VE_FORCE_RESPONSE`** | Carry Forward entered-text locator is `SelectedChoicesTextEntry` (NOT `SelectedChoicesEnteredText`). In `CustomValidation.Message`, `VE_CUSTOM_VALIDATION_0` with `libraryID: null` renders raw literal `#ValidationErrorCodes, VE_CUSTOM_VALIDATION_0#`, whereas `VE_FORCE_RESPONSE` renders clean built-in English. | Compiler emits `SelectedChoicesTextEntry` and `VE_FORCE_RESPONSE` (and prefers native `ValidNumber`/`ValidEmail`/`MinChar` validations); linter flags both typos. |

---

## 2. Self-Audit Rule Catalog (`A1`–`F7`)

Check every generated or imported `.qsf` against all `FATAL` and `WARNING` rules below before delivery. `FATAL` rules indicate import rejection or broken runtime behavior; `WARNING` rules flag portability or methodological risks.

| Category | Codes | What It Checks |
|---|---|---|
| **A — Envelope & Survey Options** | `A1`–`A9` | Top-level envelope (`A1`), 17-key `SurveyEntry` (`A2`), `SurveyElements` structure & required elements (`A3`), `STAT` placed last (`A4`), uniform `SurveyID` (`A5`), `RS` matches `SurveyActiveResponseSet` with `Payload: null` (`A6`), `SO` 4-encoding boolean check (`A7`), non-rewritten cross-account `MS_...` IDs (`A8`, warning), `SO.CustomStyles` silently stripped on import (`A9`, warning). |
| **B — Blocks (`BL`) & Loops** | `B1`–`B12` | `BL.Payload` array vs. keyed object (`B1`, warning), ≥1 active block & ≤1 `Trash` block (`B2`), `Trash` never referenced in `FL` (`B3`), block references existing `QID`s (`B4`), no orphaned `SQ`s (`B5`), `SkipLogic` array & required `QuestionID` (`B6`), valid `SkipToDestination` (`B7`), valid `RandomizeQuestions` enum (`B8`), `EvenPresentation` sibling to `Advanced` (`B9`), valid `LoopingOptions.Randomization` (`B10`), `SelectedChoicesTextEntry` in `LoopingOptions` (`B11`), misplaced `SkipLogic` on `SQ.Payload` instead of `BL.BlockElements[j]` (`B12`). |
| **C — Survey Flow (`FL`)** | `C1`–`C11` | `FL` root `Type == "Root"` & `FlowID == "FL_1"` (`C1`), valid unique `FL_<n>` IDs (`C2`), `Properties.Count >= max(FL_n)` (`C3`), Flow block refs exist (`C4`), `BlockRandomizer` integer `SubSet` in bounds (`C5`), no `"inPage"` inside `BranchLogic` (`C6`), valid `EmbeddedData.Type` (`C7`) and `VariableType` (`C8`), `EndSurvey.Options.Advanced` is string `"true"`/`"false"` (`C9`), companion top-level `SC` element for screen-out `EndSurvey` (`C10`, warning), `FL` `Block`/`Standard` vs. `BL` `Type`/`SubType` parity (`C11`, warning). |
| **D — Questions (`SQ`) & Validation** | `D1`–`D10` | Valid `SQ` payload & unique `QID<n>` (`D1`), `QC.SecondaryAttribute >= max(QID)` (`D2`), no `SubSelector` on `TE` (`D3`), `TE` `QuestionDescription` length limit (`D4`), `Language` is `[]` or non-empty dict—never `{}` (`D5`), `ChoiceOrder` (`D6`) and `AnswerOrder` (`D7`) list alignment, `NextChoiceId`/`NextAnswerId` strictly above max numeric key (`D8`), forbids `VE_CUSTOM_VALIDATION_0` with `libraryID: null` (`D9`), duplicate `DataExportTag` (`D10`, warning). |
| **E — Logic, Pipes & Math** | `E1`–`E11` | Mandatory `"Conjuction"` spelling—forbids `"Conjunction"` (`E1`), forbids `"inPage": true` under `DisplayLogic`—requires `InPageDisplayLogic` (`E2`), `LogicType: "EmbeddedField"` not `"EmbeddedData"` (`E3`), forbids `GreaterThanOrEqualTo`/`LessThanOrEqualTo` (`E4`), `QuestionIsInLoop` string `"yes"`/`"no"` (`E5`), `SelectedChoicesTextEntry` not `SelectedChoicesEnteredText` (`E6`), locator targets exist (`E7`), `${lm://...}` inside looping block (`E8`, warning), undeclared `${e://Field/...}` (`E9`, warning), nested `${...}` inside `$e{ }` math (`E10`, warning), `InPageDisplayLogic.inPage` must be `true` (`E11`). |
| **F — Tier, Layout & Hygiene** | `F1`–`F7` | Under `--tier free`: `QuestionJS` `HTTP 403` (`F1`, fatal), `EndSurvey` `Redirect` `HTTP 500` (`F2`, fatal), `FileUpload` disabled (`F3`, warning). Under `--layout simple`: unsupported question types (`F4`, warning). Methodological checks: unforced branching/screener question (`F5`, warning), exclusive-looking choice missing `ExclusiveAnswer: true` (`F6`, warning), `InPageDisplayLogic` referencing another block/page (`F7`, warning). |

---

## 3. Account Tier Capability Matrix (Free/Trial vs. Enterprise)

| Feature / QSF Field | Free / Trial (`--tier free`) | Enterprise / Paid (`--tier enterprise`) | Notes |
|---|---|---|---|
| Core Questions, Logic, `BlockRandomizer`, `Loop & Merge`, `SCO`, `i18n`, `Matrix/MaxDiff` | **Supported** | **Supported** | 100% portable across all Qualtrics tiers |
| `SQ.Payload.QuestionJS` | **Blocked (`HTTP 403` on import)** | Supported | Import rejects with *"You do not have permission to use JavaScript in the survey editor."* |
| `EndSurvey` `SurveyTermination: "Redirect"` | **Trap (`HTTP 500` on later UI edits)** | Supported | Imports initially, then breaks `Add Block` / edits with *"Your organization does not have permission to use End of Survey Redirect URLs"*. |
| `SO.CustomStyles` (Custom CSS) | **Silently stripped on `.qsf` import** | **Silently stripped on `.qsf` import** | Paste CSS in Look & Feel → Style → Custom CSS after import if required |
| `FileUpload` question type | **Disabled** | Plan-dependent | Avoid in portable specs |
| `QO` / `QG` / `QGO` (Quotas & Cross-Quotas) | **Fails if Advanced Quotas disabled** | Plan-dependent | Omit unless confirmed on target account |
| `WebService` / `Authenticator` flow nodes | **Plan-dependent** | Supported | Often requires SSO/API permissions |

---

## 4. Layout Compatibility Matrix: Classic/Flat (`*base`) vs. Simple (`*simple`)

| Capability | Classic / Flat (`layout: "classic"`, `SkinType: "templated"`, `*base`) | Simple Layout (`layout: "simple"`, `SkinType: "component"`, `*simple`) |
|---|---|---|
| Standard `MC`, `Matrix/Likert`, `Matrix/MaxDiff`, `Matrix/Bipolar`, `TE`, `Slider`, `CS`, `SBS`, `PGR`, `NPS`, `Timing`, `Meta` | **Full support** | Supported |
| `Matrix/Profile`, `Matrix/RankOrder` | **Supported** | Hidden / Disabled |
| `HeatMap`, `HotSpot`, `Highlight`, `Graphic Slider` | **Supported** | Hidden / Disabled |
| Non-DND `Rank Order` (`RO` radio/text-box/select) | **Supported** | Hidden / Disabled (only `RO/DND` works) |
| `MC` Text Entry size customization | **Supported** | Hidden / Disabled |
| **Recommendation** | **Default for all UX & quant studies** | Use only if an organization requires Simple Layout |

---

## 5. Debugging an Opaque Qualtrics Upload Error

When Qualtrics's UI shows only a generic banner like *"Error parsing file"* or *"Error calling service"*:

1. **Audit against Sections 1–2 above first:** Verify `SurveyEntry`, `BL` (`SkipLogic[i].QuestionID`), `FL` (`Properties.Count`, `BranchLogic` no `inPage`), `QC`, `Language: []`, `TE` without `SubSelector`, and account-tier rules (`QuestionJS`, `Redirect`). This catches 95%+ of structural, counter, and tier defects before uploading.
2. **Capture the real API error in Browser DevTools:**
   - Open Chrome/Edge/Firefox DevTools (**F12** or **Cmd+Option+I**) → **Network** tab.
   - Check **Preserve log**, filter by `import`.
   - Upload the `.qsf` via **Tools → Import/Export → Import Survey…**
   - Click the failing `POST /survey-projects/v1/projects/import` request and open the **Response** tab.
   - Read `meta.error.errorCode` and `meta.error.errorMessage`:
     - **`ESDEF10`** → Schema error in a specific element (usually `TE` with `SubSelector`, `SkipLogic` missing `QuestionID`, `"inPage"` inside `BranchLogic`, or invalid `VariableType`). The message names the offending field.
     - **`HTTP 403`** → Account permission block (most commonly `QuestionJS` on a free/trial account).
     - **`HTTP 500` on later UI edits** → Usually `EndSurvey` `SurveyTermination: "Redirect"` on an account without redirect permissions, or a broken `QC` / `FL.Properties.Count` counter.
     - **`Error parsing file`** → Malformed JSON, UTF-8 BOM, or legacy array `BL.Payload`.
3. **Trace the exact JSON path:** Use the `Context` path from `ValidationErrors` (e.g., `SurveyElements.0.Payload.1.BlockElements.2.SkipLogic.0`) to pinpoint the exact `QID`, `BL_`, or `FL_` node.
