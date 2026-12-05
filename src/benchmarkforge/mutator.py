"""Stage 5b: AST Mutation Testing Engine for verifying task test-suite sensitivity."""

from __future__ import annotations

import ast
import copy
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from benchmarkforge.models import MutantRecord, TaskMutationSummary

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@")


def extract_modified_lines(unified_diff: str) -> dict[str, set[int]]:
    """Parse a unified git diff and return modified new-file line numbers per path."""
    modified: dict[str, set[int]] = {}
    current_file: str | None = None
    new_line = 0

    for raw_line in unified_diff.splitlines():
        if raw_line.startswith("+++ "):
            target = raw_line[4:].strip()
            if target == "/dev/null":
                current_file = None
            else:
                current_file = target.removeprefix("b/")
                modified.setdefault(current_file, set())
            continue

        match = _HUNK_RE.match(raw_line)
        if match and current_file is not None:
            new_line = int(match.group(1))
            continue

        if current_file is None or new_line == 0:
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            modified[current_file].add(new_line)
            new_line += 1
        elif raw_line.startswith("-") and not raw_line.startswith("---"):
            continue
        else:
            new_line += 1

    return {k: v for k, v in modified.items() if v}


@dataclass
class CandidateMutant:
    rel_path: str
    lineno: int
    operator: str
    description: str
    mutated_source: str


_CMP_INVERT: dict[type[ast.cmpop], type[ast.cmpop]] = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE,
    ast.GtE: ast.Lt,
    ast.Gt: ast.LtE,
    ast.LtE: ast.Gt,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
}


def _node_key(node: ast.AST) -> tuple[int, int, str]:
    return (
        getattr(node, "lineno", 0),
        getattr(node, "col_offset", 0),
        type(node).__name__,
    )


