"""Qt6-Migration T1 — the toolkit-free GUI helpers in ``gui/``.

These were lifted out of the GTK widgets (ModelBuilder, file_choosers,
mesh_settings) so the Qt GUI inherits the same answers. The expected values pin
the GTK behavior as it stood before the move.
"""
import inspect
import subprocess
import sys
from pathlib import Path
from typing import Optional, Union

import pytest

from gui.file_formats import (
    ALL_SUPPORTED, EXPORT_FILTERS, MESH_FILTERS, OPEN_FILTERS,
    all_patterns, ensure_extension, swap_extension,
)
from gui.params import convert_value, type_name
from gui.refinements import (
    ROUND_TRIP_ACTIONS, mesh_settings_values, parse_positive, region_to_row,
    row_to_region,
)

APP_DIR = Path(__file__).resolve().parent.parent
EMPTY = inspect.Parameter.empty


def test_helpers_import_without_a_gui_toolkit():
    code = (
        "import gui, gui.params, gui.file_formats, gui.refinements, sys\n"
        "leaked = [m for m in ('gi', 'PySide6') if m in sys.modules]\n"
        "assert not leaked, leaked\n"
        "print('clean')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=APP_DIR,
                       capture_output=True, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "clean" in r.stdout


# ---- gui.params --------------------------------------------------------------

@pytest.mark.parametrize("annotation, expected", [
    (int, "int"),
    (float, "float"),
    (bool, "bool"),
    (str, "str"),
    (Optional[float], "float?"),
    (EMPTY, ""),
    (Union[int, str], str(Union[int, str])),
])
def test_type_name(annotation, expected):
    assert type_name(annotation) == expected


@pytest.mark.parametrize("text, annotation, has_default, expected", [
    ("", float, True, None),
    ("   ", Optional[float], False, None),
    ("None", int, False, None),
    ("null", float, False, None),
    ("Yes", bool, False, True),
    ("1", bool, False, True),
    ("0", bool, False, False),
    ("no", bool, False, False),
    ("3", int, False, 3),
    ("2", float, False, 2.0),
    (" hi ", str, False, "hi"),
    ("4", Optional[int], False, 4),
    ("1", EMPTY, False, 1),
    ("1.5", EMPTY, False, 1.5),
    ("abc", EMPTY, False, "abc"),
    ("true", EMPTY, False, True),
    ("no", EMPTY, False, False),
    ("a,b", list, False, "a,b"),
])
def test_convert_value(text, annotation, has_default, expected):
    value = convert_value(text, annotation, "x", has_default)
    assert value == expected
    assert type(value) is type(expected)


@pytest.mark.parametrize("text, annotation, message", [
    ("", float, "Parameter 'x' is required"),
    ("maybe", bool, "Parameter 'x' expects boolean"),
    ("3.5", int, "Parameter 'x' expects integer"),
    ("a", float, "Parameter 'x' expects number"),
    ("a", Optional[float], "Parameter 'x' expects number"),
])
def test_convert_value_errors(text, annotation, message):
    with pytest.raises(ValueError) as exc:
        convert_value(text, annotation, "x", False)
    assert str(exc.value) == message


# ---- gui.file_formats --------------------------------------------------------

def test_filter_tables():
    assert [f[2] for f in MESH_FILTERS] == ["msh", "meshdata_json", "json"]
    assert [f[2] for f in EXPORT_FILTERS] == ["step", "json"]
    assert [f[0] for f in OPEN_FILTERS] == [
        "JSON files (*.json)", "MeshData XML (*.xml)", "Gmsh mesh (*.msh)",
        "STEP files (*.step *.stp)"]
    assert ALL_SUPPORTED == "All supported formats"
    assert all_patterns(EXPORT_FILTERS) == ["*.step", "*.stp", "*.json"]
    assert all_patterns(MESH_FILTERS) == ["*.msh", "*.json"]   # no duplicates


@pytest.mark.parametrize("entry", MESH_FILTERS + EXPORT_FILTERS + OPEN_FILTERS)
def test_display_names_end_with_their_patterns(entry):
    """Qt reads a filter's patterns from the "(...)" in its name, split on
    spaces; a comma there would become part of the extension."""
    assert entry[0].endswith(f"({' '.join(entry[1])})")


@pytest.mark.parametrize("filters, name, idx, expected", [
    # A chosen filter appends its extension when the name lacks one of its own.
    (MESH_FILTERS, "m", 0, ("m.msh", "msh")),
    (MESH_FILTERS, "m.msh", 2, ("m.msh.json", "json")),
    (MESH_FILTERS, "m.json", 2, ("m.json", "json")),
    (EXPORT_FILTERS, "M.STEP", 0, ("M.STEP", "step")),
    (EXPORT_FILTERS, "m.stp", 0, ("m.stp", "step")),
    # "All supported": the first filter matching the typed extension decides.
    (MESH_FILTERS, "x.json", None, ("x.json", "meshdata_json")),
    (EXPORT_FILTERS, "x.stp", None, ("x.stp", "step")),
    (MESH_FILTERS, "m", None, ("m.msh", "msh")),
    (EXPORT_FILTERS, "m.txt", None, ("m.txt.step", "step")),
])
def test_ensure_extension(filters, name, idx, expected):
    assert ensure_extension(filters, name, idx) == expected


@pytest.mark.parametrize("name, entry, expected", [
    ("m.msh", MESH_FILTERS[1], "m.json"),
    ("a.b.msh", MESH_FILTERS[2], "a.b.json"),
    ("m.json", EXPORT_FILTERS[0], "m.step"),
    ("noext", MESH_FILTERS[1], "noext"),
    (".msh", MESH_FILTERS[1], ".msh"),
    ("", MESH_FILTERS[1], ""),
])
def test_swap_extension(name, entry, expected):
    assert swap_extension(name, entry) == expected


# ---- gui.refinements ---------------------------------------------------------

VERTEX_REGION = {'scope': 'local', 'vertex_pid': 'V3',
                 'vertex_label': 'Vertex 1', 'fine_size': 0.5, 'radius': 2.0}
EDGE_REGION = {'scope': 'contact', 'edge_pid': 'E7',
               'edge_label': 'Edge 2', 'fine_size': 0.25, 'radius': 1.5}


def test_region_rows_round_trip():
    assert region_to_row(VERTEX_REGION) == [
        'local', 'V3', '0.5', '2', 'Vertex 1', 'vertex']
    assert region_to_row(EDGE_REGION) == [
        'contact', 'E7', '0.25', '1.5', 'Edge 2', 'edge']
    for region in (VERTEX_REGION, EDGE_REGION):
        assert row_to_region(region_to_row(region)) == region


def test_row_with_bad_size_is_dropped():
    row = region_to_row(VERTEX_REGION)
    row[2] = "fine"
    assert row_to_region(row) is None


@pytest.mark.parametrize("text, expected", [
    ("1.50", "1.5"), ("2", "2"), ("0", None), ("-1", None),
    ("abc", None), (None, None),
])
def test_parse_positive(text, expected):
    assert parse_positive(text) == expected


def _values(action='ok', mesh_type='tet4', extrude_checked=False,
            sag_enabled=False, rows=None):
    return mesh_settings_values(
        action=action, mesh_type=mesh_type, element_size=5.0,
        sag_enabled=sag_enabled, sag_value=0.01,
        extrude_checked=extrude_checked, num_layers=3.0,
        rows=rows if rows is not None else [region_to_row(VERTEX_REGION)],
        active_tab=1, cap_face_pid='F4')


def test_cancel_returns_none():
    assert _values(action=None) is None


def test_ok_values_match_the_gtk_dialog():
    v = _values()
    assert list(v) == [
        'mesh_type', 'element_size', 'sag_enabled', 'sag_value',
        'relative_sag_tolerance', 'extrude_enabled', 'num_layers',
        'refinements', '_all_refinements', 'active_tab', '_action',
        'extrusion']
    assert v['refinements'] == v['_all_refinements'] == [VERTEX_REGION]
    assert v['relative_sag_tolerance'] is None
    assert v['num_layers'] == 3 and type(v['num_layers']) is int
    assert v['extrusion'] is None
    assert v['_action'] == 'ok'
    assert _values(sag_enabled=True)['relative_sag_tolerance'] == 0.01


def test_extrusion_counts_only_for_hex8_and_suppresses_refinement():
    v = _values(mesh_type='hex8', extrude_checked=True)
    assert v['extrude_enabled'] is True
    assert v['refinements'] == []
    assert v['_all_refinements'] == [VERTEX_REGION]
    assert v['extrusion'] == {'cap_face': 'F4', 'num_layers': 3}
    v = _values(mesh_type='tet4', extrude_checked=True)
    assert v['extrude_enabled'] is False
    assert v['extrusion'] is None


@pytest.mark.parametrize("action", ROUND_TRIP_ACTIONS)
def test_round_trip_actions_keep_settings_without_extrusion(action):
    v = _values(action=action)
    assert v['_action'] == action
    assert 'extrusion' not in v
    assert v['_all_refinements'] == [VERTEX_REGION]
