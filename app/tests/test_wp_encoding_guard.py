"""Windows-Portability T1 — every text-mode file open names its encoding.

Without ``encoding=``, Python uses the platform's locale encoding: UTF-8 on
Linux, cp1252 on Windows — so a non-ASCII name (a STEP product name, a YAML
owner) reads back garbled or crashes, but only on Windows. This scan catches a
missing ``encoding=`` on Linux, before a Windows run would.

App code (not tests) must also pass ``newline="\\n"`` when writing text, so
exported files are byte-identical across platforms (no CRLF on Windows).

Static (AST) rather than runtime: it covers every call site, not just the ones
a test happens to exercise, and reports file:line.
"""
import ast
import os
import subprocess

import pytest

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ``<name>.open(...)`` receivers that are not file opens (``gmsh.open(path)``
# loads a model; it takes no encoding).
_NON_FILE_OPENERS = {"gmsh"}


def _list_tracked_py_files():
    try:
        out = subprocess.run(["git", "ls-files", "*.py"], cwd=APP_DIR,
                             capture_output=True, encoding="utf-8",
                             check=True).stdout
    except (OSError, subprocess.CalledProcessError) as exc:
        pytest.skip(f"git ls-files unavailable ({exc}); cannot list tracked files")
    return [p for p in out.splitlines() if p]


def _get_const_str(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def _get_open_mode(call):
    """The mode string of an open-like call, '' if defaulted, None if dynamic."""
    for kw in call.keywords:
        if kw.arg == "mode":
            return _get_const_str(kw.value)
    func = call.func
    # open(path, mode) vs path.open(mode)
    pos = 1 if isinstance(func, ast.Name) else 0
    if len(call.args) > pos:
        return _get_const_str(call.args[pos])
    return ""


def _find_text_io_calls(tree):
    """Yield (call, kind, writes) for text-mode file I/O calls in ``tree``."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "open":
            kind = "open"
        elif isinstance(func, ast.Attribute) and func.attr == "open":
            if isinstance(func.value, ast.Name) and func.value.id in _NON_FILE_OPENERS:
                continue
            kind = "open"
        elif isinstance(func, ast.Attribute) and func.attr in ("read_text", "write_text"):
            yield node, func.attr, func.attr == "write_text"
            continue
        else:
            continue
        mode = _get_open_mode(node)
        if mode is not None and "b" in mode:
            continue
        writes = mode is None or any(c in mode for c in "wax+")
        yield node, kind, writes


def _list_keywords(call):
    return {kw.arg for kw in call.keywords}


def _find_locale_decoded_subprocess_calls(tree):
    """``subprocess.*(..., text=True)`` without ``encoding=`` decodes the
    child's output with the locale encoding (cp1252 on Windows)."""
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "subprocess"):
            continue
        kws = {kw.arg: kw.value for kw in node.keywords}
        textual = any(isinstance(kws.get(k), ast.Constant) and kws[k].value is True
                      for k in ("text", "universal_newlines"))
        if textual and "encoding" not in kws:
            yield node


def test_text_file_io_names_encoding_and_newline():
    problems = []
    for rel in _list_tracked_py_files():
        with open(os.path.join(APP_DIR, rel), encoding="utf-8") as f:
            tree = ast.parse(f.read(), filename=rel)
        is_test = rel.startswith("tests/")
        for call, kind, writes in _find_text_io_calls(tree):
            kws = _list_keywords(call)
            if "encoding" not in kws:
                problems.append(f"{rel}:{call.lineno}: {kind}() without encoding=")
            if writes and not is_test and kind == "open" and "newline" not in kws:
                problems.append(f"{rel}:{call.lineno}: text write without newline=")
            if kind == "write_text" and not is_test and "newline" not in kws:
                problems.append(f"{rel}:{call.lineno}: write_text() without newline=")
        for call in _find_locale_decoded_subprocess_calls(tree):
            problems.append(f"{rel}:{call.lineno}: subprocess text=True without encoding=")
    assert not problems, (
        "Text-mode file I/O and subprocess output must name encoding='utf-8' "
        "(and, in app code, newline='\\n' when writing):\n  " + "\n  ".join(problems))
