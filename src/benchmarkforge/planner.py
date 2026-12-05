"""Stage 2: Orthogonal 5-Axis Feature Variation Planner with upstream collision checks."""

from __future__ import annotations

from benchmarkforge.models import FeaturePlan, RepoBaseline


def _candidate_axes() -> list[FeaturePlan]:
    """Define 5 orthogonal feature variation blueprints grounded in Click's AST."""
    return [
        FeaturePlan(
            task_id="click-option-help-sections",
            title="Declarative Option Help Sections in Command Formatting",
            axis="Axis 1: Help Presentation & Formatter Sectioning",
            difficulty="medium",
            target_modules=["src/click/core.py"],
            target_symbols=[
                "Parameter.__init__",
                "Option.__init__",
                "Command.format_options",
            ],
            new_public_identifiers=["help_section"],
            summary=(
                "Allow Option/Parameter declarations to specify a `help_section` "
                "name so Command.format_options groups sectioned options under "
                "dedicated HelpFormatter sections while preserving standard 'Options' "
                "rendering for unsectioned parameters."
            ),
            rationale=(
                "Large CLIs often have dozens of options across authentication, "
                "output formatting, and networking; grouping options declaratively "
                "improves CLI discoverability without subclassing Command."
            ),
            edge_cases=[
                "Unsectioned options (help_section=None or empty) stay under standard 'Options' first.",
                "Custom sections appear after 'Options' in deterministic first-seen order.",
                "Hidden options in a section do not produce an empty section heading.",
                "Options sharing the same section name preserve declaration order and Option.to_info_dict() keeps backward-compatible keys when help_section is unset.",
            ],
            forbidden_leak_terms=[
                "sectioned_opts",
                "default_opts",
                "_help_section_order",
                "solution/",
                "reference.patch",
            ],
        ),
        FeaturePlan(
            task_id="click-param-mutual-exclusion",
            title="Declarative Parameter Mutual Exclusion & Dependency Rules",
            axis="Axis 2: Parsing Lifecycle & Cross-Parameter Constraints",
            difficulty="hard",
            target_modules=["src/click/core.py"],
            target_symbols=[
                "Parameter.__init__",
                "Option.__init__",
                "Command.parse_args",
            ],
            new_public_identifiers=["mutually_exclusive_with", "requires"],
            summary=(
                "Support declarative `mutually_exclusive_with` and `requires` "
                "parameter constraints enforced during Command.parse_args based on "
                "actual ParameterSource precedence rather than unset defaults."
            ),
            rationale=(
                "Real-world CLIs routinely need '--json' vs '--yaml' mutual exclusion "
                "or '--ssl-cert' requiring '--ssl-key' without writing repetitive "
                "manual callbacks."
            ),
            edge_cases=[
                "Unset defaults and boolean flag default False do not trigger false conflicts.",
                "Values supplied via CLI, envvar, or default_map participate in constraint validation.",
                "Conflicts and missing dependencies raise click.UsageError with sorted parameter names.",
                "Validation is skipped when ctx.resilient_parsing is True (e.g., shell completion).",
            ],
            forbidden_leak_terms=[
                "_validate_parameter_constraints",
                "_active_sources",
                "solution/",
                "reference.patch",
            ],
        ),
        FeaturePlan(
            task_id="click-group-command-aliases",
            title="First-Class Subcommand Aliases & Collision Checks on Group",
            axis="Axis 3: Group Dispatch & Command Alias Resolution",
            difficulty="medium",
            target_modules=["src/click/core.py"],
            target_symbols=[
                "Command.__init__",
                "Group.__init__",
                "Group.add_command",
                "Group.resolve_command",
                "Group.format_commands",
            ],
            new_public_identifiers=["aliases"],
            summary=(
                "Support subcommand `aliases` on Command, Group.add_command, and "
                "@group.command, resolving aliases to canonical command execution, "
                "displaying aliases in Group help, and rejecting name/alias collisions."
            ),
            rationale=(
                "Developer CLIs (git/kubectl/docker style) rely on short command aliases "
                "like `co` for `checkout` or `ls` for `list` with unified dispatch and help."
            ),
            edge_cases=[
                "Alias resolution invokes the command with canonical command name and ctx.command_path.",
                "Duplicate aliases or collisions with existing command names raise ValueError on registration.",
                "Group help displays `name (alias1, alias2)` only when aliases exist; commands without aliases render identically.",
                "Context.token_normalize_func applies to alias lookup too, and hidden commands do not expose aliases in help or shell completion.",
            ],
            forbidden_leak_terms=[
                "self._aliases",
                "_register_aliases",
                "solution/",
                "reference.patch",
            ],
        ),
        FeaturePlan(
            task_id="click-range-step-validation",
            title="Step-Granularity & Origin Validation for IntRange and FloatRange",
            axis="Axis 4: Parameter Type System & Numeric Stepped Bounds",
            difficulty="hard",
            target_modules=["src/click/types.py"],
            target_symbols=[
                "_NumberRangeBase.__init__",
                "_NumberRangeBase.convert",
                "_NumberRangeBase._describe_range",
                "IntRange",
                "FloatRange",
            ],
            new_public_identifiers=["step", "step_origin"],
            summary=(
                "Extend IntRange and FloatRange with optional `step` and `step_origin` "
                "validation, floating-point precision tolerance, stepped boundary clamping, "
                "and range description formatting."
            ),
            rationale=(
                "Configuration parameters such as batch increments, timeout intervals, "
                "or probability grids often require discrete step increments inside bounds."
            ),
            edge_cases=[
                "step <= 0 raises ValueError at construction; step=None preserves exact Click 8.5.1 behavior.",
                "step_origin defaults to min when min is set, otherwise 0; non-aligned values fail with BadParameter.",
                "FloatRange handles binary floating-point steps (e.g., 0.1, 0.25) cleanly using tolerance rather than naive %.",
                "clamp=True clamps out-of-range values inside [min, max] onto the nearest valid stepped boundary within bounds.",
            ],
            forbidden_leak_terms=[
                "_is_step_aligned",
                "math.isclose",
                "abs_tol=1e-9",
                "solution/",
                "reference.patch",
            ],
        ),
        FeaturePlan(
            task_id="click-json-completion-adapter",
            title="Structured JSON Shell Completion Adapter (JSONComplete)",
            axis="Axis 5: Shell Completion Protocol & Structured Output",
            difficulty="medium",
            target_modules=["src/click/shell_completion.py"],
            target_symbols=[
                "JSONComplete",
                "_available_shells",
                "get_completion_class",
                "shell_complete",
            ],
            new_public_identifiers=["JSONComplete"],
            summary=(
                "Introduce a built-in `JSONComplete` ShellComplete adapter registered "
                "under `'json'` so CLIs and editor/IDE integrations can request "
                "structured JSON completion payloads via Click's completion protocol."
            ),
            rationale=(
                "Modern AI agents, IDEs, and terminal UIs benefit from machine-readable "
                "completion metadata (value, type, help, custom metadata) without parsing "
                "shell-specific text delimiters."
            ),
            edge_cases=[
                "get_completion_class('json') returns JSONComplete; registered in _available_shells.",
                "format_completion / complete emits valid JSON containing prog_name, incomplete, and completions list.",
                "CompletionItem custom metadata kwargs are preserved under a 'meta' field when non-empty.",
                "json_source returns a non-empty structured descriptor / helper command referencing prog_name and complete_var.",
            ],
            forbidden_leak_terms=[
                "_item_to_dict",
                "_SOURCE_JSON",
                "solution/",
                "reference.patch",
            ],
        ),
    ]


