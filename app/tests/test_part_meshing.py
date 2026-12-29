"""Each part of an assembly has its own mesh controls: element type, size, sag
tolerance, extrusion and local refinement (docs/plans/Part-Mesh-Controls)."""

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import replace
from xml.etree import ElementTree

import cadquery as cq
import gmsh
import numpy as np
import pytest
import yaml
from OCP.TopoDS import TopoDS_Compound
from OCP.BRep import BRep_Builder

from exporter.step_exporter import export as step_export
from mesh_step_model import (
    _needs_part_meshing, _parse_part_configs, _parse_part_sizes)
from mesher import create_mesh, part_meshing
from mesher.gmsh_mesher import (
    ExtrusionSpec, MeshConfig, MeshType, MeshValidationError, RefinementSpec)
from mesher.identity_owners import (
    IdentityOwner, IdentityOwnerError, build_compound, find_entity_tags,
    import_into_gmsh, list_model_leaves)
from mesher.part_sizes import PartSize

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TET4, HEX8, WEDGE6, TET10, HEX27, HEX20 = 4, 5, 6, 11, 12, 17   # Gmsh types
# The cap faces of the two plates of the bolted lap joint.
CAP_0, CAP_1 = (-40.5885196702, 0, 6), (40.5885196702, 0, 12)
POLE = (0, 0, -10)      # of the Hertz sphere, on the block


def _build_config(mesh_type, size=5.0, sag=None, refinements=()):
    return MeshConfig(MeshType(mesh_type), size, sag,
                      refinements=list(refinements))


def _build_extruded(cap, size=5.0, sag=None, layers=3, refinements=()):
    spec = (ExtrusionSpec(cap_face=cap, num_layers=layers)
            if isinstance(cap, str)
            else ExtrusionSpec(cap_face_at=cap, num_layers=layers))
    return MeshConfig(MeshType.HEX8, size, sag, extrusion=spec,
                      refinements=list(refinements))


def _build_refinement(anchor, fine_size, radius):
    """A vertex refinement, or an edge refinement for a list of samples."""
    key = "edge_samples" if isinstance(anchor, list) else "at"
    return RefinementSpec(fine_size=fine_size, radius=radius, **{key: anchor})


def _get_number_of_elements_by_type(volume):
    return {int(kind): len(tags) for kind, tags, _ in
            zip(*gmsh.model.mesh.getElements(3, volume))}


def _build_mesh(model, configs, mesh_type="tet4", size=5.0, read=None,
                **kwargs):
    """The element counts by type of each volume, and ``read()``'s result."""
    mesher, _ = create_mesh(model, mesh_type, size, part_configs=configs,
                            **kwargs)
    try:
        counts = [_get_number_of_elements_by_type(tag)
                  for _, tag in gmsh.model.getEntities(3)]
        return (counts, read()) if read else counts
    finally:
        mesher.finalize()


def _get_number_of_elements(by_type):
    return sum(by_type.values())


def _check_mesh():
    """Each node is on its entity, the ids are unique, and the volume is right."""
    nodes = gmsh.model.mesh.getNodes()[0]
    known = set(nodes.tolist())
    assert len(known) == len(nodes)
    elements = []
    for dim, tag in gmsh.model.getEntities():
        points = gmsh.model.mesh.getNodes(dim, tag)[1].reshape(-1, 3)
        box = np.array(gmsh.model.getBoundingBox(dim, tag))
        assert (points >= box[:3] - 1e-6).all(), (dim, tag)
        assert (points <= box[3:] + 1e-6).all(), (dim, tag)
        _, tags, connectivity = gmsh.model.mesh.getElements(dim, tag)
        elements += [t for group in tags for t in group.tolist()]
        assert all(known.issuperset(ids.tolist()) for ids in connectivity)
        if dim == 3:
            volume = sum(gmsh.model.mesh.getElementQualities(group, "volume").sum()
                         for group in tags)
            assert volume == pytest.approx(
                gmsh.model.occ.getMass(3, tag), rel=0.02)
    assert len(set(elements)) == len(elements)


