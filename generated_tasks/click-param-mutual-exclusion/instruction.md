# Task: Declarative Parameter Mutual Exclusion and Dependency Constraints

## Problem Statement
CLI applications frequently need cross-parameter validation rules such as mutually exclusive flags (`--json` vs `--yaml`) or dependent options (`--ssl-cert` requiring `--ssl-key`). Add native declarative constraint support to Click parameters.

## Requirements
1. **Parameter Declaration (`click.Parameter`, `click.Option`, `click.Argument`, decorators)**:
   - Accept optional keyword arguments:
     - `mutually_exclusive_with: Sequence[str] | None = None`
     - `requires: Sequence[str] | None = None`
   - Store deduplicated tuples on `param.mutually_exclusive_with` and `param.requires` (defaulting to `()`).
   - Reject invalid self-referential or contradictory declarations at construction time with `ValueError`:
     - If `param.name` appears in `mutually_exclusive_with` or `requires`.
     - If the same parameter name appears in both `mutually_exclusive_with` and `requires` on the same parameter.
   - `Parameter.to_info_dict()` must keep existing keys unchanged when both tuples are empty, and include `"mutually_exclusive_with"` / `"requires"` lists when non-empty.

2. **Constraint Enforcement (`click.Command.parse_args`)**:
   - After parsing and processing parameter values, if `ctx.resilient_parsing` is `False`, enforce all declared `mutually_exclusive_with` and `requires` constraints:
     - If any constraint references a parameter name not present on the command (`self.get_params(ctx)`), raise `ValueError`.
     - A parameter counts as **supplied / active** if its `ParameterSource` (`ctx.get_parameter_source(name)`) is anything other than `ParameterSource.DEFAULT` (i.e. supplied via `COMMANDLINE`, `ENVIRONMENT`, `DEFAULT_MAP`, or `PROMPT`). Unset parameters or default values (such as a boolean flag defaulting to `False`) must **not** trigger conflicts or dependency checks.
     - If an active parameter has one or more active parameters in its `mutually_exclusive_with` set, raise `click.UsageError` naming the parameter and conflicting parameter(s) (deterministically ordered).
     - If an active parameter has one or more inactive parameters in its `requires` set, raise `click.UsageError` naming the parameter and missing required parameter(s) (deterministically ordered).
   - Eager options (such as `--help`) continue to short-circuit cleanly without spurious constraint errors, and `ctx.resilient_parsing=True` (shell completion) skips constraint enforcement.

## Constraints
- Preserve 100% compatibility with existing Click parsing, feature-switch options, `multiple=True`, and `to_info_dict()`.
- Implement and verify using Python and `pytest` inside `/app`.
