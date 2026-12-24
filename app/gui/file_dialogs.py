"""
file_dialogs.py - Qt file dialogs for opening, exporting and saving.

The filters, format keys and extension rules come from the toolkit-free
``gui.file_formats``; this module only drives ``QFileDialog``. On Windows the
dialogs are the native ones.
"""
import sys

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from gui.file_formats import (
    ALL_SUPPORTED, EXPORT_FILTERS, MESH_FILTERS, OPEN_FILTERS,
    list_all_patterns, get_default_extension, ensure_extension,
)


def _build_name_filters(filters):
    """Qt name-filter strings: one per entry, then the "All supported" one."""
    return [entry[0] for entry in filters] + [
        f"{ALL_SUPPORTED} ({' '.join(list_all_patterns(filters))})"]


def make_save_dialog(parent, title, filters, default_name, initial_dir=None):
    """Build (don't run) a save dialog for ``filters``.

    Switching the file type swaps the typed name's extension to match: Qt's
    own dialog does that itself, and so should the Windows native one (checked
    by hand, Qt6-Migration Test.md T9). The handler
    below keeps the default suffix in step with the chosen type, so a name
    typed without an extension gets the right one before the overwrite check.
    """
    dialog = QFileDialog(parent, title)
    dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
    dialog.setFileMode(QFileDialog.FileMode.AnyFile)
    names = _build_name_filters(filters)
    dialog.setNameFilters(names)
    dialog.selectNameFilter(names[0])
    dialog.setDefaultSuffix(get_default_extension(filters[0]).lstrip("."))
    if initial_dir:
        dialog.setDirectory(initial_dir)
    dialog.selectFile(default_name)

    def _handle_filter_selected(name):
        idx = names.index(name) if name in names else len(filters)
        # "All supported" has no single extension; ensure_extension decides.
        suffix = (get_default_extension(filters[idx]).lstrip(".")
                  if idx < len(filters) else "")
        dialog.setDefaultSuffix(suffix)

    dialog.filterSelected.connect(_handle_filter_selected)
    return dialog


def get_save_dialog_result(dialog, filters):
    """``(filename, format_key)`` from an accepted save dialog.

    The selected filter decides the format; "All supported" falls back to the
    typed extension (see ``ensure_extension``).
    """
    filename = dialog.selectedFiles()[0]
    names = _build_name_filters(filters)
    selected = dialog.selectedNameFilter()
    idx = names.index(selected) if selected in names[:len(filters)] else None
    return ensure_extension(filters, filename, idx)


def _run_save_dialog(parent, title, filters, default_name, initial_dir):
    dialog = make_save_dialog(parent, title, filters, default_name,
                              initial_dir)
    if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selectedFiles():
        return None
    return get_save_dialog_result(dialog, filters)


# ── Public API ───────────────────────────────────────────────────────────────

def ask_open_file(parent=None):
    """Show an open dialog for model/mesh files.

    Creates the ``QApplication`` when called from a script that has none (e.g.
    ``visualize.py``).

    Returns:
        Filepath string, or None if cancelled.
    """
    _app = QApplication.instance() or QApplication(sys.argv)
    filename, _ = QFileDialog.getOpenFileName(
        parent, "Select a model or mesh file", "",
        ";;".join(_build_name_filters(OPEN_FILTERS)))
    return filename or None


def ask_save_mesh_file(parent, default_name, initial_dir=None):
    """Show a save dialog for mesh files (Gmsh or JSON).

    Args:
        parent: Parent window.
        default_name: Default filename stem (without extension).
        initial_dir: Folder to open in (e.g. the last save location).

    Returns:
        Tuple of (filepath, format) where format is one of "msh",
        "meshdata_json", "json", or "meshdata_json_composite", or None if
        cancelled.
    """
    return _run_save_dialog(parent, "Save Mesh File", MESH_FILTERS,
                            f"{default_name}.msh", initial_dir)


def ask_export_file(parent, default_name, initial_dir=None):
    """Show a save dialog for CAD model export (JSON or STEP).

    Args:
        parent: Parent window.
        default_name: Default filename stem (without extension).
        initial_dir: Folder to open in (e.g. the last save location).

    Returns:
        Tuple of (filepath, format) where format is "step" or "json",
        or None if cancelled.
    """
    return _run_save_dialog(parent, "Export CAD Model", EXPORT_FILTERS,
                            f"{default_name}.step", initial_dir)
