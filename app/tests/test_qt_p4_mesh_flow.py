"""Qt6-Migration T7 — the Qt mesh flow: Mesh Settings, Create/View/Save Mesh (R6)."""
import json

import pytest
from PySide6.QtWidgets import QDialog

import gui.main_window as main_window
from gui.mesh_settings import (
    RESPONSE_ADD_CONTACT, RESPONSE_ADD_CONTACT_EDGE, RESPONSE_ADD_LOCAL,
    RESPONSE_ADD_LOCAL_EDGE, RESPONSE_PICK_CAP, MeshSettingsDialog,
    ask_mesh_settings,
)
from gui.refinements import build_mesh_settings_values, convert_region_to_row
from model.tessellation import create_polydatas_per_part
from qt_support import boxes, fake_viewer, select_model, window  # noqa: F401

VERTEX_REGION = {'scope': 'local', 'vertex_pid': 'V3',
                 'vertex_label': 'Vertex 1', 'fine_size': 0.5, 'radius': 2.0}
EDGE_REGION = {'scope': 'contact', 'edge_pid': 'E7',
               'edge_label': 'Edge 2', 'fine_size': 0.25, 'radius': 1.5}


@pytest.fixture
def make_dialog(qtbot):
    def _make(**kwargs):
        dialog = MeshSettingsDialog(**kwargs)
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog
    return _make


# ---- MeshSettingsDialog -------------------------------------------------------

def test_dialog_defaults(make_dialog):
    d = make_dialog()
    assert d.windowTitle() == "Create Mesh"
    assert [d.tabs.tabText(i) for i in range(d.tabs.count())] == [
        "General", "Refinement", "Extruded Hex"]
    assert d.tabs.currentIndex() == 0
    assert [d.mesh_type_combo.itemText(i)
            for i in range(d.mesh_type_combo.count())] == [
        "tet4", "tet10", "hex8", "hex20", "hex27"]
    assert d.mesh_type_combo.currentText() == "tet4"
    size = d.element_size_spin
    assert (size.value(), size.minimum(), size.maximum(), size.singleStep(),
            size.decimals()) == (5.0, 0.01, 1000.0, 0.5, 2)
    sag = d.sag_spin
    assert not d.sag_check.isChecked() and not sag.isEnabled()
    assert (sag.value(), sag.minimum(), sag.maximum(), sag.singleStep(),
            sag.decimals()) == (0.01, 0.0001, 1.0, 0.001, 4)
    assert not d.extrude_check.isChecked() and not d.extrude_check.isEnabled()
    assert d.cap_value.text() == "(none)"
    layers = d.layers_spin
    assert (layers.value(), layers.minimum(), layers.maximum()) == (1, 1, 1000)
    assert d.region_table.rowCount() == 0
    assert d.create_button.text() == "Create Mesh" and d.create_button.isDefault()


def test_enter_creates_the_mesh(make_dialog, qtbot):
    """Regression: Enter in a field must accept, not cancel."""
    from PySide6.QtCore import Qt
    d = make_dialog()
    d.element_size_spin.setFocus()
    qtbot.keyClick(d.element_size_spin, Qt.Key.Key_Return)
    assert d.result() == QDialog.DialogCode.Accepted


def test_sag_check_enables_its_spin(make_dialog):
    d = make_dialog()
    d.sag_check.setChecked(True)
    assert d.sag_spin.isEnabled()
    d.sag_check.setChecked(False)
    assert not d.sag_spin.isEnabled()


def test_extrusion_enable_rules(make_dialog):
    d = make_dialog()
    d.mesh_type_combo.setCurrentText("hex8")
    assert d.extrude_check.isEnabled()
    assert not d.cap_row.isEnabled() and not d.layers_row.isEnabled()
    assert d.refine_page.isEnabled()

    d.extrude_check.setChecked(True)
    assert d.cap_row.isEnabled() and d.layers_row.isEnabled()
    assert not d.refine_page.isEnabled()

    d.mesh_type_combo.setCurrentText("tet4")
    assert not d.extrude_check.isEnabled()
    assert not d.cap_row.isEnabled()
    assert d.refine_page.isEnabled()


