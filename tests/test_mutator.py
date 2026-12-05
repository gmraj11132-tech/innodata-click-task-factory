"""Unit tests for AST mutation operator generation and hunk line parsing."""

from benchmarkforge.mutator import extract_modified_lines, generate_ast_mutants


def test_extract_modified_lines_parses_unified_diff_hunks():
    diff = """diff --git a/src/demo.py b/src/demo.py
index 1111111..2222222 100644
--- a/src/demo.py
+++ b/src/demo.py
@@ -10,3 +10,5 @@ def check(x):
     y = x + 1
-    if y == 0:
+    if y >= 10 and x != 0:
+        return True
     return False
"""
    mod = extract_modified_lines(diff)
    assert mod == {"src/demo.py": {11, 12}}


def test_generate_ast_mutants_targets_only_patched_lines():
    src = """def untouched(a):
    if a == 1:
        return True
    return False

def patched(x, flag):
    if x >= 10 and flag:
        return True
    return False
"""
    mutants = generate_ast_mutants(src, "src/demo.py", {7, 8}, max_mutants=10)
    assert len(mutants) >= 3
    assert all(m.lineno in {7, 8} for m in mutants)
    operators = {m.operator for m in mutants}
    assert "CompareInvert" in operators or "IfCondNegate" in operators
    assert "BoolOpFlip" in operators
    assert "BoolConstFlip" in operators
