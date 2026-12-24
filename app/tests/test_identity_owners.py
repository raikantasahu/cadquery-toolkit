"""Identity owners: converter ids map to Gmsh entities through OCC's indexed map.

RSA Assembly-Meshing D11 and Phase 7 (T7).
"""

import argparse
import os

import cadquery as cq
import gmsh
import pytest

from converter import convert_assembly_to_modeldata, convert_part_to_modeldata
from importer import step_importer
from mesher.identity_owners import (
    IdentityOwner, IdentityOwnerError, build_owner_map, build_compound,
    import_into_gmsh, list_model_leaves, _maps)

NIST_AP203 = os.path.join(os.path.dirname(__file__), "models",
                          "AP203 with PMI", "nist_ctc_01_asme1_ap203.stp")


def _build_bracket():
    return cq.Workplane().box(10, 4, 2).faces(">Z").workplane().hole(2)


def _build_twice_assembly():
    # One bracket object in two places: the two instances share their TShapes.
    bracket = _build_bracket()
    asm = cq.Assembly(name="twice")
    asm.add(bracket, name="a")
    asm.add(bracket, name="b", loc=cq.Location((20, 0, 0), (0, 0, 1), 90))
    asm.add(cq.Workplane().cylinder(6, 1).translate((0, 0, 3)), name="pin")
    return asm


class _Session:
    """A Gmsh session with the model imported as the mesher imports it."""

    def __init__(self, model, gmsh_leaves=None):
        self.leaves = list_model_leaves(model)
        self.compound = build_compound(self.leaves)
        gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.add("t")
        import_into_gmsh(build_compound(gmsh_leaves) if gmsh_leaves
                         else self.compound)

    def map(self, owners):
        return build_owner_map(owners, self.leaves, self.compound)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        gmsh.finalize()


def _build_id_owners(part, path):
    ids = ([f"V{i}" for i in range(len(part.VertexList))]
           + [f"E{i}" for i in range(len(part.EdgeList))]
           + [f"F{i}" for i in range(len(part.FaceList))])
    return [IdentityOwner(f"{path}:{pid}", path, pid) for pid in ids]


def test_every_converter_id_of_a_part_maps_to_its_own_entity():
    model = _build_bracket()
    part = convert_part_to_modeldata(model, name="m")
    with _Session(model) as s:
        owners = _build_id_owners(part, ())
        result = s.map(owners)
        counts = [len(gmsh.model.getEntities(d)) for d in range(3)]
    assert len(result) == len(owners) == sum(counts)


def test_an_assembly_with_one_part_twice_maps_each_instance():
    model = _build_twice_assembly()
    md = convert_assembly_to_modeldata(model)
    owners = [IdentityOwner(f"Part {i}", (i,)) for i in range(3)]
    for i, comp in enumerate(md.ChildComponents):
        owners += _build_id_owners(comp.ChildModelData, (i,))
    with _Session(model) as s:
        result = s.map(owners)
        volumes = {result[(3, t)] for _, t in gmsh.model.getEntities(3)}
        faces_of_b = {t for (d, t), o in result.items()
                      if d == 2 and o.startswith("(1,)")}
        b_boundary = {abs(t) for _, t in gmsh.model.getBoundary(
            [(3, 2)], combined=False)}
    assert volumes == {"Part 0", "Part 1", "Part 2"}
    assert faces_of_b == b_boundary


def test_vertices_of_a_model_with_pmi_wires_map_to_their_own_points():
    # 433 vertices at 297 positions, many in a compound of PMI wires and free
    # vertices. The importer reads the file as an assembly (a solid and the
    # wires) or, after a read failure, as one shape.
    model = step_importer.read(NIST_AP203)
    if isinstance(model, cq.Assembly):
        parts = [(c.ChildModelData, (i,)) for i, c in
                 enumerate(convert_assembly_to_modeldata(model).ChildComponents)]
    else:
        parts = [(convert_part_to_modeldata(model, name="m"), ())]
    assert sum(len(p.VertexList) for p, _ in parts) == 433   # no merge
    owners = [IdentityOwner(f"{path}:V{i}", path, f"V{i}")
              for part, path in parts for i in range(len(part.VertexList))]
    with _Session(model) as s:
        result = s.map(owners)
    assert len({t for d, t in result if d == 0}) == 433


