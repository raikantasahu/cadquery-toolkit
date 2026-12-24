"""Composite mesh export — an assembly mesh as one MeshData per part.

Covers docs/plans/Composite-Mesh-Export/Test.md. The pure split tests
(T1–T3, T2b) and the single-mesh byte check (T7) need no Gmsh; the end-to-end
tests mesh through ``AppCore`` in the ``cadquery`` env.
"""
import json
import os
import subprocess
import sys

import cadquery as cq
import gmsh
import pytest
import yaml

from app_core import AppCore
from mesher.export import meshdata_json_exporter, meshdata_xml_exporter
from mesher.export.meshdata import (
    BoundaryEdge, BoundaryFace, EntityContainer, MeshData, MeshElement,
    MeshFragment, MeshNode, VolumePart, collect_composite, split_by_volume,
)
from model.tessellation import find_anchor_for_pick, create_polydatas_per_part

_LEAF_KEYS = ["schema", "version", "id", "owner", "nodes", "fragments",
              "boundaryEdges", "boundaryFaces", "meshEntityContainers"]
APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_ROOT_KEYS = ["schema", "version", "id", "owner", "children"]
_LISTS = ["nodes", "fragments", "boundaryEdges", "boundaryFaces",
          "meshEntityContainers"]


# ── F-synthetic: two parts, disjoint node sets {1..4} and {5..8} ────────────

def _build_synthetic_mesh():
    nodes = [MeshNode(i, float(i), 0.0, 0.0) for i in (1, 5, 2, 6, 3, 7, 4, 8)]
    return MeshData(
        mesh_id=1, owner="model",
        nodes=nodes,
        fragments=[
            MeshFragment("Tet4", "a", [MeshElement(1, [1, 2, 3, 4])]),
            MeshFragment("Tet4", "b", [MeshElement(2, [5, 6, 7, 8])]),
        ],
        boundary_edges=[BoundaryEdge(1, [5, 6]), BoundaryEdge(2, [1, 2])],
        boundary_faces=[BoundaryFace(1, [1, 2, 3]), BoundaryFace(2, [5, 6, 7])],
        containers=[
            EntityContainer("Vertex 8", 8, [8]),
            EntityContainer("Face 1", 1, [1, 2, 3], [2], [1]),
        ],
    )


def _build_volume_parts():
    return [VolumePart(tag=1, owner="a", node_ids={1, 2, 3, 4}),
            VolumePart(tag=2, owner="b", node_ids={5, 6, 7, 8})]


# ── T1 — split: partition and closure (pure) ────────────────────────────────

def test_split_partitions_items_in_input_order():
    a, b = split_by_volume(_build_synthetic_mesh(), _build_volume_parts())
    assert [n.id for n in a.nodes] == [1, 2, 3, 4]
    assert [n.id for n in b.nodes] == [5, 6, 7, 8]
    assert [f.owner for f in a.fragments] == ["a"]
    assert [f.owner for f in b.fragments] == ["b"]
    assert [e.id for e in a.boundary_edges] == [2]
    assert [e.id for e in b.boundary_edges] == [1]
    assert [f.id for f in a.boundary_faces] == [1]
    assert [f.id for f in b.boundary_faces] == [2]
    assert [c.owner for c in a.containers] == ["Face 1"]
    assert [c.owner for c in b.containers] == ["Vertex 8"]
    for child in (a, b):
        ids = {n.id for n in child.nodes}
        used = {n for f in child.fragments for e in f.elements for n in e.nodes}
        used |= {n for e in child.boundary_edges for n in e.nodes}
        used |= {n for f in child.boundary_faces for n in f.nodes}
        used |= {n for c in child.containers for n in c.node_ids}
        assert used <= ids


# ── T2 — split: loud on a shared or missing node (R8, pure) ─────────────────

def test_split_rejects_a_node_in_two_parts():
    parts = _build_volume_parts()
    parts[1].node_ids.add(4)
    with pytest.raises(ValueError, match=r"node 4.*volumes 1 and 2"):
        split_by_volume(_build_synthetic_mesh(), parts)