def _get_shape(model, index):
    return cq.Shape.cast(list_model_leaves(model)[index].shape)


def _get_bolt_edge_samples(model):
    bolt = _get_shape(model, 2)
    edge = max(bolt.Edges(), key=lambda e: e.Length())
    return [edge.positionAt(i / 8).toTuple() for i in range(8)]


def _build_two_boxes():
    box = cq.Workplane().box(1, 1, 1)
    return cq.Workplane().box(1, 1, 1).add(box.translate((3, 0, 0)))


def _build_with_box(part):
    """The part at path (0,), and a unit box away from it at path (1,)."""
    return (cq.Assembly().add(part, name="part")
            .add(cq.Workplane().box(1, 1, 1), name="box",
                 loc=cq.Location((0, 50, 0))))


def _build_plate_with_hole():
    return cq.Workplane().box(40, 20, 4).faces(">Z").workplane().hole(6)


def _build_plate_and_pin():
    sub = cq.Assembly(name="sub").add(cq.Workplane().cylinder(20, 1.0),
                                      name="pin")
    return (cq.Assembly(name="root").add(cq.Workplane().box(60, 40, 6),
                                         name="plate")
            .add(sub, name="sub", loc=cq.Location((0, 0, 50))))


# T1: tags of a part

@pytest.mark.parametrize("name", ["bolted", "hertz"])
def test_the_entity_tags_of_the_parts_cover_the_model_once(fixtures, name):
    leaves = list_model_leaves(fixtures[name]["model"])
    compound = build_compound(leaves)
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        import_into_gmsh(compound)
        tags = [(dim, tag) for leaf in leaves for (dim, _), tag
                in find_entity_tags(leaf, compound).items()]
        assert sorted(tags) == sorted(gmsh.model.getEntities())

        gmsh.clear()
        import_into_gmsh(build_compound(leaves[::-1]))
        with pytest.raises(IdentityOwnerError):
            find_entity_tags(leaves[0], compound)
    finally:
        gmsh.finalize()


# T2, T3: element types

@pytest.mark.parametrize("types, expected", [
    (("tet10", "hex8", "tet4"), (TET10, HEX8, TET4)),
    (("hex20", "hex27", "tet10"), (HEX20, HEX27, TET10)),
])
def test_each_part_gets_its_own_element_type(fixtures, types, expected):
    configs = {(i,): _build_config(t, 5.0, 0.01 if i < 2 else None)
               for i, t in enumerate(types)}
    counts, _ = _build_mesh(fixtures["bolted"]["model"], configs,
                            read=_check_mesh)
    assert [set(c) for c in counts] == [{kind} for kind in expected]


def test_two_extruded_parts_and_a_normal_part(fixtures):
    counts, _ = _build_mesh(
        fixtures["bolted"]["model"],
        {(0,): _build_extruded(CAP_0), (1,): _build_extruded(CAP_1)},
        read=_check_mesh)
    assert HEX8 in counts[0] and set(counts[0]) <= {HEX8, WEDGE6}
    assert HEX8 in counts[1] and set(counts[1]) <= {HEX8, WEDGE6}
    assert set(counts[2]) == {TET4}


@pytest.mark.parametrize("mesh_type, kind", [
    ("tet10", TET10), ("hex8", HEX8), ("hex20", HEX20)])
def test_a_part_with_no_entry_gets_the_global_type(fixtures, mesh_type, kind):
    counts = _build_mesh(fixtures["bolted"]["model"],
                         {(0,): _build_extruded(CAP_0)}, mesh_type)
    assert HEX8 in counts[0]
    assert set(counts[1]) == set(counts[2]) == {kind}


# T4: cap face of the part

def test_two_parts_can_use_their_contact_as_the_cap_face(fixtures):
    config = _build_extruded((1, 0.5, 0.5), 0.25)
    counts, _ = _build_mesh(fixtures["twocubes"]["model"],
                            {(0,): config, (1,): config}, read=_check_mesh)
    assert [set(c) for c in counts] == [{HEX8}, {HEX8}]


