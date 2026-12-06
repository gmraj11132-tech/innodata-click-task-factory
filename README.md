# BenchmarkForge AI — Automated Harbor v0.25.x Coding Task Factory

**Innodata AI Hackathon — Track 1: Coding Task Factory**

**Team:** BenchmarkForge AI (`gmraj11132-tech`)  
**Live Web Console:** [https://gmraj11132-tech.github.io/innodata-click-task-factory/](https://gmraj11132-tech.github.io/innodata-click-task-factory/)  
**Demo Video Walkthrough:** [Interactive Demo Player](https://gmraj11132-tech.github.io/innodata-click-task-factory/demo.html) ([Direct MP4](https://gmraj11132-tech.github.io/innodata-click-task-factory/demo_walkthrough.mp4))  
**Solution Deck PDF:** [Innodata_Solution_Deck.pdf](https://gmraj11132-tech.github.io/innodata-click-task-factory/Innodata_Solution_Deck.pdf)  
**GitHub Repository:** [https://github.com/gmraj11132-tech/innodata-click-task-factory](https://github.com/gmraj11132-tech/innodata-click-task-factory)  
**Target Starter Repository:** [`pallets/click`](https://github.com/pallets/click)  
**Verified Baseline Tag / Commit:** `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`)  
**Evaluation Framework:** Harbor `v0.25.0` (`schema_version = "1.4"`)

---

## Problem Statement

Static coding benchmarks suffer from three critical failure modes:
1. **Training Data Contamination:** Public bug-fix datasets leak into foundation model pretraining corpora.
2. **Shallow Variation:** Hand-crafted or naively prompted tasks frequently repeat the same behavioral pattern with surface rewording.
3. **Unverified Test Suites:** Generated tests often pass trivially on empty implementations (`nop`), break existing regressions, or miss edge cases (surviving code mutations).

**BenchmarkForge AI** solves this with a deterministic, AST-grounded, 6-stage **Automated Coding Task Factory** that reads a clean Git checkout of `pallets/click`, plans **5 substantively orthogonal feature-development tasks**, synthesizes non-leaky specifications + genuine `git diff` reference patches + comprehensive `pytest` suites, packages them strictly to **Harbor v0.25.x**, validates the full `nop` / `oracle` / regression / fractional-reward matrix, and executes **AST Mutation Testing** to mathematically prove test suite sensitivity.

---

## Pipeline Architecture (6 Stages)

1. **Stage 1 — Repository Cartography & Baseline Verification (`analyzer.py`):**
   - Verifies clean Git checkout and resolves exact 40-character `base_commit`.
   - Parses every module in `src/click/` via Python's `ast` module, indexing classes, methods, signatures, top-level variables, and existing identifiers.
   - Collects all active `pytest` node IDs (`pass_to_pass.json`) and verifies 100% baseline pass rate before task generation.
2. **Stage 2 — Orthogonal 5-Axis Variation Planner (`planner.py`):**
   - Enforces 5 distinct behavioral axes across non-overlapping subsystems:
     1. `click-option-help-sections` — Help Presentation & Formatter Sectioning (`core.py`)
     2. `click-param-mutual-exclusion` — Parsing Lifecycle & Cross-Parameter Constraints (`core.py`)
     3. `click-group-command-aliases` — Group Dispatch & Command Alias Resolution (`core.py`)
     4. `click-range-step-validation` — Parameter Type System & Numeric Stepped Bounds (`types.py`)
     5. `click-json-completion-adapter` — Shell Completion Protocol & Structured JSON Output (`shell_completion.py`)
   - Cross-checks all new public identifiers against the AST symbol table to guarantee zero upstream collisions.
3. **Stage 3 — Dual-Mode Task Synthesizer (`synthesizer.py`):**
   - **AST-Blueprint Engine (`ast-blueprint`):** Locates verified AST anchors inside isolated temporary Git clones, applies feature transformations, verifies syntax with `ast.parse`, and extracts genuine unified patches via `git diff --no-color`.
   - **Live LLM Backends (`anthropic`, `openai`, `gemini`):** Supports `--provider anthropic|openai|gemini` using `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, or `GEMINI_API_KEY` from environment variables (or `--provider auto`).
4. **Stage 4 — Harbor v0.25.x Packager & Anti-Leakage Guard (`packager.py`):**
   - Emits strict Harbor `v0.25.0` task folders (`instruction.md`, `task.toml`, `environment/Dockerfile`, `solution/reference.patch`, `solution/solve.sh`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`, `tests/verify_reward.py`, `tests/test.sh`) with POSIX LF line endings.
   - Validates every package programmatically against `harbor.models.task.task.Task`, `TaskConfig.model_validate_toml`, `harbor.lint.task.lint_task`, and an Anti-Leakage scanner.
5. **Stage 5 — Validation Matrix & AST Mutation Testing (`validator.py` & `mutator.py`):**
   - Executes `tests/verify_reward.py` in isolated clones for both `nop` (reward `0.0`) and `oracle` (reward `1.0`) across all feature and baseline regression tests.
   - Verifies fractional partial-credit scoring and the regression guard (`0.0` if any baseline test fails).
   - Generates targeted AST mutants (`CompareInvert`, `BoolOpFlip`, `BoolConstFlip`, `IfCondNegate`, `ReturnNone`) restricted to patched hunk lines and measures mutation kill scores.
6. **Stage 6 — CLI & Interactive Web Dashboard (`cli.py` & `dashboard.py`):**
   - Inspects generated packages, diffs, validation matrices, and mutation kill rates via CLI or browser dashboard.

---

## Validation & AST Mutation Evidence (`pallets/click` @ `8.5.1`)

All 5 generated tasks were verified against `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` (`2,351` passed, `107` skipped, `1` xfailed on Windows Python 3.12):

| Task ID | Behavioral Axis | Nop Reward | Oracle Reward | F2P Tests | P2P Regressions | AST Mutation Score | Harbor Lint |
|---|---|---|---|---|---|---|---|
| `click-option-help-sections` | Help Formatting & Sectioning | `0.0` | `1.0` | `7/7` pass | `2,351` pass / `0` fail | `12/12` (`100.0%`) | `0` issues |
| `click-param-mutual-exclusion` | Parsing & Cross-Param Constraints | `0.0` | `1.0` | `8/8` pass | `2,351` pass / `0` fail | `12/12` (`100.0%`) | `0` issues |
| `click-group-command-aliases` | Group Dispatch & Alias Registry | `0.0` | `1.0` | `6/6` pass | `2,351` pass / `0` fail | `12/12` (`100.0%`) | `0` issues |
| `click-range-step-validation` | Type System & Numeric Stepping | `0.0` | `1.0` | `6/6` pass | `2,351` pass / `0` fail | `10/12` (`83.3%`) | `0` issues |
| `click-json-completion-adapter` | Shell Completion JSON Protocol | `0.0` | `1.0` | `6/6` pass | `2,351` pass / `0` fail | `6/6` (`100.0%`) | `0` issues |

- **Fractional Reward & Regression Guard:** Verified synthetically across every task (`0.5` on `1/2` F2P pass; `0.0` when any baseline test fails).
- **Anti-Leakage Audit:** `5/5` tasks clean (zero diff markers, zero test filenames/names, zero private helpers leaked in `instruction.md`).
- **Docker Scope Note:** `harbor lint`, `Task.is_valid_dir`, `TaskConfig`, and native isolated-clone execution of `tests/verify_reward.py` ran and passed locally. Because Docker Desktop is not installed in this host environment, run `scripts/run_harbor_docker_matrix.sh` (or `.ps1`) on a Docker-enabled machine to execute `harbor run -a nop` and `harbor run -a oracle` inside containers.

---

## Quick Start

### 1. Environment Setup (Python >= 3.12)
```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
```

### 2. Clone Target Starter Repository at Verified Baseline Commit
```bash
git clone https://github.com/pallets/click.git /tmp/click-baseline
git -C /tmp/click-baseline checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
```

### 3. Run the Automated Task Factory End-to-End
```bash
# Deterministic AST-blueprint mode (no API credits needed)
benchmarkforge run-all --repo /tmp/click-baseline --workspace .

# Or using a live LLM provider via environment API key:
export ANTHROPIC_API_KEY="sk-ant-..."
benchmarkforge run-all --repo /tmp/click-baseline --workspace . --provider anthropic
```

### 4. Launch the Interactive Web Dashboard (Local or Vercel)
```bash
# Local interactive dashboard:
benchmarkforge dashboard --workspace . --port 8765 --open-browser

# Deploy static Web Console + report API to Vercel (live domain):
vercel login
vercel --prod
```
Static Vercel bundle lives in `public/` (`public/index.html` + `public/api/report.json`) configured via `vercel.json`.

### 5. Run Official Harbor v0.25.x Docker Matrix (Requires Docker Running)
```bash
# Linux / macOS:
bash scripts/run_harbor_docker_matrix.sh

# Windows PowerShell:
.\scripts\run_harbor_docker_matrix.ps1
```

Or validate a single task directly with Harbor CLI:
```bash
harbor lint generated_tasks/click-option-help-sections
harbor run -p generated_tasks/click-option-help-sections -a nop -k 1 -o ./harbor_jobs/nop --no-delete -y
harbor run -p generated_tasks/click-option-help-sections -a oracle -k 1 -o ./harbor_jobs/oracle --no-delete -y
```

### 6. Run BenchmarkForge Self-Tests
```bash
pytest tests -v
```

---

## Repository Layout

- `src/benchmarkforge/` — Modular 6-stage automated task factory source code
- `generated_tasks/` — 5 inspectable Harbor `v0.25.0` task packages pinned to `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`
- `validation_evidence/` — Real execution logs, JSON validation matrices, AST mutation reports, and static HTML dashboard
- `docs/` — Technical architecture specification, walkthrough guide, and Innodata Solution Deck PDF
- `scripts/` — Docker Harbor runner scripts and deck generator
- `tests/` — Factory unit tests
