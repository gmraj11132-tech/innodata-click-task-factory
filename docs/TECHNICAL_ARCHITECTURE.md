# Technical Architecture & Design Specification

## 1. Overview & Design Philosophy

**BenchmarkForge AI** is an automated Track 1 **Coding Task Factory** for the **Innodata AI Hackathon**. Rather than hand-crafting benchmark tasks or generating fragile text diffs from naive LLM prompts, BenchmarkForge combines:

1. **Static AST & Repository Cartography (`ast.parse` + Git + Pytest):** Grounding every task plan in live repository structure and verified upstream symbol tables.
2. **Orthogonal Behavioral Variation:** Partitioning generated tasks across five disjoint functional layers of `pallets/click` so tasks vary in underlying architecture, parsing rules, and cross-module interactions rather than superficial rewording.
3. **Isolated Worktree Patch Synthesis:** Generating genuine unified diffs (`git diff`) inside clean temporary clones checked out at verified release commits (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, Release `8.5.1`).
4. **Strict Harbor `v0.25.x` Packaging & Anti-Leakage Auditing:** Enforcing `schema_version = "1.4"`, clean container separation, POSIX LF line endings, and automated inspection against `harbor.models.task.task.Task` and `harbor.lint.task.lint_task`.
5. **Empirical Validation Matrix & AST Mutation Testing:** Proving every task passes baseline `nop` (`0.0`), reference `oracle` (`1.0`), full upstream regression suites (`pass_to_pass`), fractional partial-credit checks, and AST mutant kill thresholds.

---

## 2. Core Assumptions & Scope Guardrails

- **Baseline Integrity:** Target repositories must be clean Git checkouts (`git status --porcelain == ""`) at a real commit/tag whose existing test suite passes 100% prior to synthesis.
- **New Features Only:** Bug fixes and modified starting repositories are strictly rejected; all five tasks introduce new public APIs or behavioral extensions absent upstream.
- **Non-Contamination & Anti-Leakage:** `instruction.md` is the sole artifact exposed to evaluated AI coding systems. BenchmarkForge runs automated checks rejecting unified diff markers, test filenames, test function names, and private implementation helper names inside `instruction.md`.
- **Import Budget Preservation (`pallets/click` invariant):** `tests/test_imports.py` strictly bounds modules imported during top-level `import click`. Synthesized patches in `src/click/types.py` and `src/click/shell_completion.py` defer stdlib `math` / `json` imports to execution paths where needed, preserving `test_light_imports`.
- **Introspection Backward Compatibility (`tests/test_info_dict.py` invariant):** New parameter/type metadata fields are only emitted in `to_info_dict()` when explicitly configured by the caller, ensuring exact equality with all existing `test_info_dict.py` assertions when omitted.

---

## 3. Reused Components & Tooling Stack

