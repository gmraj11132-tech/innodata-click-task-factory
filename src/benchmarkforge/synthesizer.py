"""Stage 3: Dual-Mode Task Synthesizer (AST-Blueprint + Pluggable LLM Backends)."""

from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Callable

import httpx

from benchmarkforge.models import (
    FeaturePlan,
    RepoBaseline,
    SynthesizedTaskArtifacts,
)


def _replace_once(source: str, target: str, replacement: str, context: str) -> str:
    """Replace an exact unique anchor block, raising ValueError if absent or ambiguous."""
    count = source.count(target)
    if count != 1:
        raise ValueError(
            f"Anchor mismatch in {context}: expected 1 occurrence, found {count}.\n"
            f"Anchor snippet: {target[:120]!r}"
        )
    return source.replace(target, replacement, 1)


def _verify_ast_symbols(source: str, required_qualnames: list[str], rel_path: str) -> None:
    """Confirm target classes/methods exist in live AST before applying transformation."""
    tree = ast.parse(source, filename=rel_path)
    found: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            found.add(node.name)
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    found.add(f"{node.name}.{item.name}")
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.add(node.name)

    missing = [q for q in required_qualnames if q not in found]
    if missing:
        raise ValueError(f"Missing AST symbols in {rel_path}: {missing}")


# ---------------------------------------------------------------------------
# AST-Grounded Feature Transformers (pallets/click @ verified baseline)
# ---------------------------------------------------------------------------


def _apply_help_sections(worktree: Path) -> None:
    core_path = worktree / "src" / "click" / "core.py"
    src = core_path.read_text(encoding="utf-8")
    _verify_ast_symbols(
        src,
        ["Parameter.__init__", "Parameter.to_info_dict", "Option.__init__", "Command.format_options"],
        "src/click/core.py",
    )

    src = _replace_once(
        src,
        """    def format_options(self, ctx: Context, formatter: HelpFormatter) -> None:
        \"\"\"Writes all the options into the formatter if they exist.\"\"\"
        opts = []
        for param in self.get_params(ctx):
            rv = param.get_help_record(ctx)
            if rv is not None and not isinstance(param, Argument):
                opts.append(rv)

        if opts:
            with formatter.section(_("Options")):
                formatter.write_dl(opts)""",
        """    def format_options(self, ctx: Context, formatter: HelpFormatter) -> None:
        \"\"\"Writes all the options into the formatter if they exist.\"\"\"
        default_opts: list[tuple[str, str]] = []
        sectioned_opts: dict[str, list[tuple[str, str]]] = {}

        for param in self.get_params(ctx):
            if isinstance(param, Argument):
                continue
            rv = param.get_help_record(ctx)
            if rv is None:
                continue
            section = getattr(param, "help_section", None)
            if section:
                sectioned_opts.setdefault(section, []).append(rv)
            else:
                default_opts.append(rv)

        if default_opts:
            with formatter.section(_("Options")):
                formatter.write_dl(default_opts)

        for section_name, sec_opts in sectioned_opts.items():
            if sec_opts:
                with formatter.section(section_name):
                    formatter.write_dl(sec_opts)""",
        "Command.format_options",
    )

    src = _replace_once(
        src,
        """    deprecated: bool | str
    help: str | None

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        type: types.ParamType[t.Any] | t.Any | None = None,
        required: bool = False,""",
        """    deprecated: bool | str
    help: str | None
    help_section: str | None

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        type: types.ParamType[t.Any] | t.Any | None = None,
        required: bool = False,""",
        "Parameter annotations",
    )

    src = _replace_once(
        src,
        """        deprecated: bool | str = False,
        help: str | None = None,
    ) -> None:""",
        """        deprecated: bool | str = False,
        help: str | None = None,
        help_section: str | None = None,
    ) -> None:""",
        "Parameter.__init__ signature",
    )

    src = _replace_once(
        src,
        """        self.help = help

        if __debug__:""",
        """        self.help = help
        if help_section is not None:
            stripped_section = help_section.strip()
            if not stripped_section:
                raise ValueError("'help_section' cannot be empty or whitespace-only.")
            self.help_section = stripped_section
        else:
            self.help_section = None

        if __debug__:""",
        "Parameter.__init__ body",
    )

    src = _replace_once(
        src,
        """        return {
            "name": self.name,
            "param_type_name": self.param_type_name,
            "opts": self.opts,
            "secondary_opts": self.secondary_opts,
            "type": self.type.to_info_dict(),
            "required": self.required,
            "nargs": self.nargs,
            "multiple": self.multiple,
            "default": self._hide_unset(self.default),
            "envvar": self.envvar,
            "help": self.help,
        }""",
        """        info_dict: dict[str, t.Any] = {
            "name": self.name,
            "param_type_name": self.param_type_name,
            "opts": self.opts,
            "secondary_opts": self.secondary_opts,
            "type": self.type.to_info_dict(),
            "required": self.required,
            "nargs": self.nargs,
            "multiple": self.multiple,
            "default": self._hide_unset(self.default),
            "envvar": self.envvar,
            "help": self.help,
        }
        if self.help_section is not None:
            info_dict["help_section"] = self.help_section
        return info_dict""",
        "Parameter.to_info_dict",
    )

    ast.parse(src, filename=str(core_path))
    core_path.write_text(src, encoding="utf-8", newline="\n")


