"""part_settings.py - The dialog for the own mesh controls of one part.

A control that is off means "same as all parts", and has no key in the result.
The dialog closes for each 3D pick, as the Create Mesh dialog does; the window
runs the picker and opens it again.
"""
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QLabel, QPushButton,
    QSpinBox, QHBoxLayout, QVBoxLayout,
)

from gui.mesh_settings import (
    MESH_TYPES, RegionTable, add_labeled_row, build_double_spin,
)
from gui.refinements import convert_row_to_region

SAME_AS_ALL = "Same as all parts"

# Dialog result codes of the pick buttons (QDialog uses 0/1).
RESPONSE_PICK_CAP = 10      # pick the cap face of the extrusion
RESPONSE_ADD_VERTEX = 11    # pick a vertex, add a refinement
RESPONSE_ADD_EDGE = 12      # pick an edge, add a refinement

_ACTION_FOR_RESULT = {
    RESPONSE_PICK_CAP: 'pick_cap',
    RESPONSE_ADD_VERTEX: 'add_vertex',
    RESPONSE_ADD_EDGE: 'add_edge',
    int(QDialog.DialogCode.Accepted): 'ok',
}


class PartSettingsDialog(QDialog):
    """Run it with ``exec()``, then read ``get_controls()``."""

    def __init__(self, parent=None, label="", controls=None, defaults=None):
        super().__init__(parent)
        controls, defaults = controls or {}, defaults or {}
        extrusion = controls.get('extrusion') or {}
        self._cap_face_pid = extrusion.get('cap_face')
        self.pick_buttons = {}      # result code -> button
        self.setWindowTitle("Part Mesh Controls")
        self.setModal(True)
        self.resize(480, 460)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        title = QLabel(f"Mesh controls of {label}")
        title.setStyleSheet("font-weight: bold")
        layout.addWidget(title)

        _row, row = add_labeled_row(layout, "Mesh Type:")
        self.mesh_type_combo = QComboBox()
        self.mesh_type_combo.addItems([SAME_AS_ALL] + MESH_TYPES)
        self.mesh_type_combo.setCurrentText(
            controls.get('mesh_type', SAME_AS_ALL))
        row.addWidget(self.mesh_type_combo, 1)

        self.size_check, self.size_spin = self._add_value_row(
            layout, "Element Size:", (0.01, 1000.0, 0.5, 2),
            controls.get('element_size'), defaults.get('element_size', 5.0))
        self.sag_check, self.sag_spin = self._add_value_row(
            layout, "Sag Tolerance:", (0.0001, 1.0, 0.001, 4),
            controls.get('relative_sag_tolerance'),
            defaults.get('sag_value', 0.01))

        self.extrude_check = QCheckBox("Extruded hex (the part gets hex8)")
        self.extrude_check.setToolTip(
            "Mesh a cap face with quads and extrude it through the part. "
            "Needs the mesh type hex8, or the same type as all parts.")
        self.extrude_check.setChecked(bool(extrusion))
        layout.addWidget(self.extrude_check)
        self.cap_row, row = add_labeled_row(layout, "Cap Face:")
        self.cap_value = QLabel(self._cap_face_pid or "(none)")
        row.addWidget(self.cap_value, 1)
        row.addWidget(self._build_pick_button(
            "Pick…", "Pick the cap face of this part", RESPONSE_PICK_CAP))
        self.layers_row, row = add_labeled_row(layout, "Layers:")
        self.layers_spin = QSpinBox()
        self.layers_spin.setRange(1, 1000)
        self.layers_spin.setValue(int(extrusion.get('num_layers', 1)))
        row.addWidget(self.layers_spin, 1)

        layout.addWidget(QLabel("Refinements (in place of those for all parts):"))
        self.region_table = RegionTable(controls.get('refinements') or [])
        self.region_table.setColumnHidden(0, True)   # each one is local
        layout.addWidget(self.region_table, 1)
        row = QHBoxLayout()
        row.addWidget(self._build_pick_button(
            "Add Vertex…", "Pick a vertex of this part", RESPONSE_ADD_VERTEX))
        row.addWidget(self._build_pick_button(
            "Add Edge…", "Pick an edge of this part", RESPONSE_ADD_EDGE))
        self.remove_button = QPushButton("Remove")
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.region_table.remove_current)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        layout.addLayout(row)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self.ok_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.mesh_type_combo.currentIndexChanged.connect(self._sync_enablement)
        self.extrude_check.toggled.connect(self._sync_enablement)
        self._sync_enablement()

    def _add_value_row(self, layout, text, spin_range, own, default):
        """A check box and a spin box; no check means the global value."""
        _row, row = add_labeled_row(layout, text)
        check = QCheckBox()
        check.setToolTip(f"No check: {SAME_AS_ALL.lower()}")
        check.setChecked(own is not None)
        spin = build_double_spin(*spin_range, default if own is None else own)
        spin.setEnabled(check.isChecked())
        check.toggled.connect(spin.setEnabled)
        row.addWidget(check)
        row.addWidget(spin, 1)
        return check, spin

    def _build_pick_button(self, text, tip, code) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: self.done(code))
        self.pick_buttons[code] = button
        return button

    def _is_extruded(self) -> bool:
        return self.extrude_check.isEnabled() and self.extrude_check.isChecked()

    def _sync_enablement(self, *_args) -> None:
        self.extrude_check.setEnabled(
            self.mesh_type_combo.currentText() in (SAME_AS_ALL, "hex8"))
        extruded = self._is_extruded()
        self.cap_row.setEnabled(extruded)
        self.layers_row.setEnabled(extruded)
        self.ok_button.setEnabled(not extruded or bool(self._cap_face_pid))

    def done(self, result) -> None:
        # Keep a size still being typed when a button closes the dialog.
        self.region_table.commit_open_editor()
        super().done(result)

    def get_controls(self, keep_extrusion=False) -> dict:
        """The own controls of the part, in the shape of ``config["parts"]``
        of ``AppCore.mesh``.

        ``keep_extrusion`` also returns an extrusion that the mesh type turns
        off, so that it survives a pick.
        """
        controls = {}
        if self.mesh_type_combo.currentText() != SAME_AS_ALL:
            controls['mesh_type'] = self.mesh_type_combo.currentText()
        if self.size_check.isChecked():
            controls['element_size'] = self.size_spin.value()
        if self.sag_check.isChecked():
            controls['relative_sag_tolerance'] = self.sag_spin.value()
        if self._is_extruded() or (
                keep_extrusion and self.extrude_check.isChecked()):
            controls['extrusion'] = {'cap_face': self._cap_face_pid,
                                     'num_layers': self.layers_spin.value()}
        regions = [r for r in map(convert_row_to_region, self.region_table.rows)
                   if r is not None]
        if regions:
            controls['refinements'] = regions
        return controls


def ask_part_settings(parent, label, controls=None, defaults=None):
    """Show the dialog for one part.

    Args:
        label: The name of the part.
        controls: Its own controls (see ``PartSettingsDialog.get_controls``).
        defaults: The values of the Create Mesh dialog; a control that is off
            shows its global value.

    Returns:
        ``(controls, action)``: the action is ``'ok'``, ``'pick_cap'``,
        ``'add_vertex'`` or ``'add_edge'``. None if cancelled.
    """
    dialog = PartSettingsDialog(parent, label, controls, defaults)
    action = _ACTION_FOR_RESULT.get(dialog.exec())
    if action is None:
        return None
    return dialog.get_controls(keep_extrusion=action != 'ok'), action
