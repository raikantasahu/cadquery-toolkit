"""
mesh_settings.py - Mesh settings dialog for configuring element size and type.

Tabbed layout: General (type / size / sag), Refinement (a table of local/contact
refinement regions), and Extruded Hex. The Refinement tab holds a list so the
mesher can be given several regions at once; per-part controls will later become
their own tab (see docs/plans/Part-Specific-Mesh-Controls.md).

The result dict is built by the toolkit-free ``gui.refinements``, so it is the
same one the former GTK dialog returned.
"""
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QDoubleSpinBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QSpinBox,
    QTabWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from PySide6.QtCore import Qt

from gui.refinements import (
    COL_FINE, COL_RADIUS, build_mesh_settings_values, parse_positive, convert_region_to_row,
)
from gui.selection_editor import EditableTable

MESH_TYPES = ["tet4", "tet10", "hex8", "hex20", "hex27"]

# Dialog result codes for the round-trip buttons (QDialog uses 0/1 for
# Rejected/Accepted). The caller closes the dialog, runs a picker, and reopens
# with ``initial`` + ``refinements`` set so other settings survive the
# round-trip.
RESPONSE_PICK_CAP = 10          # pick the extruded-hex cap face
RESPONSE_ADD_LOCAL = 11         # pick a vertex, add a local refinement region
RESPONSE_ADD_CONTACT = 12       # pick a vertex, add a contact refinement region
RESPONSE_ADD_LOCAL_EDGE = 13    # pick an edge, add a local refinement region
RESPONSE_ADD_CONTACT_EDGE = 14  # pick an edge, add a contact refinement region

# exec() result -> the result dict's '_action'; anything else is a cancel.
_ACTION_FOR_RESULT = {
    RESPONSE_PICK_CAP: 'pick_cap',
    RESPONSE_ADD_LOCAL: 'add_local',
    RESPONSE_ADD_CONTACT: 'add_contact',
    RESPONSE_ADD_LOCAL_EDGE: 'add_local_edge',
    RESPONSE_ADD_CONTACT_EDGE: 'add_contact_edge',
    int(QDialog.DialogCode.Accepted): 'ok',
}

# Table columns shown: (title, row index, editable). Label and kind stay in
# the row data only.
_COLUMNS = (
    ("Scope", 0, False),
    ("Anchor", 1, False),
    ("Fine Size", COL_FINE, True),
    ("Refine Radius", COL_RADIUS, True),
)


def _add_labeled_row(parent_layout, label_text):
    """A horizontal row with a fixed-width label; returns (row widget, layout)."""
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(10)
    label = QLabel(label_text)
    label.setMinimumWidth(110)
    layout.addWidget(label)
    parent_layout.addWidget(row)
    return row, layout


def _build_double_spin(lower, upper, step, decimals, value):
    spin = QDoubleSpinBox()
    spin.setRange(lower, upper)
    spin.setSingleStep(step)
    spin.setDecimals(decimals)
    spin.setValue(value)
    return spin


class RegionTable(EditableTable):
    """Refinement regions: Scope and Anchor read-only, sizes editable.

    ``rows`` holds every region's six string cells (see
    ``gui.refinements.convert_region_to_row``); the table shows four of them. An edit
    that isn't a positive number is rejected and the prior value restored.
    """

    def __init__(self, refinements, parent=None):
        super().__init__(0, len(_COLUMNS), parent)
        self.rows = []
        self.setHorizontalHeaderLabels([c[0] for c in _COLUMNS])
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.verticalHeader().setVisible(False)
        self.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.Stretch)
        self.setToolTip(
            "Each row refines around one picked vertex or edge. 'local' refines "
            "only that part; 'contact' refines every part meeting at the anchor "
            "(an edge refines along its whole length — e.g. a contact line).")
        for region in refinements:
            self.add_row(convert_region_to_row(region))
        self.itemChanged.connect(self._handle_item_changed)

    def add_row(self, row) -> None:
        self.blockSignals(True)
        index = self.rowCount()
        self.insertRow(index)
        for column, (_title, field, editable) in enumerate(_COLUMNS):
            item = QTableWidgetItem(row[field])
            if not editable:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.setItem(index, column, item)
        self.rows.append(list(row))
        self.blockSignals(False)

    def remove_current(self) -> None:
        index = self.currentRow()
        if index >= 0:
            self.removeRow(index)
            del self.rows[index]

    def _handle_item_changed(self, item) -> None:
        field = _COLUMNS[item.column()][1]
        row = self.rows[item.row()]
        normalized = parse_positive(item.text())
        if normalized is not None:
            row[field] = normalized
        self.blockSignals(True)
        item.setText(row[field])        # normalized, or the prior value
        self.blockSignals(False)