def _apply_mutual_exclusion(worktree: Path) -> None:
    core_path = worktree / "src" / "click" / "core.py"
    src = core_path.read_text(encoding="utf-8")
    _verify_ast_symbols(
        src,
        ["Command.parse_args", "Parameter.__init__", "Parameter.to_info_dict"],
        "src/click/core.py",
    )

    src = _replace_once(
        src,
        """        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:
            ctx.fail(
                ngettext(
                    "Got unexpected extra argument ({args})",
                    "Got unexpected extra arguments ({args})",
                    len(args),
                ).format(args=" ".join(map(str, args)))
            )

        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        return args""",
        """        if args and not ctx.allow_extra_args and not ctx.resilient_parsing:
            ctx.fail(
                ngettext(
                    "Got unexpected extra argument ({args})",
                    "Got unexpected extra arguments ({args})",
                    len(args),
                ).format(args=" ".join(map(str, args)))
            )

        ctx.args = args
        ctx._opt_prefixes.update(parser._opt_prefixes)
        if not ctx.resilient_parsing:
            self._validate_parameter_constraints(ctx)
        return args

    def _validate_parameter_constraints(self, ctx: Context) -> None:
        params = self.get_params(ctx)
        params_by_name = {p.name: p for p in params if p.name}
        active_names = {
            name
            for name in params_by_name
            if (src := ctx.get_parameter_source(name)) is not None
            and src != ParameterSource.DEFAULT
        }

        for param in params:
            for dep_list in (param.mutually_exclusive_with, param.requires):
                for target in dep_list:
                    if target not in params_by_name:
                        raise ValueError(
                            f"Unknown parameter {target!r} referenced in constraint on {param.name!r}."
                        )

            if param.name not in active_names:
                continue

            conflicts = sorted(
                {other for other in param.mutually_exclusive_with if other in active_names}
            )
            if conflicts:
                hints = ", ".join(params_by_name[c].get_error_hint(ctx) for c in conflicts)
                raise UsageError(
                    _(
                        "Illegal usage: {param} cannot be used together with {others}."
                    ).format(param=param.get_error_hint(ctx), others=hints),
                    ctx=ctx,
                )

            missing = sorted({req for req in param.requires if req not in active_names})
            if missing:
                hints = ", ".join(params_by_name[m].get_error_hint(ctx) for m in missing)
                raise UsageError(
                    _("Illegal usage: {param} requires {missing}.").format(
                        param=param.get_error_hint(ctx), missing=hints
                    ),
                    ctx=ctx,
                )""",
        "Command.parse_args constraint validation",
    )

    src = _replace_once(
        src,
        """    deprecated: bool | str
    help: str | None

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        type: types.ParamType[t.Any] | t.Any | None = None,
        required: bool = False,""",
        """    deprecated: bool | str
    help: str | None
    mutually_exclusive_with: tuple[str, ...]
    requires: tuple[str, ...]

    def __init__(
        self,
        param_decls: cabc.Sequence[str] | None = None,
        type: types.ParamType[t.Any] | t.Any | None = None,
        required: bool = False,""",
        "Parameter annotations",
    )

    src = _replace_once(
        src,
        """        deprecated: bool | str = False,
        help: str | None = None,
    ) -> None:""",
        """        deprecated: bool | str = False,
        help: str | None = None,
        mutually_exclusive_with: cabc.Sequence[str] | None = None,
        requires: cabc.Sequence[str] | None = None,
    ) -> None:""",
        "Parameter.__init__ signature",
    )

    src = _replace_once(
        src,
        """        self.help = help

        if __debug__:""",
        """        self.help = help
        self.mutually_exclusive_with = tuple(
            dict.fromkeys(mutually_exclusive_with or ())
        )
        self.requires = tuple(dict.fromkeys(requires or ()))

        if self.name in self.mutually_exclusive_with:
            raise ValueError(
                f"Parameter {self.name!r} cannot be mutually exclusive with itself."
            )
        if self.name in self.requires:
            raise ValueError(
                f"Parameter {self.name!r} cannot require itself."
            )
        overlap = set(self.mutually_exclusive_with) & set(self.requires)
        if overlap:
            raise ValueError(
                f"Parameter {self.name!r} cannot both require and exclude {sorted(overlap)!r}."
            )

        if __debug__:""",
        "Parameter.__init__ constraints",
    )

    src = _replace_once(
        src,
        """        return {
            "name": self.name,
            "param_type_name": self.param_type_name,
            "opts": self.opts,
            "secondary_opts": self.secondary_opts,
            "type": self.type.to_info_dict(),
            "required": self.required,
            "nargs": self.nargs,
            "multiple": self.multiple,
            "default": self._hide_unset(self.default),
            "envvar": self.envvar,
            "help": self.help,
        }""",
        """        info_dict: dict[str, t.Any] = {
            "name": self.name,
            "param_type_name": self.param_type_name,
            "opts": self.opts,
            "secondary_opts": self.secondary_opts,
            "type": self.type.to_info_dict(),
            "required": self.required,
            "nargs": self.nargs,
            "multiple": self.multiple,
            "default": self._hide_unset(self.default),
            "envvar": self.envvar,
            "help": self.help,
        }
        if self.mutually_exclusive_with:
            info_dict["mutually_exclusive_with"] = list(self.mutually_exclusive_with)
        if self.requires:
            info_dict["requires"] = list(self.requires)
        return info_dict""",
        "Parameter.to_info_dict constraints",
    )

    ast.parse(src, filename=str(core_path))
    core_path.write_text(src, encoding="utf-8", newline="\n")


def _apply_group_aliases(worktree: Path) -> None:
    core_path = worktree / "src" / "click" / "core.py"
    src = core_path.read_text(encoding="utf-8")
    _verify_ast_symbols(
        src,
        [
            "Command.__init__",
            "Command.to_info_dict",
            "Group.__init__",
            "Group.add_command",
            "Group.format_commands",
            "Group.resolve_command",
        ],
        "src/click/core.py",
    )

    src = _replace_once(
        src,
        """    hidden: bool
    deprecated: bool | str

    def __init__(
        self,
        name: str | None,
        context_settings: cabc.MutableMapping[str, t.Any] | None = None,
        callback: t.Callable[..., t.Any] | None = None,
        params: list[Parameter] | None = None,
        help: str | None = None,
        epilog: str | None = None,
        short_help: str | None = None,
        options_metavar: str | None = "[OPTIONS]",
        add_help_option: bool = True,
        no_args_is_help: bool = False,
        hidden: bool = False,
        deprecated: bool | str = False,
    ) -> None:""",
        """    hidden: bool
    deprecated: bool | str
    aliases: tuple[str, ...]

    def __init__(
        self,
        name: str | None,
        context_settings: cabc.MutableMapping[str, t.Any] | None = None,
        callback: t.Callable[..., t.Any] | None = None,
        params: list[Parameter] | None = None,
        help: str | None = None,
        epilog: str | None = None,
        short_help: str | None = None,
        options_metavar: str | None = "[OPTIONS]",
        add_help_option: bool = True,
        no_args_is_help: bool = False,
        hidden: bool = False,
        deprecated: bool | str = False,
        aliases: cabc.Sequence[str] | None = None,
    ) -> None:""",
        "Command.__init__ signature",
    )

    src = _replace_once(
        src,
        """        self.hidden = hidden
        self.deprecated = deprecated

    def to_info_dict(self, ctx: Context) -> dict[str, t.Any]:
        return {
            "name": self.name,
            "params": [param.to_info_dict() for param in self.get_params(ctx)],
            "help": self.help,
            "epilog": self.epilog,
            "short_help": self.short_help,
            "hidden": self.hidden,
            "deprecated": self.deprecated,
        }""",
        """        self.hidden = hidden
        self.deprecated = deprecated
        cleaned_aliases: list[str] = []
        for alias in aliases or ():
            if not alias or not alias.strip() or alias.strip() != alias:
                raise ValueError(f"Invalid command alias: {alias!r}")
            if alias not in cleaned_aliases:
                cleaned_aliases.append(alias)
        self.aliases = tuple(cleaned_aliases)

    def to_info_dict(self, ctx: Context) -> dict[str, t.Any]:
        info_dict: dict[str, t.Any] = {
            "name": self.name,
            "params": [param.to_info_dict() for param in self.get_params(ctx)],
            "help": self.help,
            "epilog": self.epilog,
            "short_help": self.short_help,
            "hidden": self.hidden,
            "deprecated": self.deprecated,
        }
        if self.aliases:
            info_dict["aliases"] = list(self.aliases)
        return info_dict""",
        "Command.__init__ body + to_info_dict",
    )

    src = _replace_once(
        src,
        """        #: The registered subcommands by their exported names.
        self.commands = commands""",
        """        #: The registered subcommands by their exported names.
        self.commands = commands
        self._aliases: dict[str, str] = {}
        for cmd_name, cmd_obj in list(self.commands.items()):
            self._register_aliases(cmd_name, cmd_obj.aliases)""",
        "Group.__init__ alias registry",
    )

    src = _replace_once(
        src,
        """    def add_command(self, cmd: Command, name: str | None = None) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        _check_nested_chain(self, name, cmd, register=True)
        self.commands[name] = cmd""",
        """    def _register_aliases(
        self, canonical_name: str, aliases: cabc.Sequence[str]
    ) -> tuple[str, ...]:
        registered: list[str] = []
        for alias in aliases:
            if not alias or not alias.strip() or alias.strip() != alias:
                raise ValueError(f"Invalid command alias: {alias!r}")
            if alias == canonical_name:
                raise ValueError(
                    f"Alias {alias!r} cannot match canonical command name {canonical_name!r}."
                )
            if alias in self.commands:
                raise ValueError(
                    f"Alias {alias!r} collides with existing command name {alias!r}."
                )
            if alias in self._aliases and self._aliases[alias] != canonical_name:
                raise ValueError(
                    f"Alias {alias!r} is already registered for command {self._aliases[alias]!r}."
                )
            if alias not in registered:
                registered.append(alias)
        for alias in registered:
            self._aliases[alias] = canonical_name
        return tuple(registered)

    def add_command(
        self,
        cmd: Command,
        name: str | None = None,
        *,
        aliases: cabc.Sequence[str] | None = None,
    ) -> None:
        \"\"\"Registers another :class:`Command` with this group.  If the name
        is not provided, the name of the command is used.
        \"\"\"
        name = name or cmd.name
        if name is None:
            raise TypeError("Command has no name.")
        if name in self._aliases and self._aliases[name] != name:
            raise ValueError(
                f"Command name {name!r} collides with existing alias for {self._aliases[name]!r}."
            )
        _check_nested_chain(self, name, cmd, register=True)
        merged_aliases = list(dict.fromkeys([*cmd.aliases, *(aliases or ())]))
        cmd.aliases = self._register_aliases(name, merged_aliases)
        self.commands[name] = cmd""",
        "Group.add_command aliases",
    )

    src = _replace_once(
        src,
        """        # allow for 3 times the default spacing
        if len(commands):
            limit = formatter.width - 6 - max(len(cmd[0]) for cmd in commands)

            rows = []
            for subcommand, cmd in commands:
                help = cmd.get_short_help_str(limit)
                rows.append((subcommand, help))

            if rows:
                with formatter.section(_("Commands")):
                    formatter.write_dl(rows)""",
        """        # allow for 3 times the default spacing
        if len(commands):
            labels = [
                f"{subcommand} ({', '.join(cmd.aliases)})" if cmd.aliases else subcommand
                for subcommand, cmd in commands
            ]
            limit = formatter.width - 6 - max(len(label) for label in labels)

            rows = []
            for label, (_sub, cmd) in zip(labels, commands):
                help_str = cmd.get_short_help_str(limit)
                rows.append((label, help_str))

            if rows:
                with formatter.section(_("Commands")):
                    formatter.write_dl(rows)""",
        "Group.format_commands aliases",
    )

    src = _replace_once(
        src,
        """        # Get the command
        cmd = self.get_command(ctx, cmd_name)

        # If we can't find the command but there is a normalization
        # function available, we try with that one.
        if cmd is None and ctx.token_normalize_func is not None:
            cmd_name = ctx.token_normalize_func(cmd_name)
            cmd = self.get_command(ctx, cmd_name)""",
        """        # Get the command (falling back to registered aliases)
        cmd = self.get_command(ctx, cmd_name)
        if cmd is None and cmd_name in self._aliases:
            canonical = self._aliases[cmd_name]
            cmd = self.get_command(ctx, canonical)
            if cmd is not None:
                cmd_name = canonical

        # If we can't find the command but there is a normalization
        # function available, we try with that one.
        if cmd is None and ctx.token_normalize_func is not None:
            norm_name = ctx.token_normalize_func(cmd_name)
            cmd = self.get_command(ctx, norm_name)
            if cmd is not None:
                cmd_name = norm_name
            else:
                for alias_key, canonical in self._aliases.items():
                    if ctx.token_normalize_func(alias_key) == norm_name:
                        cmd = self.get_command(ctx, canonical)
                        if cmd is not None:
                            cmd_name = canonical
                            break""",
        "Group.resolve_command aliases",
    )

    ast.parse(src, filename=str(core_path))
    core_path.write_text(src, encoding="utf-8", newline="\n")


