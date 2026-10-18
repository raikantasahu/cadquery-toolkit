"""An output path whose extension disagrees with the config format.

mesh_step_model.py once wrote MeshData XML into ``-o out.json`` (the config said
``format: xml``) without a word; visualize.py then failed on it with a bare
JSONDecodeError. Now the CLI refuses the mismatch before meshing, and
visualize.py reads an XML file named .json as MeshData XML with a warning.
"""
import os
import subprocess
import sys

import pytest
import yaml

from visualize import load_file

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_TET = """<?xml version='1.0' encoding='utf-8'?>
<Mesh schema="rsa.mesh" version="1" id="1" owner="tiny">
    <Nodes count="4">
        <N id="1" location="0 0 0" />
        <N id="2" location="1 0 0" />
        <N id="3" location="0 1 0" />
        <N id="4" location="0 0 1" />
    </Nodes>
    <Fragment elementType="Tet4" owner="tiny">
        <E id="1" nodes="1 2 3 4" />
    </Fragment>
</Mesh>
"""


@pytest.mark.parametrize("fmt, out_name", [
    ("xml", "out.json"),
    ("json", "out.xml"),
    ("msh", "out.json"),
])
def test_cli_rejects_mismatched_output_extension(fixtures, tmp_path, fmt, out_name):
    cfg_path = tmp_path / "cfg.yaml"
    cfg_path.write_text(yaml.safe_dump({
        "mesh": {"elementType": "tet4", "elementSize": 8.0},
        "output": {"format": fmt},
    }), encoding="utf-8")
    out = tmp_path / out_name

    res = subprocess.run(
        [sys.executable, "mesh_step_model.py", fixtures["hertz"]["step"],
         str(cfg_path), "-o", str(out)],
        cwd=APP_DIR, capture_output=True, encoding="utf-8")

    assert res.returncode != 0
    assert f"output.format is '{fmt}'" in res.stderr
    assert not out.exists()


def test_visualize_reads_xml_named_json_with_a_warning(tmp_path, capsys):
    path = tmp_path / "mesh.json"
    path.write_text(_TET, encoding="utf-8")

    mesh, title, volumetric = load_file(str(path))

    assert (mesh.n_points, mesh.n_cells) == (4, 1)
    assert title == "tiny" and volumetric
    assert "contains XML, not JSON" in capsys.readouterr().err
