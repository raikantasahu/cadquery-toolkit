"""An output path whose extension disagrees with the config format.

mesh_step_model.py once wrote MeshData XML into ``-o out.json`` (the config said
``format: xml``) without a word; visualize.py then failed on it with a bare
JSONDecodeError. Now the -o extension sets the format (with a note on stderr
when it overrides the config) and an unknown extension is refused before
meshing; visualize.py reads an XML file named .json as MeshData XML with a
warning.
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


def _run_cli(fixtures, tmp_path, fmt, out_name):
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
    return res, out


@pytest.mark.parametrize("fmt, out_name, head", [
    ("xml", "out.json", "{"),
    ("json", "out.xml", "<?xml"),
    ("xml", "out.msh", "$MeshFormat"),
])
def test_cli_output_extension_sets_the_format(fixtures, tmp_path, fmt, out_name, head):
    res, out = _run_cli(fixtures, tmp_path, fmt, out_name)

    assert res.returncode == 0, res.stderr[-800:]
    assert out.read_text(encoding="utf-8").lstrip().startswith(head)
    assert f"config's output.format is '{fmt}'" in res.stderr


def test_cli_matching_extension_prints_no_note(fixtures, tmp_path):
    res, out = _run_cli(fixtures, tmp_path, "json", "out.json")

    assert res.returncode == 0, res.stderr[-800:]
    assert "output.format" not in res.stderr


def test_cli_rejects_an_unknown_output_extension(fixtures, tmp_path):
    res, out = _run_cli(fixtures, tmp_path, "xml", "out.txt")

    assert res.returncode != 0
    assert "must end in one of: .xml, .json, .msh" in res.stderr
    assert not out.exists()


def test_visualize_reads_xml_named_json_with_a_warning(tmp_path, capsys):
    path = tmp_path / "mesh.json"
    path.write_text(_TET, encoding="utf-8")

    mesh, title, volumetric = load_file(str(path))

    assert (mesh.n_points, mesh.n_cells) == (4, 1)
    assert title == "tiny" and volumetric
    assert "contains XML, not JSON" in capsys.readouterr().err
