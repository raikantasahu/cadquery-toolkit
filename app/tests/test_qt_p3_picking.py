"""Qt6-Migration T6 — picking and selection editing in the Qt GUI (R5)."""
import cadquery as cq
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QWidget

import gui.main_window as main_window
import viewer.model_viewer as mv
from gui.entity_picker import pick_entities
from gui.selection_editor import SelectionEditor, edit_selection
from helpers import build_cadmodeldata
from qt_support import boxes, fake_viewer, select_model, window  # noqa: F401

PICKS = [("F0", "Face 1"), ("F3", "Face 2")]


# ---- Pick menus ----------------------------------------------------------------

@pytest.mark.parametrize("action, mode, attr, picked, status", [
    ("action_pick_faces", "faces", "_picked_faces", PICKS,
     "Face picker closed. 2 faces selected."),
    ("action_pick_edges", "edges", "_picked_edges", [("E4", "Edge 1")],
     "Edge picker closed. 1 edge selected."),
    ("action_pick_vertices", "vertices", "_picked_vertices", [],
     "Vertex picker closed. No vertices selected."),
])
def test_pick_menu_commits_picks(window, fake_viewer, action, mode, attr,
                                 picked, status):
    select_model(window.parts_builder, "box")
    fake_viewer.result_picks = picked
    fake_viewer.probe = lambda: (window.tabs.isEnabled(),
                                 getattr(window, action).isEnabled())
    getattr(window, action).trigger()

    (call,) = fake_viewer.calls
    assert call["kind"] == "show_pick_viewer"
    assert call["pick_mode"] == mode
    assert call["title"] == "Pick " + mode.capitalize()
    assert call["initial"] == []
    assert call["probe"] == (False, False)
    assert getattr(window, attr) == picked
    assert window.status_label.text() == status
    assert window.tabs.isEnabled()


def test_picker_is_prepopulated_with_current_picks(window, fake_viewer):
    select_model(window.parts_builder, "box")
    fake_viewer.result_picks = PICKS
    window.action_pick_faces.trigger()
    fake_viewer.result_picks = PICKS[:1]
    window.action_pick_faces.trigger()
    assert fake_viewer.calls[1]["initial"] == PICKS
    assert window._picked_faces == PICKS[:1]


@pytest.mark.parametrize("pick, edit, attr, picked", [
    ("action_pick_faces", "action_edit_face_selection", "_picked_faces", PICKS),
    ("action_pick_edges", "action_edit_edge_selection", "_picked_edges",
     [("E1", "Edge 1")]),
    ("action_pick_vertices", "action_edit_vertex_selection",
     "_picked_vertices", [("V2", "Vertex 1")]),
])
def test_edit_action_follows_its_own_picks(window, fake_viewer, pick, edit,
                                           attr, picked):
    select_model(window.parts_builder, "box")
    assert not getattr(window, edit).isEnabled()
    fake_viewer.result_picks = picked
    getattr(window, pick).trigger()
    others = {"action_edit_face_selection", "action_edit_edge_selection",
              "action_edit_vertex_selection"} - {edit}
    assert getattr(window, edit).isEnabled()
    assert not any(getattr(window, a).isEnabled() for a in others)


# ---- Edit … Selection menus ------------------------------------------------------

@pytest.mark.parametrize("edit, attr, title, status", [
    ("action_edit_face_selection", "_picked_faces", "Edit Face Selection",
     "Face selection updated. 1 face."),
    ("action_edit_edge_selection", "_picked_edges", "Edit Edge Selection",
     "Edge selection updated. 1 edge."),
    ("action_edit_vertex_selection", "_picked_vertices",
     "Edit Vertex Selection", "Vertex selection updated. 1 vertex."),
])
def test_edit_menu_applies_the_dialog_result(window, monkeypatch, edit, attr,
                                             title, status):
    select_model(window.parts_builder, "box")
    setattr(window, attr, list(PICKS))
    window._sync_menu_enablement()
    seen = []

    def fake_edit(parent, picks, title="Edit Face Selection"):
        seen.append((list(picks), title))
        return [("F0", "Top")]

    monkeypatch.setattr(main_window, "edit_selection", fake_edit)
    getattr(window, edit).trigger()

    assert seen == [(PICKS, title)]
    assert getattr(window, attr) == [("F0", "Top")]
    assert window.status_label.text() == status