def _apply_range_step_validation(worktree: Path) -> None:
    types_path = worktree / "src" / "click" / "types.py"
    src = types_path.read_text(encoding="utf-8")
    _verify_ast_symbols(
        src,
        [
            "_NumberRangeBase.__init__",
            "_NumberRangeBase.to_info_dict",
            "_NumberRangeBase.convert",
            "_NumberRangeBase._describe_range",
            "IntRange",
            "FloatRange.__init__",
        ],
        "src/click/types.py",
    )

    src = _replace_once(
        src,
        """    min_open: bool
    max_open: bool
    clamp: bool

    def __init__(
        self,
        min: _FloatValueT_co | None = None,
        max: _FloatValueT_co | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
    ) -> None:
        self.min = min
        self.max = max
        self.min_open = min_open
        self.max_open = max_open
        self.clamp = clamp

    def to_info_dict(self) -> NumberRangeInfoDict[_FloatValueT_co]:
        return {
            "min": self.min,
            "max": self.max,
            "min_open": self.min_open,
            "max_open": self.max_open,
            "clamp": self.clamp,
            **super().to_info_dict(),
        }""",
        """    min_open: bool
    max_open: bool
    clamp: bool
    step: _FloatValueT_co | None
    step_origin: _FloatValueT_co | None

    def __init__(
        self,
        min: _FloatValueT_co | None = None,
        max: _FloatValueT_co | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: _FloatValueT_co | None = None,
        step_origin: _FloatValueT_co | None = None,
    ) -> None:
        if step is not None:
            import math

            if isinstance(step, bool) or math.isnan(step) or math.isinf(step) or step <= 0:
                raise ValueError("'step' must be a finite positive number.")
        if step_origin is not None:
            import math

            if isinstance(step_origin, bool) or math.isnan(step_origin) or math.isinf(step_origin):
                raise ValueError("'step_origin' must be a finite number.")

        self.min = min
        self.max = max
        self.min_open = min_open
        self.max_open = max_open
        self.clamp = clamp
        self.step = step
        self.step_origin = step_origin

    def _effective_step_origin(self) -> int | float:
        if self.step_origin is not None:
            return self.step_origin
        if self.min is not None:
            return self.min
        return 0

    def _is_step_aligned(self, value: int | float) -> bool:
        if self.step is None:
            return True
        origin = self._effective_step_origin()
        if (
            isinstance(value, int)
            and not isinstance(value, bool)
            and isinstance(self.step, int)
            and isinstance(origin, int)
        ):
            return (value - origin) % self.step == 0
        import math

        steps = (value - origin) / self.step
        return math.isclose(steps, round(steps), rel_tol=1e-9, abs_tol=1e-9)

    def _snap_clamped_step(
        self,
        value: _FloatValueT_co,
        direction: t.Literal[1, -1],
        param: Parameter | None,
        ctx: Context | None,
    ) -> _FloatValueT_co:
        if self.step is None:
            return value

        import operator

        def _out_of_bounds(val: int | float) -> bool:
            low = self.min is not None and (operator.le if self.min_open else operator.lt)(
                val, self.min
            )
            high = self.max is not None and (operator.ge if self.max_open else operator.gt)(
                val, self.max
            )
            return low or high

        if not _out_of_bounds(value) and self._is_step_aligned(value):
            return value

        import math

        origin = self._effective_step_origin()
        raw_k = (value - origin) / self.step
        k = math.ceil(raw_k - 1e-12) if direction == 1 else math.floor(raw_k + 1e-12)
        candidate: t.Any = origin + k * self.step
        if isinstance(self, IntRange) and isinstance(origin, int) and isinstance(self.step, int):
            candidate = int(candidate)
        else:
            candidate = float(round(candidate, 12))

        if self.min is not None and (operator.le if self.min_open else operator.lt)(candidate, self.min):
            candidate = origin + (k + 1) * self.step
        if self.max is not None and (operator.ge if self.max_open else operator.gt)(candidate, self.max):
            candidate = origin + (k - 1) * self.step

        if _out_of_bounds(candidate) or not self._is_step_aligned(candidate):
            self.fail(
                _("{value} has no valid stepped value in {range}.").format(
                    value=value, range=self._describe_range()
                ),
                param,
                ctx,
            )
        if isinstance(self, IntRange):
            return t.cast(_FloatValueT_co, int(candidate))
        return t.cast(_FloatValueT_co, float(candidate))

    def to_info_dict(self) -> NumberRangeInfoDict[_FloatValueT_co]:
        info: dict[str, t.Any] = {
            "min": self.min,
            "max": self.max,
            "min_open": self.min_open,
            "max_open": self.max_open,
            "clamp": self.clamp,
            **super().to_info_dict(),
        }
        if self.step is not None:
            info["step"] = self.step
            info["step_origin"] = self._effective_step_origin()
        return t.cast("NumberRangeInfoDict[_FloatValueT_co]", info)""",
        "_NumberRangeBase.__init__ & step helpers",
    )

    src = _replace_once(
        src,
        """        if self.clamp:
            if min is not None and lt_min:
                return self._clamp(min, 1, self.min_open)

            if max is not None and gt_max:
                return self._clamp(max, -1, self.max_open)

        if lt_min or gt_max:
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        return rv""",
        """        if self.clamp:
            if min is not None and lt_min:
                clamped = self._clamp(min, 1, self.min_open)
                return self._snap_clamped_step(clamped, 1, param, ctx)

            if max is not None and gt_max:
                clamped = self._clamp(max, -1, self.max_open)
                return self._snap_clamped_step(clamped, -1, param, ctx)

        if lt_min or gt_max:
            self.fail(
                _("{value} is not in the range {range}.").format(
                    value=rv, range=self._describe_range()
                ),
                param,
                ctx,
            )

        if self.step is not None and not self._is_step_aligned(rv):
            self.fail(
                _(
                    "{value} does not match step {step} from origin {origin} in range {range}."
                ).format(
                    value=rv,
                    step=self.step,
                    origin=self._effective_step_origin(),
                    range=self._describe_range(),
                ),
                param,
                ctx,
            )

        return rv""",
        "_NumberRangeBase.convert",
    )

    src = _replace_once(
        src,
        """    def _describe_range(self) -> str:
        \"\"\"Describe the range for use in help text.\"\"\"
        if self.min is None:
            op = "<" if self.max_open else "<="
            return f"x{op}{self.max}"

        if self.max is None:
            op = ">" if self.min_open else ">="
            return f"x{op}{self.min}"

        lop = "<" if self.min_open else "<="
        rop = "<" if self.max_open else "<="
        return f"{self.min}{lop}x{rop}{self.max}"
""",
        """    def _describe_range(self) -> str:
        \"\"\"Describe the range for use in help text.\"\"\"
        if self.min is None and self.max is None:
            base = "x"
        elif self.min is None:
            op = "<" if self.max_open else "<="
            base = f"x{op}{self.max}"
        elif self.max is None:
            op = ">" if self.min_open else ">="
            base = f"x{op}{self.min}"
        else:
            lop = "<" if self.min_open else "<="
            rop = "<" if self.max_open else "<="
            base = f"{self.min}{lop}x{rop}{self.max}"

        if self.step is not None:
            return f"{base}, step={self.step}"
        return base""",
        "_NumberRangeBase._describe_range",
    )

    # Note: remove accidental trailing space if anchor didn't have one: handle clean match
    src = _replace_once(
        src,
        """    def __init__(
        self,
        min: float | None = None,
        max: float | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
    ) -> None:
        super().__init__(
            min=min, max=max, min_open=min_open, max_open=max_open, clamp=clamp
        )""",
        """    def __init__(
        self,
        min: float | None = None,
        max: float | None = None,
        min_open: bool = False,
        max_open: bool = False,
        clamp: bool = False,
        step: float | None = None,
        step_origin: float | None = None,
    ) -> None:
        super().__init__(
            min=min,
            max=max,
            min_open=min_open,
            max_open=max_open,
            clamp=clamp,
            step=step,
            step_origin=step_origin,
        )""",
        "FloatRange.__init__",
    )

    ast.parse(src, filename=str(types_path))
    types_path.write_text(src, encoding="utf-8", newline="\n")


