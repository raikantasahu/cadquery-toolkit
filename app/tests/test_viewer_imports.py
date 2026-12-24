"""Refactor C: the viewer package imports without any GUI toolkit.

The pure pyvista/numpy rendering+picking modules (style/picking/scene/viewers)
must be importable — and their pure logic testable — without pulling in the
``ModelViewer`` controller; a lazy ``viewer/__init__`` (PEP 562) makes that hold.
Since Qt6-Migration P1 the controller itself is toolkit-free too: nothing in the
package imports ``gi`` or PySide6. These pin both so a regression fails loudly.
"""
import os
import subprocess
import sys

from viewer.picking import _compute_next_auto_pick_number

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_pure_viewer_modules_do_not_pull_controller():
    """Importing the rendering/picking submodules leaves the controller layer
    unimported. Checked in a fresh interpreter so the assertion is about what
    *these* imports drag in, not what the pytest session loaded."""
    code = (
        "import viewer.style, viewer.picking, viewer.scene, viewer.viewers\n"
        "import sys\n"
        "leaked = sorted(m for m in sys.modules\n"
        "                if m in ('viewer.model_viewer', 'viewer.mesh_viewer'))\n"
        "assert not leaked, leaked\n"
        "print('clean')\n"
    )
    r = subprocess.run([sys.executable, "-c", code],
                       cwd=APP_DIR, capture_output=True, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "clean" in r.stdout


def test_viewer_package_imports_no_gui_toolkit():
    """The whole package, controller included, loads without gi or PySide6."""
    code = (
        "import viewer.model_viewer, viewer.mesh_viewer\n"
        "import sys\n"
        "leaked = sorted(m for m in ('gi', 'PySide6', 'PyQt5', 'PyQt6')\n"
        "                if m in sys.modules)\n"
        "assert not leaked, leaked\n"
        "print('clean')\n"
    )
    r = subprocess.run([sys.executable, "-c", code],
                       cwd=APP_DIR, capture_output=True, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "clean" in r.stdout


def test_model_viewer_resolves_lazily():
    """The package still exposes the public names — they just load on access."""
    code = (
        "import viewer\n"
        "assert 'viewer.model_viewer' not in __import__('sys').modules\n"
        "assert viewer.ModelViewer.__name__ == 'ModelViewer'\n"  # triggers lazy load
        "assert 'viewer.model_viewer' in __import__('sys').modules\n"
        "print('ok')\n"
    )
    r = subprocess.run([sys.executable, "-c", code],
                       cwd=APP_DIR, capture_output=True, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "ok" in r.stdout


def test_next_auto_pick_number_pure_logic():
    """A pure picking helper, unit-testable headlessly (no plotter)."""
    assert _compute_next_auto_pick_number([]) == 1
    assert _compute_next_auto_pick_number([("F0", "Face 1"), ("F3", "Face 3")]) == 4
    assert _compute_next_auto_pick_number([("V0", "Vertex 2")], prefix="Vertex") == 3
    # a user-renamed label doesn't match "{prefix} N" and is ignored
    assert _compute_next_auto_pick_number([("F0", "Top surface")]) == 1
