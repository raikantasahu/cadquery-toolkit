"""Nested composite mesh with local ids.

Covers docs/plans/Nested-Composite-Mesh/Test.md. T1 and T2 need no Gmsh; the
other tests mesh in the ``cadquery`` env.
"""
import xml.etree.ElementTree as ET

import cadquery as cq
import pytest

from app_core import AppCore
from exporter.step_exporter import export as step_export
from mesher.export.meshdata import (
    BoundaryEdge, BoundaryFace, EntityContainer, MeshData, MeshElement,
    MeshFragment, MeshNode, localize_ids,
)
from mesher.instance_tree import (
    InstanceNode, build_instance_tree, leaves, match_volumes,
)
from test_composite_mesh_export import (
    _LEAF_KEYS, _ROOT_KEYS, _assert_closure, _assert_local_ids,
    _assert_partition, _list_leaves, _load, _run_step_cli,
)


# ── Fixtures ────────────────────────────────────────────────────────────────

def _build_nested_assembly():
    """N-nested: top -> plates/{plate_a, plate_b} (one box used twice) + pin."""
    plate = cq.Workplane().box(40, 20, 2)
    sub = cq.Assembly(name="plates", loc=cq.Location((0, 0, 10)))
    sub.add(plate, name="plate_a", loc=cq.Location((0, 0, 1)))
    sub.add(plate, name="plate_b", loc=cq.Location((60, 0, 1)))
    top = cq.Assembly(name="top")
    top.add(sub, name="plates")
    top.add(cq.Workplane().cylinder(10, 3), name="pin",
            loc=cq.Location((30, 30, 5)))
    return top


def _build_concentric_assembly():
    """N-concentric: a sleeve and a rod with the same centre of mass."""
    sleeve = cq.Workplane().cylinder(30, 5).cut(cq.Workplane().cylinder(30, 3))
    joint = cq.Assembly(name="joint")
    joint.add(sleeve, name="sleeve")
    joint.add(cq.Workplane().cylinder(30, 2), name="rod")
    top = cq.Assembly(name="top")
    top.add(cq.Workplane().box(20, 20, 4), name="base",
            loc=cq.Location((0, 0, -30)))
    top.add(joint, name="joint")
    return top


def _get_tree_shape(tree):
    """``(name, [child shapes])`` of an instance tree, for comparison."""
    return (tree.name, [_get_tree_shape(ch) for ch in tree.children])


# ── T1 — instance tree (no Gmsh) ────────────────────────────────────────────

def test_tree_has_the_assembly_structure():
    tree = build_instance_tree(_build_nested_assembly())
    assert _get_tree_shape(tree) == ("top", [
        ("plates", [("plate_a", []), ("plate_b", [])]), ("pin", [])])
    assert [leaf.path for leaf in leaves(tree)] == [
        "top/plates/plate_a", "top/plates/plate_b", "top/pin"]


def test_tree_leaf_centres_are_in_the_world_frame():
    a, b, pin = leaves(build_instance_tree(_build_nested_assembly()))
    assert a.center == pytest.approx((0, 0, 11))
    assert b.center == pytest.approx((60, 0, 11))
    assert pin.center == pytest.approx((30, 30, 5))
    assert a.volume == pytest.approx(40 * 20 * 2)


def test_tree_rejects_a_multibody_leaf():
    two = cq.Workplane().box(1, 1, 1).union(
        cq.Workplane().box(1, 1, 1).translate((5, 0, 0)))
    asm = cq.Assembly(name="top")
    asm.add(two, name="twins")
    asm.add(cq.Workplane().box(1, 1, 1), name="single",
            loc=cq.Location((0, 5, 0)))
    with pytest.raises(ValueError, match=r"'top/twins' has 2 solids"):
        build_instance_tree(asm)


def test_tree_rejects_an_instance_with_a_shape_and_children():
    asm = cq.Assembly(cq.Workplane().box(1, 1, 1), name="top")
    asm.add(cq.Workplane().box(1, 1, 1), name="child",
            loc=cq.Location((5, 0, 0)))
    with pytest.raises(ValueError, match=r"'top' has its own shape and child"):
        build_instance_tree(asm)


def test_tree_rejects_an_empty_instance():
    asm = cq.Assembly(name="top")
    asm.add(cq.Workplane().box(1, 1, 1), name="part")
    asm.add(cq.Assembly(name="empty"), name="empty")
    with pytest.raises(ValueError, match=r"'top/empty' has no shape"):
        build_instance_tree(asm)


def test_tree_of_a_lone_shape_has_one_leaf():
    tree = build_instance_tree(cq.Assembly(cq.Workplane().box(1, 1, 1),
                                           name="solo"))
    assert _get_tree_shape(tree) == ("solo", [("solo", [])])


# ── T2 — local ids (pure) ───────────────────────────────────────────────────

def _build_global_leaf():
    return MeshData(
        mesh_id=0, owner="b",
        nodes=[MeshNode(i, float(i), 0.0, 0.0) for i in (7, 5, 8, 6)],
        fragments=[
            MeshFragment("Tet4", "b", [MeshElement(4, [5, 6, 7, 8])]),
            MeshFragment("Hex8", "b", [MeshElement(9, [8, 7, 6, 5, 5, 6, 7, 8])]),
        ],
        boundary_edges=[BoundaryEdge(12, [5, 6]), BoundaryEdge(3, [7, 8])],
        boundary_faces=[BoundaryFace(20, [5, 6, 7])],
        containers=[EntityContainer("Face 1", 1, [7, 6, 5], [3, 12], [20])],
    )


