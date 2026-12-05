"""Harbor verifier runner implementing the Innodata validation reward contract."""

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
FEATURE_TEST_FILE = "test_feature_json_completion_adapter.py"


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
    return proc.returncode, proc.stdout + "\n" + proc.stderr


def _parse_summary(output: str) -> dict[str, int]:
    def _count(label: str) -> int:
        matches = re.findall(rf"(\d+)\s+{label}\b", output)
        return int(matches[-1]) if matches else 0

    return {
        "passed": _count("passed"),
        "failed": _count("failed"),
        "errors": _count("error"),
        "skipped": _count("skipped"),
        "xfailed": _count("xfailed"),
    }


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

    (LOG_DIR / "reward.txt").write_text(f"{reward}\n", encoding="utf-8")
    details = {
        "reward": reward,
        "regression_ok": regression_ok,
        "fail_to_pass_expected_count": len(f2p_expected),
        "pass_to_pass_expected_count": len(p2p_expected),
        "fail_to_pass_counts": f2p_counts,
        "pass_to_pass_counts": p2p_counts,
        "f2p_returncode": f2p_rc,
        "p2p_returncode": p2p_rc,
    }
    (LOG_DIR / "reward_details.json").write_text(
        json.dumps(details, indent=2) + "\n", encoding="utf-8"
    )
    (LOG_DIR / "feature_pytest.log").write_text(f2p_out, encoding="utf-8")
    (LOG_DIR / "regression_pytest.log").write_text(p2p_out, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
