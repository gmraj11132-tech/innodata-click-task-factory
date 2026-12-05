# Task: Declarative Option Help Sections (`help_section`)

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