def test_initial_values_are_restored(make_dialog):
    initial = {'mesh_type': 'hex8', 'element_size': 2.5, 'sag_enabled': True,
               'sag_value': 0.02, 'extrude_enabled': True, 'num_layers': 4,
               'active_tab': 2}
    d = make_dialog(cap_face_pid="F4", refinements=[VERTEX_REGION, EDGE_REGION],
                    initial=initial)
    assert d.mesh_type_combo.currentText() == "hex8"
    assert d.element_size_spin.value() == 2.5
    assert d.sag_check.isChecked() and d.sag_spin.value() == 0.02
    assert d.extrude_check.isChecked() and d.layers_spin.value() == 4
    assert d.cap_value.text() == "F4"
    assert d.tabs.currentIndex() == 2
    table = d.region_table
    assert [[table.item(r, c).text() for c in range(4)]
            for r in range(table.rowCount())] == [
        ["local", "V3", "0.5", "2"], ["contact", "E7", "0.25", "1.5"]]


def test_values_match_the_shared_builder(make_dialog):
    d = make_dialog(cap_face_pid="F4", refinements=[VERTEX_REGION])
    d.mesh_type_combo.setCurrentText("hex8")
    d.extrude_check.setChecked(True)
    d.layers_spin.setValue(3)
    d.tabs.setCurrentIndex(2)
    assert d.get_values('ok') == build_mesh_settings_values(
        action='ok', mesh_type='hex8', element_size=5.0, sag_enabled=False,
        sag_value=0.01, extrude_checked=True, num_layers=3,
        rows=[convert_region_to_row(VERTEX_REGION)], active_tab=2, cap_face_pid="F4")
    assert d.get_values(None) is None


@pytest.mark.parametrize("text, expected", [
    ("0.250", "0.25"), ("3", "3"), ("abc", "0.5"), ("-1", "0.5"), ("0", "0.5"),
])
def test_region_size_edits_are_validated(make_dialog, text, expected):
    d = make_dialog(refinements=[VERTEX_REGION])
    d.region_table.item(0, 2).setText(text)
    assert d.region_table.item(0, 2).text() == expected
    assert d.region_table.rows[0][2] == expected


def test_scope_and_anchor_are_read_only(make_dialog):
    from PySide6.QtCore import Qt
    d = make_dialog(refinements=[VERTEX_REGION])
    flags = [d.region_table.item(0, c).flags() & Qt.ItemFlag.ItemIsEditable
             for c in range(4)]
    assert [bool(f) for f in flags] == [False, False, True, True]


def test_remove_region(make_dialog):
    d = make_dialog(refinements=[VERTEX_REGION, EDGE_REGION])
    d.region_table.setCurrentCell(0, 0)
    d.remove_button.click()
    assert d.region_table.rowCount() == 1
    assert d.get_values('ok')['refinements'] == [EDGE_REGION]


@pytest.mark.parametrize("code", [
    RESPONSE_PICK_CAP, RESPONSE_ADD_LOCAL, RESPONSE_ADD_CONTACT,
    RESPONSE_ADD_LOCAL_EDGE, RESPONSE_ADD_CONTACT_EDGE,
])
def test_round_trip_buttons_close_with_their_code(make_dialog, code):
    d = make_dialog()
    if code == RESPONSE_PICK_CAP:
        d.mesh_type_combo.setCurrentText("hex8")
        d.extrude_check.setChecked(True)
    d.round_trip_buttons[code].click()
    assert d.result() == code


def test_open_size_edit_survives_a_round_trip(make_dialog):
    d = make_dialog(refinements=[VERTEX_REGION])
    table = d.region_table
    table.setCurrentCell(0, 3)
    table.editItem(table.item(0, 3))
    table.indexWidget(table.currentIndex()).setText("4.5")
    d.round_trip_buttons[RESPONSE_ADD_LOCAL].click()
    assert d.get_values('add_local')['_all_refinements'][0]['radius'] == 4.5


