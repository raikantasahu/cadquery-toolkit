"""Qt6-Migration T8 — app_qt fails loudly, and Qt stays inside the GUI layer.

- Without PySide6, importing ``app_qt`` raises an ImportError that names the CLIs.
- Without cadquery, ``app_qt`` still loads and records ``_IMPORT_ERROR`` so
  ``main()`` can show the Missing Dependencies dialog (T1.3).
- Toolkit boundary (R11): only ``app_qt.py`` and ``gui/`` import a Qt binding;
  the core, viewer, mesher, CLIs, … stay toolkit-free.
- No tracked file imports ``gi`` (GTK is gone, R10).
- The Linux-only ``DISPLAY`` default (moved from app_gtk).

Each probe runs in a fresh interpreter so the import hooks can't leak.
"""
import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

APP_DIR = Path(__file__).resolve().parent.parent

_BLOCK = r"""
import builtins
_real = builtins.__import__
def _fake(name, *a, **k):
    if name == {mod!r} or name.startswith({mod!r} + "."):
        raise ImportError("No module named " + repr({mod!r}), name={mod!r})
    return _real(name, *a, **k)
builtins.__import__ = _fake
"""

_NO_QT_PROBE = _BLOCK.format(mod="PySide6") + r"""
try:
    import app_qt
except ImportError as exc:
    print(exc)
else:
    raise SystemExit("app_qt imported without PySide6")
"""

_NO_CADQUERY_PROBE = _BLOCK.format(mod="cadquery") + r"""
import app_qt
assert app_qt._IMPORT_ERROR is not None, "_IMPORT_ERROR not set"
assert app_qt._IMPORT_ERROR.name == "cadquery", app_qt._IMPORT_ERROR.name
assert hasattr(app_qt, "main") and hasattr(app_qt, "_show_import_error")
print("OK")
"""

_DISPLAY_PROBE = r"""
import os, sys
import app_qt
sys.platform = {platform!r}
app_qt._configure_linux_display()
print("DISPLAY=" + os.environ.get("DISPLAY", "<unset>"))
for var in ("__GLX_VENDOR_LIBRARY_NAME", "LIBGL_ALWAYS_SOFTWARE"):
    assert var not in os.environ, var + " was set"
"""


def _run(code, env=None):
    return subprocess.run([sys.executable, "-c", code], cwd=APP_DIR, env=env,
                          capture_output=True, encoding="utf-8")


def test_missing_pyside6_names_the_clis():
    res = _run(_NO_QT_PROBE)
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    for cli in ("app_cli.py", "mesh_step_model.py", "step_to_cadmodeldata.py"):
        assert cli in res.stdout
    assert "PySide6" in res.stdout


def test_app_qt_loads_without_cadquery():
    res = _run(_NO_CADQUERY_PROBE)
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    assert "OK" in res.stdout


def test_app_qt_imports_normally():
    res = _run("import app_qt; assert app_qt._IMPORT_ERROR is None, "
               "app_qt._IMPORT_ERROR; print('OK')")
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    assert "OK" in res.stdout


@pytest.mark.parametrize("platform, expected", [
    ("linux", "DISPLAY=:0"),
    ("win32", "DISPLAY=<unset>"),
])
def test_display_default_is_linux_only(platform, expected):
    env = {k: v for k, v in os.environ.items()
           if k not in ("DISPLAY", "__GLX_VENDOR_LIBRARY_NAME",
                        "LIBGL_ALWAYS_SOFTWARE")}
    res = _run(_DISPLAY_PROBE.format(platform=platform), env)
    assert res.returncode == 0, (res.stdout + res.stderr)[-1500:]
    assert expected in res.stdout


# ---- Toolkit boundary --------------------------------------------------------

QT_MODULES = ("PySide6", "PySide2", "PyQt5", "PyQt6", "qtpy", "pyvistaqt")


def _list_tracked_py_files():
    out = subprocess.run(["git", "ls-files", "*.py"], cwd=APP_DIR,
                         capture_output=True, encoding="utf-8", check=True)
    return [APP_DIR / line for line in out.stdout.splitlines()]


def _list_imported_roots(path):
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.module.split(".")[0]


def _can_import_qt(rel):
    parts = rel.parts
    return rel.as_posix() == "app_qt.py" or parts[0] in ("gui", "tests")


def test_no_file_imports_gtk():
    offenders = [path.relative_to(APP_DIR).as_posix()
                 for path in _list_tracked_py_files()
                 if "gi" in set(_list_imported_roots(path))]
    assert offenders == [], "gi (GTK) imported by:\n" + "\n".join(offenders)


def test_only_the_gui_layer_imports_qt():
    offenders = []
    for path in _list_tracked_py_files():
        rel = path.relative_to(APP_DIR)
        if _can_import_qt(rel):
            continue
        bad = sorted(set(_list_imported_roots(path)) & set(QT_MODULES))
        if bad:
            offenders.append(f"{rel.as_posix()}: {', '.join(bad)}")
    assert offenders == [], "Qt imported outside app_qt.py/gui/:\n" + "\n".join(offenders)
