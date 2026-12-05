# Task: First-Class Subcommand Aliases on `click.Command` and `click.Group`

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
