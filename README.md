# Qualtrics QSF Builder

An open-source Agent Skill and zero-dependency Python compiler/linter/simulator for **UX researchers** who want to build rigorous Qualtrics `.qsf` studies—with screeners, branching, concept batching, balanced randomization, MaxDiff, Loop & Merge, and standardized UX scales—without wrestling Qualtrics's Survey Builder UI.

Every generated `.qsf` schema is calibrated against live Qualtrics 2026 imports, Preview walkthroughs, round-trip re-exports, and Data & Analysis CSV exports (`_DO` viewing-order columns).

---

## Why Use This?

- **Stop hand-clicking repetitive blocks & logic:** Describe your study in plain language (via Claude / Antigravity) or a clean symbolic JSON/YAML spec—never raw `QID14` / `BL_...` / `FL_9` IDs.
- **Built-in research design macros:**
  - **Concept Batching:** Flat K-of-N, pre-grouped batches, **Williams Balanced Latin Squares** (exact position + first-order carryover balance), and **BIBD** subsets—compiled to `BlockRandomizer` (`EvenPresentation: true`) with reused blocks so every stimulus lands in consistent export columns.
  - **MaxDiff without the XM add-on:** Balanced versioned `Matrix/MaxDiff` tasks with row/column mutual exclusion and clean export tags.
  - **A/B & Factorial Experiments:** Full $M \times N$ cell-balanced randomizers with explicit `EmbeddedData` treatment tags.
  - **Standardized UX Scales:** `SUS` (10 items, reverse-coded + optional `SCO` scoring), `UMUX-Lite`, `CSAT`, `NPS`, and 5-dimension `HEART`.
- **Hard-gate static linter + offline Monte Carlo simulator:** Catches every opaque Qualtrics import (`ESDEF10`, `HTTP 403`/`500`) and silent runtime trap (`InPageDisplayLogic` vs `DisplayLogic`, `"Conjuction"` typo, `SelectedChoicesTextEntry`, `VE_FORCE_RESPONSE`, `"Language": []`, `SkipLogic.QuestionID`, etc.) *before* you upload.
- **Zero external dependencies:** Runs on stock Python 3.9+ standard library everywhere (Claude Desktop, Claude.ai, Claude Code, Antigravity, Skills API, or your laptop).

---

## Installation

### 1. Claude Desktop App & Claude.ai (Web)
1. Download `qualtrics-qsf-builder-v2.zip` from [GitHub Releases](https://github.com/mrmoo-jpg/qualtrics-qsf-builder/releases).
2. In Claude Desktop / Claude.ai, open **Settings → Capabilities** and toggle ON **Code execution and file creation**.
3. Open **Customize → Skills** → **`+` / Add skill → Upload a skill** and upload `qualtrics-qsf-builder-v2.zip`.
4. Toggle **`qualtrics-qsf-builder`** ON and start a new chat.

### 2. Claude Code (Plugin Marketplace)
```text
/plugin marketplace add mrmoo-jpg/qualtrics-qsf-builder
/plugin install qualtrics-qsf-builder@qualtrics-qsf-builder-marketplace
```
Or install manually as a personal skill:
```bash
cp -R skills/qualtrics-qsf-builder ~/.claude/skills/qualtrics-qsf-builder
```

### 3. Antigravity
```bash
cp -R skills/qualtrics-qsf-builder ~/.gemini/config/skills/qualtrics-qsf-builder
```

### 4. Standalone Python CLI (Zero `pip install` Required)
```bash
# Compile a study spec -> validated .qsf + Markdown codebook + Mermaid flow diagram
python3 skills/qualtrics-qsf-builder/scripts/qsf_compiler.py \
  skills/qualtrics-qsf-builder/references/examples/concept-batching-study.json \
  -o study.qsf --codebook codebook.md --flow flow.mmd

# Dry-run 200 simulated respondents to verify reachability & randomizer balance
python3 skills/qualtrics-qsf-builder/scripts/qsf_simulator.py study.qsf --runs 200

# Audit or diagram any existing .qsf file
python3 skills/qualtrics-qsf-builder/scripts/qsf_inspect.py study.qsf --mermaid --lint
```

---

## Repository Layout

```text
.
├── .claude-plugin/
│   ├── plugin.json                      # Anthropic Official Directory / Claude Plugin manifest
│   └── marketplace.json                 # Self-hosted Claude Code marketplace catalog
├── .github/workflows/ci.yml             # Zero-dep Python 3.9 & 3.12 CI test suite
├── skills/
│   └── qualtrics-qsf-builder/
│       ├── SKILL.md                     # Lean agent skill instructions (≤200-char description)
│       ├── BUILD-MANIFEST.md            # Skill build provenance & check-up manifest
│       ├── LICENSE.txt                  # Apache-2.0
│       ├── references/
│       │   ├── spec-format.md           # Authoring DSL & macro schema reference
│       │   ├── study-patterns.md        # UX & quant study design playbook
│       │   ├── qsf-quirks-and-tiers.md  # Live-verified Qualtrics traps, linter codes & tiers
│       │   └── examples/
│       │       ├── concept-batching-study.json
│       │       └── maxdiff-ux-study.json
│       └── scripts/
│           ├── _qsf_common.py           # Shared traversal, sanitization, Mermaid & codebook
│           ├── qsf_compiler.py          # Symbolic spec + macros -> .qsf compiler
│           ├── qsf_linter.py            # Hard-gate static QSF linter (A1–F7)
│           ├── qsf_simulator.py         # Offline Monte Carlo respondent simulator
│           └── qsf_inspect.py           # Reverse-inspector for existing .qsf files
└── tests/
    └── test_suite.py                    # 47 stdlib unittest regression, adversarial & security tests
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

[Apache License 2.0](LICENSE)