def test_a_cap_face_id_is_the_id_in_the_part(fixtures):
    model = fixtures["bolted"]["model"]
    areas = [face.Area() for face in _get_shape(model, 1).Faces()]
    cap = f"F{int(np.argmax(areas))}"
    counts = _build_mesh(model, {(1,): _build_extruded(cap)})
    assert HEX8 in counts[1] and set(counts[0]) == {TET4}


# T5: own size and sag tolerance

@pytest.mark.parametrize("size, sag", [(3.0, None), (5.0, 0.01)])
def test_a_small_part_alone_gets_the_size_that_it_asks_for(fixtures, size, sag):
    model = fixtures["hertz"]["model"]
    alone = _build_mesh(model, {(0,): _build_config("tet4", size, sag),
                                (1,): _build_config("tet10")})[0]
    # The current path, where the size of the model does not limit the part.
    wide = (cq.Assembly().add(_get_shape(model, 0), name="sphere")
            .add(cq.Workplane().box(20, 20, 20), name="box",
                 loc=cq.Location((60, 0, 0))))
    in_model = _build_mesh(
        wide, None, part_sizes=[PartSize((0,), size, sag)])[0]
    assert _get_number_of_elements(alone) == pytest.approx(
        _get_number_of_elements(in_model), rel=0.03)


def test_the_size_of_one_part_does_not_change_the_other_parts(fixtures):
    model = fixtures["bolted"]["model"]
    first, second = (
        _build_mesh(model, {(0,): _build_extruded(CAP_0, 4.0),
                            (1,): _build_extruded(CAP_1, size)})
        for size in (8.0, 6.0))
    assert _get_number_of_elements(first[0]) > _get_number_of_elements(first[1])
    assert (_get_number_of_elements(second[1])
            > _get_number_of_elements(first[1]))
    assert (first[0], first[2]) == (second[0], second[2])


# T6: local refinement of a part

@pytest.mark.parametrize("mesh_type", ["tet4", "tet10", "hex8"])
def test_a_refinement_changes_its_part_only(fixtures, mesh_type):
    refinement = _build_refinement(POLE, 1.0, 4.0)
    coarse, fine = (
        _build_mesh(fixtures["hertz"]["model"],
                    {(0,): _build_config(mesh_type, 8.0, None, refinements),
                     (1,): _build_config("hex20", 8.0)})
        for refinements in ([], [refinement]))
    assert (_get_number_of_elements(fine[0])
            > 2 * _get_number_of_elements(coarse[0]))
    assert fine[1] == coarse[1]
    if mesh_type == "tet4":
        assert _get_number_of_elements(fine[0]) < 300, "fine near the anchor"


def test_two_parts_can_each_have_a_refinement(fixtures):
    def build_mesh(*refinements):
        return _build_mesh(fixtures["hertz"]["model"], {
            (0,): _build_config("tet4", 8.0, None, refinements[:1]),
            (1,): _build_config("tet10", 6.0, None, refinements[1:])})
    coarse = build_mesh()
    fine = build_mesh(_build_refinement(POLE, 1.0, 4.0),
                      _build_refinement(POLE, 0.5, 4.0))
    assert all(_get_number_of_elements(f) > _get_number_of_elements(c)
               for f, c in zip(fine, coarse))


def _get_mean_bolt_segment(samples):
    from mesher.resolver import GeometricResolver
    faces = gmsh.model.getBoundary([(3, 3)], oriented=False)
    bolt = {tag for _, tag in gmsh.model.getBoundary(
        faces, combined=False, oriented=False)}
    (edge,) = set(GeometricResolver().resolve_edge(samples)) & bolt
    segments = _get_number_of_elements(dict(enumerate(
        map(len, gmsh.model.mesh.getElements(1, edge)[1]))))
    return gmsh.model.occ.getMass(1, edge) / segments, segments