def _apply_json_completion(worktree: Path) -> None:
    sc_path = worktree / "src" / "click" / "shell_completion.py"
    src = sc_path.read_text(encoding="utf-8")
    _verify_ast_symbols(
        src,
        ["ShellComplete", "PowerShellComplete", "get_completion_class"],
        "src/click/shell_completion.py",
    )

    src = _replace_once(
        src,
        """_available_shells: t.Final[dict[str, type[ShellComplete]]] = {
    "bash": BashComplete,
    "fish": FishComplete,
    "powershell": PowerShellComplete,
    "zsh": ZshComplete,
}""",
        """_SOURCE_JSON = \"\"\"\\
# Click structured JSON completion invocation helper for %(prog_name)s
# Run with: COMP_WORDS="%(prog_name)s ..." COMP_CWORD=<idx> %(complete_var)s=json_complete %(prog_name)s
\"\"\"


class JSONComplete(ShellComplete):
    \"\"\"Structured JSON completion adapter for IDEs, tooling, and AI agents.\"\"\"

    name: t.ClassVar[str] = "json"
    source_template: t.ClassVar[str] = _SOURCE_JSON

    def get_completion_args(self) -> tuple[list[str], str]:
        raw_words = os.environ.get("COMP_WORDS", "")
        cwords = split_arg_string(raw_words)
        raw_cword = os.environ.get("COMP_CWORD")
        cword = int(raw_cword) if raw_cword is not None else len(cwords)
        args = cwords[1:cword] if cwords else []

        try:
            incomplete = cwords[cword]
        except IndexError:
            incomplete = ""

        return args, incomplete

    def _item_to_dict(self, item: CompletionItem[t.Any]) -> dict[str, t.Any]:
        entry: dict[str, t.Any] = {
            "value": item.value,
            "type": item.type,
            "help": item.help,
        }
        if item._info:
            entry["meta"] = dict(item._info)
        return entry

    def format_completion(self, item: CompletionItem[t.Any]) -> str:
        import json

        return json.dumps(self._item_to_dict(item))

    def complete(self) -> str:
        import json

        args, incomplete = self.get_completion_args()
        completions = self.get_completions(args, incomplete)
        payload = {
            "prog_name": self.prog_name,
            "incomplete": incomplete,
            "completions": [self._item_to_dict(item) for item in completions],
        }
        return json.dumps(payload)


_available_shells: t.Final[dict[str, type[ShellComplete]]] = {
    "bash": BashComplete,
    "fish": FishComplete,
    "json": JSONComplete,
    "powershell": PowerShellComplete,
    "zsh": ZshComplete,
}""",
        "JSONComplete registration",
    )

    src = _replace_once(
        src,
        """@t.overload
def get_completion_class(shell: t.Literal["zsh"]) -> type[ZshComplete]: ...""",
        """@t.overload
def get_completion_class(shell: t.Literal["json"]) -> type[JSONComplete]: ...
@t.overload
def get_completion_class(shell: t.Literal["zsh"]) -> type[ZshComplete]: ...""",
        "get_completion_class overload",
    )

    ast.parse(src, filename=str(sc_path))
    sc_path.write_text(src, encoding="utf-8", newline="\n")


# Fix the minor trailing-space anchor in _apply_range_step_validation before saving
_TRANSFORMERS: dict[str, Callable[[Path], None]] = {
    "click-option-help-sections": _apply_help_sections,
    "click-param-mutual-exclusion": _apply_mutual_exclusion,
    "click-group-command-aliases": _apply_group_aliases,
    "click-range-step-validation": _apply_range_step_validation,
    "click-json-completion-adapter": _apply_json_completion,
}


