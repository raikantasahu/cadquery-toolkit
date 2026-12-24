"""Qt6-Migration T5 — the Qt main window shell (R1, R2, R4, R7)."""
import json

import pytest

import gui.main_window as main_window
from gui.main_window import MeshStatsDialog
from qt_support import boxes, fake_viewer, select_model, window  # noqa: F401

MESH_CONFIG = {"mesh_type": "tet4", "element_size": 5.0}


def _find_menu(window, title):
    for menu in (window.model_menu, window.mesh_menu):
        if menu.title().replace("&", "") == title:
            assert menu.menuAction() in window.menuBar().actions()
            return menu
    raise AssertionError(f"no {title} menu")


def _list_texts(menu):
    return [a.text() if not a.isSeparator() else "---" for a in menu.actions()]


def _mesh_box(window):
    """Select box on the Parts tab and mesh it through the core."""
    select_model(window.parts_builder, "box")
    assert window._sync_core_model()
    window._core.mesh(MESH_CONFIG)
    window._sync_menu_enablement()


# ---- R1: layout ----------------------------------------------------------------

def test_window_layout(window):
    assert window.windowTitle() == "CadQuery Model Studio"
    assert not window.windowIcon().isNull()
    assert [window.tabs.tabText(i) for i in range(window.tabs.count())] == [
        "Parts", "Assemblies", "Imported STEP"]
    assert [a.text().replace("&", "") for a in window.menuBar().actions()] == [
        "Model", "Mesh"]
    assert _list_texts(_find_menu(window, "Model")) == [
        "View", "Export", "---",
        "Pick Faces…", "Edit Face Selection…",
        "Pick Edges…", "Edit Edge Selection…",
        "Pick Vertices…", "Edit Vertex Selection…"]
    assert _list_texts(_find_menu(window, "Mesh")) == [
        "Create Mesh", "View Mesh", "Save Mesh", "Show Stats"]
    assert window.status_label.text() == "Select a model type to begin"


# ---- R2: menu enablement --------------------------------------------------------

def _list_all_actions(window):
    return [a for m in ("Model", "Mesh") for a in _find_menu(window, m).actions()
            if not a.isSeparator()]


def test_nothing_enabled_without_a_model(window):
    assert [a.text() for a in _list_all_actions(window) if a.isEnabled()] == []


def test_model_actions_follow_the_selection(window):
    select_model(window.parts_builder, "box")
    assert window.action_view.isEnabled()
    assert window.action_export.isEnabled()
    assert not window.action_show_stats.isEnabled()
    window.parts_builder.clear()
    assert not window.action_view.isEnabled()
    assert not window.action_export.isEnabled()


def test_mesh_actions_follow_the_core_mesh(window):
    _mesh_box(window)
    assert window.action_show_stats.isEnabled()
    window.parts_builder.param_entries["boxx"].setText("12")
    assert not window._core.has_mesh()
    assert not window.action_show_stats.isEnabled()


# ---- R4: invalidation and tab status -------------------------------------------

def _trigger_param_edit(window):
    window.parts_builder.param_entries["boxz"].setText("31")


def _trigger_model_change(window):
    select_model(window.parts_builder, "cylinder")


def _trigger_tab_switch(window):
    window.tabs.setCurrentIndex(1)


def _trigger_step_import(window):
    window.step_panel.model_changed.emit()


@pytest.mark.parametrize("trigger", [
    _trigger_param_edit, _trigger_model_change, _trigger_tab_switch,
    _trigger_step_import,
])
def test_model_change_drops_mesh_and_selections(window, trigger):
    _mesh_box(window)
    window._picked_faces = [("F0", "Face 1")]
    window._picked_vertices = [("V0", "Vertex 1")]
    window._picked_edges = [("E0", "Edge 1")]
    window._cap_face = ("F0", "Face 1")
    window._refinements = [{"scope": "local"}]
    window._mesh_settings = {"mesh_type": "tet4"}

    trigger(window)

    assert not window._core.has_mesh()
    assert window._picked_faces == []
    assert window._picked_vertices == []
    assert window._picked_edges == []
    assert window._cap_face is None
    assert window._refinements == []
    assert window._mesh_settings is None
    assert not window.action_show_stats.isEnabled()


def test_tab_switch_restores_each_tabs_status(window):
    select_model(window.parts_builder, "box")
    assert window.status_label.text() == "Configure parameters for box"
    window.tabs.setCurrentIndex(1)
    assert window.status_label.text() == "Assemblies — no model selected"
    window.tabs.setCurrentIndex(2)
    assert window.status_label.text() == "Imported STEP — no model selected"
    window.tabs.setCurrentIndex(0)
    assert window.status_label.text() == "Configure parameters for box"
    assert window.action_view.isEnabled()