@pytest.mark.parametrize("fine_size, sag", [(0.15, 0.01), (0.5, None)])
def test_an_edge_gets_the_fine_size_also_with_a_sag_tolerance(
        fixtures, fine_size, sag):
    # 0.15 is below 5 % of the size, the lower limit with a sag tolerance.
    model = fixtures["bolted"]["model"]
    samples = _get_bolt_edge_samples(model)
    _, (segment, _) = _build_mesh(
        model,
        {(0,): _build_extruded(CAP_0),
         (2,): _build_config("tet4", 8.0, sag, [
             _build_refinement(samples, fine_size, 1.0)])},
        read=lambda: _get_mean_bolt_segment(samples))
    assert segment < 1.7 * fine_size


def test_a_refinement_does_not_make_far_fillets_fine():
    corner = (-30.0, -20.0, -5.0)
    model = _build_with_box(
        cq.Workplane().box(60, 40, 10).faces(">Z").edges().fillet(1.0))

    def get_number_of_far_nodes():
        points = gmsh.model.mesh.getNodes()[1].reshape(-1, 3)
        return (np.linalg.norm(points - corner, axis=1) > 10).sum()

    plain, refined = (
        _build_mesh(model,
                    {(0,): _build_config("tet4", 8.0, 0.01, refinements)},
                    "tet10", 8.0, read=get_number_of_far_nodes)
        for refinements in ([], [_build_refinement(corner, 0.1, 2.0)]))
    # About 6000 more: the size grows from the corner. One size of 0.1 in the
    # full radius gives more than 20000.
    assert 0 < (_get_number_of_elements(refined[0][0])
                - _get_number_of_elements(plain[0][0])) < 15000
    assert refined[1] == pytest.approx(plain[1], rel=0.1)


@pytest.mark.parametrize("solid, x", [(0, 0.5), (1, 3.5)])
def test_a_refinement_works_on_each_solid_of_a_part(solid, x):
    model = _build_with_box(_build_two_boxes())
    coarse, fine = (
        _build_mesh(model,
                    {(0,): _build_config("tet4", 1.0, None, refinements)},
                    "hex8", 1.0)
        for refinements in ([], [_build_refinement((x, 0.5, 0.5), 0.1, 0.5)]))
    assert (_get_number_of_elements(fine[solid])
            > 2 * _get_number_of_elements(coarse[solid]))
    assert fine[1 - solid] == coarse[1 - solid]


# T7: refinement of an extruded part

def _build_hole_samples(z):
    return [(3 * np.cos(a), 3 * np.sin(a), z)
            for a in np.linspace(0, 2 * np.pi, 9)]


def _get_number_of_elements_by_layer():
    _check_mesh()
    centers = np.concatenate([
        gmsh.model.mesh.getBarycenters(kind, 1, False, True)
        for kind in gmsh.model.mesh.getElementTypes(3, 1)])
    return np.unique(centers[2::3].round(3), return_counts=True)[1].tolist()


@pytest.mark.parametrize("sag", [None, 0.01])
def test_a_refinement_of_an_extruded_part_refines_all_layers(sag):
    model = _build_with_box(_build_plate_with_hole())

    def build_mesh(*refinements):
        counts, layers = _build_mesh(
            model, {(0,): _build_extruded((0, 0, 2), 4.0, sag, 2, refinements)},
            read=_get_number_of_elements_by_layer)
        assert len(layers) == 2 and layers[0] == layers[1]
        return _get_number_of_elements(counts[0])

    plain = build_mesh()
    for anchor in ((20, 10, 2), _build_hole_samples(2),
                   [(20, 10, -2), (20, 10, 0), (20, 10, 2)]):
        assert build_mesh(_build_refinement(anchor, 0.5, 5.0)) > plain, anchor


def test_the_seam_vertex_of_a_hole_is_on_the_cap():
    model = _build_with_box(_build_plate_with_hole())
    circle = next(e for e in _get_shape(model, 0).Edges()
                  if e.geomType() == "CIRCLE" and e.Center().z > 0)
    seam = circle.startPoint().toTuple()
    plain, fine = (
        _build_mesh(
            model, {(0,): _build_extruded((0, 0, 2), 4.0, None, 2, r)})[0]
        for r in ([], [_build_refinement(seam, 0.5, 5.0)]))
    assert _get_number_of_elements(fine) > _get_number_of_elements(plain)


