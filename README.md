<div align="center">

<img src=".claude-plugin/icon.png" alt="Qualtrics QSF Builder Icon" width="100" />

# Qualtrics QSF Builder

**Build Qualtrics `.qsf` surveys with screeners, branching logic, concept batching, randomization, MaxDiff, and Loop & Merge without wrestling the Qualtrics UI.**

<p>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/mrmoo-jpg/qualtrics-qsf-builder/ci.yml?branch=main&label=CI&style=flat-square" alt="CI Status" /></a>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/tag/v2.0.0"><img src="https://img.shields.io/github/v/release/mrmoo-jpg/qualtrics-qsf-builder?style=flat-square&color=14b8a6" alt="Latest Release" /></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-334155?style=flat-square" alt="Apache-2.0 License" /></a>
<img src="https://img.shields.io/badge/python-3.9%2B%20zero%20deps-1e293b?style=flat-square" alt="Python 3.9+ Zero Dependencies" />
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/stargazers"><img src="https://img.shields.io/github/stars/mrmoo-jpg/qualtrics-qsf-builder?style=flat-square&color=f59e0b" alt="GitHub Stars" /></a>
</p>

<p>
<a href="https://claude.ai/customize/plugins/id/2f2816f5-aad6-4eba-8427-f5bc61bbaaed%40anthropic-plugin-directory?via=directory"><img src="https://img.shields.io/badge/Claude_Directory-1--Click_Install-0ea5e9?style=for-the-badge&logo=anthropic&logoColor=white" alt="Install from Official Claude Directory" /></a>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/download/v2.0.0/qualtrics-qsf-builder-v2.zip"><img src="https://img.shields.io/badge/Claude_Desktop-Download_ZIP-1e293b?style=for-the-badge&logo=anthropic&logoColor=white" alt="Download ZIP for Claude Desktop" /></a>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder"><img src="https://img.shields.io/badge/Star_on_GitHub-Repo-0f172a?style=for-the-badge&logo=github&logoColor=f59e0b" alt="Star on GitHub" /></a>
</p>

<p>
<a href="#why-this-exists">Why This Exists</a> ·
<a href="#quick-start">Quick Start</a> ·
<a href="#built-in-study-templates">Study Templates</a> ·
<a href="#example-compiled-study-flow">Flow Preview</a> ·
<a href="#qualtrics-guardrails">Guardrails</a> ·
<a href="#share--contribute">Share</a>
</p>

</div>

---

I've always found it incredibly frustrating that building a robust study in the Qualtrics UI can take longer than planning and recruiting for it.

This QSF builder turns a plain study brief into a ready-to-import Qualtrics `.qsf` file with screeners, branching logic, concept batching, randomization, MaxDiff, and Loop & Merge. Before saving, it runs 35+ automatic error checks for hidden Qualtrics import and logic bugs, then sends 200 simulated test respondents through your survey so you know every branch works and every block stays balanced before you upload. Every schema was tested live against Qualtrics 2026 imports, Preview walkthroughs, and CSV exports (including viewing-order `_DO` columns).

---

## Why This Exists

| Workflow | Hand-Clicking Qualtrics UI | Qualtrics QSF Builder |
|---|---|---|
| **Concept Testing & Batching** | Manually clone blocks, wire randomizer groups, hope order bias balances out | Show each participant a subset of concepts (or rotate all concepts in a fair, order-balanced sequence) while reusing the same blocks so export columns stay clean |
| **MaxDiff Studies** | Requires the paid XM add-on or tedious manual matrix setup | Builds balanced versioned `Matrix/MaxDiff` tasks with automatic Best/Worst mutual exclusion |
| **Logic & Carry Forward** | Easy to hit silent bugs (broken in-page logic, typos in carry-forward rules) | Writes readable question names, converts them reliably, and runs **35+ automatic error checks** before saving the `.qsf` |
| **Pre-Launch QA** | Click through Preview over and over hoping no branch or block is broken | Runs **200 automated test respondents** through your survey in seconds to verify every block is reachable, screen-outs fire, and randomizer arms stay balanced |
| **Setup & Portability** | Needs enterprise API keys or limited plain-text imports | Generates a standalone `.qsf` file with nothing extra to install (runs on standard Python already on macOS/Claude) |

---

## Example Compiled Study Flow

Actual Survey Flow compiled from [`concept-batching-study.json`](skills/qualtrics-qsf-builder/references/examples/concept-batching-study.json) and verified live in Qualtrics Preview:

