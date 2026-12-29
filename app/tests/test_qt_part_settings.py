"""The Parts tab, the part dialog and their loop in the window (T6 to T9 of
docs/plans/Part-Mesh-Controls-GUI/Test.md)."""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog

import gui.main_window as main_window
from gui.mesh_settings import (
    RESPONSE_EDIT_PART, RESPONSE_PICK_PART, MeshSettingsDialog,
)
from gui.part_settings import (
    RESPONSE_ADD_EDGE, RESPONSE_ADD_VERTEX, RESPONSE_PICK_CAP, SAME_AS_ALL,
    PartSettingsDialog, ask_part_settings,
)
from helpers import build_cadmodeldata
from qt_support import boxes, fake_viewer, select_model, window  # noqa: F401
from viewer.model_viewer import ModelViewer

JOINT = "bolted_single_lap_joint"
LABELS = ["bottom-plate", "top-plate", "bolt-1"]
REGION = {'scope': 'local', 'vertex_pid': 'V3', 'vertex_label': 'Vertex 1',
          'fine_size': 0.5, 'radius': 2.0}
CONTROLS = {'mesh_type': 'hex8', 'element_size': 1.5,
            'relative_sag_tolerance': 0.02,
            'extrusion': {'cap_face': 'F4', 'num_layers': 3},
            'refinements': [REGION]}


@pytest.fixture
def show_dialog(qtbot):
    def _show(dialog):
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog
    return _show


# ---- T6: the picker shows one part ----------------------------------------------

def test_only_part_keeps_the_ids_of_the_full_model(fixtures):
    data = build_cadmodeldata(fixtures["bolted"]["model"])
    full, one = ModelViewer(), ModelViewer()
    assert full.set_mesh_from_dict(data, with_face_index=True)
    assert one.set_mesh_from_dict(data, with_face_index=True, only_part=1)
    ((label, part),) = one._parts
    assert label == "top-plate"
    assert (list(part.field_data["face_pids"])
            == list(full._parts[1][1].field_data["face_pids"]))


# ---- T7: the part dialog --------------------------------------------------------

def test_part_dialog_defaults_are_the_global_values(show_dialog):
    d = show_dialog(PartSettingsDialog(
        label="bolt-1", defaults={'element_size': 7.5, 'sag_value': 0.03}))
    assert d.mesh_type_combo.currentText() == SAME_AS_ALL
    assert (d.size_spin.value(), d.sag_spin.value()) == (7.5, 0.03)
    assert not d.size_spin.isEnabled() and not d.sag_spin.isEnabled()
    assert d.get_controls() == {}
    assert d.ok_button.isEnabled() and d.ok_button.isDefault()


def test_part_dialog_restores_and_returns_the_controls(show_dialog):
    d = show_dialog(PartSettingsDialog(controls=CONTROLS))
    assert d.get_controls() == CONTROLS


def test_part_dialog_returns_only_the_checked_values(show_dialog):
    d = show_dialog(PartSettingsDialog())
    d.size_check.setChecked(True)
    d.size_spin.setValue(2.5)
    assert d.get_controls() == {'element_size': 2.5}


def test_another_type_turns_the_extrusion_off(show_dialog):
    d = show_dialog(PartSettingsDialog(controls={
        'extrusion': {'cap_face': 'F4', 'num_layers': 3}}))
    assert d.extrude_check.isEnabled()
    d.mesh_type_combo.setCurrentText("tet10")
    assert not d.extrude_check.isEnabled()
    assert d.get_controls() == {'mesh_type': 'tet10'}


def test_an_extrusion_that_the_type_turns_off_survives_a_pick(monkeypatch):
    def pick_with_tet10(dialog):
        dialog.mesh_type_combo.setCurrentText("tet10")
        return RESPONSE_ADD_VERTEX

    extrusion = {'cap_face': 'F4', 'num_layers': 3}
    monkeypatch.setattr(PartSettingsDialog, "exec", pick_with_tet10)
    controls, _action = ask_part_settings(None, "a", {'extrusion': extrusion})
    assert controls == {'mesh_type': 'tet10', 'extrusion': extrusion}
    # OK removes it.
    monkeypatch.setattr(PartSettingsDialog, "exec", lambda self: 1)
    assert ask_part_settings(None, "a", controls)[0] == {'mesh_type': 'tet10'}