class MeshSettingsDialog(QDialog):
    """The Create Mesh dialog. Run it with ``exec()``, then read ``get_values()``."""

    def __init__(self, parent=None, cap_face_pid=None, refinements=None,
                 initial=None):
        super().__init__(parent)
        initial = initial or {}
        self._cap_face_pid = cap_face_pid
        self.round_trip_buttons = {}    # result code -> button
        self.setWindowTitle("Create Mesh")
        self.setModal(True)
        self.resize(480, 380)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 6)
        layout.setSpacing(8)
        layout.addWidget(QLabel("<b>Mesh Settings</b>"))

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)

        self._build_general(initial)
        self._build_refinement(refinements or [])
        self._build_extruded_hex(initial)

        # A renamed standard Ok, not a custom AcceptRole button: with the
        # custom one, the shown dialog made Cancel the default, so Enter
        # cancelled. The renamed Ok stays default and Enter creates the mesh.
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self.create_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.create_button.setText("Create Mesh")
        self.create_button.setDefault(True)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.mesh_type_combo.currentIndexChanged.connect(self._sync_enablement)
        self.extrude_check.toggled.connect(self._sync_enablement)
        self._sync_enablement()

        # Reopen on the tab the user was working in (survives a Pick…/Add…
        # round-trip and is restored next invocation), not always General.
        restore_tab = initial.get('active_tab', 0)
        self.tabs.setCurrentIndex(
            restore_tab if restore_tab and restore_tab > 0 else 0)

    def _add_page(self, title):
        page = QWidget()
        box = QVBoxLayout(page)
        box.setContentsMargins(12, 12, 12, 12)
        box.setSpacing(10)
        self.tabs.addTab(page, title)
        return page, box

    def _build_general(self, initial):
        _page, box = self._add_page("General")

        _row, row = _add_labeled_row(box, "Mesh Type:")
        self.mesh_type_combo = QComboBox()
        self.mesh_type_combo.addItems(MESH_TYPES)
        mesh_type = initial.get('mesh_type')
        self.mesh_type_combo.setCurrentIndex(
            MESH_TYPES.index(mesh_type) if mesh_type in MESH_TYPES else 0)
        row.addWidget(self.mesh_type_combo, 1)

        _row, row = _add_labeled_row(box, "Element Size:")
        self.element_size_spin = _build_double_spin(
            0.01, 1000.0, 0.5, 2, initial.get('element_size', 5.0))
        row.addWidget(self.element_size_spin, 1)

        _row, row = _add_labeled_row(box, "Sag Tolerance:")
        self.sag_check = QCheckBox()
        self.sag_check.setToolTip(
            "Refine curved faces so the chord sag stays below this fraction "
            "of the radius (S = δ/R). Leave unchecked to disable.")
        self.sag_check.setChecked(bool(initial.get('sag_enabled', False)))
        row.addWidget(self.sag_check)
        self.sag_spin = _build_double_spin(
            0.0001, 1.0, 0.001, 4, initial.get('sag_value', 0.01))
        self.sag_spin.setEnabled(self.sag_check.isChecked())
        self.sag_check.toggled.connect(self.sag_spin.setEnabled)
        row.addWidget(self.sag_spin, 1)

        box.addStretch(1)

    def _build_refinement(self, refinements):
        self.refine_page, box = self._add_page("Refinement")
        hint = QLabel(
            "<small>Fine mesh near a vertex or along an edge, coarse away. Add "
            "regions, then edit Fine Size / Refine Radius inline.</small>")
        hint.setWordWrap(True)
        box.addWidget(hint)

        self.region_table = RegionTable(refinements)
        box.addWidget(self.region_table, 1)

        row = QHBoxLayout()
        row.setSpacing(6)
        for text, tip, code in (
                ("Add Local…", "Pick a vertex; refine only its part",
                 RESPONSE_ADD_LOCAL),
                ("Add Contact…", "Pick a vertex; refine all parts meeting there",
                 RESPONSE_ADD_CONTACT),
                ("Add Local Edge…",
                 "Pick an edge; refine only its part along the whole edge",
                 RESPONSE_ADD_LOCAL_EDGE),
                ("Add Contact Edge…",
                 "Pick an edge (e.g. a contact line); refine every part along it",
                 RESPONSE_ADD_CONTACT_EDGE)):
            row.addWidget(self._build_round_trip_button(text, tip, code))
        self.remove_button = QPushButton("Remove")
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.region_table.remove_current)
        row.addWidget(self.remove_button)
        row.addStretch(1)
        box.addLayout(row)

    def _build_extruded_hex(self, initial):
        _page, box = self._add_page("Extruded Hex")
        self.extrude_check = QCheckBox("Extruded hex (extrude a cap face)")
        self.extrude_check.setToolTip(
            "Build structured hex8 by quad-meshing a cap face and extruding it "
            "through the thickness. Requires elementType hex8; mutually exclusive "
            "with refinement.")
        self.extrude_check.setChecked(bool(initial.get('extrude_enabled', False)))
        box.addWidget(self.extrude_check)

        self.cap_row, row = _add_labeled_row(box, "Cap Face:")
        self.cap_value = QLabel(self._cap_face_pid or "(none)")
        row.addWidget(self.cap_value, 1)
        self.pick_cap_button = self._build_round_trip_button(
            "Pick…", "Pick the cap face in the 3D viewer", RESPONSE_PICK_CAP)
        row.addWidget(self.pick_cap_button)

        self.layers_row, row = _add_labeled_row(box, "Layers:")
        self.layers_spin = QSpinBox()
        self.layers_spin.setRange(1, 1000)
        self.layers_spin.setValue(int(initial.get('num_layers', 1)))
        row.addWidget(self.layers_spin, 1)

        box.addStretch(1)

    def _build_round_trip_button(self, text, tip, code) -> QPushButton:
        """A button that closes the dialog with ``code`` for the caller to act
        on (run a picker) and reopen."""
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda _checked=False: self.done(code))
        self.round_trip_buttons[code] = button
        return button

    def _sync_enablement(self, *_args) -> None:
        is_hex8 = self.mesh_type_combo.currentText() == "hex8"
        self.extrude_check.setEnabled(is_hex8)
        extruding = is_hex8 and self.extrude_check.isChecked()
        self.cap_row.setEnabled(extruding)
        self.layers_row.setEnabled(extruding)
        # Refinement and extruded hex are mutually exclusive.
        self.refine_page.setEnabled(not extruding)

    def done(self, result) -> None:
        # Keep a size still being typed when a button closes the dialog.
        self.region_table.commit_open_editor()
        super().done(result)

    def get_values(self, action):
        """The result dict for ``action`` (None → cancelled → None)."""
        return build_mesh_settings_values(
            action=action,
            mesh_type=self.mesh_type_combo.currentText(),
            element_size=self.element_size_spin.value(),
            sag_enabled=self.sag_check.isChecked(),
            sag_value=self.sag_spin.value(),
            extrude_checked=self.extrude_check.isChecked(),
            num_layers=self.layers_spin.value(),
            rows=self.region_table.rows,
            active_tab=self.tabs.currentIndex(),
            cap_face_pid=self._cap_face_pid,
        )


def ask_mesh_settings(parent, cap_face_pid=None, refinements=None, initial=None):
    """Show a dialog for mesh generation settings.

    Args:
        parent: Parent window.
        cap_face_pid: PersistentID of the cap face for extruded hex, or None.
        refinements: List of refinement-region dicts to populate the table, each
            ``{scope, fine_size, radius}`` plus an anchor — ``vertex_pid`` +
            ``vertex_label`` for a vertex, or ``edge_pid`` + ``edge_label`` for
            an edge.
        initial: Optional dict of prior non-refinement field values to restore
            so settings survive a "Pick…" / "Add…" round-trip.

    Returns:
        ``None`` if cancelled, otherwise a dict of field values plus
        ``'refinements'`` (the table's regions) and ``'_action'``: ``'ok'`` or
        one of ``gui.refinements.ROUND_TRIP_ACTIONS``.
    """
    dialog = MeshSettingsDialog(parent, cap_face_pid=cap_face_pid,
                                refinements=refinements, initial=initial)
    result = dialog.exec()
    return dialog.get_values(_ACTION_FOR_RESULT.get(result))