def test_split_rejects_a_fragment_across_parts():
    data = _build_synthetic_mesh()
    data.fragments.append(
        MeshFragment("Tet4", "cross", [MeshElement(3, [1, 2, 3, 5])]))
    with pytest.raises(ValueError, match=r"fragment 'cross' has nodes in volumes 1, 2"):
        split_by_volume(data, _build_volume_parts())


def test_split_rejects_a_node_in_no_part():
    data = _build_synthetic_mesh()
    data.boundary_faces.append(BoundaryFace(9, [1, 2, 99]))
    with pytest.raises(ValueError, match="boundary face 9 has node 99, which is in no volume"):
        split_by_volume(data, _build_volume_parts())


def test_split_rejects_a_mesh_node_in_no_part():
    data = _build_synthetic_mesh()
    data.nodes.append(MeshNode(99, 0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match="node 99 is in no volume"):
        split_by_volume(data, _build_volume_parts())


# ── T2b — split: loud on an empty item or an empty part (R9, pure) ──────────

def test_split_rejects_an_empty_container():
    data = _build_synthetic_mesh()
    data.containers.append(EntityContainer("Face 9", 9, []))
    with pytest.raises(ValueError, match="container 'Face 9'.*no nodes"):
        split_by_volume(data, _build_volume_parts())


def test_split_rejects_an_empty_boundary_face():
    data = _build_synthetic_mesh()
    data.boundary_faces.append(BoundaryFace(9, []))
    with pytest.raises(ValueError, match="boundary face 9.*no nodes"):
        split_by_volume(data, _build_volume_parts())


def test_split_rejects_a_part_with_no_nodes():
    parts = _build_volume_parts() + [VolumePart(tag=3, owner="c", node_ids=set())]
    with pytest.raises(ValueError, match=r"volume 3 \('c'\).*no nodes"):
        split_by_volume(_build_synthetic_mesh(), parts)


def test_split_rejects_a_part_with_no_fragments():
    data = _build_synthetic_mesh()
    data.fragments = data.fragments[:1]
    with pytest.raises(ValueError, match=r"volume 2 \('b'\).*no fragments"):
        split_by_volume(data, _build_volume_parts())


def test_split_rejects_two_parts_with_the_same_owner():
    parts = _build_volume_parts()
    parts[1].owner = "a"
    with pytest.raises(ValueError, match=r"volumes 1 and 2.*same owner 'a'"):
        split_by_volume(_build_synthetic_mesh(), parts)


# ── T3 — split: owners and global ids (R6, pure; ids are made local later) ────────────────────────

def test_split_keeps_owners_and_global_ids():
    data = _build_synthetic_mesh()
    children = split_by_volume(data, _build_volume_parts())
    assert [c.owner for c in children] == ["a", "b"]
    assert all(c.mesh_id == 0 for c in children)
    assert sorted(n.id for c in children for n in c.nodes) == sorted(
        n.id for n in data.nodes)
    assert sorted(e.id for c in children for f in c.fragments
                  for e in f.elements) == [1, 2]
    assert sorted(e.id for c in children for e in c.boundary_edges) == [1, 2]
    assert sorted(f.id for c in children for f in c.boundary_faces) == [1, 2]


# ── T7 — the single mesh does not change (R2) ───────────────────────────────

_T7_EXPECTED = """\
{
  "schema": "rsa.mesh",
  "version": 1,
  "id": 1,
  "owner": "m",
  "nodes": [
    {
      "id": 1,
      "location": [
        0.0,
        0.5,
        1.25
      ]
    }
  ],
  "fragments": [
    {
      "elementType": "Tet4",
      "owner": "p",
      "elements": [
        {
          "id": 1,
          "nodes": [
            1,
            2,
            3,
            4
          ]
        }
      ]
    }
  ],
  "boundaryEdges": [
    {
      "id": 1,
      "nodes": [
        1,
        2
      ]
    }
  ],
  "boundaryFaces": [
    {
      "id": 1,
      "nodes": [
        1,
        2,
        3
      ]
    }
  ],
  "meshEntityContainers": [
    {
      "owner": "Face 7",
      "containerKey": 7,
      "nodeIds": [
        1,
        2,
        3
      ],
      "edgeIds": [
        1
      ],
      "faceIds": [
        1
      ]
    }
  ]
}
"""


def test_single_mesh_output_unchanged(tmp_path, monkeypatch):
    data = MeshData(
        mesh_id=1, owner="m",
        nodes=[MeshNode(1, 0.0, 0.5, 1.25)],
        fragments=[MeshFragment("Tet4", "p", [MeshElement(1, [1, 2, 3, 4])])],
        boundary_edges=[BoundaryEdge(1, [1, 2])],
        boundary_faces=[BoundaryFace(1, [1, 2, 3])],
        containers=[EntityContainer("Face 7", 7, [1, 2, 3], [1], [1])],
    )
    monkeypatch.setattr(meshdata_json_exporter, "collect", lambda **kw: data)
    out = tmp_path / "single.json"
    meshdata_json_exporter.save_as_meshdata_json(str(out), owner="m")
    assert out.read_bytes().decode("utf-8") == _T7_EXPECTED


# ── T7b — single XML does not change (R2); literal from the HEAD exporter ───

_T7B_EXPECTED = """\
<?xml version='1.0' encoding='utf-8'?>
<Mesh schema="rsa.mesh" version="1" id="1" owner="model">
  <Nodes count="8">
    <N id="1" location="1.0 0.0 0.0" />
    <N id="5" location="5.0 0.0 0.0" />
    <N id="2" location="2.0 0.0 0.0" />
    <N id="6" location="6.0 0.0 0.0" />
    <N id="3" location="3.0 0.0 0.0" />
    <N id="7" location="7.0 0.0 0.0" />
    <N id="4" location="4.0 0.0 0.0" />
    <N id="8" location="8.0 0.0 0.0" />
  </Nodes>
  <Fragment elementType="Tet4" owner="a" count="1">
    <E id="1" nodes="1 2 3 4" />
  </Fragment>
  <Fragment elementType="Tet4" owner="b" count="1">
    <E id="2" nodes="5 6 7 8" />
  </Fragment>
  <BoundaryEdges count="2">
    <E id="1" nodes="5 6" />
    <E id="2" nodes="1 2" />
  </BoundaryEdges>
  <BoundaryFaces count="2">
    <F id="1" nodes="1 2 3" />
    <F id="2" nodes="5 6 7" />
  </BoundaryFaces>
  <MeshEntityContainer owner="Vertex 8" containerKey="8" numNodes="1" \
numEdges="0" numFaces="0" nodeIds="8" />
  <MeshEntityContainer owner="Face 1" containerKey="1" numNodes="3" \
numEdges="1" numFaces="1" nodeIds="1 2 3" edgeIds="2" faceIds="1" />
</Mesh>"""


def test_single_xml_output_unchanged(tmp_path, monkeypatch):
    data = _build_synthetic_mesh()
    monkeypatch.setattr(meshdata_xml_exporter, "collect", lambda **kw: data)
    out = tmp_path / "single.xml"
    meshdata_xml_exporter.save_as_meshdata_xml(str(out))
    assert out.read_bytes().decode("utf-8") == _T7B_EXPECTED


# ── End-to-end helpers (AppCore + Gmsh) ─────────────────────────────────────

def _load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _save_both(core, tmp_path):
    """Save the current mesh as a single and as a composite MeshData file."""
    single, comp = tmp_path / "single.json", tmp_path / "composite.json"
    core.save_mesh(str(single), "meshdata_json")
    core.save_mesh(str(comp), "meshdata_json_composite")
    return _load(single), _load(comp)


def _format_canonical_json(item):
    return json.dumps(item, sort_keys=True)


def _list_leaves(comp):
    """The leaf meshes of a composite dict, in depth-first order."""
    out = []
    for child in comp["children"]:
        out += _list_leaves(child) if "children" in child else [child]
    return out


def _convert_ids_to_positions(mesh):
    """``{list key: [canonical item]}`` with every id replaced by positions.

    A leaf has local ids and the single mesh has global ids, so the oracle
    compares items by node position (Nested-Composite-Mesh R7). Element,
    boundary-edge and boundary-face ids are dropped; a container's edge and
    face ids become the node positions of those items.
    """
    loc = {n["id"]: n["location"] for n in mesh["nodes"]}
    edges = {e["id"]: [loc[n] for n in e["nodes"]] for e in mesh["boundaryEdges"]}
    faces = {f["id"]: [loc[n] for n in f["nodes"]] for f in mesh["boundaryFaces"]}
    return {
        "nodes": [_format_canonical_json(n["location"]) for n in mesh["nodes"]],
        "fragments": [_format_canonical_json({
            "elementType": f["elementType"], "owner": f["owner"],
            "elements": [[loc[n] for n in e["nodes"]] for e in f["elements"]]})
            for f in mesh["fragments"]],
        "boundaryEdges": [_format_canonical_json(v) for v in edges.values()],
        "boundaryFaces": [_format_canonical_json(v) for v in faces.values()],
        "meshEntityContainers": [_format_canonical_json({
            "owner": c["owner"], "containerKey": c["containerKey"],
            "nodes": sorted(loc[n] for n in c["nodeIds"]),
            "edges": [edges[e] for e in c.get("edgeIds", [])],
            "faces": [faces[f] for f in c.get("faceIds", [])]})
            for c in mesh["meshEntityContainers"]],
    }


def _assert_partition(single, comp):
    """Oracle: the leaves' lists equal the single-mesh lists as multisets,
    compared by node position.

    Equal multisets also mean that no item is in two leaves. Two parts in
    contact have distinct nodes at the same position, so a position may occur
    twice in both lists.
    """
    ref = _convert_ids_to_positions(single)
    leaves = [_convert_ids_to_positions(leaf) for leaf in _list_leaves(comp)]
    for key in _LISTS:
        union = [x for leaf in leaves for x in leaf[key]]
        assert sorted(union) == sorted(ref[key]), key


def _assert_local_ids(leaf):
    """Nodes, elements, boundary edges and faces are numbered 1..n."""
    def _list_ids(items):
        return [x["id"] for x in items]
    assert _list_ids(leaf["nodes"]) == list(range(1, len(leaf["nodes"]) + 1))
    elems = [e for f in leaf["fragments"] for e in f["elements"]]
    assert _list_ids(elems) == list(range(1, len(elems) + 1))
    for key in ("boundaryEdges", "boundaryFaces"):
        assert _list_ids(leaf[key]) == list(range(1, len(leaf[key]) + 1)), key
    for c in leaf["meshEntityContainers"]:
        assert set(c.get("edgeIds", [])) <= set(_list_ids(leaf["boundaryEdges"]))
        assert set(c.get("faceIds", [])) <= set(_list_ids(leaf["boundaryFaces"]))


def _assert_closure(child):
    ids = {n["id"] for n in child["nodes"]}
    used = {n for f in child["fragments"] for e in f["elements"]
            for n in e["nodes"]}
    used |= {n for e in child["boundaryEdges"] for n in e["nodes"]}
    used |= {n for f in child["boundaryFaces"] for n in f["nodes"]}
    used |= {n for c in child["meshEntityContainers"] for n in c["nodeIds"]}
    assert used <= ids, f"child {child['owner']}: nodes outside the child"


def _assert_children_match_gmsh_volumes(comp):
    """Cross-check: leaf i's node positions equal those of Gmsh volume i.

    Not an independent oracle: the code uses the same Gmsh call. The partition
    and closure checks are the proof. Gmsh must still be open (call before
    core.finalize()).
    """
    vols = gmsh.model.getEntities(3)
    leaves = _list_leaves(comp)
    assert len(vols) == len(leaves)
    for i, leaf in enumerate(leaves):
        _tags, coords, _ = gmsh.model.mesh.getNodes(3, vols[i][1],
                                                    includeBoundary=True)
        gmsh_pos = {tuple(float(c) for c in coords[k:k + 3])
                    for k in range(0, len(coords), 3)}
        assert {tuple(n["location"]) for n in leaf["nodes"]} == gmsh_pos


def _check_composite(single, comp):
    assert list(comp) == _ROOT_KEYS
    assert comp["schema"] == "rsa.composite_mesh"
    assert comp["version"] == 1
    assert comp["id"] == 1
    for child in _list_leaves(comp):
        assert list(child) == _LEAF_KEYS
        assert child["schema"] == "rsa.mesh"
        _assert_closure(child)
        _assert_local_ids(child)
    _assert_partition(single, comp)
    _assert_children_match_gmsh_volumes(comp)


def _get_pids(md, field, part):
    """PIDs of ``field`` (face_pids / vertex_pids / edge_pids) on ``part``."""
    for label, pd in create_polydatas_per_part(md, with_face_index=True):
        if str(label) == part:
            return [str(v) for v in pd.field_data.get(field, [])]
    raise AssertionError(f"part {part!r} not found")


def _pick(md, field, part, pred):
    hits = [pid for pid in _get_pids(md, field, part)
            if pred(find_anchor_for_pick(md, pid))]
    assert len(hits) == 1, (part, field, hits)
    return hits[0]


def _is_near(a, b):
    return abs(a - b) < 1e-6


# ── T4 — composite end to end, assembly (R3, R4, R6) ────────────────────────

def test_composite_bolted_assembly(fixtures, tmp_path):
    core = AppCore()
    core.set_model(fixtures["bolted"]["model"], "bolted")
    core.mesh({"mesh_type": "tet4", "element_size": 5.0})
    try:
        single, comp = _save_both(core, tmp_path)
        _check_composite(single, comp)
        assert comp["owner"] == "bolted"
        assert [c["id"] for c in comp["children"]] == [2, 3, 4]
        assert [c["owner"] for c in comp["children"]] == [
            "bottom-plate", "top-plate", "bolt-1"]
    finally:
        core.finalize()


# ── T5 — owned entities on two parts in contact (R4) ────────────────────────

def test_composite_twocubes_owned_entities(fixtures, tmp_path):
    core = AppCore()
    core.set_model(fixtures["twocubes"]["model"], "twocubes")
    md = core.get_model_data()
    contact = [_pick(md, "edge_pids", part, lambda a: all(
        _is_near(x, 1.0) and _is_near(z, 0.0) for (x, _y, z) in a["samples"]))
        for part in ("c1", "c2")]
    face = _pick(md, "face_pids", "c1",
                 lambda a: a and _is_near(a["centroid"][0], 0.0))
    vertex = _pick(md, "vertex_pids", "c1",
                   lambda a: all(_is_near(c, 0.0) for c in a["at"]))
    core.set_edge_owners([(contact[0], "contact-line")])
    core.set_face_owners([(face, "face-x0")])
    core.set_vertex_owners([(vertex, "vertex-origin")])
    core.mesh({"mesh_type": "tet4", "element_size": 0.25})
    try:
        single, comp = _save_both(core, tmp_path)
        _check_composite(single, comp)
    finally:
        core.finalize()

    owners = [c["owner"] for c in single["meshEntityContainers"]]
    assert owners.count("contact-line") == 2
    c1, c2 = comp["children"]
    assert (c1["owner"], c2["owner"]) == ("c1", "c2")
    for child in (c1, c2):
        conts = [c for c in child["meshEntityContainers"]
                 if c["owner"] == "contact-line"]
        assert len(conts) == 1
        loc = {n["id"]: n["location"] for n in child["nodes"]}
        assert set(conts[0]["nodeIds"]) <= set(loc)
        assert all(_is_near(loc[n][0], 1.0) and _is_near(loc[n][2], 0.0)
                   for n in conts[0]["nodeIds"])
    for label in ("face-x0", "vertex-origin"):
        assert [c["owner"] for c in c1["meshEntityContainers"]].count(label) == 1
        assert label not in [c["owner"] for c in c2["meshEntityContainers"]]


# ── T6 — a part gives one child (R7) ────────────────────────────────────────

def test_composite_part_gives_one_child(tmp_path):
    core = AppCore()
    core.set_model(cq.Workplane("XY").box(10, 20, 30), "box")
    core.mesh({"mesh_type": "tet4", "element_size": 5.0})
    try:
        single, comp = _save_both(core, tmp_path)
        _check_composite(single, comp)
    finally:
        core.finalize()
    assert len(comp["children"]) == 1
    child = comp["children"][0]
    assert child["id"] == 2
    assert child["owner"] == "box"
    assert {k: v for k, v in child.items() if k != "id"} == {
        k: v for k, v in single.items() if k != "id"}


# ── T6b — fallback owner part_N and mesh ids from mesh_id (R5, R6) ─────────

def test_composite_fallback_owner_matches_fragments(fixtures):
    core = AppCore()
    core.set_model(fixtures["twocubes"]["model"], "twocubes")
    core.mesh({"mesh_type": "tet4", "element_size": 0.25})
    try:
        tree = collect_composite(mesh_id=10)
    finally:
        core.finalize()
    assert tree.mesh_id == 10
    assert [c.mesh_id for c in tree.children] == [11, 12]
    assert [c.owner for c in tree.children] == ["part_1", "part_2"]
    for child in tree.children:
        assert {f.owner for f in child.fragments} == {child.owner}


# ── T10 — other element types (R4) ──────────────────────────────────────────

@pytest.mark.parametrize("mesh_type", ["tet10", "hex8"])
def test_composite_other_element_types(fixtures, tmp_path, mesh_type):
    core = AppCore()
    core.set_model(fixtures["twocubes"]["model"], "twocubes")
    core.mesh({"mesh_type": mesh_type, "element_size": 0.25})
    try:
        single, comp = _save_both(core, tmp_path)
        _check_composite(single, comp)
        assert len(comp["children"]) == 2
    finally:
        core.finalize()


# ── T12 — an empty part, end to end (R9) ────────────────────────────────────

def test_composite_rejects_an_unmeshed_part(fixtures, tmp_path):
    core = AppCore()
    core.set_model(fixtures["twocubes"]["model"], "twocubes")
    core.mesh({"mesh_type": "hex8", "element_size": 0.25,
               "extrusion": {"cap_face": "F4", "num_layers": 2}})
    try:
        comp = tmp_path / "composite.json"
        with pytest.raises(ValueError, match=r"volume 2 \('c2'\)"):
            core.save_mesh(str(comp), "meshdata_json_composite")
        assert not comp.exists()
        single = tmp_path / "single.json"
        core.save_mesh(str(single), "meshdata_json")
        assert {f["owner"] for f in _load(single)["fragments"]} == {"c1"}
    finally:
        core.finalize()


# ── T8 — CLI (R10) ──────────────────────────────────────────────────────────

def test_cli_writes_composite(tmp_path, monkeypatch):
    import yaml
    import app_cli

    cfg = str(tmp_path / "cfg.yaml")
    with open(cfg, "w", encoding="utf-8") as f:
        yaml.safe_dump({"mesh": {"elementType": "tet4", "elementSize": 5.0},
                        "output": {"format": "meshdata_json_composite"}}, f)
    monkeypatch.chdir(tmp_path)
    rc = app_cli.main(["bolted_single_lap_joint", "--kind", "assembly",
                       "-c", cfg])
    assert rc == 0
    out = tmp_path / "bolted_single_lap_joint.json"
    assert out.exists()
    assert len(_load(out)["children"]) == 3


# ── T8b — STEP CLI: output.composite (R11) ──────────────────────────────────

def _run_step_cli(step, tmp_path, output, out_name="out.json", owners=None):
    config = {"mesh": {"elementType": "tet4", "elementSize": 8.0},
              "output": output}
    if owners is not None:
        config["owners"] = owners
    cfg = tmp_path / "cfg.yaml"
    cfg.write_text(yaml.safe_dump(config), encoding="utf-8")
    out = tmp_path / out_name
    res = subprocess.run(
        [sys.executable, "mesh_step_model.py", str(step), str(cfg),
         "-o", str(out)],
        cwd=APP_DIR, capture_output=True, encoding="utf-8")
    return res, out


def test_step_cli_writes_composite_by_default(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "json"})
    assert res.returncode == 0, res.stderr[-800:]
    comp = _load(out)
    assert list(comp) == _ROOT_KEYS
    assert comp["schema"] == "rsa.composite_mesh"
    assert [c["id"] for c in comp["children"]] == [2, 3]
    for child in comp["children"]:
        assert child["schema"] == "rsa.mesh"
        _assert_closure(child)