def generate_ast_mutants(
    source_code: str,
    rel_path: str,
    target_lines: set[int],
    max_mutants: int = 12,
) -> list[CandidateMutant]:
    """Generate targeted AST mutants strictly on lines introduced/changed by a patch."""
    tree = ast.parse(source_code)
    candidates: list[CandidateMutant] = []

    class _Collector(ast.NodeVisitor):
        def visit_Compare(self, node: ast.Compare) -> None:
            if node.lineno in target_lines and len(node.ops) == 1:
                op_type = type(node.ops[0])
                if op_type in _CMP_INVERT:
                    new_tree = copy.deepcopy(tree)
                    key = _node_key(node)

                    class _Swap(ast.NodeTransformer):
                        def visit_Compare(self, sub: ast.Compare) -> ast.AST:
                            if _node_key(sub) == key and sub.ops:
                                sub.ops[0] = _CMP_INVERT[op_type]()
                            return self.generic_visit(sub)

                    mutated = ast.unparse(_Swap().visit(new_tree))
                    candidates.append(
                        CandidateMutant(
                            rel_path=rel_path,
                            lineno=node.lineno,
                            operator="CompareInvert",
                            description=f"Invert {op_type.__name__} -> {_CMP_INVERT[op_type].__name__} on line {node.lineno}",
                            mutated_source=mutated + "\n",
                        )
                    )
            self.generic_visit(node)

        def visit_BoolOp(self, node: ast.BoolOp) -> None:
            if node.lineno in target_lines:
                new_op: type[ast.boolop] = ast.Or if isinstance(node.op, ast.And) else ast.And
                new_tree = copy.deepcopy(tree)
                key = _node_key(node)

                class _Swap(ast.NodeTransformer):
                    def visit_BoolOp(self, sub: ast.BoolOp) -> ast.AST:
                        if _node_key(sub) == key:
                            sub.op = new_op()
                        return self.generic_visit(sub)

                mutated = ast.unparse(_Swap().visit(new_tree))
                candidates.append(
                    CandidateMutant(
                        rel_path=rel_path,
                        lineno=node.lineno,
                        operator="BoolOpFlip",
                        description=f"Flip {type(node.op).__name__} -> {new_op.__name__} on line {node.lineno}",
                        mutated_source=mutated + "\n",
                    )
                )
            self.generic_visit(node)

        def visit_Constant(self, node: ast.Constant) -> None:
            if node.lineno in target_lines and isinstance(node.value, bool):
                flipped = not node.value
                new_tree = copy.deepcopy(tree)
                key = _node_key(node)

                class _Swap(ast.NodeTransformer):
                    def visit_Constant(self, sub: ast.Constant) -> ast.AST:
                        if _node_key(sub) == key and isinstance(sub.value, bool):
                            sub.value = flipped
                        return sub

                mutated = ast.unparse(_Swap().visit(new_tree))
                candidates.append(
                    CandidateMutant(
                        rel_path=rel_path,
                        lineno=node.lineno,
                        operator="BoolConstFlip",
                        description=f"Flip boolean literal {node.value} -> {flipped} on line {node.lineno}",
                        mutated_source=mutated + "\n",
                    )
                )

        def visit_If(self, node: ast.If) -> None:
            if node.lineno in target_lines:
                new_tree = copy.deepcopy(tree)
                key = _node_key(node)

                class _Swap(ast.NodeTransformer):
                    def visit_If(self, sub: ast.If) -> ast.AST:
                        if _node_key(sub) == key:
                            sub.test = ast.UnaryOp(op=ast.Not(), operand=sub.test)
                        return self.generic_visit(sub)

                mutated = ast.unparse(_Swap().visit(new_tree))
                candidates.append(
                    CandidateMutant(
                        rel_path=rel_path,
                        lineno=node.lineno,
                        operator="IfCondNegate",
                        description=f"Negate conditional guard on line {node.lineno}",
                        mutated_source=mutated + "\n",
                    )
                )
            self.generic_visit(node)

        def visit_Return(self, node: ast.Return) -> None:
            if (
                node.lineno in target_lines
                and node.value is not None
                and not (isinstance(node.value, ast.Constant) and node.value.value is None)
            ):
                new_tree = copy.deepcopy(tree)
                key = _node_key(node)

                class _Swap(ast.NodeTransformer):
                    def visit_Return(self, sub: ast.Return) -> ast.AST:
                        if _node_key(sub) == key:
                            sub.value = ast.Constant(value=None)
                        return sub

                mutated = ast.unparse(_Swap().visit(new_tree))
                candidates.append(
                    CandidateMutant(
                        rel_path=rel_path,
                        lineno=node.lineno,
                        operator="ReturnNone",
                        description=f"Replace return value with None on line {node.lineno}",
                        mutated_source=mutated + "\n",
                    )
                )
            self.generic_visit(node)

    _Collector().visit(tree)

    # Spread selection across distinct lines & operators so coverage is broad
    selected: list[CandidateMutant] = []
    seen_slots: set[tuple[str, int, str]] = set()
    # First pass: prioritize one mutant per (file, line) for broad spatial spread
    seen_lines: set[tuple[str, int]] = set()
    for cand in candidates:
        slot = (cand.rel_path, cand.lineno, cand.operator)
        if (cand.rel_path, cand.lineno) not in seen_lines and slot not in seen_slots:
            selected.append(cand)
            seen_lines.add((cand.rel_path, cand.lineno))
            seen_slots.add(slot)
        if len(selected) >= max_mutants:
            return selected

    for cand in candidates:
        slot = (cand.rel_path, cand.lineno, cand.operator)
        if slot not in seen_slots:
            selected.append(cand)
            seen_slots.add(slot)
        if len(selected) >= max_mutants:
            break
    return selected


