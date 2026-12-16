<div align="center">

<img src=".claude-plugin/icon.png" alt="Qualtrics QSF Builder Icon" width="108" />

# Qualtrics QSF Builder

**Build rigorous Qualtrics `.qsf` studies—logic, concept batching, Williams Latin Squares, MaxDiff, and Loop & Merge—without wrestling the Qualtrics UI.**

<p>
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/actions/workflows/ci.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/mrmoo-jpg/qualtrics-qsf-builder/ci.yml?branch=main&label=CI%20%2847%20tests%29&style=flat-square&color=0ea5e9" alt="CI Status" />
  </a>
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/tag/v2.0.0">
    <img src="https://img.shields.io/github/v/release/mrmoo-jpg/qualtrics-qsf-builder?style=flat-square&color=14b8a6" alt="Latest Release" />
  </a>
  <a href="LICENSE">
    <img src="https://img.shields.io/badge/license-Apache--2.0-334155?style=flat-square" alt="Apache-2.0 License" />
  </a>
  <img src="https://img.shields.io/badge/python-3.9%2B%20%28zero%20deps%29-1e293b?style=flat-square" alt="Python 3.9+ Zero Dependencies" />
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/stargazers">
    <img src="https://img.shields.io/github/stars/mrmoo-jpg/qualtrics-qsf-builder?style=flat-square&color=f59e0b" alt="GitHub Stars" />
  </a>
</p>

<p>
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/download/v2.0.0/qualtrics-qsf-builder-v2.zip">
    <img src="https://img.shields.io/badge/Download_for_Claude_Desktop-v2.0.0-0ea5e9?style=for-the-badge&logo=anthropic&logoColor=white" alt="Download for Claude Desktop" />
  </a>
  &nbsp;
  <a href="#install-in-claude-code">
    <img src="https://img.shields.io/badge/Install_in_Claude_Code-Marketplace-1e293b?style=for-the-badge&logo=github&logoColor=white" alt="Install in Claude Code" />
  </a>
  &nbsp;
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder">
    <img src="https://img.shields.io/badge/Star_this_Repo-GitHub-0f172a?style=for-the-badge&logo=github&logoColor=f59e0b" alt="Star on GitHub" />
  </a>
</p>

<p>
  <a href="#why-this-exists">Why This Exists</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#research-design-macros">Design Macros</a> ·
  <a href="#example-compiled-study-flow">Flow Preview</a> ·
  <a href="#live-calibrated-qualtrics-guardrails">Guardrails</a> ·
  <a href="#share--contribute">Share</a>
</p>

</div>

---

> [!TIP]
> **Live-calibrated against Qualtrics 2026:** Every generated `.qsf` schema—logic trees, `InPageDisplayLogic`, `SkipLogic`, `SelectedChoicesTextEntry` carry-forward, Williams Latin Square `BlockRandomizer` reuse, `Matrix/MaxDiff`, `Matrix/Bipolar`, `PGR`, `SCO` scoring, `i18n`, and Loop & Merge subsets—was verified end-to-end via live Qualtrics import (`HTTP 201`), Preview walkthroughs, round-trip re-export, and Data & Analysis CSV exports (`_DO` viewing-order columns).

---

## Why This Exists

Hand-clicking complex studies in Qualtrics takes hours and silently breaks in ways you only discover after launching to participants. **Qualtrics QSF Builder** replaces fragile click-ops with a deterministic, zero-dependency compiler, hard-gate linter, and offline respondent simulator.

| Workflow | Hand-Clicking Qualtrics UI | Qualtrics QSF Builder |
|---|---|---|
| **Concept Batching & Counterbalancing** | Manually clone blocks, wire randomizer groups, hope carryover balances | One macro generates exact **Williams Latin Square** or **BIBD** groups reusing `BL_` blocks so every concept lands in identical export columns |
| **MaxDiff Studies** | Requires expensive XM add-on or hours of manual matrix wiring | Balanced versioned `Matrix/MaxDiff` tasks with automatic row/column mutual exclusion |
| **Logic & Carry Forward** | Silent typos (`InPageDisplayLogic` vs `DisplayLogic`, broken locators) | Symbolic slugs compiled deterministically + **35+ hard-gate lint checks** before output |
| **Pre-Launch QA** | Click through Preview 15 times hoping no block is unreachable | **Offline Monte Carlo simulator** runs 200+ synthetic respondents verifying reachability, screen-outs & cell balance |
| **Portability & Setup** | Tied to enterprise API tokens or fragile TXT imports | Pure offline `.qsf` + **stock Python 3.9+ stdlib (zero `pip install`)** |

