# Study Spec Reference (`spec-format.md`)

Write surveys as symbolic JSON (zero dependencies) or YAML (if PyYAML is installed). The compiler (`scripts/qsf_compiler.py`) deterministically assigns `QID`, `BL_`, and `FL_` IDs, expands macros, translates Logic ASTs to Qualtrics `BooleanExpression`, resolves piped text, syncs counters, and runs `scripts/qsf_linter.py`.

---

## 1. Top-Level Structure

```json
{
  "survey": { ... },
  "embedded_data": [ ... ],
  "scoring_categories": [ ... ],
  "blocks": { "<block_slug>": { ... } },
  "macros": [ ... ],
  "flow": [ ... ]
}
```

| Section | Required | Purpose |
|---|---|---|
| `survey` | Yes | Title, language(s), target `tier` (`free`\|`enterprise`), `layout` (`classic`\|`simple`), and `options` |
| `embedded_data` | No | Declared at index 0 of Survey Flow (URL parameters and initialized study variables) |
| `scoring_categories` | No | `SCO` scoring definitions referenced by `choices[].score` or `ux_scale` macros |
| `blocks` | No* | Map of symbolic block slug → block definition (*optional if all blocks come from `macros`) |
| `macros` | No | High-level research study generators (`concept_batcher`, `maxdiff`, `ab_factorial`, `ux_scale`) |
| `flow` | Yes | Ordered Survey Flow tree referencing blocks, macros, branches, randomizers, embedded data, and endings |

---

## 2. `survey` & `survey.options`

```json
"survey": {
  "title": "PulseBoard Onboarding Study",
  "language": "EN",
  "languages": ["EN", "ES"],
  "tier": "free",
  "layout": "classic",
  "options": {
    "back_button": true,
    "save_and_continue": true,
    "progress_bar": "Text",
    "anonymize_responses": false,
    "ballot_box_stuffing": false,
    "recaptcha_v3": false,
    "header_html": "",
    "next_button": "Next",
    "previous_button": "Back"
  }
}
```

| Key | Values / Default | Notes |
|---|---|---|
| `title` | string | Sets `SurveyEntry.SurveyName` |
| `language` | `"EN"` (default) | Primary language code (`SurveyLanguage`) |
| `languages` | `["EN", "ES", ...]` | Enables Qualtrics native language switcher (`SO.AvailableLanguages`) |
| `tier` | `"free"` (default) \| `"enterprise"` | Overridable via `--tier`; gates `QuestionJS` and `Redirect` |
| `layout` | `"classic"` (default) \| `"simple"` | `"classic"` = `*base` (`templated`); `"simple"` = `*simple` (`component`) |
| `options.progress_bar` | `"No"` \| `"Text"` \| `"VerboseText"` \| `"NoText"` | Progress bar display style |
| `options.back_button` | bool (`true`) | Enables Back button (`SO.BackButton`) |
| `options.save_and_continue` | bool (`true`) | Allows returning to partial sessions |
| `options.anonymize_responses` | bool (`false`) | Strips IP/location/contact fields (`SO.AnonymizeResponse: "Yes"`) |
| `options.ballot_box_stuffing` | bool (`false`) | Prevents repeat submissions via browser cookie |
| `options.recaptcha_v3` | bool (`false`) | Adds invisible bot-score detection |
| `options.header_html` | string (`""`) | Static HTML in `SO.Header` |
| `options.next_button` / `previous_button` | string (`""`) | Custom Next/Previous button labels |

---

## 3. `embedded_data` & `scoring_categories`

```json
"embedded_data": [
  {"name": "PROLIFIC_PID", "source": "url"},
  {"name": "study_version", "type": "string", "value": "v1"},
  {"name": "assigned_batch", "type": "nominal", "value": ""},
  {"name": "screenout_reason", "type": "string", "value": ""},
  {"name": "computed_score", "type": "scale", "value": ""}
],
"scoring_categories": [
  {"id": "sus_score", "name": "SUS_Score", "description": "System Usability Scale"}
]
```

- `source: "url"` compiles to Qualtrics `Type: "Recipient"` with **no `Value` key** so URL parameters (e.g., `?PROLIFIC_PID=...`) populate automatically.
- `type` maps cleanly to Qualtrics's official `VariableType` enum:
  - `"string"` → `"String"` (Text)
  - `"nominal"` → `"Nominal"` (Text Set)
  - `"multi_nominal"` → `"MultiValueNominal"` (Multi-Value Text Set)
  - `"ordinal"` → `"Ordinal"` (Number Set)
  - `"scale"` → `"Scale"` (Numeric)
  - `"date"` → `"Date"`
  - `"filter_only"` → `"FilterOnly"`

