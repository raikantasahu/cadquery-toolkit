"""Windows-Portability T2-T4 — non-ASCII names survive every text file and CLI.

Oracle is the written bytes: UTF-8 where the format carries raw text (XML,
YAML), ``\\u`` escapes where it doesn't (``json.dump`` default), and never CRLF —
so a Linux run proves what Windows writes. The name mixes a cp1252-encodable
character (``—``, ``ø``: wrong bytes if read as cp1252) with one cp1252 lacks
(``→``: a crash if written as cp1252).
"""
import json
import os
import subprocess
import sys

import cadquery as cq
import yaml

from converter import convert_assembly_to_modeldata
from mesher import (create_mesh, save_mesh_json, save_mesh_meshdata_json,
                    save_mesh_meshdata_xml)
from model.CADModelData import CADModelData
from models.parts import get_part_function

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

NAME = "Bolt—M8 ø →"


def _assert_lf_only(path):
    with open(path, "rb") as f:
        raw = f.read()
    assert b"\r\n" not in raw, f"{os.path.basename(path)} has CRLF line endings"
    return raw


# ── T2 — CADModelData round-trip ────────────────────────────────────────────

def _build_named_assembly():
    a = cq.Assembly()
    a.add(cq.Workplane("XY").box(1, 1, 1), name=NAME)
    a.add(cq.Workplane("XY").box(1, 1, 1).translate((2, 0, 0)), name="plain")
    return a


def _list_component_names(md):
    return {c.ComponentName for c in md.ChildComponents}


def test_cadmodeldata_save_load_roundtrip(tmp_path):
    md = convert_assembly_to_modeldata(_build_named_assembly())
    assert NAME in _list_component_names(md)
    out = str(tmp_path / "named.json")
    md.save(out)

    raw = _assert_lf_only(out)
    assert raw.isascii(), "json.dump escapes non-ASCII (ensure_ascii default)"
    assert NAME in _list_component_names(CADModelData.load(out))


def test_cadmodeldata_loads_raw_utf8(tmp_path):
    """A writer that emits raw UTF-8 (e.g. the C# side) must load unchanged —
    the case a locale-encoding read garbles on Windows."""
    md = convert_assembly_to_modeldata(_build_named_assembly())
    out = tmp_path / "raw.json"
    out.write_bytes(json.dumps(md.to_dict(), ensure_ascii=False).encode("utf-8"))
    assert NAME.encode("utf-8") in out.read_bytes()
    assert NAME in _list_component_names(CADModelData.load(str(out)))


# ── T3 — mesh exporters ─────────────────────────────────────────────────────

def test_mesh_exporters_write_utf8_and_lf(tmp_path):
    box = get_part_function("box")()
    mesher, _ = create_mesh(box, "tet4", 10.0)
    md_json = str(tmp_path / "m.json")
    md_xml = str(tmp_path / "m.xml")
    legacy = str(tmp_path / "legacy.json")
    try:
        save_mesh_meshdata_json(mesher, md_json, owner=NAME)
        save_mesh_meshdata_xml(mesher, md_xml, owner=NAME)
        save_mesh_json(mesher, legacy, title=NAME)
    finally:
        mesher.finalize()

    for path in (md_json, legacy):
        _assert_lf_only(path)
    with open(md_json, encoding="utf-8") as f:
        assert json.load(f)["owner"] == NAME
    with open(legacy, encoding="utf-8") as f:
        assert json.load(f)["title"] == NAME

    raw = _assert_lf_only(md_xml)
    assert raw.startswith(b"<?xml version='1.0' encoding='utf-8'?>\n")
    assert f'owner="{NAME}"'.encode("utf-8") in raw


# ── T4 — CLI: YAML config in, owners out, output decoded as UTF-8 ───────────

def test_cli_non_ascii_owner_names(fixtures, tmp_path):
    face_owner, vertex_owner = "Fläche—unten", "Kontakt→ø"
    cfg = {
        "mesh": {"elementType": "tet4", "elementSize": 8.0},
        "owners": [
            {"kind": "face", "at": [15, 15, -40], "area": 900,
             "owner": face_owner},
            {"kind": "vertex", "at": [0, 0, -10], "part": 1,
             "owner": vertex_owner},
        ],
        "output": {"format": "json", "composite": False},
    }
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_bytes(
        yaml.safe_dump(cfg, allow_unicode=True).encode("utf-8"))
    assert face_owner.encode("utf-8") in cfg_path.read_bytes()

    out = str(tmp_path / "out.json")
    res = subprocess.run(
        [sys.executable, "mesh_step_model.py", fixtures["hertz"]["step"],
         str(cfg_path), "-o", out],
        cwd=APP_DIR, capture_output=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr[-800:]

    with open(out, encoding="utf-8") as f:
        owners = {c["owner"] for c in json.load(f)["meshEntityContainers"]}
    assert {face_owner, vertex_owner} <= owners