---

## Example Compiled Study Flow

Here is the actual Survey Flow compiled from [`concept-batching-study.json`](skills/qualtrics-qsf-builder/references/examples/concept-batching-study.json)—live-verified in Qualtrics Preview:

```mermaid
flowchart TD
    START(["Start Survey"]) --> ED["Set Embedded Data: participant_id (URL), study_wave, assigned_batch, concept_order"]
    ED --> SCR["Block: Screener (4Q — anchored Other/None + InPageDisplayLogic)"]
    SCR --> BR{"Role = None of the above?"}
    BR -- "Yes" --> SO["Set screenout_reason → End Survey (Screen-Out + SC element)"]
    BR -- "No" --> RAND{{"BlockRandomizer: 1 of 6 (EvenPresentation)"}}
    RAND --> W1["Williams Row 1: C1 → C2 → C3"]
    RAND --> W2["Williams Row 2: C2 → C3 → C1"]
    RAND --> W3["Williams Row 3: C3 → C1 → C2"]
    RAND --> W4["Williams Row 4: C3 → C2 → C1"]
    RAND --> W5["Williams Row 5: C1 → C3 → C2"]
    RAND --> W6["Williams Row 6: C2 → C1 → C3"]
    W1 & W2 & W3 & W4 & W5 & W6 --> CF["Block: Workflow Prioritization (Carry Forward SelectedChoicesTextEntry, count >= 2)"]
    CF --> LM["Block: Deep Dive (Question Loop & Merge: 2 of N selected)"]
    LM --> END(["End Survey (Complete)"])
```

---

## Quick Start

### Claude Desktop App & Claude.ai (Recommended for UX Researchers)
1. Download **[`qualtrics-qsf-builder-v2.zip`](https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases/download/v2.0.0/qualtrics-qsf-builder-v2.zip)** from Releases.
2. In Claude Desktop / Claude.ai, go to **Settings → Capabilities** and toggle ON **Code execution and file creation**.
3. Open **Customize → Skills → `+` → Upload a skill**, select `qualtrics-qsf-builder-v2.zip`, and toggle it **ON**.
4. Prompt Claude naturally:
   > *"Build a free-trial-safe Qualtrics `.qsf` concept test for 3 onboarding flows using a Williams Latin Square, with a forced screener, page timing, an in-page clarity follow-up, and UMUX-Lite."*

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

### Standalone Python CLI (Zero External Dependencies)
```bash
# 1. Compile a Study Spec -> hard-linted .qsf + Markdown codebook + Mermaid flow diagram
python3 skills/qualtrics-qsf-builder/scripts/qsf_compiler.py \
  skills/qualtrics-qsf-builder/references/examples/concept-batching-study.json \
  -o study.qsf --codebook codebook.md --flow flow.mmd

# 2. Simulate 200 synthetic respondents (reachability, screen-outs, randomizer balance)
python3 skills/qualtrics-qsf-builder/scripts/qsf_simulator.py study.qsf --runs 200

# 3. Inspect or lint any existing .qsf file
python3 skills/qualtrics-qsf-builder/scripts/qsf_inspect.py study.qsf --mermaid --lint
```

---

## Research Design Macros

| Macro | Modes / Options | What It Compiles |
|---|---|---|
| **`concept_batcher`** | `flat_k_of_n`, `grouped_batches`, `williams_latin_square`, `bibd` | Balanced `Group`s inside `BlockRandomizer(SubSet: 1, EvenPresentation: true)` reusing stimulus `BL_` blocks + `Timing` + `assigned_batch` & `concept_order` Embedded Data |
| **`maxdiff`** | `items`, `items_per_set`, `tasks_per_respondent`, `versions` | Balanced versioned `Matrix/MaxDiff` tasks (`ExclusiveAnswer: true` on all rows & cols) + analysis-ready `md_v{v}_t{t}` export tags |
| **`ab_factorial`** | Arbitrary $M \times N$ `factors` + `{{factor}}` templates | Full Cartesian cell-balanced randomizer with explicit factor `EmbeddedData` columns |
| **`ux_scale`** | `SUS`, `UMUX_LITE`, `CSAT`, `NPS`, `HEART` (5 dimensions) | Canonical wording, exact `RecodeValues` (including SUS reverse-coding), and optional native Qualtrics `SCO` scoring |

---

