"""StepImportPanel — a model source backed by an imported STEP file.

Implements the same "model source" surface the window drives for ModelBuilder
(get_current_model / get_selected_model_name / get_current_build_params /
get_current_build_signature / build_model / has_model / request_view /
set_controls_enabled / last_status_message, plus the view_requested and
status_changed signals), so an imported STEP is used exactly like a built model.
Adds a ``model_changed`` signal, emitted on import, which the window wires to its
selection-invalidation. Holds one imported model at a time; re-import replaces.

See docs/plans/STEP-Import-GUI.md.
"""
import logging
import os
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
    QWidget,
)

from gui import messages
from gui.model_builder import make_separator, make_view_model_button
from importer import step_importer

logger = logging.getLogger(__name__)

STEP_FILTER = "STEP files (*.step *.stp *.STEP *.STP)"


class StepImportPanel(QWidget):

    # model handed to the viewer (mirrors ModelBuilder.view_requested)
    view_requested = Signal(object)
    status_changed = Signal(str)
    # emitted on (re)import so the window drops stale picks/mesh
    model_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = None
        self._name = None
        self._loaded_name = None        # basename of the loaded file (display)
        self._last_dir = None           # remembered import directory (session)
        self.last_status_message = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        layout.addWidget(QLabel("<b>Imported STEP</b>"))

        row = QHBoxLayout()
        self._import_btn = QPushButton("Import STEP…")
        self._import_btn.clicked.connect(self._handle_import_clicked)
        row.addWidget(self._import_btn)
        row.addStretch(1)
        layout.addLayout(row)

        self._file_label = QLabel()
        self._file_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self._file_label)

        # Bottom action row — matches the builder tabs: a "View Model" button
        # pushed to the bottom after a separator.
        layout.addStretch(1)
        layout.addWidget(make_separator())

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        self._view_btn = make_view_model_button(self.request_view)
        button_row.addWidget(self._view_btn)
        button_row.addStretch(1)
        layout.addLayout(button_row)

        self._apply_state_label()

    # ---- model-source surface ----
    def get_current_model(self):
        return self._model

    def get_selected_model_name(self):
        return self._name

    def get_current_build_params(self) -> dict:
        return {}

    def get_current_build_signature(self):
        return None

    def build_model(self) -> bool:
        """No build step for an imported model; True iff one is loaded."""
        return self._model is not None

    def has_model(self) -> bool:
        return self._model is not None

    def request_view(self) -> None:
        if self._model is not None:
            self.view_requested.emit(self._model)

    def set_controls_enabled(self, enabled: bool) -> None:
        self._import_btn.setEnabled(enabled)
        self._view_btn.setEnabled(enabled and self._model is not None)

    # ---- import ----
    def _handle_import_clicked(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Import STEP", self._last_dir or "", STEP_FILTER)
        if path:
            self._load(path)

    def _load(self, path: str) -> None:
        name = Path(path).name
        # Reading a large STEP blocks; show feedback before it starts.
        self._file_label.setText(f"Importing {name}…")
        self.status_changed.emit(f"Importing {name}…")
        QApplication.processEvents()
        try:
            model = step_importer.read(path)
        except Exception as e:
            # Loud, named — never a silent failed import.
            logger.warning("failed to import STEP %s: %s", path, e,
                           exc_info=True)
            self._apply_state_label()       # restore prior/empty state
            messages.show_error(self, "Import Error",
                                f"Could not import STEP file:\n{path}\n\n{e}")
            return
        self._model = model
        self._name = Path(path).stem
        self._loaded_name = name
        self._last_dir = os.path.dirname(path)
        self._view_btn.setEnabled(True)
        self._apply_state_label()
        self.last_status_message = f"Imported {name}"
        self.status_changed.emit(self.last_status_message)
        self.model_changed.emit()

    def _apply_state_label(self) -> None:
        """Set the file label from current state — the loaded file, or an
        italic empty-state hint when nothing is imported."""
        if self._model is not None:
            self._file_label.setTextFormat(Qt.TextFormat.PlainText)
            self._file_label.setText(f"Imported: {self._loaded_name}")
        else:
            self._file_label.setTextFormat(Qt.TextFormat.RichText)
            self._file_label.setText(
                '<i>No file imported. Click "Import STEP…" above.</i>')