---

## 4. `blocks` & Block Options

```json
"blocks": {
  "screener": {
    "title": "Screener",
    "questions": [ ... ],
    "randomize_questions": null,
    "loop_and_merge": null
  }
}
```

### `randomize_questions`
> Enabling block-level question randomization causes Qualtrics to ignore manual `{"type": "page_break"}` items inside that block. Paginate using `per_page` or split into separate blocks.

| Mode | Spec Example | Compiled Qualtrics Behavior |
|---|---|---|
| Randomize all | `{"mode": "all", "per_page": 1}` | `RandomWithXPerPage` (`per_page: 0` = all on one page; `1` = one per page) |
| Random subset | `{"mode": "subset", "count": 3, "per_page": 1}` | `RandomWithOnlyX`, `TotalRandSubset` inside `Advanced` |
| Advanced | `{"mode": "advanced", "fixed_order": ["q_intro", "$randomized", "$subset", "q_outro"], "randomize_all": ["q_a", "q_b"], "random_subset": ["q_c", "q_d", "q_e"], "subset_count": 1, "undisplayed": [], "per_page": 1, "even_presentation": true}` | `Advanced` with `{~Randomized~}` / `{~SubSet~}` placeholders and `EvenPresentation` sibling to `Advanced` |

### `loop_and_merge`
- **Static table:**
  ```json
  "loop_and_merge": {
    "mode": "static",
    "rows": [["Feature A", "Fast export"], ["Feature B", "Live sync"]],
    "randomize": "none",
    "subset_count": 2
  }
  ```
  `randomize` accepts `"none"`, `"all"`, or `"subset"`. Access fields inside the block via `${lm:1}`, `${lm:2}`, `${lm:current}`, `${lm:total}`.
- **Question-driven (loops over choices from an earlier question):**
  ```json
  "loop_and_merge": {
    "mode": "question",
    "from": "q_tools",
    "source_mode": "selected_text",
    "extra_fields": {"tool_a": ["Col 2 value"]},
    "randomize": "subset",
    "subset_count": 2
  }
  ```
  `source_mode` accepts `"selected"`, `"selected_text"` (compiles to `SelectedChoicesTextEntry`), `"unselected"`, `"displayed"`, or `"all"`.

---

## 5. Question Schema

### Supported Question `type` Values

| Category | Spec `type` | Qualtrics `Type/Selector/SubSelector` | Type-Specific Fields |
|---|---|---|---|
| **Display / Flow** | `db` | `DB/TB` | Optional `page_break_after: true` |
| | `page_break` | Block `Page Break` element | Standalone item: `{"type": "page_break"}` |
| **Multiple Choice** | `mc_single`, `mc_single_horizontal`, `mc_single_columns` | `MC/SAVR/TX`, `MC/SAHR/TX`, `MC/SACOL/TX` | `choices`, `columns` (for `*_columns`) |
| | `mc_multi`, `mc_multi_horizontal`, `mc_multi_columns` | `MC/MAVR/TX`, `MC/MAHR/TX`, `MC/MACOL/TX` | `choices`, `columns` (for `*_columns`) |
| | `mc_dropdown`, `mc_select_box`, `mc_multi_select_box` | `MC/DL`, `MC/SB`, `MC/MSB` | `choices` |
| | `nps` | `MC/NPS` | Optional `low_label`, `high_label` (0–10 auto-built) |
| **Matrix** | `matrix_likert`, `matrix_multi`, `matrix_carousel` | `Matrix/Likert/SingleAnswer`, `MultipleAnswer`, `SACV` | `rows`, `answers` |
| | `matrix_maxdiff` | `Matrix/MaxDiff` | `rows`, `answers` (auto-sets `ExclusiveAnswer: true` on all) |
| | `matrix_bipolar` | `Matrix/Bipolar` | `rows: [{id, left, right}]`, `answers` |
| | `matrix_profile` | `Matrix/Profile/SingleAnswer` | `rows` where each row has its own `answers` |
| | `matrix_cs`, `matrix_te` | `Matrix/CS/WTB`, `Matrix/TE/Long` | `rows`, `answers` |
| **Text Entry** | `te_single`, `te_multi`, `te_essay`, `te_password` | `TE/SL`, `TE/ML`, `TE/ESTB`, `TE/PW` | Optional `validation` (compiler omits `SubSelector`) |
| | `te_form` | `TE/FORM` | `fields: [{id, label, ...}]` |
| **Ranking / Scales** | `rank_order` | `RO/DND/TX` | `choices` or `carry_forward` |
| | `slider`, `slider_bars`, `star_rating` | `Slider/HSLIDER`, `Slider/HBAR`, `Slider/STAR` | `rows` (or `choices`), slider config (`min`, `max`, `stars`) |
| | `constant_sum` | `CS/VRTL/TX` | `choices`, optional `total: 100` |
| | `side_by_side` | `SBS/SBSMatrix` | `rows`, `columns: [...]` |
| **Card Sort & Utility** | `pgr` | `PGR/DragAndDrop/NoColumns` | `items: [...]`, `groups: [...]` |
| | `timing` | `Timing/PageTimer` | Optional `min_seconds`, `max_seconds` |
| | `meta` | `Meta/Browser` | Captures OS, browser, resolution silently |
| | `signature`, `captcha` | `Draw/Signature`, `Captcha/V2` | Signature pad / reCAPTCHA v2 |

