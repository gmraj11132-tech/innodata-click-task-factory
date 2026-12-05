"""Unit tests for Harbor v0.25.0 package assembly and compliance checks."""

from pathlib import Path
from benchmarkforge.models import FeaturePlan, RepoBaseline, SynthesizedTaskArtifacts
from benchmarkforge.packager import package_harbor_task


def test_package_harbor_task_passes_harbor_schema_and_lint(tmp_path: Path):
    plan = FeaturePlan(
        task_id="sample-harbor-task",
        title="Sample Feature Task",
        axis="Axis X",
        difficulty="medium",
        target_modules=["src/click/core.py"],
        target_symbols=["Command.format_options"],
        new_public_identifiers=["sample_opt"],
        summary="Summary",
        rationale="Rationale",
        edge_cases=[],
        forbidden_leak_terms=["_secret_helper"],
    )
    baseline = RepoBaseline(
        repo_url="https://github.com/pallets/click",
        repo_name="pallets/click",
        local_path=str(tmp_path),
        base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
        tag_or_ref="8.5.1",
        is_clean=True,
        python_version="Python 3.12.15",
        total_source_files=1,
        total_source_loc=10,
        pass_to_pass_tests=["tests/test_basic.py::test_ensure_string"],
        baseline_passed=1,
        baseline_skipped=0,
        baseline_xfailed=0,
        baseline_failed=0,
        baseline_duration_sec=0.1,
    )
    artifacts = SynthesizedTaskArtifacts(
        task_id="sample-harbor-task",
        plan=plan,
        provider="ast-blueprint",
        instruction_md="# Feature Specification\nImplement `sample_opt`.\n",
        reference_patch="diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n@@ -1 +1 @@\n-a=1\n+a=2\n",
        test_filename="test_feature_sample.py",
        test_code="def test_behavior():\n    assert True\n",
        fail_to_pass_ids=["tests/test_feature_sample.py::test_behavior"],
        pass_to_pass_ids=baseline.pass_to_pass_tests,
    )

    task_dir, compliance = package_harbor_task(
        artifacts=artifacts,
        baseline=baseline,
        output_root=tmp_path / "out",
    )

    assert compliance.config_valid is True
    assert compliance.is_valid_dir is True
    assert compliance.anti_leakage.passed is True
    assert compliance.lint_findings == []
    assert (task_dir / "tests" / "fail_to_pass.json").exists()
    assert (task_dir / "tests" / "pass_to_pass.json").exists()
    assert (task_dir / "solution" / "reference.patch").exists()
    # Ensure LF line endings on shell scripts for Linux Docker execution
    assert b"\r\n" not in (task_dir / "solution" / "solve.sh").read_bytes()
    assert b"\r\n" not in (task_dir / "tests" / "test.sh").read_bytes()