def test_no_ok_for_an_extrusion_without_a_cap_face(show_dialog):
    d = show_dialog(PartSettingsDialog())
    d.extrude_check.setChecked(True)
    assert not d.ok_button.isEnabled()
    d.extrude_check.setChecked(False)
    assert d.ok_button.isEnabled()


def test_open_size_edit_survives_a_pick(show_dialog):
    d = show_dialog(PartSettingsDialog(controls={'refinements': [REGION]}))
    table = d.region_table
    table.setCurrentCell(0, 3)
    table.editItem(table.item(0, 3))
    table.indexWidget(table.currentIndex()).setText("4.5")
    d.pick_buttons[RESPONSE_ADD_EDGE].click()
    assert d.result() == RESPONSE_ADD_EDGE
    assert d.get_controls()['refinements'][0]['radius'] == 4.5


@pytest.mark.parametrize("code, action", [
    (int(QDialog.DialogCode.Accepted), 'ok'), (RESPONSE_PICK_CAP, 'pick_cap'),
    (RESPONSE_ADD_VERTEX, 'add_vertex'), (RESPONSE_ADD_EDGE, 'add_edge')])
def test_ask_part_settings_maps_the_result(monkeypatch, code, action):
    monkeypatch.setattr(PartSettingsDialog, "exec", lambda self: code)
    assert ask_part_settings(None, "a", CONTROLS) == (CONTROLS, action)


def test_ask_part_settings_cancel(monkeypatch):
    monkeypatch.setattr(PartSettingsDialog, "exec", lambda self: 0)
    assert ask_part_settings(None, "a", CONTROLS) is None


# ---- T8: the Part Settings tab ----------------------------------------------------------

def _get_cells(dialog):
    table = dialog.part_table
    return [[table.item(r, c).text() for c in range(table.columnCount())]
            for r in range(table.rowCount())]


@pytest.mark.parametrize("labels", [None, [], ["box"]])
def test_no_parts_tab_for_one_part(show_dialog, labels):
    d = show_dialog(MeshSettingsDialog(part_labels=labels))
    assert d.tabs.count() == 3 and d.part_table is None
    assert 'parts' not in d.get_values('ok')


def _list_menu(dialog):
    return [action.text() for action in dialog.add_part_button.menu().actions()
            if action.isVisible()]


def _get_part_buttons(dialog):
    return (dialog.round_trip_buttons[RESPONSE_EDIT_PART],
            dialog.remove_part_button)


def test_no_part_is_shown_at_first(show_dialog):
    d = show_dialog(MeshSettingsDialog(part_labels=LABELS))
    assert d.tabs.tabText(3) == "Part Settings"
    assert _get_cells(d) == []
    assert _list_menu(d) == LABELS
    assert not any(button.isEnabled() for button in _get_part_buttons(d))
    values = d.get_values('ok')
    assert values['parts'] == {} and values['selected_part'] is None


def test_add_and_remove_a_part_by_name(show_dialog, qtbot):
    d = show_dialog(MeshSettingsDialog(part_labels=LABELS))
    menu = d.add_part_button.menu()
    for part in (2, 0):
        menu.popup(d.pos())
        qtbot.mouseClick(menu, Qt.MouseButton.LeftButton,
                         pos=menu.actionGeometry(menu.actions()[part]).center())
    same = ["(all)"] * 5
    assert _get_cells(d) == [["bottom-plate"] + same, ["bolt-1"] + same]
    assert _list_menu(d) == ["top-plate"]
    assert all(button.isEnabled() for button in _get_part_buttons(d))
    assert d.get_values('ok')['selected_part'] == 0    # the last one added
    menu.actions()[1].trigger()
    assert not d.add_part_button.isEnabled()

    d.part_table.selectRow(0)
    d.remove_part_button.click()
    assert [row[0] for row in _get_cells(d)] == ["top-plate", "bolt-1"]
    assert _list_menu(d) == ["bottom-plate"]