# ---------------------------------------------------------------------------
# Specification & Behavioral Test Generators
# ---------------------------------------------------------------------------


def _build_instruction(plan: FeaturePlan) -> str:
    if plan.task_id == "click-option-help-sections":
        return """# Task: Declarative Option Help Sections (`help_section`)

## Problem Statement
Large Click CLIs often expose dozens of options that become hard to scan inside a single flat `Options:` help block. Extend Click's parameter and help-formatting layer so options can be declaratively assigned to named help sections.

## Requirements
1. **Parameter & Option API (`click.Parameter`, `click.Option`, `@click.option`)**:
   - Accept an optional keyword argument `help_section: str | None = None` (default `None`).
   - Store the normalized section string on `param.help_section`.
   - If `help_section` is passed as an empty or whitespace-only string (e.g. `""` or `"   "`), raise `ValueError`. Leading/trailing whitespace around a non-empty section title must be stripped.
   - Backward compatibility: `Parameter.to_info_dict()` / `Option.to_info_dict()` must keep their exact existing dictionary keys when `help_section` is `None`, and include `"help_section": self.help_section` when set.

2. **Help Rendering (`click.Command.format_options`)**:
   - Options with `help_section is None` continue to render under the standard `"Options"` section (`Options:`) first, preserving existing Click behavior when no options specify `help_section`.
   - Options with a non-empty `help_section` must be grouped into separate `HelpFormatter` sections using `with formatter.section(section_name):` in deterministic first-seen section order, rendered after the standard `"Options"` section.
   - Within each section, options preserve their parameter declaration order.
   - Hidden options (`hidden=True`) must not be rendered, and a section whose options are all hidden must **not** emit an empty section header.
   - Positional `Argument` parameters remain handled by `format_arguments()` and must not be duplicated in `format_options()`.
   - Works identically on `click.Command` and `click.Group` (where custom option sections appear before `Commands:`).

## Constraints
- Do not break any existing Click help formatting, `to_info_dict()`, or test expectations when `help_section` is omitted.
- Implement and verify using Python and `pytest` inside `/app`.
"""
    if plan.task_id == "click-param-mutual-exclusion":
        return """# Task: Declarative Parameter Mutual Exclusion and Dependency Constraints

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
"""
    if plan.task_id == "click-group-command-aliases":
        return """# Task: First-Class Subcommand Aliases on `click.Command` and `click.Group`

## Problem Statement
Extend Click's multi-command routing so subcommands can declare command aliases (such as `co` for `checkout` or `ls` for `list`), with collision validation, canonical dispatch, and help-text integration.

## Requirements
1. **Command & Group Registration (`click.Command`, `click.Group`, `@group.command`)**:
   - `Command.__init__` accepts optional `aliases: Sequence[str] | None = None`, validating that every alias is a non-empty string without leading/trailing whitespace (`ValueError` otherwise), deduplicating while preserving order, and storing `self.aliases: tuple[str, ...]`.
   - `Group.add_command(cmd, name=None, *, aliases=None)` merges `cmd.aliases` and explicit `aliases` (deduplicated) and registers them for that subcommand.
   - `Group.__init__` also indexes aliases from any commands passed via `commands=...`.
   - Raise `ValueError` on collisions:
     - An alias equals the canonical command name.
     - An alias collides with an existing registered command name or with an alias already bound to a different command.
     - A newly added command's canonical name collides with an already registered alias.
   - `Command.to_info_dict()` keeps existing keys unchanged when `self.aliases` is empty, and includes `"aliases": list(self.aliases)` when non-empty.

2. **Dispatch & Help Formatting (`Group.resolve_command`, `Group.format_commands`)**:
   - `Group.resolve_command(ctx, args)` resolves either the canonical command name or any registered alias to `(canonical_name, cmd, args[1:])`, so `ctx.invoked_subcommand`, `sub_ctx.info_name`, and `default_map` lookups use the canonical command name.
   - `ctx.token_normalize_func` applies consistently to alias lookup when an exact match is not found.
   - In `Group.format_commands`, visible commands that have aliases render as `name (alias1, alias2)`, adjusting short-help truncation width accordingly; commands without aliases render identically to baseline Click. Hidden commands remain excluded from help.

## Constraints
- Preserve 100% compatibility with existing `Group`, `CommandCollection`, `chain=True`, and `to_info_dict()` tests when no aliases are used.
- Implement and verify using Python and `pytest` inside `/app`.
"""
    if plan.task_id == "click-range-step-validation":
        return """# Task: Numeric Step & Origin Granularity Validation for `IntRange` and `FloatRange`

## Problem Statement
Extend Click's numeric range types (`IntRange` and `FloatRange`, backed by `_NumberRangeBase`) to enforce discrete step increments relative to a configurable origin, with floating-point precision handling and step-aware clamping.

## Requirements
1. **Range Construction (`IntRange`, `FloatRange`, `_NumberRangeBase`)**:
   - Accept optional keyword parameters `step: int | float | None = None` and `step_origin: int | float | None = None`.
   - Raise `ValueError` if `step` is provided and is not a finite strictly positive number (`step <= 0`, `NaN`, `inf`, or `bool`), or if `step_origin` is non-finite or `bool`.
   - When `step_origin` is `None`, the effective origin defaults to `min` if `min is not None`, otherwise `0`.

2. **Validation, Floating-Point Tolerance & Stepped Clamping (`convert`)**:
   - When `step is None`, behavior must remain identical to baseline Click.
   - When `step is not None`:
     - Within bounds, converted values must satisfy `(value - effective_origin) == k * step` for an integer `k`.
     - `IntRange` uses exact integer arithmetic; `FloatRange` must account for IEEE-754 floating-point representation noise (e.g., `0.3` with `min=0.0, step=0.1` must be accepted, while `0.35` must fail with `BadParameter`).
     - When `clamp=True` and an input falls outside `[min, max]` (or open bounds), clamp into the valid bounds **and** snap to the nearest valid stepped value inside the range bounds (failing with `BadParameter` if no valid stepped value exists within the range).
   - `_describe_range()` leaves its string format unchanged when `step is None`, and appends `, step={self.step}` when `step is not None` (also handling unbounded ranges where both `min` and `max` are `None` with `step` set).
   - `to_info_dict()` keeps existing keys unchanged when `step is None`, and includes `"step"` and `"step_origin"` when `step is not None`.

## Constraints
- Do not introduce top-level imports prohibited by Click's lightweight import test (`tests/test_imports.py`).
- Preserve 100% compatibility with all existing Click `IntRange`, `FloatRange`, and `to_info_dict()` tests.
- Implement and verify using Python and `pytest` inside `/app`.
"""
    if plan.task_id == "click-json-completion-adapter":
        return """# Task: Structured JSON Shell Completion Adapter (`JSONComplete`)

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
"""
    raise ValueError(f"Unknown task_id: {plan.task_id}")