def test_inactive_tab_status_is_ignored(window):
    select_model(window.parts_builder, "box")
    window.assemblies_builder._emit_status("from the hidden tab")
    assert window.status_label.text() == "Configure parameters for box"


# ---- View ---------------------------------------------------------------------

def test_view_part_disables_the_window_while_open(window, fake_viewer):
    select_model(window.parts_builder, "box")
    fake_viewer.probe = lambda: (window.tabs.isEnabled(),
                                 window.action_view.isEnabled())
    window.action_view.trigger()

    assert [c["kind"] for c in fake_viewer.calls] == ["show_pyvista"]
    assert fake_viewer.calls[0]["probe"] == (False, False)
    assert window.tabs.isEnabled() and window.action_view.isEnabled()
    assert window.status_label.text() == "Viewer closed. Ready to continue."


def test_view_button_opens_the_viewer_too(window, fake_viewer):
    select_model(window.parts_builder, "box")
    window.parts_builder.view_button.click()
    assert [c["kind"] for c in fake_viewer.calls] == ["show_pyvista"]


def test_view_assembly_uses_the_parts_viewer(window, fake_viewer):
    window.tabs.setCurrentIndex(1)
    select_model(window.assemblies_builder, "bolted_single_lap_joint")
    window.action_view.trigger()
    assert [c["kind"] for c in fake_viewer.calls] == ["show_model_viewer"]
    assert window.boxes["error"] == []


def test_view_conversion_failure_is_reported(window, fake_viewer, monkeypatch):
    select_model(window.parts_builder, "box")

    def raise_error():
        raise RuntimeError("tessellation failed")

    monkeypatch.setattr(window._core, "get_model_data", raise_error)
    window.action_view.trigger()
    assert fake_viewer.calls == []
    assert window.boxes["error"] == [
        ("Conversion Error", "Failed to convert model:\ntessellation failed")]
    assert window.status_label.text() == "Error: Conversion failed"
    assert window.tabs.isEnabled()


# ---- R7: export -----------------------------------------------------------------

@pytest.mark.parametrize("name, fmt", [("box.step", "step"), ("box.json", "json")])
def test_export(window, monkeypatch, tmp_path, name, fmt):
    target = tmp_path / name
    asked = []

    def fake_ask(parent, default_name, initial_dir=None):
        asked.append((default_name, initial_dir))
        return str(target), fmt

    monkeypatch.setattr(main_window, "ask_export_file", fake_ask)
    select_model(window.parts_builder, "box")
    window.action_export.trigger()

    assert asked == [("box", None)]
    assert target.exists() and target.stat().st_size > 0
    if fmt == "json":
        json.loads(target.read_text(encoding="utf-8"))
    assert window.status_label.text() == f"Exported to {name}"
    assert window.boxes["info"] == [
        ("Export Successful", f"Model exported to:\n{target}")]
    assert window._last_save_dir == str(tmp_path)

    window.action_export.trigger()          # reopens in the last folder
    assert asked[-1] == ("box", str(tmp_path))


def test_export_cancel(window, monkeypatch):
    monkeypatch.setattr(main_window, "ask_export_file",
                        lambda parent, default_name, initial_dir=None: None)
    select_model(window.parts_builder, "box")
    window.action_export.trigger()
    assert window.status_label.text() == "Export cancelled"


# ---- Show Stats ---------------------------------------------------------------

def test_stats_dialog_rows(qtbot):
    stats = {"node_count": 12, "element_count": 20,
             "element_types": {"tet4": 20}}
    dialog = MeshStatsDialog(stats)
    qtbot.addWidget(dialog)
    assert dialog.rows == [("Nodes", "12"), ("Elements", "20"),
                           ("Element Types", "{'tet4': 20}")]
    dialog = MeshStatsDialog({**stats, "warning": "3 inverted"})
    qtbot.addWidget(dialog)
    assert dialog.rows[-1] == ("Warning", "3 inverted")


def test_show_stats_opens_the_dialog(window, monkeypatch):
    shown = []
    monkeypatch.setattr(MeshStatsDialog, "exec",
                        lambda self: shown.append(self.rows))
    _mesh_box(window)
    window.action_show_stats.trigger()
    assert len(shown) == 1 and shown[0][0][0] == "Nodes"


def test_closing_the_window_drops_the_mesh(window):
    _mesh_box(window)
    window.close()
    assert not window._core.has_mesh()