@pytest.mark.parametrize("result, action", [
    (int(QDialog.DialogCode.Accepted), 'ok'),
    (RESPONSE_PICK_CAP, 'pick_cap'),
    (RESPONSE_ADD_LOCAL, 'add_local'),
    (RESPONSE_ADD_CONTACT, 'add_contact'),
    (RESPONSE_ADD_LOCAL_EDGE, 'add_local_edge'),
    (RESPONSE_ADD_CONTACT_EDGE, 'add_contact_edge'),
    (int(QDialog.DialogCode.Rejected), None),
])
def test_ask_mesh_settings_maps_the_result(monkeypatch, result, action):
    monkeypatch.setattr(MeshSettingsDialog, "exec", lambda self: result)
    values = ask_mesh_settings(None)
    assert (values and values['_action']) == action


# ---- Create Mesh ----------------------------------------------------------------

def _build_settings(action='ok', mesh_type='tet4', element_size=5.0, rows=()):
    return build_mesh_settings_values(
        action=action, mesh_type=mesh_type, element_size=element_size,
        sag_enabled=False, sag_value=0.01, extrude_checked=False, num_layers=1,
        rows=list(rows), active_tab=0, cap_face_pid=None)


class ScriptedSettings:
    """Stands in for ask_mesh_settings: returns ``results`` in turn and records
    each call's keyword arguments."""

    def __init__(self, *results):
        self.results = list(results)
        self.calls = []

    def __call__(self, parent, cap_face_pid=None, refinements=None, initial=None,
                 part_labels=None):
        self.calls.append({'cap_face_pid': cap_face_pid,
                           'refinements': [dict(r) for r in refinements or []],
                           'initial': initial})
        return self.results.pop(0)


def test_create_mesh(window, monkeypatch):
    settings = _build_settings()
    monkeypatch.setattr(main_window, "ask_mesh_settings",
                        ScriptedSettings(settings))
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()

    assert window._core.has_mesh()
    assert window.status_label.text().startswith("Mesh created — Nodes: ")
    assert "Types: " in window.status_label.text()
    assert window._mesh_settings is settings
    for action in ("action_view_mesh", "action_save_mesh", "action_show_stats"):
        assert getattr(window, action).isEnabled()
    assert window.boxes["error"] == []


def test_settings_persist_for_the_same_model(window, monkeypatch):
    first = _build_settings(element_size=6.0)
    script = ScriptedSettings(first, None)
    monkeypatch.setattr(main_window, "ask_mesh_settings", script)
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()
    window.action_create_mesh.trigger()
    assert script.calls[1]['initial'] is first
    assert window.status_label.text() == "Mesh creation cancelled"


def test_create_mesh_cancel(window, monkeypatch):
    monkeypatch.setattr(main_window, "ask_mesh_settings", ScriptedSettings(None))
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()
    assert not window._core.has_mesh()
    assert window.status_label.text() == "Mesh creation cancelled"


@pytest.mark.parametrize("action, kind, title, region", [
    ("add_local", "vertex", "Pick Refinement Vertex",
     {'scope': 'local', 'vertex_pid': 'V1', 'vertex_label': 'Picked',
      'fine_size': 0.5, 'radius': 2.0}),
    ("add_contact", "vertex", "Pick Refinement Vertex",
     {'scope': 'contact', 'vertex_pid': 'V1', 'vertex_label': 'Picked',
      'fine_size': 0.5, 'radius': 2.0}),
    ("add_local_edge", "edge", "Pick Refinement Edge",
     {'scope': 'local', 'edge_pid': 'V1', 'edge_label': 'Picked',
      'fine_size': 0.5, 'radius': 2.0}),
    ("add_contact_edge", "edge", "Pick Refinement Edge",
     {'scope': 'contact', 'edge_pid': 'V1', 'edge_label': 'Picked',
      'fine_size': 0.5, 'radius': 2.0}),
])
def test_add_region_round_trip(window, monkeypatch, action, kind, title, region):
    first = _build_settings(action=action, rows=[convert_region_to_row(VERTEX_REGION)])
    script = ScriptedSettings(first, None)
    picks = []

    def fake_pick(parent, model_data, kind, single, title, initial):
        picks.append((kind, single, title, initial))
        return ("V1", "Picked")

    monkeypatch.setattr(main_window, "ask_mesh_settings", script)
    monkeypatch.setattr(main_window, "pick_entities", fake_pick)
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()

    assert picks == [(kind, True, title, [])]
    # Reopened with the edited table + the new region, and the prior state.
    assert script.calls[1]['refinements'] == [VERTEX_REGION, region]
    assert script.calls[1]['initial'] is first
    assert window._refinements == [VERTEX_REGION, region]


