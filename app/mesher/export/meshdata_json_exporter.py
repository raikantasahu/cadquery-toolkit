"""
meshdata_json_exporter - Save a Gmsh mesh to the MeshData JSON format.

Same structure as the MeshData XML but serialized as JSON.
Must be called while Gmsh is initialized and a mesh has been generated.
"""

import json

from .meshdata import (
    COMPOSITE_SCHEMA, SCHEMA, VERSION, MeshDataTree, collect,
    collect_composite,
)


def save_as_meshdata_json(filename: str, mesh_id: int = 1,
                          owner: str = "model",
                          entity_owners: dict = None,
                          owner_by_tag: dict = None) -> None:
    """
    Write the current Gmsh mesh to a MeshData JSON file.

    Args:
        filename: Output file path (should end with .json).
        mesh_id: Integer id for the mesh.
        owner: Owner string for the mesh.
        entity_owners: Legacy PersistentID -> owner mapping (fallback).
        owner_by_tag: Geometry-resolved ``{(dim, tag): owner}`` mapping (from
            GeometricResolver). Preferred; see :func:`meshdata.collect`.
    """
    data = collect(mesh_id=mesh_id, owner=owner, entity_owners=entity_owners,
                   owner_by_tag=owner_by_tag)
    _write_json(filename, _convert_mesh_to_dict(data))


def save_as_composite_meshdata_json(filename: str, mesh_id: int = 1,
                                    owner: str = "model",
                                    entity_owners: dict = None,
                                    owner_by_tag: dict = None,
                                    tree=None) -> None:
    """
    Write the current Gmsh mesh to a composite MeshData JSON file.

    The root carries ``schema`` (:data:`COMPOSITE_SCHEMA`), ``version``, ``id``,
    ``owner`` and ``children``. A child is a complete MeshData leaf for a part,
    or a nested composite for a sub-assembly. ``tree`` is the matched instance
    tree (see :func:`meshdata.collect_composite`); without it, the root has one
    part per Gmsh volume. Other arguments as :func:`save_as_meshdata_json`.
    Raises ValueError (before the file is opened) when the mesh cannot be split
    exactly by part; see :func:`meshdata.split_by_volume`.
    """
    data = collect_composite(mesh_id=mesh_id, owner=owner,
                             entity_owners=entity_owners,
                             owner_by_tag=owner_by_tag, tree=tree)
    _write_json(filename, _convert_composite_to_dict(data))


def _convert_composite_to_dict(tree: MeshDataTree):
    """One composite as a dict with nested ``children``."""
    return {
        "schema": COMPOSITE_SCHEMA,
        "version": VERSION,
        "id": tree.mesh_id,
        "owner": tree.owner,
        "children": [_convert_composite_to_dict(child)
                     if isinstance(child, MeshDataTree)
                     else _convert_mesh_to_dict(child)
                     for child in tree.children],
    }


def _convert_mesh_to_dict(data):
    """One MeshData as a leaf dict (the single-mesh file layout)."""
    return {
        "schema": SCHEMA,
        "version": VERSION,
        "id": data.mesh_id,
        "owner": data.owner,
        "nodes": [
            {"id": n.id, "location": [n.x, n.y, n.z]}
            for n in data.nodes
        ],
        "fragments": [
            {
                "elementType": frag.element_type,
                "owner": frag.owner,
                "elements": [
                    {"id": elem.id, "nodes": elem.nodes}
                    for elem in frag.elements
                ],
            }
            for frag in data.fragments
        ],
        "boundaryEdges": [
            {"id": edge.id, "nodes": edge.nodes}
            for edge in data.boundary_edges
        ],
        "boundaryFaces": [
            {"id": face.id, "nodes": face.nodes}
            for face in data.boundary_faces
        ],
        "meshEntityContainers": [
            _convert_container_to_dict(c) for c in data.containers
        ],
    }


def _write_json(filename, obj):
    """Write ``obj`` as UTF-8 JSON with LF line ends and a final newline."""
    with open(filename, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")


def _convert_container_to_dict(c):
    d = {
        "owner": c.owner,
        "containerKey": c.container_key,
        "nodeIds": c.node_ids,
    }
    if c.edge_ids:
        d["edgeIds"] = c.edge_ids
    if c.face_ids:
        d["faceIds"] = c.face_ids
    return d
