"""Unit tests for BenchmarkForge AST cartography and identifier extraction."""

from pathlib import Path
from benchmarkforge.analyzer import collect_existing_identifiers, scan_python_module


def test_scan_python_module_extracts_classes_and_methods(tmp_path: Path):
    src_dir = tmp_path / "src" / "pkg"
    src_dir.mkdir(parents=True)
    sample = src_dir / "demo.py"
    sample.write_text(
        '''"""Demo module."""

class Widget:
    """A UI widget."""
    def render(self, width: int = 80) -> str:
        return "ok"

def helper(flag: bool = False) -> None:
    pass
''',
        encoding="utf-8",
    )

    carto = scan_python_module(sample, tmp_path)
    assert carto.rel_path == "src/pkg/demo.py"
    assert carto.classes == ["Widget"]
    assert carto.functions == ["helper"]
    qualnames = {s.qualname for s in carto.symbols}
    assert {"Widget", "Widget.render", "helper"} <= qualnames

    idents = collect_existing_identifiers(tmp_path)
    assert {"Widget", "render", "width", "helper", "flag"} <= idents