@pytest.mark.parametrize("anchor", [(20, 10, -2), _build_hole_samples(-2)],
                         ids=["vertex", "edge"])
def test_an_anchor_away_from_the_cap_is_refused(anchor):
    config = _build_extruded((0, 0, 2), 4.0, None, 2,
                             [_build_refinement(anchor, 0.5, 5.0)])
    with pytest.raises(MeshValidationError, match="must touch the cap face"):
        _build_mesh(_build_with_box(_build_plate_with_hole()), {(0,): config})


@pytest.mark.parametrize("scope", ["local", "contact"])
def test_a_global_extrusion_can_have_a_refinement(scope):
    refinement = _build_refinement((20, 10, 2), 0.5, 5.0)
    plate = _build_plate_with_hole()
    config = _build_extruded((0, 0, 2), 4.0, None, 2, [refinement])
    in_assembly = _build_mesh(_build_with_box(plate), {(0,): config})[0]
    alone = _build_mesh(plate, None, "hex8", 4.0, extrusion=config.extrusion,
                        refinements=[replace(refinement, scope=scope)])[0]
    assert alone == in_assembly


def test_a_fine_size_of_zero_on_an_extrusion_is_refused():
    config = _build_extruded((0, 0, 2), 4.0, None, 2,
                             [_build_refinement(_build_hole_samples(2), 0, 5.0)])
    with pytest.raises(MeshValidationError, match="must be positive"):
        _build_mesh(_build_plate_with_hole(), None, "hex8", 4.0,
                    extrusion=config.extrusion, refinements=config.refinements)


# T8: outputs and owners

def test_the_outputs_and_the_owners(tmp_path):
    owners = [IdentityOwner(f"{path}:{pid}", path, pid)
              for path in ((0,), (1, 0)) for pid in ("F0", "E0", "V0")]
    mesher, stats = create_mesh(
        _build_plate_and_pin(), "tet4", 2.0,
        part_configs={(0,): _build_extruded((0, 0, 3), 10.0),
                      (1, 0): _build_config("tet10", 1.5)})
    names = ("composite.json", "single.json", "composite.xml", "single.xml")
    try:
        in_session = {kind: _get_number_of_elements(
                          _get_number_of_elements_by_type(kind))
                      for _, kind in gmsh.model.getEntities(3)}
        for name in names:
            kind = "composite_" if name.startswith("composite") else ""
            getattr(mesher, f"save_as_{kind}meshdata_{name.split('.')[1]}")(
                str(tmp_path / name), selections=owners)
        mesher.save(str(tmp_path / "mesh.msh"))
    finally:
        mesher.finalize()

    composite = json.loads((tmp_path / "composite.json").read_text(encoding="utf-8"))
    leaves = [composite["children"][0],
              composite["children"][1]["children"][0]]
    assert [[f["elementType"] for f in leaf["fragments"]]
            for leaf in leaves] == [["Hex8"], ["Tet10"]]
    for leaf, path in zip(leaves, ("(0,)", "(1, 0)")):
        assert ({c["owner"] for c in leaf["meshEntityContainers"]}
                == {f"{path}:{pid}" for pid in ("F0", "E0", "V0")})

    single = json.loads((tmp_path / "single.json").read_text(encoding="utf-8"))
    assert (len(single["nodes"]) == sum(len(leaf["nodes"]) for leaf in leaves)
            == stats["node_count"])
    for name in ("composite.xml", "single.xml"):
        root = ElementTree.parse(tmp_path / name).getroot()
        assert len(root.findall(".//Nodes/N")) == stats["node_count"], name
        assert (len(root.findall(".//Fragment/E"))
                == stats["element_count"]), name

    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.open(str(tmp_path / "mesh.msh"))
        assert in_session == {tag: _get_number_of_elements(
                                  _get_number_of_elements_by_type(tag))
                              for _, tag in gmsh.model.getEntities(3)}
    finally:
        gmsh.finalize()


