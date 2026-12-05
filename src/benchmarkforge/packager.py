"""Stage 4: Harbor v0.25.x Task Package Assembler, Anti-Leakage Guard & Linter."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from harbor import __version__ as HARBOR_VERSION
from harbor.lint.models import DEFAULT_RULES, LintConfig
from harbor.lint.task import lint_task
from harbor.models.task.config import TaskConfig
from harbor.models.task.task import Task

from benchmarkforge.models import (
    AntiLeakageResult,
    HarborComplianceResult,
    RepoBaseline,
    SynthesizedTaskArtifacts,
)


def check_anti_leakage(artifacts: SynthesizedTaskArtifacts) -> AntiLeakageResult:
    """Verify instruction.md does not leak solution files, patches, or private internals."""
    text = artifacts.instruction_md
    violations: list[str] = []

    for term in artifacts.plan.forbidden_leak_terms:
        if term in text:
            violations.append(f"Forbidden internal/solution leak term found: {term!r}")

    if "diff --git" in text or "@@ -" in text:
        violations.append("Unified diff patch markers detected in instruction.md.")

    if artifacts.test_filename in text:
        violations.append(
            f"Test filename {artifacts.test_filename!r} leaked in instruction.md."
        )

    for node_id in artifacts.fail_to_pass_ids:
        fn_name = node_id.split("::")[-1]
        if fn_name in text:
            violations.append(f"Test function name {fn_name!r} leaked in instruction.md.")

    return AntiLeakageResult(passed=len(violations) == 0, violations=violations)


def _write_lf(path: Path, content: str) -> None:
    """Write text with POSIX LF line endings for Linux Docker container compatibility."""
    path.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    path.write_bytes(normalized.encode("utf-8"))


def _build_task_toml(
    artifacts: SynthesizedTaskArtifacts,
    baseline: RepoBaseline,
    author_name: str,
    author_email: str,
) -> str:
    plan = artifacts.plan
    keywords_json = json.dumps(
        ["pallets/click", "feature-development", plan.task_id, plan.axis.split(":")[0].lower()]
    )
    return f"""schema_version = "1.4"

[task]
name = "innodata-factory/{plan.task_id}"
version = "1.0.0"
description = {json.dumps(plan.title)}
keywords = {keywords_json}

[[task.authors]]
name = {json.dumps(author_name)}
email = {json.dumps(author_email)}

[metadata]
repository = {json.dumps(baseline.repo_url)}
repo_name = {json.dumps(baseline.repo_name)}
base_commit = {json.dumps(baseline.base_commit)}
base_ref = {json.dumps(baseline.tag_or_ref)}
language = "python"
license = "BSD-3-Clause"
category = "feature-development"
difficulty = {json.dumps(plan.difficulty)}
axis = {json.dumps(plan.axis)}
synthesizer_provider = {json.dumps(artifacts.provider)}
new_public_identifiers = {json.dumps(plan.new_public_identifiers)}
target_modules = {json.dumps(plan.target_modules)}

[metadata.harbor.lint]
ignore = ["shared-verifier", "unpinned-image"]

[verifier]
timeout_sec = 300.0

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
cpus = 2
memory_mb = 2048
storage_mb = 4096
network_mode = "no-network"
workdir = "/app"
os = "linux"
"""


def _build_dockerfile(baseline: RepoBaseline) -> str:
    return f"""FROM python:3.12.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \\
    PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \\
        git \\
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git clone {baseline.repo_url}.git /app \\
    && git checkout {baseline.base_commit}

RUN pip install --no-cache-dir -e . pytest==9.2.0
"""


def _build_solve_sh() -> str:
    return """#!/bin/bash
set -euo pipefail

cd /app
git apply --check /solution/reference.patch
git apply /solution/reference.patch
"""


def _build_test_sh() -> str:
    return """#!/bin/bash
set -u

mkdir -p /logs/verifier
cd /app
python /tests/verify_reward.py
"""


def _build_verify_reward_py(test_filename: str) -> str:
    return f"""\"\"\"Harbor verifier runner implementing the Innodata validation reward contract.\"\"\"

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

APP_DIR = Path(os.environ.get("HARBOR_APP_DIR", "/app"))
TESTS_DIR = Path(os.environ.get("HARBOR_TESTS_DIR", "/tests"))
LOG_DIR = Path(os.environ.get("HARBOR_VERIFIER_LOG_DIR", "/logs/verifier"))
FEATURE_TEST_FILE = {json.dumps(test_filename)}


def _run_pytest(target_args: list[str], cwd: Path) -> tuple[int, str]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(cwd / "src")
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", *target_args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode, proc.stdout + "\\n" + proc.stderr


def _parse_summary(output: str) -> dict[str, int]:
    def _count(label: str) -> int:
        matches = re.findall(rf"(\\d+)\\s+{{label}}\\b", output)
        return int(matches[-1]) if matches else 0

    return {{
        "passed": _count("passed"),
        "failed": _count("failed"),
        "errors": _count("error"),
        "skipped": _count("skipped"),
        "xfailed": _count("xfailed"),
    }}


