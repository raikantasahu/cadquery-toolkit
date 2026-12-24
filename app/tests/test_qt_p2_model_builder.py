"""Qt6-Migration T3 — the Qt ModelBuilder matches the GTK form (R3)."""
import cadquery as cq
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel

from gui.model_builder import ModelBuilder
from models.parts import get_all_parts
from qt_support import select_model


@pytest.fixture
def builder(qtbot):
    b = ModelBuilder(model_functions=get_all_parts(), kind_label="Part")
    qtbot.addWidget(b)
    b.show()
    return b


def _spy(signal):
    seen = []
    signal.connect(lambda *args: seen.append(args))
    return seen


def _list_param_labels(builder):
    return [w.text() for w in builder.params_widget.findChildren(QLabel)]


def test_starts_empty_with_a_sorted_combo(builder):
    combo = builder.function_combo
    assert [combo.itemText(i) for i in range(combo.count())] == sorted(get_all_parts())
    assert combo.currentIndex() == -1
    assert builder.get_selected_model_name() is None
    assert builder.has_model() is False
    assert builder.view_button.isEnabled() is False


def test_selecting_a_model_builds_the_form(builder):
    changed = _spy(builder.model_type_changed)
    statuses = _spy(builder.status_changed)
    select_model(builder, "box")

    assert changed == [("box",)]
    assert builder.description_label.text() == "Create a simple box"
    assert _list_param_labels(builder) == [
        "boxx (float):", "boxy (float):", "boxz (float):"]
    assert {k: e.text() for k, e in builder.param_entries.items()} == {
        "boxx": "10", "boxy": "20", "boxz": "30"}
    assert builder.view_button.isEnabled()
    assert statuses[-1] == ("Configure parameters for box",)
    assert builder.last_status_message == "Configure parameters for box"


def test_bool_parameter_gets_a_placeholder(builder):
    select_model(builder, "complex_part")
    entry = builder.param_entries["add_fillets"]
    assert entry.placeholderText() == "true / false"
    assert entry.text() == "True"


def test_model_without_parameters(builder):
    select_model(builder, "loft")
    assert builder.param_entries == {}
    assert _list_param_labels(builder) == ["This model requires no parameters"]


def test_editing_a_parameter_emits_params_changed(builder, qtbot):
    select_model(builder, "box")
    changed = _spy(builder.params_changed)
    qtbot.keyClicks(builder.param_entries["boxx"], "5")
    assert changed == [()]


def test_enter_builds_and_requests_view(builder, qtbot):
    select_model(builder, "box")
    views = _spy(builder.view_requested)
    builds = _spy(builder.model_built)
    qtbot.keyClick(builder.param_entries["boxy"], Qt.Key.Key_Return)

    assert len(views) == 1 and len(builds) == 1
    assert isinstance(views[0][0], cq.Workplane)
    assert builder.get_current_model() is views[0][0]
    assert builder.get_current_build_params() == {
        "boxx": 10.0, "boxy": 20.0, "boxz": 30.0}
    assert list(builder.get_current_build_signature().parameters) == [
        "boxx", "boxy", "boxz"]
    assert builder.last_status_message == "Model 'box' built successfully"


def test_bad_value_reports_and_does_not_view(builder):
    select_model(builder, "box")
    builder.param_entries["boxx"].setText("abc")
    views = _spy(builder.view_requested)
    builder.request_view()
    assert views == []
    assert builder.last_status_message == (
        "Input error: Parameter 'boxx' expects number")


def test_build_without_selection(builder):
    assert builder.build_model() is False
    assert builder.last_status_message == "Please select a model type first"


def test_clear_resets_everything(builder):
    select_model(builder, "box")
    builder.request_view()
    changed = _spy(builder.model_type_changed)
    builder.clear()

    assert changed == [("",)]
    assert builder.function_combo.currentIndex() == -1
    assert builder.description_label.text() == ""
    assert builder.param_entries == {}
    assert _list_param_labels(builder) == []
    assert builder.get_current_model() is None
    assert builder.get_current_build_params() == {}
    assert builder.view_button.isEnabled() is False
    assert builder.last_status_message == "Select a model type to begin"


def test_clear_button(builder, qtbot):
    select_model(builder, "box")
    qtbot.mouseClick(builder.clear_button, Qt.MouseButton.LeftButton)
    assert builder.get_selected_model_name() is None


def test_controls_can_be_disabled(builder):
    select_model(builder, "box")
    builder.set_controls_enabled(False)
    assert not builder.function_combo.isEnabled()
    assert not builder.view_button.isEnabled()
    assert not builder.clear_button.isEnabled()
    assert not builder.params_widget.isEnabled()
    builder.set_controls_enabled(True)
    assert builder.function_combo.isEnabled()
    assert builder.view_button.isEnabled()
    assert builder.params_widget.isEnabled()