def test_the_warning_of_a_part_is_in_the_statistics(monkeypatch):
    build_part_meshes = part_meshing.build_part_meshes

    def build_part_meshes_with_warning(*args):
        parts = build_part_meshes(*args)
        parts[1].warning = "check me"
        return parts

    monkeypatch.setattr(part_meshing, "build_part_meshes",
                        build_part_meshes_with_warning)
    mesher, stats = create_mesh(
        _build_plate_and_pin(), "tet4", 2.0,
        part_configs={(0,): _build_extruded((0, 0, 3), 10.0)})
    mesher.finalize()
    assert stats["warning"] == "part [1, 0]: check me"


# T9: loud errors

def _check_refused(model, configs, message, **kwargs):
    with pytest.raises(MeshValidationError, match=re.escape(message)):
        _build_mesh(model, configs, **kwargs)
    assert not gmsh.isInitialized()


def test_an_unknown_part_is_refused(fixtures):
    _check_refused(fixtures["bolted"]["model"], {(9,): _build_config("tet10")},
                   "no part at component path [9]")


@pytest.mark.parametrize("cap", [(500, 0, 0), "F99"])
def test_a_bad_cap_face_is_refused(fixtures, cap):
    _check_refused(fixtures["bolted"]["model"], {(0,): _build_extruded(cap)},
                   "part [0]: ")


def test_a_part_that_is_not_a_prism_is_refused(fixtures):
    model = fixtures["bolted"]["model"]
    cap = next(face.Center().toTuple() for face in _get_shape(model, 2).Faces()
               if face.geomType() == "PLANE")
    _check_refused(model, {(2,): _build_extruded(cap)}, "part [2]: ")


def test_an_extruded_part_must_be_one_solid():
    message = "part [0]: an extruded part must be exactly one solid"
    config = _build_extruded((0, 0, 0.5), 0.5)
    free_face = cq.Compound.makeCompound([
        cq.Face.makePlane(1, 1, (0, 0, 9)), cq.Workplane().box(1, 1, 1).val()])
    _check_refused(_build_with_box(_build_two_boxes()), {(0,): config}, message)
    _check_refused(_build_with_box(free_face), {(0,): config}, message)


def test_a_part_of_two_solids_works_next_to_an_extruded_part():
    counts = _build_mesh(_build_with_box(_build_two_boxes()),
                         {(1,): _build_extruded((0, 50, 0.5), 0.5)}, size=0.5)
    assert [set(c) for c in counts] == [{TET4}, {TET4}, {HEX8}]


def test_an_anchor_on_another_part_is_refused():
    refinement = _build_refinement((0.5, 50.5, 0.5), 0.1, 1.0)
    _check_refused(_build_with_box(_build_two_boxes()),
                   {(0,): _build_config("tet4", 1.0, None, [refinement])},
                   "part [0]: refinement anchor")


def test_the_hex_check_names_the_part():
    _check_refused(_build_with_box(cq.Workplane().cylinder(20, 1.0)),
                   {(0,): _build_config("hex8", 2.0)}, "part [0]: hex8 mesh has")


@pytest.mark.parametrize("with_box", [False, True])
def test_a_solid_with_no_elements_is_refused(with_box):
    part = cq.Workplane().cylinder(20, 1.0)
    if with_box:
        part = cq.Workplane().box(20, 20, 20).add(part.translate((30, 0, 0)))
    # Another type than the global one, so that each part is meshed alone.
    _check_refused(_build_with_box(part), {(0,): _build_config("tet4", 8.0)},
                   "part [0]: Gmsh made no elements in a solid",
                   mesh_type="tet10")


def test_a_part_with_no_geometry_is_refused():
    empty = TopoDS_Compound()
    BRep_Builder().MakeCompound(empty)
    _check_refused(_build_with_box(cq.Shape.cast(empty)),
                   {(1,): _build_config("tet10", 1.0)}, "part [0]: ")


def test_parts_that_share_a_face_are_refused():
    halves = (cq.Workplane().box(2, 1, 1).val()
              .split(cq.Face.makePlane(5, 5, (0, 0, 0), (1, 0, 0))).Solids())
    model = cq.Assembly().add(halves[0], name="a").add(halves[1], name="b")
    _check_refused(model, {(0,): _build_config("tet10", 0.5)},
                   "the parts [0] and [1] share one CAD entity")


