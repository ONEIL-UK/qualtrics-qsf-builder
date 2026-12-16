# UX & Quantitative Study Patterns (`study-patterns.md`)

Methodological playbook for translating real research designs into clean, analysis-ready Study Specs. Each pattern explains **why** the design is structured this way so you can adapt it cleanly to novel briefs.

---

## Pattern 1: Screener & Screen-Out Hygiene

Screeners fail silently when a respondent skips a gate question or drops out without a recorded reason.

### Best Practices
1. **Capture panel IDs at Flow index 0:** Declare `PROLIFIC_PID`, `STUDY_ID`, `SESSION_ID` (or equivalent panel query params) in `embedded_data` with `"source": "url"`.
2. **Force every screening item:** Set `"required": "force"` on all screener questions. An unforced screener lets respondents advance past `Branch` logic with blank values.
3. **Tag `screenout_reason` before `EndSurvey`:** Inside every screen-out `Branch`, run `{"set_embedded": {"screenout_reason": "..."}}` immediately before `end_survey`. Without it, multi-criterion screeners collapse into an opaque "screened out" count in CSV exports.
4. **Disable quota counting on screen-outs:** Set `"count_quotas": false` and `"screenout": true` with a clear `screenout_name` (the compiler automatically generates the companion `SC` Screen-Out element).
5. **Respect tier limits on redirects:**
   - **Free / Trial (`--tier free`):** Leave `"redirect_url": null` (uses `SurveyTermination: "DefaultMessage"`). Setting a redirect URL on a free/trial account can trigger `HTTP 500` on later Qualtrics UI edits.
   - **Enterprise / Paid (`--tier enterprise`):** Set `"redirect_url": "https://app.prolific.com/submissions/complete?cc=SCREENOUT_CODE"` (or append `&pid=${ed:PROLIFIC_PID}` for platforms that require echoing the respondent ID).
6. **Silent quality telemetry:** Add a `meta` (`Meta/Browser`) question in the intro block, `timing` (`Timing/PageTimer`) on stimulus pages, and optionally `options.recaptcha_v3: true` or `captcha` for open panels.

---

## Pattern 2: Concept Testing & Stimulus Batching

When testing $N$ product concepts, showing all $N$ to every respondent causes fatigue and order bias. Choose the batching mode that matches your sample size and analytic goal:

| Design | When to Use | Macro / Flow Config | What It Controls |
|---|---|---|---|
| **Monadic (1 of $N$)** | Large sample; zero cross-concept contamination required (e.g., pricing/positioning tests) | `concept_batcher` with `mode: "flat_k_of_n"`, `batch_size: 1` | Exact marginal balance across concepts |
| **Sequential Monadic (Flat $K$ of $N$)** | Moderate sample; want within-subject lift without strict pair balance | `concept_batcher` with `mode: "flat_k_of_n"`, `batch_size: K` | Marginal counts via `EvenPresentation` |
| **Pre-Grouped Batches** | Stimuli belong to fixed thematic subsets (e.g., 12 concepts → 4 batches of 3, shuffled within batch) | `concept_batcher` with `mode: "grouped_batches"`, `batch_size: 3` | Even batch assignment + within-batch order shuffle |
| **Williams Balanced Latin Square** | Small-to-medium $N$ (3–8 concepts) where **position AND immediate carryover** bias matter | `concept_batcher` with `mode: "williams_latin_square"` | Every concept appears equally in each position **and** follows every other concept equally often |
| **BIBD (Balanced Incomplete Block Design)** | Many concepts ($N=6\text{–}15$), each respondent sees $K < N$, and **every pair** must co-occur equally ($\lambda$) | `concept_batcher` with `mode: "bibd"`, `batch_size: K` | Marginal counts **and** pairwise co-occurrence |

### Decision Table: `BlockRandomizer` vs. `Loop & Merge` vs. Block `Advanced` Randomization

