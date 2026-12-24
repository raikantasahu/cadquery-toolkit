"""Qt6-Migration T5/R6/R7 — the Qt save dialogs route on the chosen file type.

The dialogs are built but never run. Qt's own (non-native) dialog is forced so
the behavior is the same on Linux and Windows; the Windows native dialog is
checked by hand (Test.md T9).
"""
import pytest
from PySide6.QtWidgets import QFileDialog

from gui.file_dialogs import make_save_dialog, get_save_dialog_result
from gui.file_formats import ALL_SUPPORTED, EXPORT_FILTERS, MESH_FILTERS


@pytest.fixture
def make(qtbot, tmp_path):
    def _make(filters, default_name):
        dialog = make_save_dialog(None, "Save", filters, default_name,
                                  initial_dir=str(tmp_path))
        dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
        qtbot.addWidget(dialog)
        return dialog
    return _make


def _format_qt_path(path):
    """``path`` as Qt reports it: always with "/" separators, on every OS."""
    return path.as_posix()


def _choose(dialog, name):
    """Pick a file type as the user would (Qt emits filterSelected then)."""
    dialog.selectNameFilter(name)
    dialog.filterSelected.emit(name)


def test_filters_and_defaults(make, tmp_path):
    dialog = make(MESH_FILTERS, "box.msh")
    assert dialog.nameFilters() == [
        "Gmsh files (*.msh)", "MeshData JSON (*.json)", "Simple JSON (*.json)",
        "MeshData JSON composite (*.json)", f"{ALL_SUPPORTED} (*.msh *.json)"]
    assert dialog.selectedNameFilter() == "Gmsh files (*.msh)"
    assert dialog.acceptMode() == QFileDialog.AcceptMode.AcceptSave
    assert dialog.selectedFiles() == [_format_qt_path(tmp_path / "box.msh")]
    assert dialog.defaultSuffix() == "msh"
    assert not dialog.testOption(QFileDialog.Option.DontConfirmOverwrite)


@pytest.mark.parametrize("choice, expected_name, fmt, suffix", [
    (1, "box.json", "meshdata_json", "json"),
    (2, "box.json", "json", "json"),
    (3, "box.json", "meshdata_json_composite", "json"),
    (0, "box.msh", "msh", "msh"),
])
def test_file_type_decides_extension_and_format(make, tmp_path, choice,
                                                expected_name, fmt, suffix):
    dialog = make(MESH_FILTERS, "box.msh")
    _choose(dialog, dialog.nameFilters()[choice])
    assert dialog.defaultSuffix() == suffix
    assert get_save_dialog_result(dialog, MESH_FILTERS) == (
        _format_qt_path(tmp_path / expected_name), fmt)


def test_all_supported_routes_on_the_typed_extension(make, tmp_path):
    dialog = make(EXPORT_FILTERS, "part.step")
    _choose(dialog, dialog.nameFilters()[-1])
    assert dialog.defaultSuffix() == ""
    dialog.selectFile("part.json")
    assert get_save_dialog_result(dialog, EXPORT_FILTERS) == (
        _format_qt_path(tmp_path / "part.json"), "json")


def test_name_without_extension_gets_the_chosen_one(make, tmp_path):
    dialog = make(EXPORT_FILTERS, "part.step")
    _choose(dialog, dialog.nameFilters()[1])
    dialog.selectFile("part")
    assert get_save_dialog_result(dialog, EXPORT_FILTERS) == (
        _format_qt_path(tmp_path / "part.json"), "json")


def test_step_type_gives_a_clean_step_extension(make, tmp_path):
    """Regression: a "(*.step, *.stp)" label made Qt write "part.step,"."""
    dialog = make(EXPORT_FILTERS, "part.json")
    _choose(dialog, dialog.nameFilters()[1])
    _choose(dialog, dialog.nameFilters()[0])
    assert get_save_dialog_result(dialog, EXPORT_FILTERS) == (
        _format_qt_path(tmp_path / "part.step"), "step")