| Component | Source / Library | Role in Pipeline |
|---|---|---|
| Target Codebase | `pallets/click` (`8.5.1`, BSD-3-Clause) | Subject repository at `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| Task Runtime Schema & Linter | `harbor==0.25.0` (`Task`, `TaskConfig`, `lint_task`) | Task directory validation, TOML schema checks, and static task linting |
| AST Analysis & Mutation | Python 3.12 stdlib `ast` (`NodeVisitor`, `NodeTransformer`, `ast.unparse`) | Symbol cartography, anchor checks, syntax validation, and mutant generation |
| Test Runner & Isolation | `pytest==9.2.0` + `git clone` / `git apply` | Baseline verification, F2P/P2P split execution, and mutation evaluation |
| CLI & Telemetry UI | `click`, `rich`, `pydantic`, `http.server` | Pipeline orchestration (`benchmarkforge`) and live inspection web dashboard |
| Optional LLM Synthesis | `httpx` + `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` / `GEMINI_API_KEY` | Pluggable remote model synthesis when live API credentials are supplied |

---

## 4. Model Choices & Dual-Mode Synthesis Strategy

BenchmarkForge supports `--provider auto | ast-blueprint | anthropic | openai | gemini`:

- **Deterministic `ast-blueprint` Mode (Default when no API keys are exported):** Uses live AST symbol verification and isolated worktree transformations across five orthogonal feature blueprints. This guarantees **100% repeatable, zero-cost execution** in offline or containerized judging environments.
- **Live LLM Provider Mode (`anthropic`, `openai`, `gemini`):** Feeds compact module AST cartography, upstream symbol collision blacklists, and non-leakage constraints to frontier models (`claude-sonnet-4-6`, `gpt-4.1`, `gemini-2.5-pro`) via environment API keys, followed by `ast.parse` syntax verification, real `git diff` extraction, and Harbor/mutation validation gates.

All tools, providers, and target commit metadata are explicitly recorded per task inside `task.toml` under `[metadata]`.

---

## 5. Task Variation Strategy (5 Orthogonal Behavioral Axes)

1. **`click-option-help-sections` (Axis 1: Help Presentation & Formatter Sectioning)**
   - Adds `help_section: str | None = None` to `Parameter`/`Option` and updates `Command.format_options` to group sectioned options into ordered `HelpFormatter` sections after `"Options"`, omitting empty sections when options are hidden.
2. **`click-param-mutual-exclusion` (Axis 2: Parsing Lifecycle & Cross-Parameter Constraints)**
   - Adds `mutually_exclusive_with` and `requires` to `Parameter`, enforced in `Command.parse_args` strictly via `ParameterSource` (distinguishing explicit CLI/`envvar`/`default_map`/`prompt` inputs from unset/boolean defaults while respecting `resilient_parsing`).
3. **`click-group-command-aliases` (Axis 3: Group Dispatch & Command Alias Resolution)**
   - Adds `aliases` support to `Command`, `Group.__init__`, `Group.add_command`, `Group.resolve_command`, and `Group.format_commands`, validating against name/alias collisions, supporting `token_normalize_func`, and dispatching canonically.
4. **`click-range-step-validation` (Axis 4: Parameter Type System & Numeric Stepped Bounds)**
   - Adds `step` and `step_origin` to `_NumberRangeBase` (`IntRange` / `FloatRange`) with exact integer modulo, floating-point `math.isclose` tolerance, stepped boundary clamping (`clamp=True`), and range description formatting.
5. **`click-json-completion-adapter` (Axis 5: Shell Completion Protocol & Structured Output)**
   - Adds `JSONComplete(ShellComplete)` registered under `"json"`, emitting machine-readable completion payloads (`prog_name`, `incomplete`, `completions` with `value`, `type`, `help`, and custom `meta`) via `shell_complete(..., "json_complete")`.

---

## 6. Harbor v0.25.x Validation & AST Mutation Testing

### Harbor Reward Contract (`tests/verify_reward.py`)
Every task executes both `fail_to_pass.json` feature tests and `pass_to_pass.json` upstream regression tests:
- Any regression failure => **`0.0`**
- All feature tests pass and all regression tests pass => **`1.0`**
- Partial feature tests pass (with 0 regression failures) => **`passed / total`**

### AST Mutation Testing (`src/benchmarkforge/mutator.py`)
To verify that generated feature test suites detect broken implementations rather than trivially passing:
1. Unified diff hunk lines (`+`) are extracted from `solution/reference.patch`.
2. `ast.NodeTransformer` injects targeted semantic mutants strictly inside patched lines: `CompareInvert`, `BoolOpFlip`, `BoolConstFlip`, `IfCondNegate`, and `ReturnNone`.
3. Each mutant runs against the task's `fail_to_pass` tests in an isolated clone; any failing test marks the mutant **KILLED**, computing an objective per-task Mutation Score (`killed / total`).

---

## 7. Observed Validation Metrics, Failure Cases & Documented Fixes

### End-to-End Pipeline Metrics (`pallets/click` @ `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`)
- **Baseline Tests:** `2,351` passed, `107` skipped (POSIX-only PTY/shell tests on Windows), `1` xfailed (`35.59s`).
- **Task Matrix (`nop` -> `oracle`):** All 5 tasks achieved `0.0` baseline reward (`0` F2P passed, `2,351` P2P passed) and `1.0` oracle reward (`33/33` F2P passed across 5 tasks, `2,351/2,351` P2P passed per task, `0` Harbor lint findings, `5/5` anti-leakage clean).
- **AST Mutation Scores:** `12/12` (`100.0%`) on Help Sections, `12/12` (`100.0%`) on Mutual Exclusion, `12/12` (`100.0%`) on Group Aliases, `10/12` (`83.3%`) on Range Step Validation, and `6/6` (`100.0%`) on JSON Completion (`52/54` total killed, `96.7%` mean across tasks).

### Real Failure Cases Caught & Documented Fixes
1. **Fractional Reward `0.8571` on `click-option-help-sections`:** Initial validation flagged `6/7` feature tests passing (`reward = 0.8571`). Log inspection (`oracle/feature_pytest.log`) showed `test_help_section_only_custom_sections_omits_empty_options` invoked `["--help"]` on a command configured with `add_help_option=False`. Fixed test to inspect `cli.get_help(click.Context(cli))` directly, raising oracle reward to `1.0`.
2. **`gettext` `_` Shadowing in `Group.format_commands`:** Unpacking `for label, (_, cmd) in zip(...)` shadowed module-level `gettext as _` inside `Group.format_commands`, causing `TypeError: 'str' object is not callable` on `_("Commands")`. Renamed dummy variable to `_sub`, verified clean across `--help` and full regression suite.
3. **Top-Level Import Budget Invariant (`tests/test_imports.py`):** Click's `test_light_imports` enforces an `ALLOWED_IMPORTS` set on `import click`. Deferred `import math` and `import json` inside method scopes in `src/click/types.py` and `src/click/shell_completion.py`.
4. **Anti-Leakage Rule Tuning on `click-json-completion-adapter`:** Anti-leakage guard initially rejected `instruction.md` for mentioning `format_completion`, which is a public `ShellComplete` abstract method contract rather than a private helper. Replaced forbidden term with private `_item_to_dict` helper.

