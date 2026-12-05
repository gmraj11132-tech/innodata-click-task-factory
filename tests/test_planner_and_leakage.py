"""Unit tests for orthogonal variation planning and anti-leakage checks."""

from benchmarkforge.models import (
    FeaturePlan,
    ModuleCartography,
    RepoBaseline,
    SymbolInfo,
    SynthesizedTaskArtifacts,
)
from benchmarkforge.packager import check_anti_leakage
from benchmarkforge.planner import plan_feature_variations


def _mock_baseline(extra_identifiers: list[str] | None = None) -> RepoBaseline:
    core_syms = [
        SymbolInfo(kind="method", name="__init__", qualname="Parameter.__init__", lineno=1, end_lineno=2, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="__init__", qualname="Option.__init__", lineno=3, end_lineno=4, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="format_options", qualname="Command.format_options", lineno=5, end_lineno=6, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="parse_args", qualname="Command.parse_args", lineno=7, end_lineno=8, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="__init__", qualname="Command.__init__", lineno=9, end_lineno=10, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="__init__", qualname="Group.__init__", lineno=11, end_lineno=12, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="add_command", qualname="Group.add_command", lineno=13, end_lineno=14, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="resolve_command", qualname="Group.resolve_command", lineno=15, end_lineno=16, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="format_commands", qualname="Group.format_commands", lineno=17, end_lineno=18, signature="(self)", has_docstring=True),
    ]
    types_syms = [
        SymbolInfo(kind="method", name="__init__", qualname="_NumberRangeBase.__init__", lineno=1, end_lineno=2, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="convert", qualname="_NumberRangeBase.convert", lineno=3, end_lineno=4, signature="(self)", has_docstring=True),
        SymbolInfo(kind="method", name="_describe_range", qualname="_NumberRangeBase._describe_range", lineno=5, end_lineno=6, signature="(self)", has_docstring=True),
        SymbolInfo(kind="class", name="IntRange", qualname="IntRange", lineno=7, end_lineno=8, signature="(...)", has_docstring=True),
        SymbolInfo(kind="class", name="FloatRange", qualname="FloatRange", lineno=9, end_lineno=10, signature="(...)", has_docstring=True),
        SymbolInfo(kind="method", name="__init__", qualname="FloatRange.__init__", lineno=11, end_lineno=12, signature="(self)", has_docstring=True),
    ]
    sc_syms = [
        SymbolInfo(kind="class", name="ShellComplete", qualname="ShellComplete", lineno=1, end_lineno=2, signature="(...)", has_docstring=True),
        SymbolInfo(kind="variable", name="_available_shells", qualname="_available_shells", lineno=2, end_lineno=2, signature="var", has_docstring=False),
        SymbolInfo(kind="function", name="get_completion_class", qualname="get_completion_class", lineno=3, end_lineno=4, signature="(shell)", has_docstring=True),
        SymbolInfo(kind="function", name="shell_complete", qualname="shell_complete", lineno=5, end_lineno=6, signature="(cli)", has_docstring=True),
    ]
    return RepoBaseline(
        repo_url="https://github.com/pallets/click",
        repo_name="pallets/click",
        local_path="/tmp/click",
        base_commit="0" * 40,
        tag_or_ref="8.5.1",
        is_clean=True,
        python_version="Python 3.12.15",
        total_source_files=3,
        total_source_loc=100,
        baseline_passed=100,
        baseline_skipped=0,
        baseline_xfailed=0,
        baseline_failed=0,
        baseline_duration_sec=1.0,
        modules=[
            ModuleCartography(rel_path="src/click/core.py", loc=40, symbols=core_syms),
            ModuleCartography(rel_path="src/click/types.py", loc=30, symbols=types_syms),
            ModuleCartography(rel_path="src/click/shell_completion.py", loc=30, symbols=sc_syms),
        ],
        existing_identifiers=extra_identifiers or [],
    )


def test_planner_produces_five_orthogonal_axes():
    plans = plan_feature_variations(_mock_baseline(), count=5)
    assert len(plans) == 5
    assert len({p.axis for p in plans}) == 5
    assert len({p.task_id for p in plans}) == 5


def test_anti_leakage_catches_patch_and_private_symbol_leaks():
    plan = FeaturePlan(
        task_id="demo-task",
        title="Demo",
        axis="Axis 1",
        difficulty="medium",
        target_modules=["src/click/core.py"],
        target_symbols=["Command.format_options"],
        new_public_identifiers=["help_section"],
        summary="Summary",
        rationale="Rationale",
        edge_cases=[],
        forbidden_leak_terms=["_internal_helper", "reference.patch"],
    )
    clean_art = SynthesizedTaskArtifacts(
        task_id="demo-task",
        plan=plan,
        provider="ast-blueprint",
        instruction_md="# Clean Requirement\nImplement `help_section`.",
        reference_patch="diff --git a/x b/x\n",
        test_filename="test_feature_demo.py",
        test_code="def test_ok(): pass\n",
        fail_to_pass_ids=["tests/test_feature_demo.py::test_ok"],
        pass_to_pass_ids=[],
    )
    assert check_anti_leakage(clean_art).passed is True

    leaky_art = clean_art.model_copy(
        update={
            "instruction_md": "Edit using _internal_helper and test_ok and diff --git"
        }
    )
    leak_res = check_anti_leakage(leaky_art)
    assert leak_res.passed is False
    assert len(leak_res.violations) >= 3
