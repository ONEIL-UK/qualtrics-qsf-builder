# qualtrics-qsf-builder

An open-source AI agent skill and zero-dependency Python toolchain for UX and quantitative researchers who build, validate, simulate, and debug **Qualtrics `.qsf` survey files**.

Write a readable symbolic JSON (or YAML) Study Spec—complete with screeners, branching, concept batching, Williams Latin Squares, BIBD MaxDiff, factorial vignettes, Carry Forward, Loop & Merge, or standardized UX scales—and compile it into an import-ready `.qsf` file, Mermaid flow diagram, and variable codebook without hand-editing Qualtrics JSON or manually clicking through dozens of Survey Flow menus.

---

## Why Use This

- **Zero raw Qualtrics IDs:** Author with clean slugs (`q_role`, `choice: "none"`, `block: "screener"`). The compiler deterministically generates `QID`/`BL_`/`FL_` IDs, resolves `${q:...}` piped text, and syncs all monotonic high-water counters.
- **Calibrated against real Qualtrics imports:** Built-in hard-gate static linter catches live-verified `.qsf` landmines before you upload (keyed-object `BL.Payload`, `InPageDisplayLogic` vs. `DisplayLogic`, mandatory `"Conjuction"` spelling, `TE` `SubSelector` rejections, Free/Trial permission traps, and methodological hygiene issues).
- **Offline dry-run simulator:** Monte Carlo + edge-case path runner verifies zero unreachable blocks or questions, balanced randomizer/batch/version counts, Loop & Merge bounds, and piped-text integrity before touching Qualtrics.
- **Zero pip dependencies:** Every script in `scripts/` runs on stock Python 3.9+ standard library (`PyYAML` is optional if you prefer `.yaml` specs over `.json`).
- **Works everywhere:** Compatible with Claude.ai, Claude Code, Antigravity, or standalone CLI workflows.

---

## Quick Start

### 1. Claude.ai
1. Download the versioned `qualtrics-qsf-builder-v*.zip` release package.
2. In Claude.ai, go to **Settings → Capabilities → Skills** and upload the ZIP.
3. Ask Claude to build a Qualtrics `.qsf` survey (or upload an existing `.qsf` to audit/fix).

### 2. Claude Code
Copy the `qualtrics-qsf-builder/` folder into your personal or project skills directory:
```bash
cp -R qualtrics-qsf-builder ~/.claude/skills/qualtrics-qsf-builder
```

### 3. Antigravity
Copy the `qualtrics-qsf-builder/` folder into your global skills directory:
```bash
cp -R qualtrics-qsf-builder ~/.gemini/config/skills/qualtrics-qsf-builder
```

### 4. Standalone Python CLI (Zero Dependencies)

```bash
# Compile a Study Spec to .qsf + codebook + Mermaid flow diagram (auto-lints)
python3 scripts/qsf_compiler.py references/examples/concept-batching-study.json \
  -o study.qsf --tier free --layout classic \
  --codebook codebook.md --flow flow.mmd

# Simulate 200 respondents + edge-case paths offline
python3 scripts/qsf_simulator.py study.qsf --runs 200 --seed 42

# Lint any existing .qsf (including strict mode for methodological warnings)
python3 scripts/qsf_linter.py existing.qsf --tier free --strict

# Inspect an existing .qsf and emit summary, Mermaid diagram, codebook, and lint report
python3 scripts/qsf_inspect.py existing.qsf --mermaid --codebook --lint --tier free
```

### Importing into Qualtrics
1. In Qualtrics, go to **Projects → Create project → Survey → Get started** and create a blank survey project.
2. Open **Tools → Import/Export → Import Survey…** and select your compiled `.qsf`.
3. Click **Preview** to verify desktop and mobile rendering.
4. When exporting results later, enable **"Export viewing order data for randomized surveys"** so `_DO` order columns are included in your CSV.

---

## Included Research Patterns & Macros

- **Screener & Screen-Out Hygiene:** Forced-response screeners, multi-condition branching, `screenout_reason` embedded data tagging, `SC` Screen-Out counter, and Free/Trial vs. Enterprise panel redirect support (Prolific, CloudResearch, UserInterviews).
- **Concept Testing & Stimulus Batching (`concept_batcher`):** Monadic, Sequential Monadic (K-of-N), Pre-Grouped Batches, Williams Balanced Latin Square, and BIBD compiled to `BlockRandomizer` + reused blocks with optional per-stimulus page timing.
- **MaxDiff Without Enterprise XM (`maxdiff`):** Balanced Incomplete Block Design (BIBD) generator + `Matrix/MaxDiff` (`ExclusiveAnswer: true` on all rows & columns) + versioned `BlockRandomizer` + analysis-ready export tags.
- **A/B & Factorial Vignettes (`ab_factorial`):** Exact cell balance across all $M \times N$ combinations with automatic factor-level `EmbeddedData` tagging.
- **Standardized UX Scales (`ux_scale`):** Canonical `SUS` (with reverse coding & `SCO` scoring), `UMUX-Lite`, `CSAT`, `NPS`, and `HEART`.
- **Advanced Interactions & `i18n`:** Card sorting (`PGR`), Carry Forward (`SelectedChoicesTextEntry` + static "None" option), same-page follow-ups (`InPageDisplayLogic`), native validations, and multi-language translation tables.

---

## Repository Layout

```text
qualtrics-qsf-builder/
├── SKILL.md                                     # Always-loaded skill instructions
├── README.md                                    # This file
├── LICENSE.txt                                  # Apache-2.0 license
├── BUILD-MANIFEST.md                            # Build & verification record
├── references/
│   ├── spec-format.md                           # Full Study Spec JSON/YAML schema
│   ├── study-patterns.md                        # Methodological UX & quant playbook
│   ├── qsf-quirks-and-tiers.md                  # 14 Qualtrics traps, linter codes, tier matrix
│   └── examples/
│       ├── concept-batching-study.json          # Screener + InPageDisplayLogic + Williams concept batching + Likert/Bipolar + Carry Forward + Loop & Merge
│       └── maxdiff-ux-study.json                # Screener (ValidNumber + SkipLogic) + 8-item BIBD MaxDiff + SUS (SCO) + PGR + NPS + EN/ES i18n
└── scripts/
    ├── qsf_compiler.py                          # Spec -> .qsf + codebook + Mermaid
    ├── qsf_linter.py                            # Hard-gate static .qsf validator
    ├── qsf_simulator.py                         # Offline path & balance simulator
    └── qsf_inspect.py                           # Existing .qsf inspector
```

---

## License

Licensed under the [Apache License, Version 2.0](LICENSE.txt).