def main() -> int:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    f2p_expected = json.loads((TESTS_DIR / "fail_to_pass.json").read_text(encoding="utf-8"))
    p2p_expected = json.loads((TESTS_DIR / "pass_to_pass.json").read_text(encoding="utf-8"))

    # 1. Run new feature tests (fail_to_pass)
    feature_test_path = TESTS_DIR / FEATURE_TEST_FILE
    f2p_rc, f2p_out = _run_pytest([str(feature_test_path), "-v", "--tb=short"], cwd=APP_DIR)
    f2p_counts = _parse_summary(f2p_out)

    # 2. Run baseline regression suite (pass_to_pass)
    # In fast local mode HARBOR_REGRESSION_FAST=1 can run a targeted slice,
    # while inside Docker / full verification all baseline tests run.
    reg_target = os.environ.get("HARBOR_REGRESSION_TARGET", "tests")
    p2p_rc, p2p_out = _run_pytest([reg_target, "-q"], cwd=APP_DIR)
    p2p_counts = _parse_summary(p2p_out)

    regression_ok = (
        p2p_rc == 0
        and p2p_counts["failed"] == 0
        and p2p_counts["errors"] == 0
    )

    f2p_total = max(len(f2p_expected), f2p_counts["passed"] + f2p_counts["failed"] + f2p_counts["errors"])
    if not regression_ok:
        reward = 0.0
    elif f2p_rc == 0 and f2p_counts["failed"] == 0 and f2p_counts["errors"] == 0 and f2p_counts["passed"] > 0:
        reward = 1.0
    elif f2p_total > 0:
        reward = round(f2p_counts["passed"] / f2p_total, 4)
    else:
        reward = 0.0

    (LOG_DIR / "reward.txt").write_text(f"{{reward}}\\n", encoding="utf-8")
    details = {{
        "reward": reward,
        "regression_ok": regression_ok,
        "fail_to_pass_expected_count": len(f2p_expected),
        "pass_to_pass_expected_count": len(p2p_expected),
        "fail_to_pass_counts": f2p_counts,
        "pass_to_pass_counts": p2p_counts,
        "f2p_returncode": f2p_rc,
        "p2p_returncode": p2p_rc,
    }}
    (LOG_DIR / "reward_details.json").write_text(
        json.dumps(details, indent=2) + "\\n", encoding="utf-8"
    )
    (LOG_DIR / "feature_pytest.log").write_text(f2p_out, encoding="utf-8")
    (LOG_DIR / "regression_pytest.log").write_text(p2p_out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


def package_harbor_task(
    *,
    artifacts: SynthesizedTaskArtifacts,
    baseline: RepoBaseline,
    output_root: Path,
    author_name: str = "BenchmarkForge AI",
    author_email: str = "gmraj11132@gmail.com",
) -> tuple[Path, HarborComplianceResult]:
    """Write a complete Harbor v0.25.x task package and validate via Harbor APIs."""
    task_dir = (output_root / artifacts.task_id).resolve()
    task_dir.mkdir(parents=True, exist_ok=True)

    _write_lf(task_dir / "instruction.md", artifacts.instruction_md)
    _write_lf(
        task_dir / "task.toml",
        _build_task_toml(artifacts, baseline, author_name, author_email),
    )
    _write_lf(task_dir / "environment" / "Dockerfile", _build_dockerfile(baseline))
    _write_lf(task_dir / "solution" / "reference.patch", artifacts.reference_patch)
    _write_lf(task_dir / "solution" / "solve.sh", _build_solve_sh())
    _write_lf(task_dir / "tests" / "test.sh", _build_test_sh())
    _write_lf(
        task_dir / "tests" / "verify_reward.py",
        _build_verify_reward_py(artifacts.test_filename),
    )
    _write_lf(task_dir / "tests" / artifacts.test_filename, artifacts.test_code)
    _write_lf(
        task_dir / "tests" / "fail_to_pass.json",
        json.dumps(artifacts.fail_to_pass_ids, indent=2) + "\n",
    )
    _write_lf(
        task_dir / "tests" / "pass_to_pass.json",
        json.dumps(artifacts.pass_to_pass_ids, indent=2) + "\n",
    )

    anti_leakage = check_anti_leakage(artifacts)

    # Validate directly against Harbor v0.25.0 Python classes and linter
    config_valid = False
    is_valid = False
    lint_dicts: list[dict[str, Any]] = []

    try:
        TaskConfig.model_validate_toml((task_dir / "task.toml").read_text(encoding="utf-8"))
        config_valid = True
    except Exception as exc:
        lint_dicts.append({"rule": "config-validation-error", "message": str(exc)})

    try:
        is_valid = Task.is_valid_dir(task_dir)
        Task(task_dir)
    except Exception as exc:
        is_valid = False
        lint_dicts.append({"rule": "task-load-error", "message": str(exc)})

    lint_cfg = LintConfig(ignore=["shared-verifier", "unpinned-image"])
    selected_rules = lint_cfg.apply(set(DEFAULT_RULES))
    findings = lint_task(task_dir, selected_rules=selected_rules)
    for f in findings:
        lint_dicts.append(
            {
                "rule": str(f.rule),
                "path": f.path,
                "line": f.line,
                "message": f.message,
            }
        )

    return task_dir, HarborComplianceResult(
        task_id=artifacts.task_id,
        task_dir=str(task_dir),
        harbor_version=HARBOR_VERSION,
        is_valid_dir=is_valid,
        config_valid=config_valid,
        lint_findings=lint_dicts,
        anti_leakage=anti_leakage,
    )
