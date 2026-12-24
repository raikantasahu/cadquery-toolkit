"""
model_builder.py - Composite widget for CadQuery model construction

This widget provides:
- Model type selection dropdown
- Dynamic parameter inputs based on function signature
- View and clear actions

Usage:
    builder = ModelBuilder(get_all_parts(), kind_label="Part")
    builder.view_requested.connect(on_view_requested)
"""
import inspect
from typing import Callable, Dict, Optional

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from gui.params import convert_value, get_type_name


def make_view_model_button(on_clicked) -> QPushButton:
    """The "View Model" button shared by the model-source tabs.

    Built disabled (no model yet); the caller packs it into its own action row
    and toggles it. Marked as the default button so the platform style gives it
    its accent look. ``on_clicked`` takes no arguments.
    """
    button = QPushButton("View Model")
    button.setDefault(True)
    button.setEnabled(False)
    button.setMinimumWidth(150)
    button.clicked.connect(lambda _checked=False: on_clicked())
    return button


def make_separator() -> QFrame:
    """A horizontal rule between form sections."""
    line = QFrame()
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFrameShadow(QFrame.Shadow.Sunken)
    return line


class ModelBuilder(QWidget):
    """
    Composite widget for building CadQuery models.

    Signals:
        model_built(model): a model was successfully built
        view_requested(model): the user asked to view the built model
        status_changed(message): the status message changed
        params_changed(): a parameter entry was edited
        model_type_changed(name): the selected model changed ("" when cleared)
    """

    model_built = Signal(object)
    view_requested = Signal(object)
    status_changed = Signal(str)
    params_changed = Signal()
    model_type_changed = Signal(str)

    def __init__(
        self,
        model_functions: Optional[Dict[str, Callable]] = None,
        kind_label: str = "Model Type",
        parent: Optional[QWidget] = None,
    ):
        """
        Initialize the ModelBuilder widget.

        Args:
            model_functions: Dictionary of {name: function} for available models.
                            If None, will attempt to load from models.parts.
            kind_label: Bold label shown next to the selection combo box —
                e.g. "Part" or "Assembly" depending on which registry the
                widget wraps. Cosmetic only; defaults to "Model Type".
        """
        super().__init__(parent)

        # State
        self.functions = model_functions or {}
        self.kind_label = kind_label
        self.param_entries = {}
        self.current_model = None
        self.current_build_params = {}
        self.current_build_sig = None
        # Last value passed to _emit_status; used by callers (e.g. the parent
        # tab widget) to restore this widget's status when it becomes visible
        # again after another tab held focus.
        self.last_status_message = ""

        # Load models if not provided
        if not self.functions:
            self._load_models()

        # Build UI
        self._create_widgets()

    def _load_models(self) -> None:
        """Load model functions from models module"""
        try:
            from models.parts import get_all_parts
            self.functions = get_all_parts()
        except ImportError:
            self.functions = {}

    def _create_widgets(self) -> None:
        """Create the widget UI"""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # Model type selection
        selection_row = QHBoxLayout()
        selection_row.setSpacing(10)
        selection_row.addWidget(QLabel(f"<b>{self.kind_label}:</b>"))
        self.function_combo = QComboBox()
        self.function_combo.addItems(sorted(self.functions.keys()))
        self.function_combo.setCurrentIndex(-1)
        self.function_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.function_combo.currentIndexChanged.connect(
            self._handle_function_changed)
        selection_row.addWidget(self.function_combo, 1)
        layout.addLayout(selection_row)

        # Description label
        self.description_label = QLabel()
        self.description_label.setWordWrap(True)
        layout.addWidget(self.description_label)

        layout.addWidget(make_separator())

        # Parameters section
        layout.addWidget(QLabel("<b>Parameters:</b>"))

        # Scroll area for parameters; its inner widget is replaced per model.
        self.params_scroll = QScrollArea()
        self.params_scroll.setWidgetResizable(True)
        self.params_scroll.setMinimumHeight(200)
        self.params_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._reset_params_grid()
        layout.addWidget(self.params_scroll, 1)

        # Action buttons
        layout.addWidget(make_separator())

        button_row = QHBoxLayout()
        button_row.setSpacing(10)
        button_row.addStretch(1)

        # View Model button (shared factory — see StepImportPanel)
        self.view_button = make_view_model_button(self._handle_view_clicked)
        button_row.addWidget(self.view_button)

        # Clear button
        self.clear_button = QPushButton("Clear")
        self.clear_button.setMinimumWidth(100)
        self.clear_button.clicked.connect(self.clear)
        button_row.addWidget(self.clear_button)

        button_row.addStretch(1)
        layout.addLayout(button_row)

    def _reset_params_grid(self) -> QGridLayout:
        """Replace the parameter area with an empty grid and return it.

        ``QScrollArea.setWidget`` deletes the previous inner widget, which
        drops the old entries with it.
        """
        self.params_widget = QWidget()
        grid = QGridLayout(self.params_widget)
        grid.setContentsMargins(10, 10, 10, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        self.params_scroll.setWidget(self.params_widget)
        self.param_entries.clear()
        return grid

    def _handle_function_changed(self, _index: int) -> None:
        """Handle model type selection"""
        func_name = self.get_selected_model_name()
        self.model_type_changed.emit(func_name or "")
        if not func_name:
            return

        func = self.functions[func_name]

        # Update description
        doc = inspect.getdoc(func)
        self.description_label.setText(doc.split('\n')[0] if doc else "")

        # Create parameter inputs
        grid = self._reset_params_grid()
        sig = inspect.signature(func)

        if sig.parameters:
            row = 0
            for param_name, param in sig.parameters.items():
                shown_type = get_type_name(param.annotation)

                label_text = f"{param_name} ({shown_type}):" if shown_type else f"{param_name}:"
                grid.addWidget(QLabel(label_text), row, 0)

                entry = QLineEdit()
                entry.setMinimumWidth(160)

                if param.annotation == bool:
                    entry.setPlaceholderText("true / false")

                if param.default != inspect.Parameter.empty:
                    entry.setText(str(param.default))

                # Enter triggers View; edits (after the default is set) are
                # parameter changes.
                entry.returnPressed.connect(self._handle_view_clicked)
                entry.textChanged.connect(
                    lambda _text: self.params_changed.emit())

                grid.addWidget(entry, row, 1)
                self.param_entries[param_name] = entry
                row += 1
            grid.setRowStretch(row, 1)
        else:
            grid.addWidget(QLabel("This model requires no parameters"), 0, 0, 1, 2)
            grid.setRowStretch(1, 1)

        self.view_button.setEnabled(True)
        self._emit_status(f"Configure parameters for {func_name}")

    def _build_model(self) -> bool:
        """Build the current model. Returns True on success."""
        func_name = self.get_selected_model_name()
        if not func_name:
            self._emit_status("Please select a model type first")
            return False

        func = self.functions[func_name]
        sig = inspect.signature(func)

        # Collect parameters
        params = {}
        try:
            for param_name, param in sig.parameters.items():
                if param_name in self.param_entries:
                    value_str = self.param_entries[param_name].text()
                    has_default = param.default != inspect.Parameter.empty

                    converted = convert_value(
                        value_str,
                        param.annotation,
                        param_name,
                        has_default
                    )

                    if converted is not None:
                        params[param_name] = converted
                    elif not has_default:
                        params[param_name] = None

            # Build model
            self._emit_status(f"Building {func_name}...")

            # Let the status repaint before the (blocking) build
            QApplication.processEvents()

            self.current_model = func(**params)
            self.current_build_params = params
            self.current_build_sig = sig

            self._emit_status(f"Model '{func_name}' built successfully")
            self.model_built.emit(self.current_model)
            return True

        except ValueError as e:
            self._emit_status(f"Input error: {str(e)}")
            return False
        except Exception as e:
            self._emit_status(f"Build error: {str(e)}")
            return False

    def _handle_view_clicked(self) -> None:
        """Handle View Model button click"""
        if self._build_model():
            self.view_requested.emit(self.current_model)

    def _emit_status(self, message: str) -> None:
        """Emit status_changed and record it as this widget's last status, so
        a parent can restore it on later focus."""
        self.last_status_message = message
        self.status_changed.emit(message)

    # Public API

    def clear(self) -> None:
        """Clear the form and reset state"""
        self.function_combo.setCurrentIndex(-1)
        self.description_label.setText("")
        self._reset_params_grid()

        self.current_model = None
        self.current_build_params = {}
        self.current_build_sig = None

        self.view_button.setEnabled(False)
        self._emit_status("Select a model type to begin")

    def build_model(self) -> bool:
        """Public wrapper around _build_model(). Returns True on success."""
        return self._build_model()

    def request_view(self) -> None:
        """Trigger the View action programmatically (equivalent to clicking
        the View Model button). Builds the model and, on success, emits
        ``view_requested``."""
        self._handle_view_clicked()

    def set_controls_enabled(self, enabled: bool) -> None:
        """Enable or disable all controls"""
        self.function_combo.setEnabled(enabled)
        self.view_button.setEnabled(enabled and self.has_model())
        self.clear_button.setEnabled(enabled)
        self.params_widget.setEnabled(enabled)

    def get_selected_model_name(self) -> Optional[str]:
        """Get the currently selected model name (None if nothing selected)"""
        if self.function_combo.currentIndex() < 0:
            return None
        return self.function_combo.currentText()

    def has_model(self) -> bool:
        """Whether this source currently offers a model (a selection exists).

        Part of the model-source surface the window relies on (see
        MainWindow.active_source); StepImportPanel implements the same.
        """
        return self.get_selected_model_name() is not None

    def get_current_model(self):
        """Get the current built model (or None)"""
        return self.current_model

    def get_current_build_params(self) -> dict:
        """Get the parameters used for the last build"""
        return self.current_build_params

    def get_current_build_signature(self):
        """Get the inspect.Signature used for the last build (or None)"""
        return self.current_build_sig
