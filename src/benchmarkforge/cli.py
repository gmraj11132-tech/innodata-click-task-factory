"""BenchmarkForge CLI: Automated Harbor v0.25.x Coding Task Factory."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import click
from rich.console import Console
from rich.table import Table

from benchmarkforge.analyzer import analyze_repository
from benchmarkforge.dashboard import export_static_dashboard, serve_dashboard
from benchmarkforge.models import PipelineReport, ValidationOutcome
from benchmarkforge.mutator import run_mutation_testing
from benchmarkforge.packager import check_anti_leakage, package_harbor_task
from benchmarkforge.planner import plan_feature_variations
from benchmarkforge.synthesizer import synthesize_task
from benchmarkforge.validator import (
    _verify_fractional_and_regression_guard,
    validate_task_package,
)

console = Console()


def _save_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(data, "model_dump_json"):
        path.write_text(data.model_dump_json(indent=2) + "\n", encoding="utf-8")
    else:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


@click.group()
def main() -> None:
    """BenchmarkForge AI — Automated Harbor v0.25.x Coding Task Factory."""


@main.command()
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--out", type=click.Path(path_type=Path), default=Path("validation_evidence/baseline_scan.json"))
@click.option("--skip-tests", is_flag=True, help="Skip baseline pytest run (AST + collection only).")
def analyze(repo: Path, out: Path, skip_tests: bool) -> None:
    """Stage 1: Verify git commit, scan Python AST, and benchmark baseline tests."""
    console.print(f"[bold cyan]Analyzing repository:[/bold cyan] {repo}")
    baseline = analyze_repository(repo, python_exe=sys.executable, run_baseline_tests=not skip_tests)
    _save_json(out, baseline)
    console.print(
        f"[green]Verified clean commit[/green] {baseline.base_commit} ({baseline.tag_or_ref}) | "
        f"{baseline.total_source_files} modules, {baseline.total_source_loc} LOC | "
        f"{baseline.baseline_passed} passed, {baseline.baseline_skipped} skipped"
    )


@main.command("run-all")
@click.option("--repo", type=click.Path(exists=True, file_okay=False, path_type=Path), required=True)
@click.option("--workspace", type=click.Path(path_type=Path), default=Path("."))
@click.option(
    "--provider",
    type=click.Choice(["auto", "ast-blueprint", "anthropic", "openai", "gemini"]),
    default="auto",
    help="Task synthesis backend.",
)
@click.option("--count", type=int, default=5, show_default=True)
@click.option("--max-mutants", type=int, default=12, show_default=True)
@click.option(
    "--resume",
    is_flag=True,
    help="Reuse existing verified nop/oracle reward_details.json logs when present for matching base_commit.",
)
def run_all(
    repo: Path,
    workspace: Path,
    provider: str,
    count: int,
    max_mutants: int,
    resume: bool,
) -> None:
    """Run the complete end-to-end 6-stage Coding Task Factory pipeline."""
    workspace = workspace.resolve()
    tasks_root = workspace / "generated_tasks"
    evidence_dir = workspace / "validation_evidence"
    tasks_root.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    console.rule("[bold blue]Stage 1: Repository AST Cartography & Baseline Verification")
    baseline = analyze_repository(repo, python_exe=sys.executable, run_baseline_tests=True)
    _save_json(evidence_dir / "baseline_scan.json", baseline)
    console.print(
        f"Commit: [bold]{baseline.base_commit}[/bold] ({baseline.tag_or_ref}) | "
        f"Baseline Tests: [green]{baseline.baseline_passed} passed[/green], "
        f"{baseline.baseline_skipped} skipped in {baseline.baseline_duration_sec}s"
    )

    console.rule("[bold blue]Stage 2: Orthogonal Feature Variation Planning")
    plans = plan_feature_variations(baseline, count=count)
    for idx, plan in enumerate(plans, 1):
        console.print(f"  {idx}. [bold]{plan.task_id}[/bold] — {plan.axis}")

    harbor_checks = []
    validations = []
    mutations = []

    for plan in plans:
        console.rule(f"[bold cyan]Stage 3-5: {plan.task_id}")
        artifacts = synthesize_task(
            plan=plan,
            baseline=baseline,
            provider=provider,
            python_exe=sys.executable,
        )
        task_dir, compliance = package_harbor_task(
            artifacts=artifacts,
            baseline=baseline,
            output_root=tasks_root,
        )
        harbor_checks.append(compliance)

        if not compliance.anti_leakage.passed:
            raise click.ClickException(
                f"Anti-leakage check failed for {plan.task_id}: {compliance.anti_leakage.violations}"
            )
        if not compliance.is_valid_dir or not compliance.config_valid or compliance.lint_findings:
            raise click.ClickException(
                f"Harbor compliance failed for {plan.task_id}: {compliance.model_dump_json()}"
            )

        nop_det_path = evidence_dir / "logs" / plan.task_id / "nop" / "reward_details.json"
        ora_det_path = evidence_dir / "logs" / plan.task_id / "oracle" / "reward_details.json"
        if resume and nop_det_path.exists() and ora_det_path.exists():
            nop_det = json.loads(nop_det_path.read_text(encoding="utf-8"))
            ora_det = json.loads(ora_det_path.read_text(encoding="utf-8"))
            frac_ok, reg_guard_ok = _verify_fractional_and_regression_guard(
                base_repo=Path(baseline.local_path),
                base_commit=baseline.base_commit,
                task_dir=task_dir,
                python_exe=sys.executable,
            )
            nop_f2p = nop_det.get("fail_to_pass_counts", {})
            nop_p2p = nop_det.get("pass_to_pass_counts", {})
            ora_f2p = ora_det.get("fail_to_pass_counts", {})
            ora_p2p = ora_det.get("pass_to_pass_counts", {})
            val = ValidationOutcome(
                task_id=plan.task_id,
                nop_reward=float(nop_det["reward"]),
                nop_f2p_passed=nop_f2p.get("passed", 0),
                nop_f2p_failed=nop_f2p.get("failed", 0) + nop_f2p.get("errors", 0),
                nop_p2p_passed=nop_p2p.get("passed", 0),
                nop_p2p_failed=nop_p2p.get("failed", 0) + nop_p2p.get("errors", 0),
                oracle_reward=float(ora_det["reward"]),
                oracle_f2p_passed=ora_f2p.get("passed", 0),
                oracle_f2p_failed=ora_f2p.get("failed", 0) + ora_f2p.get("errors", 0),
                oracle_p2p_passed=ora_p2p.get("passed", 0),
                oracle_p2p_failed=ora_p2p.get("failed", 0) + ora_p2p.get("errors", 0),
                fractional_reward_verified=frac_ok,
                regression_guard_verified=reg_guard_ok,
                duration_sec=0.0,
                passed_matrix=(
                    float(nop_det["reward"]) == 0.0
                    and nop_f2p.get("passed", 0) == 0
                    and (nop_f2p.get("failed", 0) + nop_f2p.get("errors", 0)) > 0
                    and nop_p2p.get("failed", 0) == 0
                    and float(ora_det["reward"]) == 1.0
                    and ora_f2p.get("failed", 0) == 0
                    and ora_f2p.get("passed", 0) > 0
                    and ora_p2p.get("failed", 0) == 0
                    and frac_ok
                    and reg_guard_ok
                ),
            )
        else:
            val = validate_task_package(
                task_dir=task_dir,
                baseline=baseline,
                evidence_dir=evidence_dir,
                python_exe=sys.executable,
            )
        validations.append(val)
        if not val.passed_matrix:
            raise click.ClickException(
                f"Validation matrix failed for {plan.task_id}: {val.notes}"
            )

        mut = run_mutation_testing(
            task_id=plan.task_id,
            base_repo=Path(baseline.local_path),
            base_commit=baseline.base_commit,
            reference_patch=artifacts.reference_patch,
            feature_test_path=task_dir / "tests" / artifacts.test_filename,
            python_exe=sys.executable,
            max_mutants=max_mutants,
        )
        mutations.append(mut)

        console.print(
            f"[green]PASS[/green] {plan.task_id}: nop={val.nop_reward} -> oracle={val.oracle_reward} "
            f"| F2P={val.oracle_f2p_passed}/{val.oracle_f2p_passed + val.oracle_f2p_failed} "
            f"| P2P={val.oracle_p2p_passed} pass | Mutation={mut.killed}/{mut.total_mutants} ({mut.mutation_score_pct}%)"
        )

    report = PipelineReport(
        generated_at=datetime.now(timezone.utc).isoformat(),
        baseline=baseline,
        plans=plans,
        harbor_checks=harbor_checks,
        validations=validations,
        mutations=mutations,
    )
    _save_json(evidence_dir / "pipeline_report.json", report)
    _save_json(evidence_dir / "harbor_lint_report.json", [c.model_dump() for c in harbor_checks])
    _save_json(evidence_dir / "harbor_validation_report.json", [v.model_dump() for v in validations])
    _save_json(evidence_dir / "mutation_report.json", [m.model_dump() for m in mutations])

    dash_path = export_static_dashboard(workspace, evidence_dir / "dashboard.html")
    console.rule("[bold green]Pipeline Summary")
    table = Table(title="BenchmarkForge Pipeline Validation & Mutation Summary")
    table.add_column("Task ID")
    table.add_column("Nop")
    table.add_column("Oracle")
    table.add_column("Regressions")
    table.add_column("Mutation Score")
    table.add_column("Harbor Lint")
    for v, m, c in zip(validations, mutations, harbor_checks):
        table.add_row(
            v.task_id,
            str(v.nop_reward),
            str(v.oracle_reward),
            f"{v.oracle_p2p_passed} pass / {v.oracle_p2p_failed} fail",
            f"{m.killed}/{m.total_mutants} ({m.mutation_score_pct}%)",
            f"{len(c.lint_findings)} findings",
        )
    console.print(table)
    console.print(f"Exported dashboard: {dash_path}")


@main.command()
@click.option("--workspace", type=click.Path(exists=True, file_okay=False, path_type=Path), default=Path("."))
@click.option("--host", default="127.0.0.1", show_default=True)
@click.option("--port", default=8765, type=int, show_default=True)
@click.option("--open-browser", is_flag=True)
def dashboard(workspace: Path, host: str, port: int, open_browser: bool) -> None:
    """Launch the interactive BenchmarkForge Web Dashboard."""
    serve_dashboard(workspace.resolve(), host=host, port=port, open_browser=open_browser)


if __name__ == "__main__":
    main()