## Live-Calibrated Qualtrics Guardrails

<details>
<summary><strong>See the 10+ Qualtrics import & runtime traps caught automatically by the linter</strong></summary>

1. **`InPageDisplayLogic` vs. `DisplayLogic`:** Putting `"inPage": true` inside `"DisplayLogic"` checks the box in the Builder UI yet silently paginates at runtime—the compiler emits top-level `"InPageDisplayLogic"` and the linter blocks `"DisplayLogic"` with `"inPage": true`.
2. **`SkipLogic[i].QuestionID` (`ESDEF10`):** Qualtrics rejects the entire upload if `QuestionID` isn't duplicated inside every `SkipLogic` rule inside `BL.BlockElements`.
3. **Mandatory `"Conjuction"` typo:** Qualtrics silently ignores correctly spelled `"Conjunction"`—must be `"Conjuction"`.
4. **`SelectedChoicesTextEntry`:** Carry Forward and Question-driven Loop & Merge silently drop items if given `SelectedChoicesEnteredText` instead of `SelectedChoicesTextEntry`.
5. **Clean built-in validation errors:** `CustomValidation` with `VE_CUSTOM_VALIDATION_0` and `libraryID: null` renders raw `#ValidationErrorCodes, VE_CUSTOM_VALIDATION_0#` to respondents—we use native `ContentType` (`ValidNumber`, `ValidEmail`, `MinChar`, `ChoiceRange`) and `VE_FORCE_RESPONSE`.
6. **Official `EmbeddedData.VariableType` enum:** Uses `"Nominal"` (not `"TextSet"`), `"Scale"` (not `"Number"`), and `"LogicType": "EmbeddedField"` (not `"EmbeddedData"`).
7. **`"Language": []` ghost-text guard:** Untranslated questions must use `[]`, never `{}`.
8. **`TE` without `SubSelector` + ≤80-char `QuestionDescription`:** Prevents opaque `Error calling service` import failures.
9. **Free / Trial tier protection (`--tier free` default):** Blocks `QuestionJS` (`HTTP 403` on import) and `EndSurvey` `Redirect` (`HTTP 500` on later UI edits) unless `--tier enterprise` is specified.
10. **Monotonic counter & key parity sync:** Automatically syncs `QC.SecondaryAttribute`, `FL.Payload.Properties.Count`, `NextChoiceId`, `NextAnswerId`, and `SC` screen-out elements.

</details>

<details>
<summary><strong>Repository layout & running the 47-test automated suite</strong></summary>

```text
.
├── .claude-plugin/
│   ├── icon.png                         # 1024×1024 plugin icon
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

If this saved you hours of clicking around Qualtrics, consider starring the repo or sharing it with fellow UX researchers:

<p>
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder">
    <img src="https://img.shields.io/badge/Star_on_GitHub-mrmoo--jpg%2Fqualtrics--qsf--builder-0f172a?style=for-the-badge&logo=github&logoColor=f59e0b" alt="Star on GitHub" />
  </a>
  &nbsp;
  <a href="https://www.linkedin.com/sharing/share-offsite/?url=https%3A%2F%2Fgithub.com%2Fmrmoo-jpg%2Fqualtrics-qsf-builder">
    <img src="https://img.shields.io/badge/Share_on_LinkedIn-UX_Research-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white" alt="Share on LinkedIn" />
  </a>
  &nbsp;
  <a href="https://x.com/intent/tweet?text=Open-source%20Qualtrics%20QSF%20Builder%20for%20UX%20Researchers%20%E2%80%94%20logic%2C%20Williams%20Latin%20Square%20concept%20batching%2C%20MaxDiff%2C%20Loop%20%26%20Merge%2C%20hard-gate%20linter%20%26%20simulator%3A&url=https%3A%2F%2Fgithub.com%2Fmrmoo-jpg%2Fqualtrics-qsf-builder">
    <img src="https://img.shields.io/badge/Share_on_X-Post-000000?style=for-the-badge&logo=x&logoColor=white" alt="Share on X" />
  </a>
  &nbsp;
  <a href="https://github.com/mrmoo-jpg/qualtrics-qsf-builder/issues/new">
    <img src="https://img.shields.io/badge/Request_a_Study_Pattern-Issues-14b8a6?style=for-the-badge&logo=github&logoColor=white" alt="Request a Study Pattern" />
  </a>
</p>

<sub>Built for UX Researchers · Licensed under <a href="LICENSE">Apache 2.0</a></sub>

</div>
