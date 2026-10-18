"""
file_choosers.py - GTK file chooser dialog helpers.
"""

import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk

from gui.file_formats import (
    ALL_SUPPORTED, EXPORT_FILTERS, MESH_FILTERS, OPEN_FILTERS,
    all_patterns, ensure_extension, swap_extension,
)


def _make_filter(name, patterns):
    """Create a Gtk.FileFilter from a name and list of glob patterns."""
    f = Gtk.FileFilter()
    f.set_name(name)
    for p in patterns:
        f.add_pattern(p)
    return f


def _run_dialog(title, parent, action, filters, default_name=None,
                swap_ext=False, initial_dir=None):
    """Run a GTK file chooser dialog.

    Args:
        title: Dialog window title.
        parent: Parent GTK window (or None).
        action: Gtk.FileChooserAction (OPEN or SAVE).
        filters: List of (name, [patterns]) tuples for per-type filters.
        default_name: Default filename for SAVE dialogs (with extension).
        swap_ext: If True, swap the file extension when the filter changes.

    Returns:
        (filename, selected_filter_index) if accepted.
        selected_filter_index is the index into *filters*, or None if
        the "All supported" filter was active.
        Returns (None, None) if cancelled.
    """
    is_save = (action == Gtk.FileChooserAction.SAVE)
    ok_stock = Gtk.STOCK_SAVE if is_save else Gtk.STOCK_OPEN

    dialog = Gtk.FileChooserDialog(
        title=title, parent=parent, action=action,
    )
    dialog.add_buttons(
        Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
        ok_stock, Gtk.ResponseType.OK,
    )

    # Per-type filters
    gtk_filters = []
    for entry in filters:
        name, patterns = entry[0], entry[1]
        f = _make_filter(name, patterns)
        dialog.add_filter(f)
        gtk_filters.append(f)

    # "All supported" catch-all filter
    all_filter = _make_filter(ALL_SUPPORTED, all_patterns(filters))
    dialog.add_filter(all_filter)

    if initial_dir:
        dialog.set_current_folder(initial_dir)

    if is_save:
        dialog.set_do_overwrite_confirmation(True)
        if default_name:
            dialog.set_current_name(default_name)

    # Auto-swap extension when user switches filter
    if swap_ext:
        entry_for_filter = {
            id(f): entry for f, entry in zip(gtk_filters, filters)}

        def _on_filter_changed(dlg, _pspec):
            entry = entry_for_filter.get(id(dlg.get_filter()))
            if entry is None:
                return
            name = dlg.get_current_name() or ""
            swapped = swap_extension(name, entry)
            if swapped != name:
                dlg.set_current_name(swapped)

        dialog.connect("notify::filter", _on_filter_changed)

    response = dialog.run()
    filename = dialog.get_filename()
    selected = dialog.get_filter()
    dialog.destroy()

    while Gtk.events_pending():
        Gtk.main_iteration()

    if response != Gtk.ResponseType.OK or not filename:
        return None, None

    # Map selected Gtk.FileFilter back to an index into filters
    idx = None
    for i, gf in enumerate(gtk_filters):
        if gf == selected:
            idx = i
            break

    return filename, idx


# ── Public API ───────────────────────────────────────────────────────────────

def ask_open_file(parent=None):
    """Show an open dialog for model/mesh files.

    Args:
        parent: Optional parent GTK window.

    Returns:
        Filepath string, or None if cancelled.
    """
    filename, _ = _run_dialog(
        "Select a model or mesh file", parent,
        Gtk.FileChooserAction.OPEN, OPEN_FILTERS,
    )
    return filename


def ask_save_mesh_file(parent, default_name, initial_dir=None):
    """Show a save dialog for mesh files (Gmsh or JSON).

    Args:
        parent: Parent GTK window.
        default_name: Default filename stem (without extension).
        initial_dir: Folder to open in (e.g. the last save location).

    Returns:
        Tuple of (filepath, format) where format is one of "msh",
        "meshdata_json", or "json", or None if cancelled.
    """
    filename, idx = _run_dialog(
        "Save Mesh File", parent,
        Gtk.FileChooserAction.SAVE, MESH_FILTERS,
        default_name=f"{default_name}.msh", swap_ext=True,
        initial_dir=initial_dir,
    )
    if filename is None:
        return None
    return ensure_extension(MESH_FILTERS, filename, idx)


def ask_export_file(parent, default_name, initial_dir=None):
    """Show a save dialog for CAD model export (JSON or STEP).

    Args:
        parent: Parent GTK window.
        default_name: Default filename stem (without extension).
        initial_dir: Folder to open in (e.g. the last save location).

    Returns:
        Tuple of (filepath, format) where format is "step" or "json",
        or None if cancelled.
    """
    filename, idx = _run_dialog(
        "Export CAD Model", parent,
        Gtk.FileChooserAction.SAVE, EXPORT_FILTERS,
        default_name=f"{default_name}.step", swap_ext=True,
        initial_dir=initial_dir,
    )
    if filename is None:
        return None
    return ensure_extension(EXPORT_FILTERS, filename, idx)