```mermaid
flowchart TD
    START(["Start Survey"]) --> ED["Set Embedded Data: participant_id (URL), study_wave, assigned_batch, concept_order"]
    ED --> SCR["Block: Screener (4Q, anchored Other/None + InPageDisplayLogic)"]
    SCR --> BR{"Role = None of the above?"}
    BR -- "Yes" --> SO["Set screenout_reason -> End Survey (Screen-Out + SC element)"]
    BR -- "No" --> RAND{{"Randomizer: 1 of 6 balanced orders (Even Presentation)"}}
    RAND --> W1["Order 1: C1 -> C2 -> C3"]
    RAND --> W2["Order 2: C2 -> C3 -> C1"]
    RAND --> W3["Order 3: C3 -> C1 -> C2"]
    RAND --> W4["Order 4: C3 -> C2 -> C1"]
    RAND --> W5["Order 5: C1 -> C3 -> C2"]
    RAND --> W6["Order 6: C2 -> C1 -> C3"]
    W1 & W2 & W3 & W4 & W5 & W6 --> CF["Block: Workflow Prioritization (Carry Forward SelectedChoicesTextEntry, count >= 2)"]
    CF --> LM["Block: Deep Dive (Question Loop & Merge: 2 of N selected)"]
    LM --> END(["End Survey (Complete)"])
```

---

## Quick Start

### Claude Desktop App & Claude.ai

