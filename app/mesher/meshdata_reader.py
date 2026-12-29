"""
meshdata_reader - Load MeshData (JSON or XML) into a PyVista UnstructuredGrid.

Reader counterpart of :mod:`mesher.export.meshdata_json_exporter` and
:mod:`mesher.export.meshdata_xml_exporter`.  Converts the MeshData schema
(nodes + fragments + boundary entities) into a volumetric PyVista mesh.
A composite mesh (a tree of meshes in ``children``) gives one mesh too.

MeshData files preserve Gmsh's native element node ordering; for Tet10,
Hex20 and Hex27 that ordering differs from VTK's, so we reorder those
node lists on the way out to match what PyVista expects.
"""

import json
import sys
from xml.etree.ElementTree import parse as _xml_parse

import numpy as np
import pyvista as pv

from mesh_parts import set_mesh_part_labels


# MeshData element type name → VTK cell type code (3D elements only).
_ELEMENT_TYPE_TO_VTK = {
    "Tet4": 10,
    "Hex8": 12,
    "Wedge6": 13,
    "Pyramid5": 14,
    "Tet10": 24,
    "Hex20": 25,
    "Hex27": 29,
}

# Gmsh→VTK node reordering for second-order elements.  MeshData stores
# Gmsh's native order; the same reorder is applied in gmsh_mesher.py
# when going straight from a live Gmsh session to PyVista.
_NODE_ORDER_GMSH_TO_VTK = {
    # 10-node tet: Gmsh orders the last two mid-edges as (2,3),(1,3)
    # but VTK wants (1,3),(2,3).
    "Tet10": [0, 1, 2, 3, 4, 5, 6, 7, 9, 8],
    "Hex20": [0, 1, 2, 3, 4, 5, 6, 7,
              8, 11, 13, 9, 16, 18, 19, 17, 10, 12, 14, 15],
    "Hex27": [0, 1, 2, 3, 4, 5, 6, 7,
              8, 11, 13, 9, 16, 18, 19, 17, 10, 12, 14, 15,
              22, 23, 21, 24, 20, 25, 26],
}


def is_meshdata(data: dict) -> bool:
    """True if ``data`` has the shape of a single or a composite MeshData."""
    return "children" in data or ("nodes" in data and "fragments" in data)


def _list_leaf_meshes(data: dict) -> list:
    """The leaf meshes of ``data``, depth first; a single mesh is one leaf."""
    if "children" not in data:
        return [data]
    return [leaf for child in data["children"]
            for leaf in _list_leaf_meshes(child)]


