"""Stage 5: Automated Nop / Oracle / Regression / Fractional-Reward Matrix Verifier."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from benchmarkforge.models import RepoBaseline, ValidationOutcome


def _run_verify_in_worktree(
    *,
    base_repo: Path,
    base_commit: str,
    task_dir: Path,
    apply_solution: bool,
    python_exe: str,
    log_subdir: Path,
) -> tuple[float | None, dict]:
    """Run the task's exact tests/verify_reward.py inside an isolated git clone."""
    with tempfile.TemporaryDirectory(prefix="bf_val_") as tmp:
        worktree = Path(tmp) / "app"
        subprocess.run(
            ["git", "clone", "--quiet", str(base_repo), str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", base_commit],
            cwd=str(worktree),
            check=True,
            capture_output=True,
        )

        if apply_solution:
            patch_path = task_dir / "solution" / "reference.patch"
            check_res = subprocess.run(
                ["git", "apply", "--check", str(patch_path)],
                cwd=str(worktree),
                capture_output=True,
                text=True,
            )
            if check_res.returncode != 0:
                raise RuntimeError(f"git apply --check failed: {check_res.stderr}")
            subprocess.run(
                ["git", "apply", str(patch_path)],
                cwd=str(worktree),
                check=True,
                capture_output=True,
            )

        log_subdir.mkdir(parents=True, exist_ok=True)
        env = os.environ.copy()
        env["HARBOR_APP_DIR"] = str(worktree)
        env["HARBOR_TESTS_DIR"] = str(task_dir / "tests")
        env["HARBOR_VERIFIER_LOG_DIR"] = str(log_subdir)

        proc = subprocess.run(
            [python_exe, str(task_dir / "tests" / "verify_reward.py")],
            cwd=str(worktree),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=300,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"verify_reward.py crashed (rc={proc.returncode}):\n{proc.stderr}\n{proc.stdout}"
            )

        reward_txt = log_subdir / "reward.txt"
        details_json = log_subdir / "reward_details.json"
        if not reward_txt.exists() or not details_json.exists():
            return None, {}
        reward = float(reward_txt.read_text(encoding="utf-8").strip())
        details = json.loads(details_json.read_text(encoding="utf-8"))
        return reward, details


def _verify_fractional_and_regression_guard(
    *,
    base_repo: Path,
    base_commit: str,
    task_dir: Path,
    python_exe: str,
) -> tuple[bool, bool]:
    """Verify verify_reward.py computes fractional reward on partial feature pass and 0.0 on regression break."""
    with tempfile.TemporaryDirectory(prefix="bf_frac_") as tmp:
        tmp_path = Path(tmp)
        worktree = tmp_path / "app"
        subprocess.run(
            ["git", "clone", "--quiet", str(base_repo), str(worktree)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "checkout", "--quiet", base_commit],
            cwd=str(worktree),
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "apply", str(task_dir / "solution" / "reference.patch")],
            cwd=str(worktree),
            check=True,
            capture_output=True,
        )

        # Create synthetic tests dir with 1 passing + 1 failing feature test -> fractional reward ~0.5
        synth_tests = tmp_path / "tests_frac"
        synth_tests.mkdir()
        (synth_tests / "verify_reward.py").write_bytes(
            (task_dir / "tests" / "verify_reward.py").read_bytes()
        )
        test_files = list((task_dir / "tests").glob("test_feature_*.py"))
        feat_name = test_files[0].name
        (synth_tests / feat_name).write_text(
            "def test_pass_one():\n    assert True\n\n"
            "def test_fail_one():\n    assert False\n",
            encoding="utf-8",
        )
        (synth_tests / "fail_to_pass.json").write_text(
            json.dumps([f"{feat_name}::test_pass_one", f"{feat_name}::test_fail_one"]),
            encoding="utf-8",
        )
        (synth_tests / "pass_to_pass.json").write_text("[]", encoding="utf-8")

        log_frac = tmp_path / "logs_frac"
        env = os.environ.copy()
        env["HARBOR_APP_DIR"] = str(worktree)
        env["HARBOR_TESTS_DIR"] = str(synth_tests)
        env["HARBOR_VERIFIER_LOG_DIR"] = str(log_frac)
        env["HARBOR_REGRESSION_TARGET"] = "tests/test_basic.py"
        subprocess.run(
            [python_exe, str(synth_tests / "verify_reward.py")],
            cwd=str(worktree),
            env=env,
            check=True,
            capture_output=True,
        )
        frac_val = float((log_frac / "reward.txt").read_text(encoding="utf-8").strip())
        fractional_ok = abs(frac_val - 0.5) < 1e-6

        # Now inject a synthetic regression failure into tests/test_basic.py -> reward MUST drop to 0.0
        (synth_tests / feat_name).write_text(
            "def test_pass_one():\n    assert True\n", encoding="utf-8"
        )
        (synth_tests / "fail_to_pass.json").write_text(
            json.dumps([f"{feat_name}::test_pass_one"]), encoding="utf-8"
        )
        basic_test = worktree / "tests" / "test_basic.py"
        basic_test.write_text(
            basic_test.read_text(encoding="utf-8")
            + "\n\ndef test_synthetic_regression_failure():\n    assert False\n",
            encoding="utf-8",
        )
        log_reg = tmp_path / "logs_reg"
        env["HARBOR_VERIFIER_LOG_DIR"] = str(log_reg)
        subprocess.run(
            [python_exe, str(synth_tests / "verify_reward.py")],
            cwd=str(worktree),
            env=env,
            check=True,
            capture_output=True,
        )
        reg_val = float((log_reg / "reward.txt").read_text(encoding="utf-8").strip())
        regression_guard_ok = reg_val == 0.0

    return fractional_ok, regression_guard_ok


