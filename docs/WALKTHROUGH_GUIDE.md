# BenchmarkForge AI — End-to-End Walkthrough & Video Demo Script

Use this guide to demonstrate BenchmarkForge AI live (or record the walkthrough video) for Innodata AI Hackathon judges.

## 1. Show Clean Baseline Repo Verification (0:00 – 0:45)
```bash
git -C /tmp/click-baseline rev-parse HEAD
# Expected: cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 (Release 8.5.1)
git -C /tmp/click-baseline status --porcelain
# Expected: empty (clean tree)
benchmarkforge analyze --repo /tmp/click-baseline
```
Point out:
- Full 40-char commit hash recorded automatically in every `task.toml` under `[metadata].base_commit`.
- AST cartography indexes all Click modules, classes, methods, and identifiers to prevent upstream collisions.

## 2. Run Automated 6-Stage Factory (0:45 – 2:15)
```bash
benchmarkforge run-all --repo /tmp/click-baseline --workspace .
```
Highlight on screen:
- Stage 2 plans 5 substantively distinct behavioral axes (`help_section`, `mutually_exclusive_with`/`requires`, `aliases`, `step`/`step_origin`, `JSONComplete`).
- Stage 3 generates genuine unified patches via `git diff` inside isolated temporary clones.
- Stage 4 validates Harbor `v0.25.0` compliance (`Task.is_valid_dir`, `TaskConfig.model_validate_toml`, `harbor lint`, and anti-leakage checks).
- Stage 5 executes `nop` (`reward=0.0`), `oracle` (`reward=1.0`), full upstream regression suite (`0` failures), fractional reward check, and AST mutation testing.

## 3. Inspect Generated Harbor Packages & Web Dashboard (2:15 – 3:30)
```bash
benchmarkforge dashboard --workspace . --port 8765 --open-browser
```
Walk through one task package (e.g., `generated_tasks/click-range-step-validation/`):
- `instruction.md`: Self-contained behavioral specification (only file visible to evaluated coding agent; zero leakage).
- `solution/reference.patch` & `solution/solve.sh`: Patch + Harbor oracle runner.
- `tests/fail_to_pass.json`, `tests/pass_to_pass.json`, `tests/verify_reward.py`, `tests/test.sh`: Strict SWE-bench-style test split + Harbor reward writer.
- `environment/Dockerfile` & `task.toml`: Reproducible container build starting at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`.

## 4. Docker Harbor CLI Execution (3:30 – 4:30)
On a host with Docker daemon running:
```bash
bash scripts/run_harbor_docker_matrix.sh
```
Shows `harbor run -a nop` scoring `0.0` and `harbor run -a oracle` scoring `1.0` inside isolated Linux Docker containers.