def plan_feature_variations(
    baseline: RepoBaseline, count: int = 5
) -> list[FeaturePlan]:
    """Verify 5 orthogonal feature plans against live AST cartography and symbol table."""
    module_map = {m.rel_path: m for m in baseline.modules}
    existing_ids = set(baseline.existing_identifiers)

    selected: list[FeaturePlan] = []
    seen_axes: set[str] = set()

    for plan in _candidate_axes():
        if len(selected) >= count:
            break
        # 1. Verify target modules exist in the analyzed baseline checkout
        for mod_path in plan.target_modules:
            if mod_path not in module_map:
                raise ValueError(
                    f"Planner verification failed: module {mod_path!r} not in baseline"
                )
        # 2. Verify target symbols (except newly introduced classes) exist in AST
        mod_symbols = {
            s.qualname
            for m in plan.target_modules
            for s in module_map[m].symbols
        }
        for sym in plan.target_symbols:
            if sym in plan.new_public_identifiers:
                continue
            if sym not in mod_symbols:
                raise ValueError(
                    f"Planner verification failed: anchor symbol {sym!r} missing from AST"
                )
        # 3. Verify new public identifiers do NOT already exist upstream!
        collisions = [
            ident for ident in plan.new_public_identifiers if ident in existing_ids
        ]
        if collisions:
            raise ValueError(
                f"Upstream collision detected for {plan.task_id}: {collisions}"
            )
        # 4. Enforce orthogonal variation axes
        if plan.axis in seen_axes:
            raise ValueError(f"Duplicate variation axis: {plan.axis}")
        seen_axes.add(plan.axis)
        selected.append(plan)

    if len(selected) != count:
        raise ValueError(f"Requested {count} distinct plans, got {len(selected)}")

    return selected