### Common Question Fields

```json
{
  "id": "q_tools",
  "export_tag": "primary_tools",
  "type": "mc_multi",
  "text": "Which tools does your team use at ${ed:company_size} scale?",
  "required": "force",
  "choices": [
    {"id": "docs", "label": "Shared Docs", "recode": 1, "export_tag": "docs"},
    {"id": "boards", "label": "Whiteboards", "recode": 2},
    {"id": "other", "label": "Other (please specify)", "text_entry": true, "text_entry_required": true},
    {"id": "none", "label": "None of the above", "exclusive": true}
  ],
  "randomize_choices": {
    "type": "advanced",
    "anchor_last": ["other", "none"]
  },
  "validation": {"type": "choice_range", "min": 1, "max": 3},
  "display_if": {"q": "q_role", "op": "not_selected", "choice": "none"},
  "in_page_if": null,
  "skip_logic": [
    {"when": {"q": "q_tools", "op": "selected", "choice": "none"}, "to": "end_of_block"}
  ],
  "translations": {
    "ES": {"text": "¿Qué herramientas usa su equipo?", "choices": {"none": "Ninguna de las anteriores"}}
  }
}
```

- **`id` / `export_tag`**: `id` is the unique symbolic slug and default `DataExportTag`. Set `export_tag` to override the CSV column header.
- **`choices` / `rows` / `answers`**: Support `id`, `label`, `recode`, `export_tag`, `text_entry`, `text_entry_required`, `exclusive` (`ExclusiveAnswer: true`), `display_if` (choice/row/column display logic), and `score: {"cat_id": points}`.
- **`carry_forward`**: `{"from": "q_tools", "mode": "selected" | "selected_text" | "unselected" | "displayed" | "not_displayed" | "all"}`. Can coexist with static `choices` (e.g., an anchored `"None of these"` option).
- **`randomize_choices`**: `true` (randomize all) or `{"type": "all" | "advanced", "anchor_first": [...], "anchor_last": [...], "subset": int, "even_presentation": bool, "consistent_scale_reversal": bool}`.
- **`required`**: `"none"` | `"force"` | `"request"` (or `true` → `"force"`).
- **`validation`**:
  - `{"type": "number", "min": 18, "max": 99, "decimals": 0}`
  - `{"type": "email"}`
  - `{"type": "min_chars", "min": 5}`
  - `{"type": "choice_range", "min": 1, "max": 3}`
  - `{"type": "total", "total": 100}`
  - `{"type": "custom", "logic": <LogicAST>, "message": "..."}` (emits portable `VE_FORCE_RESPONSE` fallback so Qualtrics never prints raw `#ValidationErrorCodes#`).
- **`display_if` vs. `in_page_if`**: Use `display_if` for cross-page visibility (`DisplayLogic`, `inPage: false`). Use `in_page_if` for same-page dynamic follow-ups (**`InPageDisplayLogic`**, `inPage: true`); never place a `page_break` between the trigger and target.
- **`skip_logic`**: List of `{"when": <LeafCondition>, "to": "end_of_block" | "end_of_survey" | "<question_slug>"}` (compiles onto `BL.BlockElements[j].SkipLogic` with required `QuestionID`).
- **`js`**: Optional JavaScript string (`QuestionJS`). Allowed only under `--tier enterprise`; blocked in `free` tier.

---

## 6. Piped Text & Math Operations