def test_table_shows_the_own_controls(show_dialog):
    d = show_dialog(MeshSettingsDialog(part_labels=LABELS, initial={
        'parts': {0: {'extrusion': {'cap_face': 'F4', 'num_layers': 3}},
                  2: CONTROLS}, 'selected_part': 2}))
    same = "(all)"
    assert _get_cells(d) == [
        ["bottom-plate", "hex8", same, same, "F4, 3 layers", "none"],
        ["bolt-1", "hex8", "1.5", "0.02", "F4, 3 layers", "1"]]
    assert d.get_values('ok')['selected_part'] == 2


def test_remove_part_changes_only_the_copy(show_dialog):
    initial = {'parts': {2: CONTROLS}, 'selected_part': 2}
    d = show_dialog(MeshSettingsDialog(part_labels=LABELS, initial=initial))
    d.remove_part_button.click()
    assert _get_cells(d) == []
    assert not any(button.isEnabled() for button in _get_part_buttons(d))
    assert d.get_values('ok')['parts'] == {}
    assert initial['parts'] == {2: CONTROLS}


def test_parts_tab_buttons_and_double_click(show_dialog, qtbot):
    for code in (RESPONSE_PICK_PART, RESPONSE_EDIT_PART):
        d = show_dialog(MeshSettingsDialog(part_labels=LABELS, initial={
            'parts': {1: {}}, 'selected_part': 1}))
        d.round_trip_buttons[code].click()
        assert d.result() == code
    d = show_dialog(MeshSettingsDialog(part_labels=LABELS,
                                       initial={'active_tab': 3, 'parts': {
                                           0: {}, 2: {}}}))
    table = d.part_table
    place = table.visualItemRect(table.item(1, 0)).center()
    qtbot.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
    qtbot.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert d.result() == RESPONSE_EDIT_PART
    assert d.get_values('edit_part')['selected_part'] == 2


# ---- T9: the loop in the window -------------------------------------------------

def _replace_dialogs(monkeypatch, mesh_steps, part_steps=()):
    """Drive the real dialogs with no event loop: each step gets the dialog, and
    returns its result code. Returns the list of the mesh dialogs."""
    mesh_dialogs, mesh_steps, part_steps = [], list(mesh_steps), list(part_steps)

    def run_mesh_step(self):
        mesh_dialogs.append(self)
        return mesh_steps.pop(0)(self)

    monkeypatch.setattr(MeshSettingsDialog, "exec", run_mesh_step)
    monkeypatch.setattr(PartSettingsDialog, "exec",
                        lambda self: part_steps.pop(0)(self))
    return mesh_dialogs


def _select_joint(window):
    window.tabs.setCurrentIndex(1)
    select_model(window.assemblies_builder, JOINT)


def _replace_meshing(window, monkeypatch):
    configs = []
    monkeypatch.setattr(window._core, "mesh", lambda config: configs.append(
        config) or {'node_count': 1, 'element_count': 1, 'element_types': {}})
    return configs


def _accept(_dialog):
    return 1


def _cancel(_dialog):
    return 0


def _edit_part(row):
    def _run_step(dialog):
        dialog.part_table.add_part(row)
        return RESPONSE_EDIT_PART
    return _run_step


def _set_tet10(dialog):
    dialog.mesh_type_combo.setCurrentText("tet10")
    return 1


def test_edit_part_gives_the_controls_to_the_core(window, monkeypatch):
    _select_joint(window)
    configs = _replace_meshing(window, monkeypatch)
    dialogs = _replace_dialogs(monkeypatch, [_edit_part(2), _accept, _accept],
                              [_set_tet10])
    window.action_create_mesh.trigger()

    # The names are there at the first use, before any other model sync.
    assert [row[0] for row in _get_cells(dialogs[0])] == ["bolt-1"]
    assert configs[0]['parts'] == {2: {'mesh_type': 'tet10'}}
    assert dialogs[1].part_table.get_current_part() == 2
    # The next Create Mesh of the same model has them again.
    window.action_create_mesh.trigger()
    assert configs[1]['parts'] == {2: {'mesh_type': 'tet10'}}
    # Another model removes them.
    select_model(window.assemblies_builder,
                 "hertzian_sphere_on_block_quarter_symmetry")
    assert window._mesh_settings is None