| Dimension | `BlockRandomizer` + Reused `BL_` Blocks *(Recommended)* | `Loop & Merge` | Block `Advanced` Question Randomization |
|---|---|---|---|
| **Viewing-order `_DO` export** | **Yes** (`FL_<id>_DO` exports exact sequence) | **No** (randomized loop order is NOT exported!) | Yes (`BlockRandomization_DO`) |
| **Even presentation (`EvenPresentation`)** | **Yes** (balances versions/blocks) | **No** (pure random subset) | Yes (on subset) |
| **CSV column structure** | Clean: 1 set of columns per stimulus block (reused across versions) | **Sparse explosion:** $L \times Q$ columns even if showing $K \ll L$ | Clean: 1 column per question |
| **Between-stimulus logic / timing** | Full (`EmbeddedData`, `Branch`, per-page `Timing`) | None (no Flow inside loops) | Limited (manual `page_break` is ignored!) |
| **Dynamic rows from prior question** | Not suited | **Best fit** (`mode: "question"`, e.g., follow up on 2 of the user's selected tools) | Not suited |

**Practical tips:**
- Set `include_timing: true` on `concept_batcher` to detect speeders who click past concept descriptions in under 3 seconds.
- Always record `batch_field` (`assigned_batch`) and `order_field` (`concept_order`) in `EmbeddedData` so analysts can check order effects directly without parsing `FL_*_DO`.

---

## Pattern 3: MaxDiff Without Enterprise XM Add-On

Qualtrics's native MaxDiff project type requires a costly XM Conjoint/MaxDiff add-on. You can run a publication-grade MaxDiff on **any** Qualtrics license (even Free) using the `maxdiff` macro.

### How It Works
1. **BIBD Design Sizing:**
   - Standard UX configuration: `items_per_set: 4` (3–5 is the cognitive sweet spot; 4 maximizes information per click without overload).
   - Target each item appearing **at least 3 times per respondent**: `tasks_per_respondent` $\approx \lceil 3 \times I / K \rceil$ (e.g., 8 items × 4 per set → 6 tasks; 12 items × 4 per set → 9 tasks).
   - Use multiple `versions` (typically 4–6) so item pairs co-occur across the sample with high D-efficiency while keeping total block count compact.
2. **Enforced Mutual Exclusion:** Each task compiles to `Matrix/MaxDiff` with `"ExclusiveAnswer": true` on **every row and every column**—preventing respondents from picking two "Most important" items or marking the same item as both Most and Least.
3. **Versioned `BlockRandomizer`:** All versions sit as `Group`s inside one `BlockRandomizer(SubSet: 1, EvenPresentation: true)` with `EmbeddedData` tagging `maxdiff_version`.
4. **Analysis-Ready Exports:** Questions receive predictable `DataExportTag` names (`md_v1_t1`, `md_v1_t2`, …) and consistent item recode IDs, ready for Best-Minus-Worst counting, multinomial logit (MNL), or Hierarchical Bayes (HB) in R (`bwsTools` / `choicetools`) or Python.

---

## Pattern 4: A/B & Factorial Vignette Experiments

When testing multiple experimental factors (e.g., `pricing_frame`: monthly vs. annual × `social_proof`: none vs. badge):

- **Exact Cell Balance (Recommended for $\le 12$ cells):** Use the `ab_factorial` macro. It enumerates all $M \times N$ cells into a single `BlockRandomizer(SubSet: 1, EvenPresentation: true)` and writes every factor level to `EmbeddedData` (`pricing_frame`, `social_proof`) right before the stimulus block.
- **Marginal Balance (for large $2^4+$ designs):** Use sequential `BlockRandomizer` nodes in `flow`—one per factor—setting `EmbeddedData` for each factor, then pipe `${ed:factor_name}` or branch into the stimulus block. Trade-off: individual interaction cells may drift slightly at small $N$, so prefer exact cell balance whenever cell count is manageable.
- **Always tag factors explicitly:** Never rely solely on reverse-engineering `FL_*_DO` strings during analysis.
- **Add a manipulation check after the primary DV** (never before, so you don't tip off respondents to the hypothesis).

---

## Pattern 5: Card Sorting (`PGR`), Carry Forward, & Same-Page Follow-Ups

### Closed / Hybrid Card Sorting (`pgr`)
Use `type: "pgr"` (`PGR/DragAndDrop/NoColumns`) with `items` (cards) and `groups` (buckets). Keep cards under ~25 and groups under ~6 so mobile and desktop drag-and-drop stays usable. Always enable `randomize_choices: true` to avoid alphabetical clustering bias.

### Carry Forward (`SelectedChoicesTextEntry`) + Static Option
When a follow-up question (e.g., ranking or primary-choice selection) should display only the tools a respondent selected earlier—including what they typed into "Other (please specify)"—plus a static fallback:
```json
{
  "id": "q_primary_tool",
  "type": "mc_single",
  "text": "Of the tools you use, which one is most critical?",
  "carry_forward": {"from": "q_tools", "mode": "selected_text"},
  "choices": [
    {"id": "no_primary", "label": "None is clearly primary", "exclusive": true}
  ],
  "required": "force"
}
```
- `"mode": "selected_text"` compiles to Qualtrics's verified `SelectedChoicesTextEntry` locator (not the broken `SelectedChoicesEnteredText`).
- Static `choices` coexist natively with `DynamicChoices`. Note that carried-forward choices export with `x`-prefixed IDs (e.g., `x1`, `x4_TEXT`).
- Place the source question on an **earlier page** (separate by `{"type": "page_break"}` or a separate block); Qualtrics cannot carry forward from the same page.

### Same-Page Dynamic Follow-Ups (`in_page_if`)
Use `in_page_if` when a follow-up ("Why did you rate this below 3?" or "Which integration failed?") should appear smoothly on the **same page** as soon as the trigger choice is clicked:
- Compiles to top-level **`InPageDisplayLogic`** (`inPage: true`) — never the broken `DisplayLogic` with `inPage: true`.
- **Rule:** Never put a `page_break` between the trigger question and an `in_page_if` target, and do not pipe the trigger's answer text into an `in_page_if` question (piped text only resolves across a page boundary).

---

## Pattern 6: Standardized UX Scales & Multi-Language Studies (`i18n`)

### Standardized UX Scales (`ux_scale` macro)
Use `ux_scale` instead of manually typing Likert matrices so item wording, anchors, and reverse coding stay exact:

| `scale` | Items & Anchors | Scoring & Analysis Notes |
|---|---|---|
| `"SUS"` | 10 items, 1 (Strongly disagree) – 5 (Strongly agree) | Odd items scored `val - 1`, even items reverse-coded `5 - val`; multiply sum by `2.5` for 0–100 score. Pass `scoring_category` to attach native `SCO` scoring. |
| `"UMUX_LITE"` | 2 items (Capabilities + Ease of Use), 1–7 | Lightweight usability benchmark; maps closely to SUS (`0.65 * ((q1 + q2 - 2) * (100/12)) + 22.9`). |
| `"CSAT"` | 1 item, 1 (Very dissatisfied) – 5 (Very satisfied) | Report Top-2-Box % (4 or 5). |
| `"NPS"` | Native `MC/NPS` (0–10) with labeled endpoints | Qualtrics automatically exports `*_NPS_GROUP` (Detractor / Passive / Promoter). |
| `"HEART"` | 5-item diagnostic covering Happiness, Engagement, Adoption, Retention, Task Success | Pair with behavioral telemetry where possible; great for longitudinal product benchmarks. |

### Multi-Language Studies (`i18n`)
1. Declare all locales in `survey.languages` (e.g., `["EN", "ES", "FR"]`) with the base language in `survey.language`.
2. Add a `translations` dictionary on any question:
   ```json
   "translations": {
     "ES": {
       "text": "¿Con qué frecuencia usa Northstar Notes?",
       "choices": {"daily": "Todos los días", "weekly": "Semanalmente"}
     }
   }
   ```
   For matrix questions, translate `"choices"` (rows) and `"answers"` (scale columns).
3. Qualtrics automatically renders a native language dropdown at the top of the survey when `SO.AvailableLanguages` has 2+ entries, and records the respondent's active locale in `Q_Language` (`UserLanguage`). Keep English labels concise—Spanish and German translations typically expand text length by 20–30%, which matters on horizontal scales and Matrix columns.
