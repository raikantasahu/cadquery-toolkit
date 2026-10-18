"""messages.py - Modal message boxes for the Qt GUI.

Thin wrappers over ``QMessageBox`` so every caller shows titles and details the
same way, and tests can patch one function instead of a Qt class. The detail
text is selectable so an error can be copied into a bug report.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QMessageBox


def _show(parent, icon, title: str, message: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(icon)
    box.setWindowTitle(title)
    box.setText(title)
    box.setInformativeText(message)
    box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    box.exec()


def show_info(parent, title: str, message: str) -> None:
    """Show an information box with ``title`` as its heading."""
    _show(parent, QMessageBox.Icon.Information, title, message)


def show_error(parent, title: str, message: str) -> None:
    """Show an error box with ``title`` as its heading and selectable text."""
    _show(parent, QMessageBox.Icon.Critical, title, message)
