"""Qt6-Migration T2 — ``ModelViewer`` reports events through plain callbacks.

The pyvista window is never opened: ``show_pick_viewer`` is monkeypatched with a
fake that records its call and picks one face. Also pins that ``visualize.py``
loads no GUI toolkit when it is given a file.
"""
import subprocess
import sys
from pathlib import Path

import cadquery as cq
import pytest

import viewer.model_viewer as mv
from helpers import build_cadmodeldata

APP_DIR = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def box_data():
    return build_cadmodeldata(cq.Workplane("XY").box(10, 20, 30))


class Recorder:
    """Collects ``(event, args)`` from every ModelViewer callback."""

    def __init__(self):
        self.events = []

    def build_callbacks(self):
        def make(name):
            return lambda viewer, *args: self.events.append((name, args))
        return {f"on_{n}": make(n)
                for n in ("opened", "closed", "mesh_loaded", "error")}

    def get_names(self):
        return [name for name, _ in self.events]


def test_mesh_loaded_reports_info(box_data):
    rec = Recorder()
    viewer = mv.ModelViewer(**rec.build_callbacks())
    assert viewer.set_mesh_from_dict(box_data) is True
    assert rec.get_names() == ["mesh_loaded"]
    info = rec.events[0][1][0]
    assert info["loaded"] is True and info["n_points"] > 0


def test_callbacks_are_optional(box_data):
    viewer = mv.ModelViewer()
    assert viewer.set_mesh_from_dict(box_data) is True
    assert viewer.set_mesh_from_dict(None) is False


def test_bad_data_reports_error():
    rec = Recorder()
    viewer = mv.ModelViewer(**rec.build_callbacks())
    assert viewer.set_mesh_from_dict(None) is False
    assert rec.get_names() == ["error"]
    assert rec.events[0][1][0].startswith("Failed to create mesh:")


def test_show_without_mesh_reports_error_and_does_not_open():
    rec = Recorder()
    mv.ModelViewer(**rec.build_callbacks()).show_viewer()
    assert rec.get_names() == ["error"]


def test_picks_are_stored_before_closed_fires(box_data, monkeypatch):
    calls = []

    def fake_pick_viewer(parts, title, pick_state, pick_mode, single):
        calls.append((title, pick_mode, single, list(pick_state["picks"])))
        pick_state["picks"].append(("F1", "Face 2"))

    monkeypatch.setattr(mv, "show_pick_viewer", fake_pick_viewer)
    seen_at_close = []
    viewer = mv.ModelViewer(
        on_closed=lambda v: seen_at_close.append(v.picked_faces))
    viewer.set_mesh_from_dict(box_data, with_face_index=True)
    viewer.show_viewer(title="Pick Faces", pick_faces=True,
                       initial_picks=[("F0", "Face 1")], pick_mode="faces")

    assert calls == [("Pick Faces", "faces", False, [("F0", "Face 1")])]
    assert seen_at_close == [[("F0", "Face 1"), ("F1", "Face 2")]]
    assert viewer.is_open is False


def test_closed_fires_once_even_if_the_window_fails(box_data, monkeypatch):
    def raise_viewer_error(*args, **kwargs):
        raise RuntimeError("no display")

    monkeypatch.setattr(mv, "show_pick_viewer", raise_viewer_error)
    rec = Recorder()
    viewer = mv.ModelViewer(**rec.build_callbacks())
    viewer.set_mesh_from_dict(box_data, with_face_index=True)
    rec.events.clear()
    with pytest.raises(RuntimeError, match="no display"):
        viewer.show_viewer(pick_faces=True)
    assert rec.get_names() == ["opened", "closed"]
    assert viewer.is_open is False


def test_visualize_with_a_file_needs_no_gui_toolkit():
    """visualize.py imports its open-file dialog only when given no file."""
    code = (
        "import visualize, sys\n"
        "leaked = [m for m in ('gi', 'PySide6', 'gui.file_dialogs')\n"
        "          if m in sys.modules]\n"
        "assert not leaked, leaked\n"
        "print('clean')\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=APP_DIR,
                       capture_output=True, encoding="utf-8")
    assert r.returncode == 0, (r.stdout + r.stderr)[-1500:]
    assert "clean" in r.stdout