def _build_sheet():
    return cq.Workplane().rect(4, 4).extrude(1).faces(">Z").val()


def _build_box():
    return cq.Workplane().box(2, 2, 2).translate((10, 0, 0))


def _build_wire():
    return cq.Workplane().polyline([(0, 0, 5), (3, 0, 5), (3, 3, 5)]).val()


@pytest.mark.parametrize("parts", [
    ["sheet", "box"], ["box", "sheet", "box"], ["wire", "box"],
], ids=lambda p: "-".join(p))
def test_free_shapes_before_a_solid_keep_the_map(parts):
    # Gmsh numbers solids before free faces, edges and vertices.
    make = {"sheet": _build_sheet, "box": _build_box, "wire": _build_wire}
    asm = cq.Assembly(name="m")
    for i, name in enumerate(parts):
        shape = make[name]()
        shape = shape.translate((0, 20 * i, 0))
        asm.add(shape, name=f"{name}{i}")
    owners = []
    for i in range(len(parts)):
        leaf = list_model_leaves(asm)[i]
        m = _maps(leaf.shape)
        owners += [IdentityOwner(f"{i}:{l}{k}", (i,), f"{l}{k}")
                   for d, l in enumerate("VEF") for k in range(m[d].Extent())]
    with _Session(asm) as s:
        result = s.map(owners)
    assert len(result) == len(owners)


def test_a_part_of_two_touching_boxes_keeps_all_its_edges():
    # Two boxes that touch and are not fused: coincident edges stay two edges,
    # and each face lists its own.
    a = cq.Workplane().box(2, 2, 2).val()
    b = cq.Workplane().box(2, 2, 2).translate((2, 0, 0)).val()
    part = convert_part_to_modeldata(cq.Compound.makeCompound([a, b]), name="m")
    used = {e for f in part.FaceList for e in f.EdgeList}
    assert len(part.EdgeList) == 24
    assert used == set(range(24))


def test_a_workplane_with_two_shapes_numbers_both():
    wp = cq.Workplane().newObject([_build_box().val(), _build_box().translate((0, 9, 0)).val()])
    part = convert_part_to_modeldata(wp, name="m")
    assert len(part.FaceList) == 12


def test_a_gmsh_numbering_that_differs_stops_the_run():
    model = _build_twice_assembly()
    leaves = list_model_leaves(model)
    with _Session(model, gmsh_leaves=list(reversed(leaves))) as s:
        with pytest.raises(IdentityOwnerError, match="not the same entity"):
            s.map([IdentityOwner("Face 1", (0,), "F0")])


def test_two_owners_on_one_entity_stop_the_run():
    with _Session(_build_twice_assembly()) as s:
        with pytest.raises(IdentityOwnerError, match="two owners"):
            s.map([IdentityOwner("Face 1", (0,), "F0"),
                   IdentityOwner("Face 2", (0,), "F0")])


@pytest.mark.parametrize("owner, message", [
    (IdentityOwner("Part 9", (9,)), "no part at component path"),
    (IdentityOwner("Face 9", (0,), "F99"), "entities of that kind"),
    (IdentityOwner("Face 9", (0,), "X1"), "V, E, F or S"),
])
def test_an_unknown_part_or_id_stops_the_run(owner, message):
    with _Session(_build_twice_assembly()) as s:
        with pytest.raises(IdentityOwnerError, match=message):
            s.map([owner])


def test_the_mesher_writes_identity_owners(tmp_path):
    from mesher.gmsh_mesher import create_mesh
    model = _build_twice_assembly()
    mesher, _ = create_mesh(model, "tet4", 2.0)
    try:
        out = tmp_path / "m.json"
        mesher.save_as_composite_meshdata_json(
            str(out), owner="Assembly 1",
            selections=[IdentityOwner(f"Part {i}", (i,)) for i in range(3)]
            + [IdentityOwner("Face 7", (1,), "F0")])
    finally:
        mesher.finalize()
    text = out.read_text(encoding="utf-8")
    assert all(f'"Part {i}"' in text for i in range(3))
    assert '"Face 7"' in text