@pytest.mark.parametrize("control", [
    {"extrusion": ExtrusionSpec(cap_face="F1")},
    {"refinements": [RefinementSpec(at=(0, 0, 0), fine_size=1, radius=2)]},
    {"part_sizes": [PartSize((0,), 2.0)]},
])
def test_part_configs_with_a_global_control_are_refused(control):
    _check_refused(_build_with_box(_build_two_boxes()),
                   {(0,): _build_config("tet10")},
                   "part configs cannot be combined", **control)


# T10: CLI parser

EXTRUSION = {"capFace": [0, 0, 1], "capFaceArea": 4, "numLayers": 2}
REFINEMENT = {"at": [0, 0, 1], "fineSize": 1, "radius": 2}


def _parse(entry, **mesh):
    parser = argparse.ArgumentParser()
    mesh_cfg = {"elementType": "tet4", "elementSize": 5.0, **mesh,
                "parts": [{"part": [1], **entry}]}
    sizes = _parse_part_sizes(mesh_cfg, parser)
    return _parse_part_configs(mesh_cfg, sizes, parser)[(1,)]


def test_the_cli_fills_absent_keys_from_the_mesh():
    assert _parse({}, relativeSagTolerance=0.02) == MeshConfig(
        MeshType.TET4, 5.0, 0.02)
    assert _parse({"elementType": "hex20", "elementSize": 2}) == MeshConfig(
        MeshType.HEX20, 2.0)


def test_the_cli_reads_an_extrusion():
    for entry in ({}, {"elementType": "hex8"}):
        assert _parse({"extrusion": EXTRUSION, **entry}) == MeshConfig(
            MeshType.HEX8, 5.0, extrusion=ExtrusionSpec(
                cap_face_at=(0.0, 0.0, 1.0), cap_face_area=4.0, num_layers=2))
    assert (_parse({"extrusion": {"capFace": "F4"}}).extrusion
            == ExtrusionSpec(cap_face="F4", num_layers=1))


def test_the_cli_reads_one_refinement_or_a_list():
    edge = {"samples": [[0, 0, 0], [1, 0, 0]], "fineSize": 1, "radius": 2}
    vertex_spec = RefinementSpec(at=(0.0, 0.0, 1.0), fine_size=1.0, radius=2.0,
                                 scope="contact")
    edge_spec = RefinementSpec(edge_samples=[(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)],
                               fine_size=1.0, radius=2.0, scope="contact")
    assert _parse({"localRefinement": REFINEMENT}).refinements == [vertex_spec]
    assert _parse({"localRefinement": [REFINEMENT, edge]}).refinements == [
        vertex_spec, edge_spec]


@pytest.mark.parametrize("entry, expected", [
    ({"elementSize": 1.0}, False),
    ({"elementType": "tet4"}, False),
    ({"elementType": "hex8"}, True),
    ({"extrusion": EXTRUSION}, True),
    ({"localRefinement": REFINEMENT}, True),
])
def test_only_a_new_control_needs_part_meshing(entry, expected):
    assert _needs_part_meshing(
        {(1,): _parse(entry)}, MeshType.TET4) is expected


@pytest.mark.parametrize("entry", [
    {"extrusion": EXTRUSION, "elementType": "tet10"},
    {"extrusion": {"numLayers": 1}},
    {"extrusion": {**EXTRUSION, "numLayers": 0}},
    {"extrusion": {**EXTRUSION, "numLayers": "x"}},
    {"extrusion": {**EXTRUSION, "numLayer": 3}},
    {"extrusion": {"capFace": ["a", "b", "c"]}},
    {"extrusion": "F4"},
    {"extrusion": {}},
    {"extrusion": None},
    {"localRefinement": None},
    {"localRefinement": "x"},
    {"localRefinement": {**REFINEMENT, "part": 0}},
    {"localRefinement": {**REFINEMENT, "part": [2]}},
    {"extrusion": {**EXTRUSION, "numLayers": float("inf")}},
    {"localRefinement": {"at": [0, 0, 1], "fineSize": 1}},
    {"localrefinement": REFINEMENT},
    {"contactRefinement": REFINEMENT},
    {"elementType": "hexx"},
    {"elementSize": "x"},
    {"elementSize": -1},
    {"relativeSagTolerance": "x"},
], ids=str)
def test_the_cli_refuses_a_bad_entry_and_names_the_part(entry, capsys):
    with pytest.raises(SystemExit):
        _parse(entry)
    assert "mesh.parts, part [1]: " in capsys.readouterr().err