def test_step_cli_composite_false_writes_single(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "json", "composite": False})
    assert res.returncode == 0, res.stderr[-800:]
    single = _load(out)
    assert list(single) == _LEAF_KEYS
    assert len({f["owner"] for f in single["fragments"]}) == 2


def test_step_cli_one_part_writes_single(tmp_path):
    step = tmp_path / "box.step"
    cq.exporters.export(cq.Workplane("XY").box(10, 20, 30), str(step))
    res, out = _run_step_cli(step, tmp_path, {"format": "json"})
    assert res.returncode == 0, res.stderr[-800:]
    assert list(_load(out)) == _LEAF_KEYS


def test_step_cli_one_part_explicit_composite_writes_one_leaf(tmp_path):
    """Nested-Composite-Mesh R9: an explicit ``composite: true`` gives a
    composite with one leaf for a model with one volume."""
    step = tmp_path / "box.step"
    cq.exporters.export(cq.Workplane("XY").box(10, 20, 30), str(step))
    for fmt, name in (("json", "out.json"), ("xml", "out.xml")):
        res, out = _run_step_cli(step, tmp_path,
                                 {"format": fmt, "composite": True}, name)
        assert res.returncode == 0, res.stderr[-800:]
        if fmt == "json":
            comp = _load(out)
            assert list(comp) == _ROOT_KEYS
            assert [c["id"] for c in comp["children"]] == [2]
            assert list(comp["children"][0]) == _LEAF_KEYS
        else:
            root, children = _load_xml_children(out)
            assert root.get("schema") == "rsa.composite_mesh"
            assert [c.get("schema") for c in children] == ["rsa.mesh"]