@pytest.mark.parametrize("make", [_build_bracket, _build_twice_assembly, lambda: step_importer.read(NIST_AP203)],
                         ids=["bracket", "twice", "nist-ap203"])
def test_each_converter_id_is_the_mesher_entity_with_that_index(make):
    # The premise of identity owners: converter V{i}/E{i}/F{i} is entry i + 1
    # of the indexed map of the part's shape, which the mesher maps through.
    from OCP.BRep import BRep_Tool
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    from OCP.TopExp import TopExp
    from OCP.TopoDS import TopoDS
    model = make()
    if isinstance(model, cq.Assembly):
        md = convert_assembly_to_modeldata(model)
        parts = [c.ChildModelData for c in md.ChildComponents]
    else:
        parts = [convert_part_to_modeldata(model, name="m")]
    leaves = list_model_leaves(model)
    assert len(leaves) == len(parts)
    for part, leaf in zip(parts, leaves):
        if isinstance(model, cq.Assembly):   # the converter's local frame
            child = model.children[leaves.index(leaf)]
            shape = (child.obj.val() if isinstance(child.obj, cq.Workplane)
                     else child.obj).wrapped
        else:
            shape = leaf.shape
        m = _maps(shape)
        assert [len(part.VertexList), len(part.EdgeList), len(part.FaceList)] \
            == [m[0].Extent(), m[1].Extent(), m[2].Extent()]
        for i, v in enumerate(part.VertexList):
            p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(m[0].FindKey(i + 1)))
            assert v.Location == pytest.approx([p.X(), p.Y(), p.Z()], abs=1e-9)
        for i, e in enumerate(part.EdgeList):
            edge = TopoDS.Edge_s(m[1].FindKey(i + 1))
            ends = {m[0].FindIndex(TopExp.FirstVertex_s(edge)) - 1,
                    m[0].FindIndex(TopExp.LastVertex_s(edge)) - 1}
            assert {e.Start, e.End} == ends
        for i, f in enumerate(part.FaceList):
            props = GProp_GProps()
            BRepGProp.SurfaceProperties_s(m[2].FindKey(i + 1), props)
            assert f.Area == pytest.approx(props.Mass(), rel=1e-9)


def test_an_instance_with_its_own_shape_and_children_still_meshes():
    from mesher.gmsh_mesher import create_mesh
    asm = cq.Assembly(_build_bracket(), name="root").add(_build_box(), name="box")
    mesher, stats = create_mesh(asm, "tet4", 2.0)
    try:
        # The root's own shape is leaf (); the child's owners still map.
        result = mesher._build_owner_map([IdentityOwner("Part 1", (0,)),
                                    IdentityOwner("Face 1", (0,), "F0")])
    finally:
        mesher.finalize()
    assert stats["volume_count"] == 2
    assert [k for k, o in result.items() if o == "Part 1"] == [(3, 2)]


def _parse(owners):
    from mesh_step_model import _parse_owners
    parser = argparse.ArgumentParser()
    parser.error = lambda m: (_ for _ in ()).throw(SystemExit(m))
    return _parse_owners(owners, parser)


def test_the_cli_reads_identity_owners():
    _, sel = _parse([{"owner": "Part 1", "part": [0]},
                     {"owner": "Face 2", "part": [], "id": "F3"}])
    assert sel == [IdentityOwner("Part 1", (0,)),
                   IdentityOwner("Face 2", (), "F3")]


@pytest.mark.parametrize("owners", [
    [{"owner": "Part 1", "part": [0]}, {"owner": "F", "kind": "face",
                                        "at": [0, 0, 0]}],
    [{"owner": "Part 1", "part": "0"}],
    [{"owner": "Face 2", "part": [], "id": 3}],
])
def test_the_cli_refuses_a_bad_identity_list(owners):
    with pytest.raises(SystemExit):
        _parse(owners)