# T11: CLI end to end

def _run_cli(step, tmp_path, mesh):
    config, output = tmp_path / "config.yaml", tmp_path / "out.json"
    config.write_text(yaml.safe_dump(
        {"mesh": mesh, "output": {"format": "json"}}), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "mesh_step_model.py", str(step), str(config),
         "-o", str(output)], cwd=APP_DIR, capture_output=True, text=True,
        encoding="utf-8")
    return result, output


def _build_bolted_mesh_cfg(samples, cap=CAP_0, **mesh):
    return {"elementType": "tet4", "elementSize": 5.0, **mesh, "parts": [
        {"part": [0], "extrusion": {"capFace": list(cap), "numLayers": 3}},
        {"part": [1], "elementType": "hex8", "relativeSagTolerance": 0.01},
        {"part": [2], "elementType": "tet10", "localRefinement": {
            "samples": [[float(c) for c in p] for p in samples],
            "fineSize": 1.0, "radius": 4.0}}]}


def test_the_cli_meshes_each_part_with_its_controls(fixtures, tmp_path):
    samples = _get_bolt_edge_samples(fixtures["bolted"]["model"])
    result, output = _run_cli(fixtures["bolted"]["step"], tmp_path,
                              _build_bolted_mesh_cfg(samples))
    assert result.returncode == 0, result.stderr
    children = json.loads(output.read_text(encoding="utf-8"))["children"]
    assert [[f["elementType"] for f in child["fragments"]]
            for child in children] == [["Hex8"], ["Hex8"], ["Tet10"]]


@pytest.mark.parametrize("change, message", [
    ({"cap": (500, 0, 0)}, "part [0]: no face near"),
    ({"extrusion": {"capFace": "F1"}}, "mesh.extrusion cannot be combined"),
    ({"contactRefinement": REFINEMENT},
     "mesh.contactRefinement cannot be combined"),
])
def test_the_cli_stops_with_a_message(fixtures, tmp_path, change, message):
    samples = _get_bolt_edge_samples(fixtures["bolted"]["model"])
    result, output = _run_cli(fixtures["bolted"]["step"], tmp_path,
                              _build_bolted_mesh_cfg(samples, **change))
    assert result.returncode != 0 and not output.exists()
    assert message in result.stderr and "Traceback" not in result.stderr


def test_the_cli_accepts_a_global_extrusion_with_a_refinement(tmp_path):
    step = tmp_path / "plate.step"
    step_export(_build_plate_with_hole(), str(step))
    counts = []
    for extra in ({}, {"localRefinement": {
            "at": [20, 10, 2], "fineSize": 0.5, "radius": 5}}):
        result, _ = _run_cli(step, tmp_path, {
            "elementType": "hex8", "elementSize": 4.0,
            "extrusion": {"capFace": [0, 0, 2], "numLayers": 2}, **extra})
        assert result.returncode == 0, result.stderr
        counts.append(int(re.search(r"elements=(\d+)", result.stdout)[1]))
    assert counts[1] > counts[0]


# T12: no change for the current configs

def test_the_current_controls_do_not_mesh_the_parts_alone(
        fixtures, monkeypatch):
    def raise_error(*_):
        raise AssertionError("the parts are meshed alone")

    monkeypatch.setattr(part_meshing, "build_part_meshes", raise_error)
    model = fixtures["bolted"]["model"]
    _build_mesh(model, None, part_sizes=[PartSize((0,), 4.0)])
    _build_mesh(model, None, "hex8", extrusion=ExtrusionSpec(cap_face_at=CAP_0))