def _build_test_suite(plan: FeaturePlan) -> tuple[str, str]:
    if plan.task_id == "click-option-help-sections":
        filename = "test_feature_option_help_sections.py"
        code = """import pytest
import click
from click.testing import CliRunner


def test_help_section_groups_options_after_default_section():
    @click.command()
    @click.option("--verbose", is_flag=True, help="Enable verbose output.")
    @click.option("--token", help="API token.", help_section="Authentication")
    @click.option("--user", help="Username.", help_section="Authentication")
    @click.option("--format", default="json", help="Output format.", help_section="Output")
    def cli(verbose, token, user, format):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert "Options:" in out
    assert "Authentication:" in out
    assert "Output:" in out
    assert out.index("Options:") < out.index("Authentication:") < out.index("Output:")
    assert out.index("--token") < out.index("--user")


def test_help_section_only_custom_sections_omits_empty_options():
    @click.command(add_help_option=False)
    @click.option("--endpoint", help="Endpoint URL.", help_section="Connection")
    def cli(endpoint):
        pass

    out = cli.get_help(click.Context(cli))
    assert "Options:" not in out
    assert "Connection:" in out
    assert "--endpoint" in out


def test_help_section_strips_whitespace_and_rejects_blank():
    opt = click.Option(["--key"], help_section="  Security  ")
    assert opt.help_section == "Security"

    with pytest.raises(ValueError):
        click.Option(["--bad"], help_section="")

    with pytest.raises(ValueError):
        click.Option(["--bad2"], help_section="   \\t  ")


def test_help_section_hidden_options_do_not_emit_empty_section():
    @click.command()
    @click.option("--secret", hidden=True, help_section="Internal", help="Secret flag.")
    @click.option("--normal", help="Normal flag.")
    def cli(secret, normal):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "Internal:" not in res.output
    assert "--secret" not in res.output
    assert "Options:" in res.output


def test_help_section_to_info_dict_backward_compat_and_present():
    plain = click.Option(["--plain"])
    assert "help_section" not in plain.to_info_dict()

    sectioned = click.Option(["--token"], help_section="Auth")
    assert sectioned.to_info_dict()["help_section"] == "Auth"


def test_help_section_on_group_renders_before_commands():
    @click.group()
    @click.option("--profile", help="Auth profile.", help_section="Auth")
    def grp(profile):
        pass

    @grp.command()
    def status():
        pass

    res = CliRunner().invoke(grp, ["--help"])
    assert res.exit_code == 0
    assert "Options:" in res.output
    assert "Auth:" in res.output
    assert "Commands:" in res.output
    assert res.output.index("Options:") < res.output.index("Auth:") < res.output.index("Commands:")


def test_help_section_interleaved_declaration_order_preserved():
    @click.command()
    @click.option("--a1", help="First A", help_section="Alpha")
    @click.option("--b1", help="First B", help_section="Beta")
    @click.option("--a2", help="Second A", help_section="Alpha")
    def cli(a1, b1, a2):
        pass

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    out = res.output
    assert out.index("Alpha:") < out.index("Beta:")
    assert out.index("--a1") < out.index("--a2") < out.index("Beta:")
"""
        return filename, code

    if plan.task_id == "click-param-mutual-exclusion":
        filename = "test_feature_param_mutual_exclusion.py"
        code = """import pytest
import click
from click.testing import CliRunner


def test_mutual_exclusion_rejects_conflicting_cli_options():
    @click.command()
    @click.option("--json", "as_json", is_flag=True, mutually_exclusive_with=["as_yaml"])
    @click.option("--yaml", "as_yaml", is_flag=True)
    def export(as_json, as_yaml):
        click.echo(f"{as_json}:{as_yaml}")

    runner = CliRunner()
    ok = runner.invoke(export, ["--json"])
    assert ok.exit_code == 0
    assert ok.output.strip() == "True:False"

    bad = runner.invoke(export, ["--json", "--yaml"])
    assert bad.exit_code == 2
    assert "cannot be used together" in bad.output
    assert "--json" in bad.output
    assert "--yaml" in bad.output


def test_mutual_exclusion_ignores_unset_bool_defaults():
    @click.command()
    @click.option("--fast", is_flag=True, default=False, mutually_exclusive_with=["thorough"])
    @click.option("--thorough", is_flag=True, default=False, mutually_exclusive_with=["fast"])
    def run(fast, thorough):
        click.echo("ok")

    res = CliRunner().invoke(run, [])
    assert res.exit_code == 0
    assert res.output.strip() == "ok"


def test_mutual_exclusion_detects_envvar_conflict_with_cli():
    @click.command()
    @click.option("--token", envvar="API_TOKEN", mutually_exclusive_with=["keyfile"])
    @click.option("--keyfile")
    def auth(token, keyfile):
        click.echo("authed")

    runner = CliRunner()
    res = runner.invoke(auth, ["--keyfile", "id.pem"], env={"API_TOKEN": "secret"})
    assert res.exit_code == 2
    assert "cannot be used together" in res.output


def test_mutual_exclusion_detects_default_map_conflict():
    @click.command()
    @click.option("--local", is_flag=True, mutually_exclusive_with=["remote"])
    @click.option("--remote")
    def deploy(local, remote):
        click.echo("deployed")

    runner = CliRunner()
    res = runner.invoke(
        deploy,
        ["--local"],
        default_map={"remote": "prod.example.com"},
    )
    assert res.exit_code == 2
    assert "cannot be used together" in res.output


def test_requires_constraint_enforces_companion_param():
    @click.command()
    @click.option("--ssl-cert", requires=["ssl_key"])
    @click.option("--ssl-key")
    def serve(ssl_cert, ssl_key):
        click.echo(f"{ssl_cert}:{ssl_key}")

    runner = CliRunner()
    # Neither provided -> valid
    assert runner.invoke(serve, []).exit_code == 0

    # Cert without key -> fails
    bad = runner.invoke(serve, ["--ssl-cert", "cert.pem"])
    assert bad.exit_code == 2
    assert "requires" in bad.output
    assert "--ssl-key" in bad.output

    # Both provided -> valid
    good = runner.invoke(serve, ["--ssl-cert", "cert.pem", "--ssl-key", "key.pem"])
    assert good.exit_code == 0
    assert good.output.strip() == "cert.pem:key.pem"


def test_self_or_contradictory_or_unknown_constraints_raise_value_error():
    with pytest.raises(ValueError):
        click.Option(["--a"], mutually_exclusive_with=["a"])

    with pytest.raises(ValueError):
        click.Option(["--a"], requires=["a"])

    with pytest.raises(ValueError):
        click.Option(["--a"], mutually_exclusive_with=["b"], requires=["b"])

    @click.command()
    @click.option("--a", mutually_exclusive_with=["nonexistent"])
    def bad_cmd(a):
        pass

    with pytest.raises(ValueError):
        bad_cmd.make_context("bad", ["--a", "1"])


def test_help_and_resilient_parsing_skip_constraints():
    @click.command()
    @click.option("--cert", requires=["key"])
    @click.option("--key")
    def cmd(cert, key):
        pass

    res = CliRunner().invoke(cmd, ["--help"])
    assert res.exit_code == 0

    ctx = cmd.make_context("cmd", ["--cert", "c.pem"], resilient_parsing=True)
    assert ctx.params["cert"] == "c.pem"


def test_constraints_to_info_dict_only_when_non_empty():
    plain = click.Option(["--plain"])
    assert "mutually_exclusive_with" not in plain.to_info_dict()
    assert "requires" not in plain.to_info_dict()

    constrained = click.Option(
        ["--a"], mutually_exclusive_with=["b"], requires=["c"]
    )
    info = constrained.to_info_dict()
    assert info["mutually_exclusive_with"] == ["b"]
    assert info["requires"] == ["c"]
"""
        return filename, code

    if plan.task_id == "click-group-command-aliases":
        filename = "test_feature_group_command_aliases.py"
        code = """import pytest
import click
from click.testing import CliRunner


def test_group_resolves_aliases_to_canonical_command():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["co", "chk"])
    @click.argument("branch")
    @click.pass_context
    def checkout(ctx, branch):
        click.echo(f"{ctx.info_name}:{ctx.command_path}:{branch}")

    runner = CliRunner()
    for token in ("checkout", "co", "chk"):
        res = runner.invoke(cli, [token, "main"])
        assert res.exit_code == 0
        assert res.output.strip() == "checkout:cli checkout:main"


def test_group_add_command_merges_and_init_indexes_aliases():
    @click.command(aliases=["ls"])
    def list_items():
        click.echo("listed")

    grp = click.Group("app", commands=[list_items])
    assert CliRunner().invoke(grp, ["ls"]).output.strip() == "listed"

    @click.command()
    def deploy():
        click.echo("deployed")

    grp.add_command(deploy, name="deploy", aliases=["dep", "d"])
    assert CliRunner().invoke(grp, ["dep"]).output.strip() == "deployed"
    assert CliRunner().invoke(grp, ["d"]).output.strip() == "deployed"


def test_group_help_displays_aliases_and_preserves_plain_commands():
    @click.group()
    def cli():
        pass

    @cli.command(aliases=["st", "s"])
    def status():
        \"\"\"Show working status.\"\"\"

    @cli.command()
    def build():
        \"\"\"Build project.\"\"\"

    @cli.command(hidden=True, aliases=["sec"])
    def secret():
        \"\"\"Hidden command.\"\"\"

    res = CliRunner().invoke(cli, ["--help"])
    assert res.exit_code == 0
    assert "status (st, s)" in res.output
    assert "build" in res.output
    assert "build (" not in res.output
    assert "secret" not in res.output
    assert "sec" not in res.output


def test_alias_collision_and_invalid_alias_validation():
    with pytest.raises(ValueError):
        click.Command("run", aliases=[""])

    with pytest.raises(ValueError):
        click.Command("run", aliases=[" bad "])

    @click.group()
    def cli():
        pass

    @cli.command(aliases=["r"])
    def run():
        pass

    @cli.command()
    def build():
        pass

    with pytest.raises(ValueError):
        cli.add_command(click.Command("self"), aliases=["self"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("other"), aliases=["build"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("another"), aliases=["r"])

    with pytest.raises(ValueError):
        cli.add_command(click.Command("r"))


def test_alias_respects_token_normalize_func_and_default_map():
    @click.group(context_settings={"token_normalize_func": str.lower})
    def cli():
        pass

    @cli.command(aliases=["rm"])
    @click.option("--force", is_flag=True)
    def remove(force):
        click.echo(f"remove:{force}")

    res = CliRunner().invoke(
        cli,
        ["RM"],
        default_map={"remove": {"force": True}},
    )
    assert res.exit_code == 0
    assert res.output.strip() == "remove:True"


def test_command_aliases_to_info_dict():
    plain = click.Command("plain")
    assert "aliases" not in plain.to_info_dict(click.Context(plain))

    aliased = click.Command("deploy", aliases=["d", "dep"])
    assert aliased.to_info_dict(click.Context(aliased))["aliases"] == ["d", "dep"]
"""
        return filename, code

    if plan.task_id == "click-range-step-validation":
        filename = "test_feature_range_step_validation.py"
        code = """import pytest
import click
from click.testing import CliRunner


def test_int_range_step_validation_with_min_origin():
    r = click.IntRange(0, 10, step=2)
    assert r.convert("0", None, None) == 0
    assert r.convert("4", None, None) == 4
    assert r.convert("10", None, None) == 10

    with pytest.raises(click.BadParameter, match="step"):
        r.convert("3", None, None)


def test_int_range_step_with_custom_origin_and_unbounded():
    r = click.IntRange(step=5, step_origin=2)
    assert r.convert("2", None, None) == 2
    assert r.convert("7", None, None) == 7
    assert r.convert("-3", None, None) == -3

    with pytest.raises(click.BadParameter):
        r.convert("5", None, None)


def test_float_range_step_handles_ieee754_precision():
    r = click.FloatRange(0.0, 1.0, step=0.1)
    assert r.convert("0.0", None, None) == pytest.approx(0.0)
    assert r.convert("0.3", None, None) == pytest.approx(0.3)
    assert r.convert("0.7", None, None) == pytest.approx(0.7)

    with pytest.raises(click.BadParameter):
        r.convert("0.35", None, None)


def test_step_clamping_snaps_to_valid_stepped_bound():
    r_int = click.IntRange(0, 10, step=3, clamp=True)
    assert r_int.convert("-5", None, None) == 0
    assert r_int.convert("15", None, None) == 9

    r_open = click.IntRange(0, 10, min_open=True, max_open=True, step=3, clamp=True)
    assert r_open.convert("0", None, None) == 3
    assert r_open.convert("10", None, None) == 9

    r_float = click.FloatRange(0.0, 1.0, step=0.3, clamp=True)
    assert r_float.convert("2.0", None, None) == pytest.approx(0.9)

    r_impossible = click.IntRange(1, 2, min_open=True, max_open=True, step=5, clamp=True)
    with pytest.raises(click.BadParameter):
        r_impossible.convert("10", None, None)


def test_invalid_step_or_origin_raises_value_error():
    for bad in (0, -2, float("nan"), float("inf"), True):
        with pytest.raises(ValueError):
            click.IntRange(0, 10, step=bad)

    for bad_origin in (float("nan"), float("inf"), False):
        with pytest.raises(ValueError):
            click.FloatRange(0.0, 1.0, step=0.5, step_origin=bad_origin)


def test_describe_range_and_to_info_dict_and_cli_integration():
    plain = click.IntRange(0, 10)
    assert plain._describe_range() == "0<=x<=10"
    assert "step" not in plain.to_info_dict()

    stepped = click.IntRange(2, 10, step=2)
    assert stepped._describe_range() == "2<=x<=10, step=2"
    info = stepped.to_info_dict()
    assert info["step"] == 2
    assert info["step_origin"] == 2

    unbounded = click.IntRange(step=4)
    assert unbounded._describe_range() == "x, step=4"

    @click.command()
    @click.option("--workers", type=click.IntRange(2, 16, step=2))
    def run(workers):
        click.echo(str(workers))

    runner = CliRunner()
    assert runner.invoke(run, ["--workers", "6"]).output.strip() == "6"
    bad = runner.invoke(run, ["--workers", "5"])
    assert bad.exit_code == 2
"""
        return filename, code

    if plan.task_id == "click-json-completion-adapter":
        filename = "test_feature_json_completion_adapter.py"
        code = """import json
import click
import click.shell_completion as sc
from click.shell_completion import CompletionItem, get_completion_class, shell_complete


def _sample_cli():
    @click.group()
    @click.option("--verbose", is_flag=True, help="Verbose logging.")
    def app(verbose):
        pass

    @app.command()
    @click.option(
        "--format",
        type=click.Choice(["json", "yaml"]),
        help="Output format.",
    )
    def export(format):
        \"\"\"Export dataset.\"\"\"

    @app.command(hidden=True)
    def hidden_cmd():
        pass

    return app


def test_json_complete_registered_and_metadata():
    JSONComplete = getattr(sc, "JSONComplete")
    cls = get_completion_class("json")
    assert cls is JSONComplete
    assert cls.name == "json"


def test_json_complete_subcommands_payload(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app ")
    monkeypatch.setenv("COMP_CWORD", "1")
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())

    assert payload["prog_name"] == "app"
    assert payload["incomplete"] == ""
    values = [c["value"] for c in payload["completions"]]
    assert values == ["export"]
    assert payload["completions"][0]["type"] == "plain"
    assert payload["completions"][0]["help"] == "Export dataset."


def test_json_complete_options_and_choice_values(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app export --")
    monkeypatch.setenv("COMP_CWORD", "2")
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())
    values = [c["value"] for c in payload["completions"]]
    assert "--format" in values
    assert "--help" in values

    monkeypatch.setenv("COMP_WORDS", "app export --format ")
    monkeypatch.setenv("COMP_CWORD", "3")
    payload2 = json.loads(comp.complete())
    assert [c["value"] for c in payload2["completions"]] == ["json", "yaml"]


def test_json_format_completion_preserves_custom_meta():
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")

    plain = json.loads(comp.format_completion(CompletionItem("run", type="plain", help="Run task")))
    assert plain == {"value": "run", "type": "plain", "help": "Run task"}
    assert "meta" not in plain

    with_meta = json.loads(
        comp.format_completion(
            CompletionItem("cfg.yaml", type="file", help="Config", priority=10)
        )
    )
    assert with_meta == {
        "value": "cfg.yaml",
        "type": "file",
        "help": "Config",
        "meta": {"priority": 10},
    }


def test_shell_complete_entrypoint_json_complete_and_source(monkeypatch, capsys):
    cli = _sample_cli()
    monkeypatch.setenv("COMP_WORDS", "app ex")
    monkeypatch.setenv("COMP_CWORD", "1")
    rc = shell_complete(cli, {}, "app", "_APP_COMPLETE", "json_complete")
    assert rc == 0
    captured = capsys.readouterr()
    data = json.loads(captured.out)
    assert data["incomplete"] == "ex"
    assert [c["value"] for c in data["completions"]] == ["export"]

    rc_src = shell_complete(cli, {}, "app", "_APP_COMPLETE", "json_source")
    assert rc_src == 0
    src_out = capsys.readouterr().out
    assert "app" in src_out
    assert "_APP_COMPLETE" in src_out


def test_json_complete_handles_empty_comp_words(monkeypatch):
    JSONComplete = getattr(sc, "JSONComplete")
    cli = _sample_cli()
    monkeypatch.delenv("COMP_WORDS", raising=False)
    monkeypatch.delenv("COMP_CWORD", raising=False)
    comp = JSONComplete(cli, {}, "app", "_APP_COMPLETE")
    payload = json.loads(comp.complete())
    assert [c["value"] for c in payload["completions"]] == ["export"]
"""
        return filename, code

    raise ValueError(f"Unknown task_id: {plan.task_id}")


