# Release Notes — `qualtrics-qsf-builder` v2.0.0

First public open-source release of **Qualtrics QSF Builder** for UX researchers!

## Highlights
- **Zero-dependency Python 3.9+ stdlib toolchain** (`qsf_compiler.py`, `qsf_linter.py`, `qsf_simulator.py`, `qsf_inspect.py`)—runs out of the box inside Claude Desktop, Claude.ai, Claude Code, Antigravity, and local terminals.
- **Built-in research design macros:**
  - `concept_batcher` (`flat_k_of_n`, `grouped_batches`, `williams_latin_square`, `bibd`)
  - `maxdiff` (balanced versioned `Matrix/MaxDiff`, no XM add-on required)
  - `ab_factorial` (exact cell-balanced $M \times N$ designs)
  - `ux_scale` (`SUS` with reverse-coding & optional `SCO` scoring, `UMUX-Lite`, `CSAT`, `NPS`, 5-dimension `HEART`)
- **Live-calibrated against Qualtrics 2026:** Hard-gate linter catches `SkipLogic.QuestionID` (`ESDEF10`), `InPageDisplayLogic` vs `DisplayLogic`, `"Conjuction"` typo, `SelectedChoicesTextEntry`, `VE_FORCE_RESPONSE` vs broken `VE_CUSTOM_VALIDATION_0`, `"Language": []`, `TE` `SubSelector`, free-tier `QuestionJS` (`403`) & `Redirect` (`500`) traps, and Simple Layout incompatibilities.
- **Hardened & code-reviewed:** 47/47 unit, adversarial mutation, simulator, and security hardening tests passing.

## How to Install
- **Claude Desktop / Claude.ai:** Download `qualtrics-qsf-builder-v2.zip` attached below → **Settings → Capabilities → enable Code execution and file creation** → **Customize → Skills → `+` → Upload a skill**.
- **Claude Code:**
  ```text
  /plugin marketplace add mrmoo-jpg/qualtrics-qsf-builder
  /plugin install qualtrics-qsf-builder@qualtrics-qsf-builder-marketplace
  ```
