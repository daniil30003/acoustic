# -*- coding: utf-8 -*-
"""Страж: в UI не должно быть имён, которые используются, но нигде не связаны.

Ловит несозданные виджеты (splitter) и забытые импорты (Qt, QtCore, Path).
Использование Qt ищется по AST, поэтому проза в докстрингах не мешает.
Анализатор прогоняется тестами на себе и на синтетических модулях.
"""
import ast
import builtins
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "acustic" / "ui"

ALLOWED = set(dir(builtins)) | {
    "__file__", "__name__", "__doc__", "__package__", "__spec__",
    "__loader__", "__builtins__", "__debug__",
}


def _args(node):
    out = set()
    a = getattr(node, "args", None)
    if a is None:
        return out
    for x in list(getattr(a, "posonlyargs", [])) + list(a.args) + list(a.kwonlyargs):
        out.add(x.arg)
    if a.vararg:
        out.add(a.vararg.arg)
    if a.kwarg:
        out.add(a.kwarg.arg)
    return out


def bound_in(node):
    out = set()
    for sub in ast.walk(node):
        if isinstance(sub, ast.Name) and isinstance(sub.ctx, (ast.Store, ast.Del)):
            out.add(sub.id)
        elif isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(sub.name)
            out |= _args(sub)
        elif isinstance(sub, ast.Lambda):
            out |= _args(sub)
        elif isinstance(sub, (ast.Import, ast.ImportFrom)):
            for alias in sub.names:
                out.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(sub, ast.ExceptHandler) and sub.name:
            out.add(sub.name)
        elif isinstance(sub, (ast.Global, ast.Nonlocal)):
            out |= set(sub.names)
    return out


def module_bound(tree):
    names = set()

    def body(stmts):
        nonlocal names
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names.add(stmt.name)
                continue
            names |= bound_in(stmt)
            for field in ("body", "orelse", "finalbody"):
                inner = getattr(stmt, field, None)
                if isinstance(inner, list):
                    body(inner)
            for handler in getattr(stmt, "handlers", []) or []:
                body(handler.body)

    body(tree.body)
    return names


def top_functions(tree):
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append(node)
        elif isinstance(node, ast.ClassDef):
            out.extend(m for m in node.body
                       if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef)))
    return out


def uses_attribute(tree, base):
    """Есть ли в КОДЕ обращение base.something (не в строках и комментариях)."""
    for node in ast.walk(tree):
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id == base):
            return True
    return False


def offenders_source(text, label="src"):
    tree = ast.parse(text)
    scope = module_bound(tree) | ALLOWED
    bad = []
    for fn in top_functions(tree):
        allowed = scope | bound_in(fn)
        for sub in ast.walk(fn):
            if (isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load)
                    and sub.id not in allowed):
                bad.append("{}:{} — {} (в {})".format(
                    label, sub.lineno, sub.id, fn.name))
    return bad


def offenders(path):
    return offenders_source(path.read_text(encoding="utf-8"), path.name)


class TestGuardWorks(unittest.TestCase):
    def test_guard_module_is_clean(self):
        self.assertEqual(offenders(Path(__file__)), [])

    def test_detects_missing_import(self):
        bad = offenders_source("def f():\n    return Qt.Horizontal\n", "bad.py")
        self.assertTrue(any("Qt" in item for item in bad), bad)

    def test_clean_module_passes(self):
        good = "from x import Qt\n\n\ndef f():\n    return Qt.Horizontal\n"
        self.assertEqual(offenders_source(good, "good.py"), [])

    def test_detects_unassigned_widget(self):
        bad = offenders_source(
            "def build():\n    splitter.addWidget(left)\n", "bad.py")
        self.assertTrue(any("splitter" in item for item in bad), bad)

    def test_local_assignment_is_fine(self):
        good = ("def build():\n"
                "    splitter = object()\n"
                "    splitter.addWidget(1)\n")
        self.assertEqual(offenders_source(good, "good.py"), [])

    def test_prose_is_not_usage(self):
        tree = ast.parse('"""Не зависит от переводов Qt."""\n\n\ndef f():\n    return 1\n')
        self.assertFalse(uses_attribute(tree, "Qt"))

    def test_comment_is_not_usage(self):
        tree = ast.parse("# Qt.Horizontal в комментарии\ndef f():\n    return 1\n")
        self.assertFalse(uses_attribute(tree, "Qt"))

    def test_string_is_not_usage(self):
        tree = ast.parse('def f():\n    return "Qt.Horizontal"\n')
        self.assertFalse(uses_attribute(tree, "Qt"))

    def test_real_usage_detected(self):
        tree = ast.parse("def f():\n    return Qt.Horizontal\n")
        self.assertTrue(uses_attribute(tree, "Qt"))
        self.assertNotIn("Qt", module_bound(tree))


class TestUiNames(unittest.TestCase):
    def test_no_unbound_names(self):
        bad = []
        for path in sorted(UI.glob("*.py")):
            bad.extend(offenders(path))
        self.assertEqual(bad, [], "несвязанные имена:\n" + "\n".join(bad))

    def test_qt_imported_where_used(self):
        missing = []
        for path in sorted((ROOT / "acustic").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            if not uses_attribute(tree, "Qt"):
                continue
            if "Qt" not in module_bound(tree):
                missing.append(path.relative_to(ROOT).as_posix())
        self.assertEqual(missing, [], "Qt используется без импорта:\n" + "\n".join(missing))


if __name__ == "__main__":
    unittest.main()