def _patch_diff_stats(patch_text: str) -> dict[str, int]:
    files = 0
    added = 0
    removed = 0
    for line in patch_text.splitlines():
        if line.startswith("diff --git "):
            files += 1
        elif line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return {"files_changed": files, "lines_added": added, "lines_removed": removed}


def _collect_feature_test_node_ids(
    worktree: Path, test_filename: str, test_code: str, python_exe: str
) -> list[str]:
    """Run pytest --collect-only inside patched worktree to get exact node IDs."""
    test_path = worktree / "tests" / test_filename
    test_path.write_text(test_code, encoding="utf-8", newline="\n")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(worktree / "src")
    res = subprocess.run(
        [python_exe, "-m", "pytest", "--collect-only", "-q", f"tests/{test_filename}"],
        cwd=str(worktree),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Failed collecting feature test IDs:\n{res.stdout}\n{res.stderr}")
    nodes = [
        line.strip()
        for line in res.stdout.splitlines()
        if "::" in line and not line.strip().startswith(("=", "<"))
    ]
    test_path.unlink(missing_ok=True)
    return nodes


def _call_llm_provider(
    provider: str, plan: FeaturePlan, repo_context: str
) -> dict[str, str]:
    """Optional live LLM synthesis backend using environment API keys."""
    prompt = (
        "You are generating a Harbor coding feature-development task on pallets/click.\n"
        f"Feature Plan:\n{plan.model_dump_json(indent=2)}\n\n"
        "Constraints:\n"
        "- Do NOT leak internal helper names or file paths in instruction_md.\n"
        "- Return JSON with keys: instruction_md, file_path, updated_content, test_code.\n\n"
        f"Context:\n{repo_context[:14000]}"
    )
    if provider == "anthropic":
        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json={
                "model": os.environ.get("BENCHMARKFORGE_MODEL", "claude-sonnet-4-6"),
                "max_tokens": 4096,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=90,
        )
        resp.raise_for_status()
        text = resp.json()["content"][0]["text"]
        return json.loads(text)

    if provider == "openai":
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is not set.")
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.environ.get("BENCHMARKFORGE_MODEL", "gpt-4.1"),
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=90,
        )
        resp.raise_for_status()
        return json.loads(resp.json()["choices"][0]["message"]["content"])

    if provider == "gemini":
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY is not set.")
        model = os.environ.get("BENCHMARKFORGE_MODEL", "gemini-2.5-pro")
        resp = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json"},
            },
            timeout=90,
        )
        resp.raise_for_status()
        return json.loads(
            resp.json()["candidates"][0]["content"]["parts"][0]["text"]
        )

    raise ValueError(f"Unsupported LLM provider: {provider}")


