# Task: Structured JSON Shell Completion Adapter (`JSONComplete`)

## Problem Statement
Click supports Bash, Zsh, Fish, and PowerShell completion output, which emit shell-specific line formats. Add a built-in structured JSON completion adapter (`JSONComplete`) registered under `"json"` for programmatic tooling, IDE extensions, and agent integrations.

## Requirements
1. **Registration & Class API (`click.shell_completion`)**:
   - Define `class JSONComplete(ShellComplete)` with class attribute `name = "json"` and a `source_template` describing invocation for `%(prog_name)s` and `%(complete_var)s`.
   - Register `"json": JSONComplete` in `_available_shells` so `get_completion_class("json")` returns `JSONComplete` and `shell_complete(..., instruction="json_complete")` / `"json_source"` work out of the box.

2. **Completion Arguments & JSON Output Protocol**:
   - `get_completion_args()` parses `COMP_WORDS` (with `split_arg_string`, gracefully defaulting empty `COMP_WORDS`) and `COMP_CWORD` (defaulting to `len(cwords)` when unset) to return `(args, incomplete)`.
   - `format_completion(item)` returns a JSON string encoding `{"value": item.value, "type": item.type, "help": item.help}` (and includes `"meta": dict(...)` only when custom metadata kwargs were attached to the `CompletionItem`).
   - `complete()` returns a single valid JSON object string containing:
     - `"prog_name"`: `self.prog_name`
     - `"incomplete"`: current incomplete token string
     - `"completions"`: list of serialized completion item dictionaries (preserving item order, `type`, `help`, and optional `meta`).
   - `shell_complete(cli, {}, prog_name, complete_var, "json_complete")` exits with `0` and emits valid JSON on stdout; `"json_source"` exits with `0` and outputs the formatted source snippet referencing `prog_name` and `complete_var`.

## Constraints
- Do not affect top-level `import click` module load constraints (`tests/test_imports.py`).
- Preserve 100% compatibility with Bash, Zsh, Fish, PowerShell, and custom completion classes.
- Implement and verify using Python and `pytest` inside `/app`.