def test_localize_ids_numbers_from_one_in_list_order():
    leaf = localize_ids(_build_global_leaf())
    # node map: 7->1, 5->2, 8->3, 6->4
    assert [(n.id, n.x) for n in leaf.nodes] == [
        (1, 7.0), (2, 5.0), (3, 8.0), (4, 6.0)]
    assert [(e.id, e.nodes) for f in leaf.fragments for e in f.elements] == [
        (1, [2, 4, 1, 3]), (2, [3, 1, 4, 2, 2, 4, 1, 3])]
    assert [(e.id, e.nodes) for e in leaf.boundary_edges] == [
        (1, [2, 4]), (2, [1, 3])]
    assert [(f.id, f.nodes) for f in leaf.boundary_faces] == [(1, [2, 4, 1])]
    (c,) = leaf.containers
    assert (c.owner, c.container_key) == ("Face 1", 1)
    assert (c.node_ids, c.edge_ids, c.face_ids) == ([1, 2, 4], [2, 1], [1])


def test_localize_ids_rejects_a_reference_outside_the_leaf():
    leaf = _build_global_leaf()
    leaf.boundary_faces.append(BoundaryFace(21, [5, 6, 99]))
    with pytest.raises(ValueError, match=r"boundary face 21 in part 'b' "
                                         r"refers to node 99"):
        localize_ids(leaf)


# ── T3 — volume map ─────────────────────────────────────────────────────────

def _build_meshed_core(model, name, size):
    core = AppCore()
    core.set_model(model, name)
    core.mesh({"mesh_type": "tet4", "element_size": size})
    return core


@pytest.mark.parametrize("model, size", [(_build_nested_assembly, 5.0), (_build_concentric_assembly, 2.0)])
def test_match_volumes_maps_each_leaf(model, size):
    asm = model()
    core = _build_meshed_core(asm, "m", size)
    try:
        tree = build_instance_tree(asm)
        match_volumes(tree)
    finally:
        core.finalize()
    assert [leaf.volume_index for leaf in leaves(tree)] == [0, 1, 2]


def test_match_volumes_rejects_a_swapped_pair():
    asm = _build_nested_assembly()
    core = _build_meshed_core(asm, "m", 5.0)
    try:
        tree = build_instance_tree(asm)
        tree.children.reverse()           # pin first: the order is wrong
        with pytest.raises(ValueError,
                           match=r"volume \d+ does not match instance 'top/pin'"):
            match_volumes(tree)
    finally:
        core.finalize()


def test_match_volumes_rejects_a_count_mismatch():
    asm = _build_nested_assembly()
    core = _build_meshed_core(asm, "m", 5.0)
    try:
        tree = build_instance_tree(asm)
        tree.children.append(InstanceNode(name="extra", path="top/extra",
                                          center=(0, 0, 0), volume=1.0))
        with pytest.raises(ValueError, match="4 leaf instances but the mesh "
                                             "has 3 volumes"):
            match_volumes(tree)
    finally:
        core.finalize()


# ── T4 — nested composite end to end (STEP CLI, JSON and XML) ───────────────

def _convert_xml_to_tree(el):
    """``(schema, owner, id, [children])`` of an XML composite element."""
    return (el.get("schema"), el.get("owner"), int(el.get("id")),
            [_convert_xml_to_tree(ch) for ch in el.findall("Mesh")])


def _convert_json_to_tree(d):
    return (d["schema"], d["owner"], d["id"],
            [_convert_json_to_tree(ch) for ch in d.get("children", [])])


def test_step_cli_writes_the_nested_tree(tmp_path):
    step = tmp_path / "nested.step"
    step_export(_build_nested_assembly(), str(step))
    res, out = _run_step_cli(step, tmp_path, {"format": "json"})
    assert res.returncode == 0, res.stderr[-800:]
    res, single_out = _run_step_cli(step, tmp_path,
                                    {"format": "json", "composite": False},
                                    "single.json")
    assert res.returncode == 0, res.stderr[-800:]
    res, xml_out = _run_step_cli(step, tmp_path, {"format": "xml"}, "out.xml")
    assert res.returncode == 0, res.stderr[-800:]

    comp = _load(out)
    assert list(comp) == _ROOT_KEYS
    assert _convert_json_to_tree(comp) == (
        "rsa.composite_mesh", "nested", 1, [
            ("rsa.composite_mesh", "plates", 2, [
                ("rsa.mesh", "part_1", 3, []),
                ("rsa.mesh", "part_2", 4, [])]),
            ("rsa.mesh", "part_3", 5, [])])
    assert list(comp["children"][0]) == _ROOT_KEYS     # no own items (R8)
    for leaf in _list_leaves(comp):
        assert list(leaf) == _LEAF_KEYS
        _assert_closure(leaf)
        _assert_local_ids(leaf)
    _assert_partition(_load(single_out), comp)

    root = ET.parse(xml_out).getroot()
    assert _convert_xml_to_tree(root) == _convert_json_to_tree(comp)
    assert root.find("Mesh").find("Nodes") is None      # no own items (R8)


# ── T5 — a Workplane gives a flat composite ─────────────────────────────────

def test_workplane_gives_a_flat_composite(tmp_path):
    two = cq.Workplane().box(1, 1, 1).union(
        cq.Workplane().box(1, 1, 1).translate((5, 0, 0)))
    core = _build_meshed_core(two, "twins", 0.5)
    try:
        out = tmp_path / "comp.json"
        core.save_mesh(str(out), "meshdata_json_composite")
    finally:
        core.finalize()
    comp = _load(out)
    assert [c["schema"] for c in comp["children"]] == ["rsa.mesh"] * 2
    for leaf in comp["children"]:
        _assert_local_ids(leaf)