| Symbolic Shortcut | Compiled Qualtrics Pipe |
|---|---|
| `${q:q_role:selected}` | `${q://QIDx/ChoiceGroup/SelectedChoices}` |
| `${q:q_role:selected_text}` | `${q://QIDx/ChoiceGroup/SelectedChoicesTextEntry}` |
| `${q:q_role:recode}` | `${q://QIDx/SelectedChoicesRecode}` |
| `${q:q_role:text}` | `${q://QIDx/ChoiceTextEntryValue}` |
| `${q:q_role:count}` | `${q://QIDx/SelectedChoicesCount}` |
| `${ed:field_name}` | `${e://Field/field_name}` |
| `${lm:1}`, `${lm:current}`, `${lm:total}` | `${lm://Field/1}`, `${lm://CurrentLoopNumber}`, `${lm://TotalLoops}` |
| `${score:sus_score}`, `${score:sus_score:items}` | `${gr://SC_.../Score}`, `${gr://SC_.../Items}` |

Raw Qualtrics pipes (`${q://...}`, `${e://...}`, `${lm://...}`) pass through untouched. In Survey Flow `set_embedded`, write math cleanly as `{"math": "q:q_role:recode * 10"}` — the compiler formats Qualtrics's strict single-ASCII-space `$e{ ... }` syntax and strips inner `${}`.

---

## 7. Logic AST (`<LogicAST>`)

Used in `display_if`, `in_page_if`, `choices[].display_if`, `branch.if`, and `validation.logic`.

### Leaf Conditions
```json
{"q": "q_role", "op": "selected", "choice": "pm"}
{"q": "q_mat", "row": "speed", "col": "poor", "op": "selected"}
{"q": "q_age", "field": "text", "op": "gte", "value": "18"}
{"q": "q_tools", "field": "count", "op": "gte", "value": "2"}
{"q": "q_tools", "field": "choice_text", "choice": "other", "op": "not_empty"}
{"ed": "assigned_batch", "op": "eq", "value": "batch_A"}
{"device": "mobile", "op": "is"}
{"quota": "q_age_18_34", "op": "met"}
```

- Choice ops: `"selected"`, `"not_selected"`, `"displayed"`, `"not_displayed"`
- Value ops: `"eq"`, `"neq"`, `"gt"`, `"gte"`, `"lt"`, `"lte"`, `"contains"`, `"not_contains"`, `"empty"`, `"not_empty"`, `"regex"`
- Device values/ops: `"mobile" | "android" | "iphone" | "ipad"` with `"is" | "is_not"`
- Quota ops: `"met" | "not_met"`

### Compound & Multi-Set Logic
- Single set AND / OR: `{"all": [leaf1, leaf2]}` or `{"any": [leaf1, leaf2]}` (emits `"Conjuction": "And" | "Or"`). For a threshold on an `mc_single` Likert scale (e.g., "clarity ≤ 2"), use `"any"` over the matching choice leaves: `{"any": [{"q": "clarity", "op": "selected", "choice": "1"}, {"q": "clarity", "op": "selected", "choice": "2"}]}`.
- Multi-set (e.g., `(A AND B) OR (C AND D)`):
  ```json
  {
    "sets": [
      {"all": [leafA, leafB]},
      {"join": "or", "all": [leafC, leafD]}
    ]
  }
  ```
  (`"join": "or"` → `"Type": "ElseIf"`; `"join": "and"` → `"Type": "AndIf"`).

---

## 8. Flow Nodes (`flow: [...]`)

| Node | Example |
|---|---|
| Block | `{"block": "screener"}` |
| Macro | `{"macro": "concept_study"}` |
| Branch | `{"branch": {"description": "Screenout", "if": <LogicAST>, "then": [...]}}` |
| Embedded Data | `{"set_embedded": {"screenout_reason": "role_ineligible", "score": {"math": "q:q_role:recode * 10"}}}` |
| Randomizer | `{"randomize": {"subset": 1, "even_presentation": true, "children": [...]}}` |
| Group | `{"group": {"description": "Arm A", "children": [...]}}` |
| Table of Contents | `{"toc": {"show_sidebar": true, "conclusion": false, "children": [...]}}` |
| End of Survey | `{"end_survey": {"screenout": true, "screenout_name": "Role Ineligible", "count_quotas": false, "ignore_response": false, "redirect_url": null}}` |

When `screenout: true`, the compiler automatically emits the companion top-level `SC` (Screen-Out) element.

---

## 9. Built-In Research Macros (`macros: [...]`)

Reference any declared macro in `flow` with `{"macro": "<id>"}`.

