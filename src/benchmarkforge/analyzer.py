"""Stage 1: Git baseline verification, AST cartography, and pytest baseline scan."""

from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from benchmarkforge.models import ModuleCartography, RepoBaseline, SymbolInfo


def _run_cmd(
    cmd: list[str], cwd: Path, env: dict[str, str] | None = None, timeout: int = 300
) -> subprocess.CompletedProcess[str]:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=merged_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _format_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    args = [a.arg for a in node.args.posonlyargs]
    if node.args.posonlyargs:
        args.append("/")
    args.extend(a.arg for a in node.args.args)
    if node.args.vararg:
        args.append(f"*{node.args.vararg.arg}")
    elif node.args.kwonlyargs:
        args.append("*")
    args.extend(a.arg for a in node.args.kwonlyargs)
    if node.args.kwarg:
        args.append(f"**{node.args.kwarg.arg}")
    return f"({', '.join(args)})"


def scan_python_module(path: Path, repo_root: Path) -> ModuleCartography:
    """Parse one Python source module with stdlib ast and collect symbols."""
    text = path.read_text(encoding="utf-8")
    tree = ast.parse(text, filename=str(path))
    rel_path = path.relative_to(repo_root).as_posix()
    classes: list[str] = []
    functions: list[str] = []
    symbols: list[SymbolInfo] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            classes.append(node.name)
            symbols.append(
                SymbolInfo(
                    kind="class",
                    name=node.name,
                    qualname=node.name,
                    lineno=node.lineno,
                    end_lineno=node.end_lineno or node.lineno,
                    signature="(...)",
                    has_docstring=ast.get_docstring(node) is not None,
                )
            )
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    symbols.append(
                        SymbolInfo(
                            kind="method",
                            name=item.name,
                            qualname=f"{node.name}.{item.name}",
                            lineno=item.lineno,
                            end_lineno=item.end_lineno or item.lineno,
                            signature=_format_signature(item),
                            has_docstring=ast.get_docstring(item) is not None,
                        )
                    )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)
            symbols.append(
                SymbolInfo(
                    kind="function",
                    name=node.name,
                    qualname=node.name,
                    lineno=node.lineno,
                    end_lineno=node.end_lineno or node.lineno,
                    signature=_format_signature(node),
                    has_docstring=ast.get_docstring(node) is not None,
                )
            )
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            symbols.append(
                SymbolInfo(
                    kind="variable",
                    name=node.target.id,
                    qualname=node.target.id,
                    lineno=node.lineno,
                    end_lineno=node.end_lineno or node.lineno,
                    signature="var",
                    has_docstring=False,
                )
            )
        elif isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    symbols.append(
                        SymbolInfo(
                            kind="variable",
                            name=tgt.id,
                            qualname=tgt.id,
                            lineno=node.lineno,
                            end_lineno=node.end_lineno or node.lineno,
                            signature="var",
                            has_docstring=False,
                        )
                    )

    return ModuleCartography(
        rel_path=rel_path,
        loc=len(text.splitlines()),
        classes=classes,
        functions=functions,
        symbols=symbols,
    )


def collect_existing_identifiers(repo_root: Path, src_subpath: str = "src") -> set[str]:
    """Collect all class, function, method, and keyword parameter names in source."""
    identifiers: set[str] = set()
    src_dir = repo_root / src_subpath
    for py_file in src_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                identifiers.add(node.name)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for arg in (
                        *node.args.posonlyargs,
                        *node.args.args,
                        *node.args.kwonlyargs,
                    ):
                        identifiers.add(arg.arg)
    return identifiers


def _parse_pytest_summary(output: str) -> tuple[int, int, int, int]:
    """Extract (passed, skipped, xfailed, failed) counts from pytest output."""
    def _extract(label: str) -> int:
        matches = re.findall(rf"(\d+)\s+{label}\b", output)
        return int(matches[-1]) if matches else 0

    return (
        _extract("passed"),
        _extract("skipped"),
        _extract("xfailed"),
        _extract("failed") + _extract("error"),
    )


