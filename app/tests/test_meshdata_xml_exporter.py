"""The MeshData XML exporter must not lose precision in node coordinates."""
import json

import cadquery as cq

from mesher import (create_mesh, save_mesh_meshdata_json,
                    save_mesh_meshdata_xml)
from mesher.meshdata_reader import meshdata_xml_to_dict


def test_xml_coordinates_equal_json_coordinates(tmp_path):
    # Far from the origin, so a fixed number of significant digits shows up.
    part = cq.Workplane("XY").cylinder(10, 5).translate((1234.5, 0, 0))
    mesher, _ = create_mesh(part, "tet4", 3.0)
    md_json, md_xml = str(tmp_path / "m.json"), str(tmp_path / "m.xml")
    try:
        save_mesh_meshdata_json(mesher, md_json)
        save_mesh_meshdata_xml(mesher, md_xml)
    finally:
        mesher.finalize()

    with open(md_json, encoding="utf-8") as f:
        json_nodes = json.load(f)["nodes"]
    assert meshdata_xml_to_dict(md_xml)["nodes"] == json_nodes
