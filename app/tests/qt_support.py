"""Shared fixtures for the Qt GUI tests (Qt6-Migration T3–T7).

Import the fixtures by name into a test module (``from qt_support import
window, fake_viewer``). The window runs on the offscreen Qt platform (set in
conftest). No 3D window ever opens: ``fake_viewer`` replaces the pyvista window
functions that ``ModelViewer`` calls, and message boxes are recorded instead of
shown.
"""
import pytest

import viewer.model_viewer as mv
from gui import messages

VIEWER_FUNCTIONS = ("show_pyvista", "show_model_viewer",
                    "show_volumetric_viewer", "show_pick_viewer")


class FakeViewer:
    """Records each would-be 3D window and, for pick windows, sets the picks.

    ``probe`` (optional) is called while the "window" is open; its result is
    stored with the call, e.g. to check the main window was disabled.
    ``result_picks`` replaces the pick list, as if the user picked these.
    """

    def __init__(self):
        self.calls = []
        self.probe = None
        self.result_picks = None

    def _record(self, kind, args, kwargs):
        pick_state = kwargs.get("pick_state")
        self.calls.append({
            "kind": kind,
            "title": kwargs.get("title"),
            "pick_mode": kwargs.get("pick_mode"),
            "single": kwargs.get("single"),
            "initial": (list(pick_state["picks"])
                        if pick_state is not None else None),
            "probe": self.probe() if self.probe else None,
        })
        if pick_state is not None and self.result_picks is not None:
            pick_state["picks"][:] = list(self.result_picks)


@pytest.fixture
def fake_viewer(monkeypatch):
    fake = FakeViewer()
    for name in VIEWER_FUNCTIONS:
        monkeypatch.setattr(
            mv, name,
            lambda *args, _kind=name, **kwargs: fake._record(_kind, args, kwargs))
    return fake


@pytest.fixture
def boxes(monkeypatch):
    """Record message boxes instead of showing them: ``boxes['error']`` and
    ``boxes['info']`` are lists of ``(title, message)``."""
    shown = {"error": [], "info": []}
    monkeypatch.setattr(messages, "show_error",
                        lambda parent, title, msg: shown["error"].append((title, msg)))
    monkeypatch.setattr(messages, "show_info",
                        lambda parent, title, msg: shown["info"].append((title, msg)))
    return shown


@pytest.fixture
def window(qtbot, boxes):
    """A shown MainWindow; its message boxes go to ``window.boxes``."""
    from gui.main_window import MainWindow
    w = MainWindow()
    qtbot.addWidget(w)
    w.show()
    w.boxes = boxes
    return w


def select_model(builder, name):
    """Select ``name`` in a ModelBuilder's combo, as the user would."""
    index = builder.function_combo.findText(name)
    assert index >= 0, f"{name!r} not in the combo"
    builder.function_combo.setCurrentIndex(index)
