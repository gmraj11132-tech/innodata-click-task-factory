"""Typed Pydantic models for BenchmarkForge pipeline stages."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class SymbolInfo(BaseModel):
    kind: Literal["class", "function", "method", "variable"]
    name: str
    qualname: str
    lineno: int
    end_lineno: int
    signature: str
    has_docstring: bool


class ModuleCartography(BaseModel):
    rel_path: str
    loc: int
    classes: list[str] = Field(default_factory=list)
    functions: list[str] = Field(default_factory=list)
    symbols: list[SymbolInfo] = Field(default_factory=list)


class RepoBaseline(BaseModel):
    repo_url: str
    repo_name: str
    local_path: str
    base_commit: str
    tag_or_ref: str
    is_clean: bool
    python_version: str
    total_source_files: int
    total_source_loc: int
    pass_to_pass_tests: list[str] = Field(default_factory=list)
    baseline_passed: int
    baseline_skipped: int
    baseline_xfailed: int
    baseline_failed: int
    baseline_duration_sec: float
    modules: list[ModuleCartography] = Field(default_factory=list)
    existing_identifiers: list[str] = Field(default_factory=list)


class FeaturePlan(BaseModel):
    task_id: str
    title: str
    axis: str
    difficulty: Literal["easy", "medium", "hard"]
    target_modules: list[str]
    target_symbols: list[str]
    new_public_identifiers: list[str]
    summary: str
    rationale: str
    edge_cases: list[str]
    forbidden_leak_terms: list[str] = Field(default_factory=list)


class SynthesizedTaskArtifacts(BaseModel):
    task_id: str
    plan: FeaturePlan
    provider: str
    instruction_md: str
    reference_patch: str
    test_filename: str
    test_code: str
    fail_to_pass_ids: list[str]
    pass_to_pass_ids: list[str]
    patch_stats: dict[str, int] = Field(default_factory=dict)


class AntiLeakageResult(BaseModel):
    passed: bool
    violations: list[str] = Field(default_factory=list)


class HarborComplianceResult(BaseModel):
    task_id: str
    task_dir: str
    harbor_version: str
    is_valid_dir: bool
    config_valid: bool
    lint_findings: list[dict[str, Any]] = Field(default_factory=list)
    anti_leakage: AntiLeakageResult


class ValidationOutcome(BaseModel):
    task_id: str
    nop_reward: float | None
    nop_f2p_passed: int
    nop_f2p_failed: int
    nop_p2p_passed: int
    nop_p2p_failed: int
    oracle_reward: float | None
    oracle_f2p_passed: int
    oracle_f2p_failed: int
    oracle_p2p_passed: int
    oracle_p2p_failed: int
    fractional_reward_verified: bool
    regression_guard_verified: bool
    duration_sec: float
    passed_matrix: bool
    notes: list[str] = Field(default_factory=list)


class MutantRecord(BaseModel):
    mutant_id: str
    rel_path: str
    lineno: int
    operator: str
    description: str
    status: Literal["KILLED", "SURVIVED", "ERROR"]
    exit_code: int
    duration_sec: float
    failing_test_sample: str | None = None


class TaskMutationSummary(BaseModel):
    task_id: str
    total_mutants: int
    killed: int
    survived: int
    errors: int
    mutation_score_pct: float
    mutants: list[MutantRecord] = Field(default_factory=list)


class PipelineReport(BaseModel):
    generated_at: str
    baseline: RepoBaseline
    plans: list[FeaturePlan]
    harbor_checks: list[HarborComplianceResult]
    validations: list[ValidationOutcome]
    mutations: list[TaskMutationSummary]