def test_pick_cap_round_trip(window, monkeypatch):
    script = ScriptedSettings(_build_settings(action='pick_cap'),
                              _build_settings(action='pick_cap'), None)
    picks = []

    def fake_pick(parent, model_data, kind, single, title, initial):
        picks.append((kind, title, initial))
        return ("F2", "Face 3")

    monkeypatch.setattr(main_window, "ask_mesh_settings", script)
    monkeypatch.setattr(main_window, "pick_entities", fake_pick)
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()

    assert picks == [("face", "Pick Cap Face", []),
                     ("face", "Pick Cap Face", [("F2", "Face 3")])]
    assert [c['cap_face_pid'] for c in script.calls] == [None, "F2", "F2"]
    assert window._cap_face == ("F2", "Face 3")


def test_cancelled_pick_adds_nothing(window, monkeypatch):
    script = ScriptedSettings(_build_settings(action='add_local'), None)
    monkeypatch.setattr(main_window, "ask_mesh_settings", script)
    monkeypatch.setattr(main_window, "pick_entities",
                        lambda parent, model_data, **kw: None)
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()
    assert script.calls[1]['refinements'] == []


def test_mesh_failure_is_reported(window, monkeypatch):
    monkeypatch.setattr(main_window, "ask_mesh_settings",
                        ScriptedSettings(_build_settings()))
    select_model(window.parts_builder, "box")

    def raise_error(config):
        raise RuntimeError("gmsh says no")

    monkeypatch.setattr(window._core, "mesh", raise_error)
    window.action_create_mesh.trigger()
    assert window.boxes["error"] == [
        ("Mesh Error", "Failed to generate mesh:\ngmsh says no")]
    assert window.status_label.text() == "Error: Mesh generation failed"


def test_mesh_warning_is_shown(window, monkeypatch):
    monkeypatch.setattr(main_window, "ask_mesh_settings",
                        ScriptedSettings(_build_settings()))
    select_model(window.parts_builder, "box")
    monkeypatch.setattr(window._core, "mesh", lambda config: {
        'node_count': 1, 'element_count': 2, 'element_types': {},
        'warning': "2 inverted elements"})
    window.action_create_mesh.trigger()
    assert window.boxes["error"] == [("Mesh Warning", "2 inverted elements")]


def test_missing_gmsh(window, monkeypatch):
    monkeypatch.setattr(main_window, "HAS_GMSH", False)
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()
    assert window.boxes["error"] == [
        ("Missing Dependency", "Gmsh is not installed.\nRun: pip install gmsh")]


# ---- View / Save Mesh -----------------------------------------------------------

def _create_box_mesh(window, monkeypatch):
    monkeypatch.setattr(main_window, "ask_mesh_settings",
                        ScriptedSettings(_build_settings()))
    select_model(window.parts_builder, "box")
    window.action_create_mesh.trigger()
    assert window._core.has_mesh()


def test_view_mesh(window, monkeypatch, fake_viewer):
    _create_box_mesh(window, monkeypatch)
    fake_viewer.probe = lambda: (window.tabs.isEnabled(),
                                 window.action_view_mesh.isEnabled())
    window.action_view_mesh.trigger()
    (call,) = fake_viewer.calls
    assert call["kind"] == "show_volumetric_viewer"
    assert call["probe"] == (False, False)
    assert window.tabs.isEnabled() and window.action_view_mesh.isEnabled()
    assert window.status_label.text() == "Viewer closed. Ready to continue."