def test_step_cli_rejects_a_non_bool_composite(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "json", "composite": "yes"})
    assert res.returncode != 0
    assert "output.composite must be true or false" in res.stderr
    assert not out.exists()


def _load_xml_children(path):
    import xml.etree.ElementTree as ET
    root = ET.parse(path).getroot()
    return root, root.findall("Mesh")


def test_step_cli_writes_composite_xml(fixtures, tmp_path):
    res, out_json = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                                  {"format": "json"})
    assert res.returncode == 0, res.stderr[-800:]
    res, out_xml = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                                 {"format": "xml"}, "out.xml")
    assert res.returncode == 0, res.stderr[-800:]
    root, children = _load_xml_children(out_xml)
    assert root.get("schema") == "rsa.composite_mesh"
    assert (root.get("version"), root.get("id")) == ("1", "1")
    assert root.find("Nodes") is None
    comp = _load(out_json)
    assert root.get("owner") == comp["owner"]
    assert len(children) == len(comp["children"]) == 2
    for x, j in zip(children, comp["children"]):
        assert x.get("schema") == "rsa.mesh"
        assert (int(x.get("id")), x.get("owner")) == (j["id"], j["owner"])
        assert [int(n.get("id")) for n in x.find("Nodes")] == [
            n["id"] for n in j["nodes"]]
        assert [len(f) for f in x.findall("Fragment")] == [
            len(f["elements"]) for f in j["fragments"]]


def test_step_cli_composite_false_writes_single_xml(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "xml", "composite": False},
                             "out.xml")
    assert res.returncode == 0, res.stderr[-800:]
    root, children = _load_xml_children(out)
    assert root.get("schema") == "rsa.mesh"
    assert children == [] and root.find("Nodes") is not None


def test_step_cli_stops_on_a_split_error(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "json"},
                             owners={"P0": "same", "P1": "same"})
    assert res.returncode != 0
    assert "same owner 'same'" in res.stderr
    assert not out.exists()


def test_step_cli_xml_extension_overrides_to_composite_xml(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "json"}, "out.xml")
    assert res.returncode == 0, res.stderr[-800:]
    root, children = _load_xml_children(out)
    assert root.get("schema") == "rsa.composite_mesh"
    assert len(children) == 2


def test_step_cli_composite_has_no_effect_on_msh(fixtures, tmp_path):
    res, out = _run_step_cli(fixtures["hertz"]["step"], tmp_path,
                             {"format": "msh", "composite": True}, "out.msh")
    assert res.returncode == 0, res.stderr[-800:]
    assert out.read_text(encoding="utf-8").startswith("$MeshFormat")