def collect_pytest_nodes(
    repo_root: Path, python_exe: str | None = None
) -> list[str]:
    """Collect active non-stress pytest node IDs from the target repository."""
    py = python_exe or sys.executable
    src_path = str(repo_root / "src")
    res = _run_cmd(
        [py, "-m", "pytest", "--collect-only", "-q"],
        cwd=repo_root,
        env={"PYTHONPATH": src_path},
        timeout=120,
    )
    nodes: list[str] = []
    for line in res.stdout.splitlines():
        stripped = line.strip()
        if "::" in stripped and not stripped.startswith(("=", "<", "ERROR", "WARNING")):
            nodes.append(stripped)
    return nodes


def analyze_repository(
    repo_path: Path,
    *,
    repo_url: str = "https://github.com/pallets/click",
    repo_name: str = "pallets/click",
    python_exe: str | None = None,
    run_baseline_tests: bool = True,
) -> RepoBaseline:
    """Inspect a local git checkout and produce a verified RepoBaseline."""
    repo_root = repo_path.resolve()
    if not (repo_root / ".git").exists():
        raise ValueError(f"Not a git repository: {repo_root}")

    commit_res = _run_cmd(["git", "rev-parse", "HEAD"], cwd=repo_root)
    if commit_res.returncode != 0:
        raise RuntimeError(f"git rev-parse HEAD failed: {commit_res.stderr}")
    base_commit = commit_res.stdout.strip()
    if len(base_commit) != 40:
        raise RuntimeError(f"Expected 40-char commit hash, got {base_commit!r}")

    status_res = _run_cmd(["git", "status", "--porcelain"], cwd=repo_root)
    is_clean = status_res.stdout.strip() == ""
    if not is_clean:
        raise RuntimeError(
            f"Target repository has uncommitted modifications:\n{status_res.stdout}"
        )

    tag_res = _run_cmd(
        ["git", "describe", "--tags", "--exact-match", "HEAD"], cwd=repo_root
    )
    tag_or_ref = (
        tag_res.stdout.strip() if tag_res.returncode == 0 else base_commit[:12]
    )

    py = python_exe or sys.executable
    py_ver = _run_cmd([py, "--version"], cwd=repo_root).stdout.strip()

    src_dir = repo_root / "src"
    py_files = sorted(src_dir.rglob("*.py"))
    modules = [scan_python_module(path, repo_root) for path in py_files]
    identifiers = sorted(collect_existing_identifiers(repo_root))

    pass_to_pass_nodes = collect_pytest_nodes(repo_root, python_exe=py)

    passed = skipped = xfailed = failed = 0
    duration = 0.0
    if run_baseline_tests:
        start = time.perf_counter()
        test_res = _run_cmd(
            [py, "-m", "pytest", "-q"],
            cwd=repo_root,
            env={"PYTHONPATH": str(src_dir)},
            timeout=300,
        )
        duration = round(time.perf_counter() - start, 2)
        passed, skipped, xfailed, failed = _parse_pytest_summary(
            test_res.stdout + "\n" + test_res.stderr
        )
        if test_res.returncode != 0 or failed > 0:
            raise RuntimeError(
                f"Baseline pytest suite failed at {base_commit} "
                f"(exit={test_res.returncode}, failed={failed})."
            )

    return RepoBaseline(
        repo_url=repo_url,
        repo_name=repo_name,
        local_path=str(repo_root),
        base_commit=base_commit,
        tag_or_ref=tag_or_ref,
        is_clean=is_clean,
        python_version=py_ver,
        total_source_files=len(modules),
        total_source_loc=sum(m.loc for m in modules),
        pass_to_pass_tests=pass_to_pass_nodes,
        baseline_passed=passed,
        baseline_skipped=skipped,
        baseline_xfailed=xfailed,
        baseline_failed=failed,
        baseline_duration_sec=duration,
        modules=modules,
        existing_identifiers=identifiers,
    )