def convert_meshdata_to_pyvista(data: dict) -> pv.UnstructuredGrid:
    """Convert a MeshData dict (JSON shape) to a PyVista UnstructuredGrid.

    Args:
        data: Dict with ``nodes`` (list of ``{"id", "location":[x,y,z]}``)
            and ``fragments`` (list of
            ``{"elementType", "owner", "elements":[{"id", "nodes":[...]}]}``)
            — the shape produced by
            :func:`mesher.export.meshdata_json_exporter.save_as_meshdata_json`.
            Or a composite: a dict with ``children``, each one a leaf of the
            shape above or a composite. All leaves go into one grid.

    Each cell is tagged with its part in ``cell_data["part_index"]`` (the index
    of its fragment's ``owner`` among the distinct owners), and the distinct
    owners go in ``field_data["part_labels"]`` — so the viewer can hide/show each
    part independently. Fragments that share an owner but differ by element type
    collapse to one part (keyed by owner, not by fragment). Two leaves of a
    composite are always two parts, also with the same owner.

    Returns:
        pv.UnstructuredGrid containing the volumetric mesh.

    Raises:
        ValueError: If the dict or a leaf has no nodes, or if there are no
            supported volumetric elements.
    """
    leaves = _list_leaf_meshes(data)
    if not leaves:
        raise ValueError("MeshData has no nodes")

    points: list = []
    cells: list = []
    celltypes: list = []
    part_index: list = []
    part_labels: list = []

    for leaf in leaves:
        raw_nodes = leaf.get("nodes") or []
        if not raw_nodes:
            raise ValueError("MeshData has no nodes" if leaf is data else
                             f"MeshData {leaf.get('owner', '')!r} has no nodes")

        # Node ids and owners are unique in one leaf only.
        tag_to_index: dict = {}
        owner_to_part: dict = {}
        first_cell = len(celltypes)
        for n in raw_nodes:
            loc = n["location"]
            tag_to_index[int(n["id"])] = len(points)
            points.append((float(loc[0]), float(loc[1]), float(loc[2])))

        for frag in leaf.get("fragments", []):
            type_name = frag.get("elementType")
            vtk_type = _ELEMENT_TYPE_TO_VTK.get(type_name)
            if vtk_type is None:
                continue
            reorder = _NODE_ORDER_GMSH_TO_VTK.get(type_name)

            owner = frag.get("owner", "")
            if owner not in owner_to_part:
                owner_to_part[owner] = len(part_labels)
                part_labels.append(owner)
            pidx = owner_to_part[owner]

            for elem in frag.get("elements", []):
                indices = [tag_to_index[int(n)] for n in elem["nodes"]]
                if reorder is not None:
                    indices = [indices[j] for j in reorder]
                cells.append(len(indices))
                cells.extend(indices)
                celltypes.append(vtk_type)
                part_index.append(pidx)

        if leaf is not data and len(celltypes) == first_cell:
            print(f"WARNING: mesh {leaf.get('owner', '')!r} has no supported "
                  "volumetric elements; it is not shown.", file=sys.stderr)

    if not celltypes:
        raise ValueError("MeshData has no supported volumetric elements")

    cells_arr = np.array(cells, dtype=np.int64)
    celltypes_arr = np.array(celltypes, dtype=np.uint8)
    grid = pv.UnstructuredGrid(cells_arr, celltypes_arr,
                               np.array(points, dtype=np.float64))
    grid.cell_data["part_index"] = np.array(part_index, dtype=np.int32)
    set_mesh_part_labels(grid, part_labels)
    return grid


def load_meshdata_xml(path: str) -> dict:
    """Parse a MeshData XML file into the same dict shape as MeshData JSON.

    The returned dict can be fed directly to :func:`convert_meshdata_to_pyvista`.
    Only the fields needed for visualisation (id, owner, nodes, fragments)
    are populated — boundary edges/faces and entity containers are ignored.
    A composite gives ``children`` in place of nodes and fragments.
    """
    return _convert_mesh_element_to_dict(_xml_parse(path).getroot())


def _convert_mesh_element_to_dict(root) -> dict:
    """One ``<Mesh>`` element (a single mesh or a composite) as a dict."""
    children = root.findall("Mesh")
    if children:
        return {
            "id": int(root.attrib.get("id", 0)),
            "owner": root.attrib.get("owner", ""),
            "children": [_convert_mesh_element_to_dict(c) for c in children],
        }

    nodes = []
    nodes_el = root.find("Nodes")
    if nodes_el is not None:
        for n in nodes_el.findall("N"):
            x, y, z = n.attrib["location"].split()
            nodes.append({
                "id": int(n.attrib["id"]),
                "location": [float(x), float(y), float(z)],
            })

    fragments = []
    for frag_el in root.findall("Fragment"):
        elements = [
            {
                "id": int(e.attrib["id"]),
                "nodes": [int(t) for t in e.attrib["nodes"].split()],
            }
            for e in frag_el.findall("E")
        ]
        fragments.append({
            "elementType": frag_el.attrib.get("elementType", ""),
            "owner": frag_el.attrib.get("owner", ""),
            "elements": elements,
        })

    return {
        "id": int(root.attrib.get("id", 0)),
        "owner": root.attrib.get("owner", ""),
        "nodes": nodes,
        "fragments": fragments,
    }