- **Option 1: Install from the Official Claude Directory (1-click install, live across Claude Desktop, Claude.ai, Cowork, and Claude Code)**
  Open the **[Official Claude Directory listing](https://claude.ai/customize/plugins/id/2f2816f5-aad6-4eba-8427-f5bc61bbaaed%40anthropic-plugin-directory?via=directory)** (or go to **Customize > Browse Directory** and search **"Unofficial Qualtrics QSF Builder"**) and click **Install**. *(Installs the zero-script Directory edition.)*
- **Option 2: Manual ZIP Upload (available immediately, includes the local `.qsf` builder, error checker, and test-respondent simulator)**
  1. Download **[`qualtrics-qsf-builder-v2.zip`](https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/download/v2.0.0/qualtrics-qsf-builder-v2.zip)** from Releases.
  2. Open **Settings > Capabilities** and toggle ON **Code execution and file creation**.
  3. Open **Customize > Skills > `+` > Upload a skill**, select `qualtrics-qsf-builder-v2.zip`, and toggle it **ON**.

**Example prompt (works with `/qualtrics-qsf-builder` or natural language):**
```text
/qualtrics-qsf-builder Build a Qualtrics .qsf concept test for 3 onboarding flows
(Guided Checklist, Interactive Sandbox, AI Setup Wizard) rotated in a balanced order to prevent
order bias. Include a forced workspace-setup screener with screen-out tracking, anchored
Other/None pain points, a conditional Carry Forward rank-order question (only if 2+ selected),
page timing, an in-page follow-up if clarity is 2 or lower, and UMUX-Lite + NPS. After building
and running 200 simulated test respondents, run a fresh-context review subagent to audit the
codebook, flow diagram, and logic for screener loopholes, leading wording, or analysis gaps,
fix any issues, and hand me the final .qsf.
```

### Install in Claude Code
```text
/plugin marketplace add mrmoo-jpg/qualtrics-qsf-builder
/plugin install qualtrics-qsf-builder@qualtrics-qsf-builder-marketplace
```
Or install directly as a personal skill:
```bash
cp -R skills/qualtrics-qsf-builder ~/.claude/skills/qualtrics-qsf-builder
```

### Antigravity
```bash
cp -R skills/qualtrics-qsf-builder ~/.gemini/config/skills/qualtrics-qsf-builder
```

### Standalone Python CLI (Nothing Extra to Install)
```bash
# 1. Build a validated .qsf file, Markdown codebook, and Mermaid flow diagram
python3 skills/qualtrics-qsf-builder/scripts/qsf_compiler.py \
  skills/qualtrics-qsf-builder/references/examples/concept-batching-study.json \
  -o study.qsf --codebook codebook.md --flow flow.mmd

# 2. Run 200 simulated test respondents (checks reachability, screen-outs, and randomization balance)
python3 skills/qualtrics-qsf-builder/scripts/qsf_simulator.py study.qsf --runs 200

# 3. Inspect or error-check any existing .qsf file
python3 skills/qualtrics-qsf-builder/scripts/qsf_inspect.py study.qsf --mermaid --lint
```

---

## Built-In Study Templates

| Template | Modes / Options | What It Builds |
|---|---|---|
| **`concept_batcher`** | Show K-of-N (`flat_k_of_n`), grouped batches (`grouped_batches`), fair subset pairs (`bibd`), or order-balanced rotation (`williams_latin_square`) | Balanced concept groups inside a Qualtrics Randomizer (`Evenly Present Elements` on) reusing concept blocks, with page timers plus `assigned_batch` and `concept_order` Embedded Data |
| **`maxdiff`** | `items`, `items_per_set`, `tasks_per_respondent`, `versions` | Balanced versioned `Matrix/MaxDiff` tasks (`ExclusiveAnswer: true` on all rows and columns) with clean `md_v{v}_t{t}` export tags |
| **`ab_factorial`** | Any combination of experimental factors + `{{factor}}` templates | All factor combinations balanced across a single Randomizer with clean factor `EmbeddedData` columns |
| **`ux_scale`** | `SUS`, `UMUX_LITE`, `CSAT`, `NPS`, `HEART` (5 dimensions) | Standard scale wording, exact numeric recodes (including SUS reverse-coding), and optional native Qualtrics Scoring |

---

## Qualtrics Guardrails

<details>
<summary><strong>10+ Qualtrics import and runtime traps caught automatically by the linter</strong></summary>

1. **`InPageDisplayLogic` vs. `DisplayLogic`:** Putting `"inPage": true` inside `"DisplayLogic"` checks the box in the Builder UI yet silently paginates at runtime. The compiler emits top-level `"InPageDisplayLogic"` and the linter blocks `"DisplayLogic"` with `"inPage": true`.
2. **`SkipLogic[i].QuestionID` (`ESDEF10`):** Qualtrics rejects the entire upload if `QuestionID` is not duplicated inside every `SkipLogic` rule inside `BL.BlockElements`.
3. **Mandatory `"Conjuction"` typo:** Qualtrics silently ignores correctly spelled `"Conjunction"`; it must be `"Conjuction"`.
4. **`SelectedChoicesTextEntry`:** Carry Forward and Question-driven Loop & Merge silently drop items if given `SelectedChoicesEnteredText` instead of `SelectedChoicesTextEntry`.
5. **Clean built-in validation errors:** `CustomValidation` with `VE_CUSTOM_VALIDATION_0` and `libraryID: null` renders raw `#ValidationErrorCodes, VE_CUSTOM_VALIDATION_0#` to respondents. We use native `ContentType` (`ValidNumber`, `ValidEmail`, `MinChar`, `ChoiceRange`) and `VE_FORCE_RESPONSE`.
6. **Official `EmbeddedData.VariableType` enum:** Uses `"Nominal"` (not `"TextSet"`), `"Scale"` (not `"Number"`), and `"LogicType": "EmbeddedField"` (not `"EmbeddedData"`).
7. **`"Language": []` ghost-text guard:** Untranslated questions must use `[]`, never `{}`.
8. **`TE` without `SubSelector` + max 80-char `QuestionDescription`:** Prevents opaque `Error calling service` import failures.
9. **Free / Trial tier protection (`--tier free` default):** Blocks `QuestionJS` (`HTTP 403` on import) and `EndSurvey` `Redirect` (`HTTP 500` on later UI edits) unless `--tier enterprise` is specified.
10. **Monotonic counter and key parity sync:** Automatically syncs `QC.SecondaryAttribute`, `FL.Payload.Properties.Count`, `NextChoiceId`, `NextAnswerId`, and `SC` screen-out elements.

</details>

<details>
<summary><strong>Repository layout and running the 47-test automated suite</strong></summary>

```text
.
├── .claude-plugin/
│   ├── icon.png                         # 1024x1024 plugin icon
│   ├── plugin.json                      # Anthropic Directory & Claude Plugin manifest
│   └── marketplace.json                 # Self-hosted Claude Code marketplace catalog
├── directory-plugin/                    # Pure-Markdown/JSON edition for Anthropic Official Directory
├── skills/qualtrics-qsf-builder/
│   ├── SKILL.md                         # Lean agent skill instructions
│   ├── BUILD-MANIFEST.md                # Provenance & check-up manifest
│   ├── references/                      # Spec schema, UX study patterns, Qualtrics quirks & worked examples
│   └── scripts/                         # Zero-dep Python compiler, linter, simulator & inspector
└── tests/test_suite.py                  # 47 stdlib unit, adversarial mutation & security tests
```

Run all 47 tests with zero setup:
```bash
python3 -m unittest discover -s tests -v
```

</details>

---

## Share & Contribute

<div align="center">

If this saved you time in Qualtrics, star the repo or share it with other UX researchers:

<p>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder"><img src="https://img.shields.io/badge/Star_on_GitHub-qualtrics--qsf--builder-0f172a?style=for-the-badge&logo=github&logoColor=f59e0b" alt="Star on GitHub" /></a>
<a href="https://www.linkedin.com/sharing/share-offsite/?url=https%3A%2F%2Fgithub.com%2Fmrmoo-jpg%2Fqualtrics-qsf-builder"><img src="https://img.shields.io/badge/Share_on_LinkedIn-UX_Research-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="Share on LinkedIn" /></a>
<a href="https://x.com/intent/tweet?text=Open-source%20Qualtrics%20QSF%20Builder%20for%20UX%20Researchers%20(screeners%2C%20branching%2C%20concept%20batching%2C%20MaxDiff%2C%20Loop%20%26%20Merge%2C%20auto%20QA)%3A&url=https%3A%2F%2Fgithub.com%2Fmrmoo-jpg%2Fqualtrics-qsf-builder"><img src="https://img.shields.io/badge/Share_on_X-Post-000000?style=for-the-badge&logo=x&logoColor=white" alt="Share on X" /></a>
<a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/issues/new"><img src="https://img.shields.io/badge/Request_a_Pattern-Issues-14b8a6?style=for-the-badge&logo=github&logoColor=white" alt="Request a Study Pattern" /></a>
</p>

<sub>Built by Owen O'Neil for UX Researchers · Independent open-source project, not affiliated with Qualtrics · Licensed under <a href="LICENSE">Apache 2.0</a></sub>

</div>