def test_a_mesh_error_keeps_the_controls(window, monkeypatch):
    _select_joint(window)

    def raise_error(_config):
        raise RuntimeError("part 'bolt-1': no")

    monkeypatch.setattr(window._core, "mesh", raise_error)
    dialogs = _replace_dialogs(
        monkeypatch, [_edit_part(2), _accept, _cancel], [_set_tet10])
    window.action_create_mesh.trigger()
    assert "part 'bolt-1': no" in window.boxes["error"][0][1]
    window.action_create_mesh.trigger()
    assert dialogs[2].part_table.controls == {2: {'mesh_type': 'tet10'}}


def test_cancel_keeps_the_old_controls(window, monkeypatch):
    _select_joint(window)
    _replace_meshing(window, monkeypatch)

    def remove_and_cancel(dialog):
        dialog.part_table.select_part(2)
        dialog.remove_part_button.click()
        return 0

    _replace_dialogs(
        monkeypatch,
        [_edit_part(2), _accept,             # first run: the bolt gets tet10
         _edit_part(0), _cancel,             # edit a plate, cancel the mesh dialog
         remove_and_cancel,
         _edit_part(2), _accept],            # cancel in the part dialog
        [_set_tet10, _set_tet10, _cancel])
    for _ in range(4):
        window.action_create_mesh.trigger()
        assert window._mesh_settings['parts'] == {2: {'mesh_type': 'tet10'}}


def test_pick_part_adds_and_selects_the_row(window, monkeypatch, fake_viewer):
    _select_joint(window)
    data = window._get_current_model_data()
    viewer = ModelViewer()
    viewer.set_mesh_from_dict(data, with_face_index=True)
    face = str(viewer._parts[1][1].field_data["face_pids"][0])
    fake_viewer.result_picks = [(face, "Face 1")]
    dialogs = _replace_dialogs(monkeypatch,
                              [lambda _d: RESPONSE_PICK_PART, _cancel])
    window.action_create_mesh.trigger()
    assert fake_viewer.calls[0]["title"] == "Pick Part"
    assert dialogs[1].part_table.controls == {1: {}}
    assert dialogs[1].part_table.get_current_part() == 1


def test_part_picks_go_to_the_part(window, monkeypatch):
    _select_joint(window)
    configs = _replace_meshing(window, monkeypatch)
    picks = []

    def fake_pick(parent, model_data, **kwargs):
        picks.append(kwargs)
        return ("P1", "Picked")

    monkeypatch.setattr(main_window, "pick_entities", fake_pick)

    def pick_cap(dialog):
        dialog.extrude_check.setChecked(True)
        dialog.layers_spin.setValue(3)
        return RESPONSE_PICK_CAP

    _replace_dialogs(monkeypatch, [_edit_part(0), _accept], [
        pick_cap, lambda _d: RESPONSE_ADD_VERTEX, lambda _d: RESPONSE_ADD_EDGE,
        lambda _d: RESPONSE_PICK_CAP, _accept])
    window.action_create_mesh.trigger()

    assert [(p["kind"], p["only_part"], p["initial"]) for p in picks] == [
        ("face", 0, []), ("vertex", 0, []), ("edge", 0, []),
        ("face", 0, [("P1", "Cap Face")])]
    assert configs[0]['parts'] == {0: {
        'extrusion': {'cap_face': 'P1', 'num_layers': 3},
        'refinements': [
            {'scope': 'local', 'vertex_pid': 'P1', 'vertex_label': 'Picked',
             'fine_size': 0.5, 'radius': 2.0},
            {'scope': 'local', 'edge_pid': 'P1', 'edge_label': 'Picked',
             'fine_size': 0.5, 'radius': 2.0}]}}


def test_window_meshes_a_part_with_its_own_type(window, monkeypatch):
    """The full chain, with the real core and mesher."""
    _select_joint(window)
    _replace_dialogs(monkeypatch, [_edit_part(2), _accept], [_set_tet10])
    window.action_create_mesh.trigger()
    assert window.boxes["error"] == []
    types = window._core.get_mesh_stats()["element_types"]
    assert "Tetrahedron 4 " in types and "Tetrahedron 10 " in types