def validate_task_package(
    *,
    task_dir: Path,
    baseline: RepoBaseline,
    evidence_dir: Path,
    python_exe: str | None = None,
) -> ValidationOutcome:
    """Execute Baseline (nop) and Oracle (oracle) validation passes plus reward-contract checks."""
    py = python_exe or sys.executable
    task_id = task_dir.name
    base_repo = Path(baseline.local_path)
    task_logs = evidence_dir / "logs" / task_id
    t0 = time.perf_counter()

    nop_reward, nop_det = _run_verify_in_worktree(
        base_repo=base_repo,
        base_commit=baseline.base_commit,
        task_dir=task_dir,
        apply_solution=False,
        python_exe=py,
        log_subdir=task_logs / "nop",
    )

    oracle_reward, oracle_det = _run_verify_in_worktree(
        base_repo=base_repo,
        base_commit=baseline.base_commit,
        task_dir=task_dir,
        apply_solution=True,
        python_exe=py,
        log_subdir=task_logs / "oracle",
    )

    frac_ok, reg_guard_ok = _verify_fractional_and_regression_guard(
        base_repo=base_repo,
        base_commit=baseline.base_commit,
        task_dir=task_dir,
        python_exe=py,
    )

    dur = round(time.perf_counter() - t0, 2)

    nop_f2p = nop_det.get("fail_to_pass_counts", {})
    nop_p2p = nop_det.get("pass_to_pass_counts", {})
    ora_f2p = oracle_det.get("fail_to_pass_counts", {})
    ora_p2p = oracle_det.get("pass_to_pass_counts", {})

    notes: list[str] = []
    if nop_reward != 0.0:
        notes.append(f"Expected nop reward 0.0, got {nop_reward}")
    if nop_f2p.get("passed", 0) != 0:
        notes.append(
            f"Some fail_to_pass tests passed unexpectedly at baseline: {nop_f2p.get('passed')}"
        )
    if oracle_reward != 1.0:
        notes.append(f"Expected oracle reward 1.0, got {oracle_reward}")
    if ora_p2p.get("failed", 0) != 0 or ora_p2p.get("errors", 0) != 0:
        notes.append("Regression failures detected under oracle patch")
    if not frac_ok:
        notes.append("Fractional reward verification failed")
    if not reg_guard_ok:
        notes.append("Regression guard verification failed")

    passed_matrix = (
        nop_reward == 0.0
        and nop_f2p.get("passed", 0) == 0
        and (nop_f2p.get("failed", 0) + nop_f2p.get("errors", 0)) > 0
        and nop_p2p.get("failed", 0) == 0
        and oracle_reward == 1.0
        and ora_f2p.get("failed", 0) == 0
        and ora_f2p.get("passed", 0) > 0
        and ora_p2p.get("failed", 0) == 0
        and frac_ok
        and reg_guard_ok
    )

    return ValidationOutcome(
        task_id=task_id,
        nop_reward=nop_reward,
        nop_f2p_passed=nop_f2p.get("passed", 0),
        nop_f2p_failed=nop_f2p.get("failed", 0) + nop_f2p.get("errors", 0),
        nop_p2p_passed=nop_p2p.get("passed", 0),
        nop_p2p_failed=nop_p2p.get("failed", 0) + nop_p2p.get("errors", 0),
        oracle_reward=oracle_reward,
        oracle_f2p_passed=ora_f2p.get("passed", 0),
        oracle_f2p_failed=ora_f2p.get("failed", 0) + ora_f2p.get("errors", 0),
        oracle_p2p_passed=ora_p2p.get("passed", 0),
        oracle_p2p_failed=ora_p2p.get("failed", 0) + ora_p2p.get("errors", 0),
        fractional_reward_verified=frac_ok,
        regression_guard_verified=reg_guard_ok,
        duration_sec=dur,
        passed_matrix=passed_matrix,
        notes=notes,
    )
