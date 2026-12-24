"""
selection_editor.py - Dialog for editing a picked-entity list.

Lets the user rename or remove entries from the list returned by the model
viewer's face, edge or vertex picker, before they flow into a MeshData save as
MeshEntityContainers. The dialog is entity-agnostic — it edits
``[(persistent_id, label)]`` rows; only the window title differs.
"""
from typing import List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemDelegate, QAbstractItemView, QDialog, QDialogButtonBox,
    QHBoxLayout, QHeaderView, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout,
)

Picks = List[Tuple[str, str]]


class EditableTable(QTableWidget):
    """A table whose in-progress cell edit can be committed on demand.

    Pressing a dialog button while a cell editor is still open would otherwise
    lose what was typed on some platforms (the button may not take focus).
    """

    def commit_open_editor(self) -> None:
        """Commit a cell edit still in progress (e.g. OK pressed mid-edit)."""
        if self.state() != QAbstractItemView.State.EditingState:
            return
        editor = self.indexWidget(self.currentIndex())
        if editor is not None:
            self.commitData(editor)
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.NoHint)


class PickTable(EditableTable):
    """Two columns: Persistent ID (read-only) and an editable Owner label."""

    def __init__(self, picks: Picks, parent=None):
        super().__init__(len(picks), 2, parent)
        self.setHorizontalHeaderLabels(["Persistent ID", "Owner label"])
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.verticalHeader().setVisible(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for row, (pid, label) in enumerate(picks):
            pid_item = QTableWidgetItem(pid)
            pid_item.setFlags(pid_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.setItem(row, 0, pid_item)
            self.setItem(row, 1, QTableWidgetItem(label))

    def get_picks(self) -> Picks:
        """The rows as ``(pid, label)``, labels stripped, empty labels dropped."""
        rows = []
        for row in range(self.rowCount()):
            pid = self.item(row, 0).text()
            label = self.item(row, 1).text().strip()
            if label:
                rows.append((pid, label))
        return rows


class SelectionEditor(QDialog):
    """Rename or remove picked entities; ``get_picks()`` holds the result."""

    def __init__(self, picks: Picks, title: str = "Edit Face Selection",
                 parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(420, 320)

        self.table = PickTable(picks)

        self.remove_button = QPushButton("Remove selected")
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self._handle_remove)
        self.clear_button = QPushButton("Remove all")
        self.clear_button.setAutoDefault(False)
        self.clear_button.clicked.connect(lambda: self.table.setRowCount(0))

        button_row = QHBoxLayout()
        button_row.addWidget(self.remove_button)
        button_row.addWidget(self.clear_button)
        button_row.addStretch(1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table, 1)
        layout.addLayout(button_row)
        layout.addWidget(self.buttons)

    def _handle_remove(self) -> None:
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def accept(self) -> None:
        self.table.commit_open_editor()
        super().accept()

    def get_picks(self) -> Picks:
        return self.table.get_picks()


def edit_selection(parent, picks: Picks,
                   title: str = "Edit Face Selection") -> Optional[Picks]:
    """Show a dialog to rename or remove entries in a picked-entity list.

    Args:
        parent: Parent window.
        picks: Current picks as ``[(persistent_id, owner_label), ...]``.
        title: Window title (e.g. ``"Edit Vertex Selection"``). The dialog is
            otherwise entity-agnostic.

    Returns:
        The edited list on OK (empty labels dropped), or ``None`` on cancel.
    """
    dialog = SelectionEditor(picks, title=title, parent=parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.get_picks()