### 9.1 `concept_batcher`
Generates balanced stimulus blocks + `BlockRandomizer` + `Group`s with reused `BL_` blocks and order tracking:
```json
{
  "type": "concept_batcher",
  "id": "concept_study",
  "mode": "williams_latin_square",
  "batch_size": 2,
  "even_presentation": true,
  "batch_field": "assigned_batch",
  "order_field": "concept_order",
  "concepts": [
    {"id": "c1", "title": "Smart Digest", "description": "Weekly summary of team blockers.", "image_url": null},
    {"id": "c2", "title": "Auto-Triage", "description": "Routes incoming requests automatically.", "image_url": null}
  ],
  "evaluation_questions": [
    {"id": "appeal", "type": "mc_single", "text": "How appealing is {{title}}?", "required": "force", "choices": [...]}
  ],
  "include_timing": true
}
```
Supported `mode` values: `"flat_k_of_n"`, `"grouped_batches"`, `"bibd"`, `"williams_latin_square"`.
- **Template variables & local-ID scoping:** Inside `evaluation_questions`, `{{title}}`, `{{description}}`, and `{{id}}` expand per concept. The compiler emits `<macro_id>_<concept_id>_<local_id>` (e.g., `clarity` → `concept_study_c1_clarity`), while intra-concept `in_page_if`, `display_if`, `skip_logic`, and `${q:...}` references to a sibling local ID (like `"q": "clarity"`) automatically resolve to that concept's scoped ID.
- **`batch_size`:** Controls how many concepts each respondent sees in `flat_k_of_n`, `grouped_batches`, and `bibd` modes; in `williams_latin_square` mode, every respondent sees all $N$ concepts in balanced order (`batch_size` is optional/ignored).

### 9.2 `maxdiff`
Generates a BIBD MaxDiff study using native `Matrix/MaxDiff` (no Qualtrics XM add-on required):
```json
{
  "type": "maxdiff",
  "id": "feature_maxdiff",
  "items": [{"id": "f1", "label": "Offline mode"}, {"id": "f2", "label": "Fast search"}],
  "items_per_set": 4,
  "tasks_per_respondent": 6,
  "versions": 4,
  "best_label": "Most important",
  "worst_label": "Least important",
  "prompt": "Which feature is most important and least important to you?",
  "version_field": "maxdiff_version",
  "force_response": true
}
```

### 9.3 `ab_factorial`
Generates all $M \times N$ factorial cells inside a single `BlockRandomizer(SubSet: 1, EvenPresentation: true)` and tags each factor in `EmbeddedData`:
```json
{
  "type": "ab_factorial",
  "id": "pricing_experiment",
  "factors": {
    "pricing_frame": ["monthly", "annual"],
    "social_proof": ["none", "badge"]
  },
  "cell_template": {
    "title": "Cell {{pricing_frame}} / {{social_proof}}",
    "questions": [ ... ]
  }
}
```

### 9.4 `ux_scale`
Emits canonical UX scale blocks with validated wording, exact recode values (including SUS reverse coding), and optional `SCO` scoring:
```json
{
  "type": "ux_scale",
  "id": "sus_block",
  "scale": "SUS",
  "product_name": "Northstar Notes",
  "scoring_category": "sus_score"
}
```
Supported `scale` values: `"SUS"`, `"UMUX_LITE"`, `"CSAT"`, `"NPS"`, `"HEART"`. `scoring_category` is optional (omit unless you want native `SCO` scoring), items default to `required: "force"`, and default export tags are standardized per scale (e.g., `sus_01`..`sus_10`, `umux_capabilities`/`umux_ease`, `csat_overall`, `nps_recommend`, and all 5 `HEART` dimensions: `heart_happiness`, `heart_engagement`, `heart_adoption`, `heart_retention`, `heart_task_success` with optional `scoring_category`).

---

## 10. CLI Quick Reference

```bash
# Compile Study Spec -> .qsf (+ hard-gate lint, optional codebook & Mermaid diagram)
python3 scripts/qsf_compiler.py <spec.json|yaml> -o <out.qsf> \
  [--tier free|enterprise] [--layout classic|simple] \
  [--codebook <out.md>] [--flow <out.mmd>] [--no-lint]

# Lint any .qsf file
python3 scripts/qsf_linter.py <file.qsf> [--tier free|enterprise] [--layout classic|simple] [--json] [--strict]

# Dry-run simulate respondent paths & balance
python3 scripts/qsf_simulator.py <file.qsf> [--runs 200] [--seed 42] [--json]

# Inspect any existing .qsf (supports both keyed-object and array BL.Payload)
python3 scripts/qsf_inspect.py <file.qsf> [--mermaid] [--codebook] [--lint] [--tier free|enterprise]
```