def _find_first_pids(model_data):
    found = {}
    for _label, pd in create_polydatas_per_part(model_data, with_face_index=True):
        for key in ("face_pids", "vertex_pids", "edge_pids"):
            if key not in found and len(pd.field_data.get(key, [])):
                found[key] = str(pd.field_data[key][0])
    return found


@pytest.mark.parametrize("name, fmt", [
    ("box.msh", "msh"), ("box.json", "meshdata_json"), ("box.json", "json"),
    ("box.json", "meshdata_json_composite"),
])
def test_save_mesh(window, monkeypatch, tmp_path, name, fmt):
    _create_box_mesh(window, monkeypatch)
    target = tmp_path / name
    asked = []

    def fake_ask(parent, default_name, initial_dir=None):
        asked.append((default_name, initial_dir))
        return str(target), fmt

    monkeypatch.setattr(main_window, "ask_save_mesh_file", fake_ask)
    window.action_save_mesh.trigger()

    assert asked == [("box", None)]
    assert target.exists() and target.stat().st_size > 0
    assert window.status_label.text() == f"Mesh saved to {name}"
    assert window._last_save_dir == str(tmp_path)
    assert window.boxes["error"] == []


def test_save_meshdata_carries_the_picked_owners(window, monkeypatch, tmp_path):
    _create_box_mesh(window, monkeypatch)
    pids = _find_first_pids(window._core.get_model_data())
    window._picked_faces = [(pids["face_pids"], "myface")]
    window._picked_vertices = [(pids["vertex_pids"], "myvertex")]
    window._picked_edges = [(pids["edge_pids"], "myedge")]
    target = tmp_path / "owners.json"
    monkeypatch.setattr(main_window, "ask_save_mesh_file",
                        lambda parent, name, initial_dir=None: (str(target),
                                                                "meshdata_json"))
    window.action_save_mesh.trigger()

    data = json.loads(target.read_text(encoding="utf-8"))
    owners = {c["owner"]: c for c in data["meshEntityContainers"]}
    for owner in ("myface", "myvertex", "myedge"):
        assert owner in owners and owners[owner]["nodeIds"], owner


def test_save_composite_carries_the_picked_owners(window, monkeypatch,
                                                  tmp_path):
    _create_box_mesh(window, monkeypatch)
    pids = _find_first_pids(window._core.get_model_data())
    window._picked_faces = [(pids["face_pids"], "myface")]
    target = tmp_path / "composite.json"
    monkeypatch.setattr(main_window, "ask_save_mesh_file",
                        lambda parent, name, initial_dir=None: (
                            str(target), "meshdata_json_composite"))
    window.action_save_mesh.trigger()

    data = json.loads(target.read_text(encoding="utf-8"))
    (child,) = data["children"]
    owners = {c["owner"]: c for c in child["meshEntityContainers"]}
    assert "myface" in owners and owners["myface"]["nodeIds"]


def test_save_mesh_cancel(window, monkeypatch):
    _create_box_mesh(window, monkeypatch)
    monkeypatch.setattr(main_window, "ask_save_mesh_file",
                        lambda parent, name, initial_dir=None: None)
    window.action_save_mesh.trigger()
    assert window.status_label.text() == "Mesh save cancelled"


def test_save_mesh_failure_is_reported(window, monkeypatch, tmp_path):
    _create_box_mesh(window, monkeypatch)
    monkeypatch.setattr(main_window, "ask_save_mesh_file",
                        lambda parent, name, initial_dir=None: (
                            str(tmp_path / "m.msh"), "msh"))

    def raise_error(path, fmt, model_name=None):
        raise OSError("disk full")

    monkeypatch.setattr(window._core, "save_mesh", raise_error)
    window.action_save_mesh.trigger()
    assert window.boxes["error"] == [("Mesh Error", "Failed to save mesh:\ndisk full")]
    assert window.status_label.text() == "Error: Mesh save failed"
