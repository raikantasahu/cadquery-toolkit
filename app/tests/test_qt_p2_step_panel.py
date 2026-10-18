"""Qt6-Migration T4 — the Qt StepImportPanel matches the GTK tab (R3)."""
import logging
from pathlib import Path

import pytest

from gui.step_import_panel import StepImportPanel
from qt_support import boxes  # noqa: F401  (fixture)

NIST = Path(__file__).resolve().parent / "models" / "nist_ctc_01_asme1_ap242-e1.stp"


@pytest.fixture
def panel(qtbot, boxes):  # noqa: F811
    p = StepImportPanel()
    qtbot.addWidget(p)
    p.show()
    p.boxes = boxes
    return p


@pytest.fixture(scope="module")
def nist_panel_state():
    """Import the NIST file once (it takes a few seconds) for reuse."""
    from importer import step_importer
    return step_importer.read(str(NIST))


def _spy(signal):
    seen = []
    signal.connect(lambda *args: seen.append(args))
    return seen


def test_empty_state(panel):
    assert "No file imported" in panel._file_label.text()
    assert panel.has_model() is False
    assert panel.build_model() is False
    assert panel.get_selected_model_name() is None
    assert panel._view_btn.isEnabled() is False


def test_import_loads_the_model(panel, monkeypatch, nist_panel_state):
    import importer.step_importer as si
    monkeypatch.setattr(si, "read", lambda path: nist_panel_state)
    statuses = _spy(panel.status_changed)
    changed = _spy(panel.model_changed)
    panel._load(str(NIST))

    assert panel.has_model() and panel.build_model()
    assert panel.get_current_model() is nist_panel_state
    assert panel.get_selected_model_name() == NIST.stem
    assert panel.get_current_build_params() == {}
    assert panel.get_current_build_signature() is None
    assert panel._file_label.text() == f"Imported: {NIST.name}"
    assert statuses == [(f"Importing {NIST.name}…",), (f"Imported {NIST.name}",)]
    assert panel.last_status_message == f"Imported {NIST.name}"
    assert changed == [()]
    assert panel._view_btn.isEnabled()
    assert panel._last_dir == str(NIST.parent)

    views = _spy(panel.view_requested)
    panel.request_view()
    assert views == [(nist_panel_state,)]


def test_real_import_of_the_nist_file(panel):
    panel._load(str(NIST))
    assert panel.has_model()
    assert panel.boxes["error"] == []


def test_bad_file_is_loud_and_keeps_the_prior_model(
        panel, tmp_path, caplog, monkeypatch, nist_panel_state):
    import importer.step_importer as si
    real_read = si.read
    monkeypatch.setattr(si, "read", lambda path: (
        nist_panel_state if path.endswith("good.step") else real_read(path)))
    good = tmp_path / "good.step"
    panel._load(str(good))
    prior = panel.get_current_model()

    bad = tmp_path / "bad.step"
    bad.write_text("not a STEP file", encoding="utf-8")
    changed = _spy(panel.model_changed)
    with caplog.at_level(logging.WARNING):
        panel._load(str(bad))

    assert panel.get_current_model() is prior
    assert panel._file_label.text() == "Imported: good.step"
    assert changed == []
    assert [t for t, _ in panel.boxes["error"]] == ["Import Error"]
    assert str(bad) in panel.boxes["error"][0][1]
    assert any("failed to import STEP" in r.message for r in caplog.records)


def test_controls_can_be_disabled(panel, monkeypatch, nist_panel_state):
    import importer.step_importer as si
    monkeypatch.setattr(si, "read", lambda path: nist_panel_state)
    panel._load(str(NIST))
    panel.set_controls_enabled(False)
    assert not panel._import_btn.isEnabled()
    assert not panel._view_btn.isEnabled()
    panel.set_controls_enabled(True)
    assert panel._import_btn.isEnabled() and panel._view_btn.isEnabled()