def synthesize_task(
    *,
    plan: FeaturePlan,
    baseline: RepoBaseline,
    provider: str = "auto",
    python_exe: str | None = None,
) -> SynthesizedTaskArtifacts:
    """Synthesize instruction.md, real git-diff patch, and pytest feature suite."""
    py = python_exe or sys.executable
    resolved_provider = provider
    if provider == "auto":
        if os.environ.get("ANTHROPIC_API_KEY"):
            resolved_provider = "anthropic"
        elif os.environ.get("OPENAI_API_KEY"):
            resolved_provider = "openai"
        elif os.environ.get("GEMINI_API_KEY"):
            resolved_provider = "gemini"
        else:
            resolved_provider = "ast-blueprint"

    base_repo = Path(baseline.local_path)
    with tempfile.TemporaryDirectory(prefix=f"bf_synth_{plan.task_id}_") as tmp:
        worktree = Path(tmp) / "repo"
        subprocess.run(
            ["git", "clone", "--quiet", str(base_repo), str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", baseline.base_commit],
            cwd=str(worktree),
            check=True,
            capture_output=True,
        )

        if resolved_provider == "ast-blueprint":
            transformer = _TRANSFORMERS[plan.task_id]
            transformer(worktree)
            instruction_md = _build_instruction(plan)
            test_filename, test_code = _build_test_suite(plan)
        else:
            # Live LLM mode with AST verification and git-diff generation
            ctx_chunks = [
                f"### {m}\n{(worktree / m).read_text(encoding='utf-8')[:12000]}"
                for m in plan.target_modules
            ]
            llm_out = _call_llm_provider(resolved_provider, plan, "\n\n".join(ctx_chunks))
            target_file = worktree / llm_out["file_path"]
            ast.parse(llm_out["updated_content"], filename=str(target_file))
            target_file.write_text(llm_out["updated_content"], encoding="utf-8", newline="\n")
            instruction_md = llm_out["instruction_md"]
            test_filename = f"test_feature_{plan.task_id.replace('-', '_')}.py"
            test_code = llm_out["test_code"]

        diff_res = subprocess.run(
            ["git", "diff", "--no-color"],
            cwd=str(worktree),
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        reference_patch = diff_res.stdout
        if not reference_patch.strip():
            raise RuntimeError(f"Generated empty git diff for {plan.task_id}")

        f2p_ids = _collect_feature_test_node_ids(worktree, test_filename, test_code, py)

    return SynthesizedTaskArtifacts(
        task_id=plan.task_id,
        plan=plan,
        provider=resolved_provider,
        instruction_md=instruction_md,
        reference_patch=reference_patch,
        test_filename=test_filename,
        test_code=test_code,
        fail_to_pass_ids=f2p_ids,
        pass_to_pass_ids=baseline.pass_to_pass_tests,
        patch_stats=_patch_diff_stats(reference_patch),
    )