def run_mutation_testing(
    *,
    task_id: str,
    base_repo: Path,
    base_commit: str,
    reference_patch: str,
    feature_test_path: Path,
    python_exe: str | None = None,
    max_mutants: int = 12,
) -> TaskMutationSummary:
    """Apply reference patch in an isolated copy and test AST mutants against fail_to_pass tests."""
    py = python_exe or sys.executable
    modified_map = extract_modified_lines(reference_patch)

    with tempfile.TemporaryDirectory(prefix=f"bf_mut_{task_id}_") as tmp:
        worktree = Path(tmp) / "repo"
        clone_res = subprocess.run(
            ["git", "clone", "--quiet", str(base_repo), str(worktree)],
            capture_output=True,
            text=True,
        )
        if clone_res.returncode != 0:
            raise RuntimeError(f"git clone failed: {clone_res.stderr}")
        subprocess.run(
            ["git", "checkout", "--quiet", base_commit],
            cwd=str(worktree),
            check=True,
            capture_output=True,
        )
        patch_file = Path(tmp) / "reference.patch"
        patch_file.write_bytes(reference_patch.replace("\r\n", "\n").encode("utf-8"))
        apply_res = subprocess.run(
            ["git", "apply", str(patch_file)],
            cwd=str(worktree),
            capture_output=True,
            text=True,
        )
        if apply_res.returncode != 0:
            raise RuntimeError(f"git apply failed during mutation setup: {apply_res.stderr}")

        test_copy = Path(tmp) / feature_test_path.name
        shutil.copy2(feature_test_path, test_copy)

        all_candidates: list[CandidateMutant] = []
        for rel_path, lines in modified_map.items():
            if not rel_path.endswith(".py"):
                continue
            target_file = worktree / rel_path
            if not target_file.exists():
                continue
            orig_src = target_file.read_text(encoding="utf-8")
            all_candidates.extend(
                generate_ast_mutants(orig_src, rel_path, lines, max_mutants=max_mutants)
            )

        selected = all_candidates[:max_mutants]
        records: list[MutantRecord] = []
        env = os.environ.copy()
        env["PYTHONPATH"] = str(worktree / "src")

        for idx, cand in enumerate(selected, 1):
            target_file = worktree / cand.rel_path
            original_bytes = target_file.read_bytes()
            t0 = time.perf_counter()
            try:
                target_file.write_text(cand.mutated_source, encoding="utf-8")
                res = subprocess.run(
                    [py, "-m", "pytest", str(test_copy), "-x", "-q", "--tb=line"],
                    cwd=str(worktree),
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=30,
                )
                dur = round(time.perf_counter() - t0, 3)
                if res.returncode == 0:
                    status = "SURVIVED"
                    failing = None
                else:
                    status = "KILLED"
                    fail_lines = [
                        ln.strip()
                        for ln in res.stdout.splitlines()
                        if ln.startswith("FAILED ")
                    ]
                    failing = fail_lines[0] if fail_lines else f"exit={res.returncode}"
                records.append(
                    MutantRecord(
                        mutant_id=f"{task_id}-M{idx:02d}",
                        rel_path=cand.rel_path,
                        lineno=cand.lineno,
                        operator=cand.operator,
                        description=cand.description,
                        status=status,
                        exit_code=res.returncode,
                        duration_sec=dur,
                        failing_test_sample=failing,
                    )
                )
            except Exception as exc:
                records.append(
                    MutantRecord(
                        mutant_id=f"{task_id}-M{idx:02d}",
                        rel_path=cand.rel_path,
                        lineno=cand.lineno,
                        operator=cand.operator,
                        description=cand.description,
                        status="ERROR",
                        exit_code=-1,
                        duration_sec=round(time.perf_counter() - t0, 3),
                        failing_test_sample=str(exc),
                    )
                )
            finally:
                target_file.write_bytes(original_bytes)

    killed = sum(1 for r in records if r.status == "KILLED")
    survived = sum(1 for r in records if r.status == "SURVIVED")
    errors = sum(1 for r in records if r.status == "ERROR")
    denom = killed + survived
    score = round((killed / denom * 100.0) if denom > 0 else 0.0, 1)

    return TaskMutationSummary(
        task_id=task_id,
        total_mutants=len(records),
        killed=killed,
        survived=survived,
        errors=errors,
        mutation_score_pct=score,
        mutants=records,
    )