def test_edit_menu_cancel_changes_nothing(window, monkeypatch):
    select_model(window.parts_builder, "box")
    window._picked_faces = list(PICKS)
    window._sync_menu_enablement()
    window.status_label.setText("before")
    monkeypatch.setattr(main_window, "edit_selection",
                        lambda parent, picks, title=None: None)
    window.action_edit_face_selection.trigger()
    assert window._picked_faces == PICKS
    assert window.status_label.text() == "before"


# ---- SelectionEditor -------------------------------------------------------------

@pytest.fixture
def editor(qtbot):
    dialog = SelectionEditor(list(PICKS), title="Edit Edge Selection")
    qtbot.addWidget(dialog)
    dialog.show()
    return dialog


def test_editor_rows(editor):
    table = editor.table
    assert editor.windowTitle() == "Edit Edge Selection"
    assert [table.horizontalHeaderItem(c).text() for c in range(2)] == [
        "Persistent ID", "Owner label"]
    assert editor.get_picks() == PICKS
    assert not table.item(0, 0).flags() & Qt.ItemFlag.ItemIsEditable
    assert table.item(0, 1).flags() & Qt.ItemFlag.ItemIsEditable


def test_editor_rename_and_drop_empty(editor):
    editor.table.item(0, 1).setText("  Top  ")
    editor.table.item(1, 1).setText("   ")
    assert editor.get_picks() == [("F0", "Top")]


def test_editor_remove_selected_and_all(editor):
    editor.table.setCurrentCell(1, 0)
    editor.remove_button.click()
    assert editor.get_picks() == PICKS[:1]
    editor.clear_button.click()
    assert editor.get_picks() == []


def test_editor_commits_an_open_edit_on_ok(editor):
    table = editor.table
    table.setCurrentCell(0, 1)
    table.editItem(table.item(0, 1))
    open_editor = table.indexWidget(table.currentIndex())
    assert open_editor is not None
    open_editor.setText("Typed but not committed")
    editor.accept()
    assert editor.result() == QDialog.DialogCode.Accepted
    assert editor.get_picks()[0] == ("F0", "Typed but not committed")


@pytest.mark.parametrize("code, expected", [
    (QDialog.DialogCode.Accepted, PICKS),
    (QDialog.DialogCode.Rejected, None),
])
def test_edit_selection_returns_none_on_cancel(monkeypatch, code, expected):
    monkeypatch.setattr(SelectionEditor, "exec", lambda self: code)
    assert edit_selection(None, list(PICKS)) == expected


# ---- pick_entities ---------------------------------------------------------------

@pytest.fixture(scope="module")
def box_data():
    return build_cadmodeldata(cq.Workplane("XY").box(10, 20, 30))


@pytest.fixture
def parent(qtbot):
    w = QWidget()
    qtbot.addWidget(w)
    w.show()
    return w


@pytest.mark.parametrize("kind, single, title, expected", [
    ("face", True, "Pick Face", ("F3", "Face 2")),
    ("edge", False, "Pick Edges", PICKS),
    ("vertex", True, "Pick Vertex", ("F3", "Face 2")),
])
def test_pick_entities(parent, box_data, fake_viewer, kind, single, title,
                       expected):
    fake_viewer.result_picks = PICKS
    fake_viewer.probe = parent.isEnabled
    result = pick_entities(parent, box_data, kind=kind, single=single,
                           initial=[("F0", "Face 1")])
    (call,) = fake_viewer.calls
    assert call["title"] == title
    assert call["single"] is single
    assert call["initial"] == [("F0", "Face 1")]
    assert call["probe"] is False
    assert parent.isEnabled()
    assert result == expected


def test_pick_entities_nothing_picked(box_data, fake_viewer):
    fake_viewer.result_picks = []
    assert pick_entities(None, box_data, kind="face", single=True) is None
    assert pick_entities(None, box_data, kind="face", single=False) == []


def test_pick_entities_reenables_parent_on_failure(parent, box_data,
                                                   monkeypatch):
    def raise_error(*args, **kwargs):
        raise RuntimeError("no display")

    monkeypatch.setattr(mv, "show_pick_viewer", raise_error)
    with pytest.raises(RuntimeError, match="no display"):
        pick_entities(parent, box_data, kind="edge")
    assert parent.isEnabled()


def test_pick_entities_rejects_unknown_kind(box_data):
    with pytest.raises(ValueError, match="unsupported pick kind 'solid'"):
        pick_entities(None, box_data, kind="solid")


def test_pick_entities_bad_model(fake_viewer):
    assert pick_entities(None, None, kind="face", single=True) is None
    assert pick_entities(None, None, kind="face", single=False) == []
    assert fake_viewer.calls == []
