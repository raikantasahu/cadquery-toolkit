"""
app_qt.py - CadQuery Model Studio (Qt 6 GUI)

Entry point for the Qt GUI. The window and widgets live in the ``gui`` package
(a thin shell over the toolkit-free app_core.AppCore); this module only checks
the dependencies and starts the application.

Usage:
    python app_qt.py
"""
# Lazy annotations (PEP 563): keep signatures from evaluating names of the
# guarded import block below at definition time (T1.3).
from __future__ import annotations

import logging
import os
import sys

# Without PySide6 there is no dialog to show, so a missing Qt fails here — with
# a message that says what to do instead.
try:
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication, QMessageBox
except ImportError as _qt_exc:
    raise ImportError(
        f"The GUI needs Qt 6 (PySide6): {_qt_exc}. Install the project env "
        "(conda env create -f environment.yml; FreeCAD brings PySide6). "
        "The command-line tools work without it: app_cli.py, "
        "mesh_step_model.py, step_to_cadmodeldata.py."
    ) from _qt_exc

# Dependency-sensitive imports are guarded as one block (Architecture-Review
# T1.3): a missing dependency (cadquery/freecad/vtk/gmsh) on this chain would
# otherwise crash at module load with a raw traceback before main() can show a
# friendly dialog.
try:
    from converter import HAS_FREECAD
    from gui.main_window import ICON_PATH, MainWindow

    _IMPORT_ERROR = None
except ImportError as _exc:
    _IMPORT_ERROR = _exc


def _show_import_error(exc: ImportError) -> None:
    """Friendly dialog when a required dependency is missing (T1.3)."""
    missing = getattr(exc, "name", None) or "a required module"
    box = QMessageBox(QMessageBox.Icon.Critical, "Missing Dependencies",
                      "Missing Dependencies")
    box.setInformativeText(
        f"Could not start: '{missing}' is not available.\n\n"
        f"  {exc}\n\n"
        "Install the project dependencies in the conda environment "
        "(e.g. cadquery, freecad) and try again."
    )
    box.exec()


def _show_dependency_error(message: str) -> None:
    """Dialog for a dependency that imports but is unusable (e.g. FreeCAD)."""
    box = QMessageBox(QMessageBox.Icon.Critical, "Missing Dependencies",
                      "Missing Dependencies")
    box.setInformativeText(message)
    box.exec()


def _configure_linux_display() -> None:
    """Default to the local X display when launched without one (Linux only)."""
    if not sys.platform.startswith("linux"):
        return
    if 'DISPLAY' not in os.environ or not os.environ['DISPLAY']:
        os.environ['DISPLAY'] = ':0'


def main():
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    _configure_linux_display()

    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("CadQuery Model Studio")

    # A dependency was missing at import (guarded block above): report it loudly
    # to stderr (developers) and via a friendly dialog (users), then exit.
    if _IMPORT_ERROR is not None:
        import traceback
        traceback.print_exception(type(_IMPORT_ERROR), _IMPORT_ERROR,
                                  _IMPORT_ERROR.__traceback__)
        _show_import_error(_IMPORT_ERROR)
        return 1

    # FreeCAD can be absent while cadquery imports, so check it here.
    if not HAS_FREECAD:
        _show_dependency_error(
            "FreeCAD not installed.\nRun: conda install -c conda-forge freecad")
        return 1

    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
