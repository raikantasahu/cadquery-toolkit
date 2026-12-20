"""Assembly-Meshing Phase 0 steps 1b and 1c: part owners with a volume, and
face/edge/vertex owners scoped to their part (``part_owner``).

The two parts are separate volumes with no fragment, as in a composite
(non-conformal) mesh, so the shared face and edges exist once on each part.
"""
import math

import cadquery as cq
import gmsh
import pytest

from helpers import edge_samples, gmsh_session, part_to_modeldata
from mesher.resolver import EntityResolutionError, GeometricResolver


@pytest.fixture
def session():
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add("parts")
    try:
        yield
    finally:
        gmsh.finalize()


def _two_touching_boxes():
    """Box A at x 0..1 and box B at x 1..3: they touch on the face x = 1."""
    occ = gmsh.model.occ
    a = occ.addBox(0, 0, 0, 1, 1, 1)
    b = occ.addBox(1, 0, 0, 2, 1, 1)
    occ.synchronize()
    return a, b


def _parts(a_vol=1.0, b_vol=2.0):
    return [({"kind": "part", "centroid": (0.5, 0.5, 0.5), "volume_measure": a_vol}, "Part A"),
            ({"kind": "part", "centroid": (2.0, 0.5, 0.5), "volume_measure": b_vol}, "Part B")]


def _face_on(vol, x):
    return next(abs(t) for _d, t in gmsh.model.getBoundary([(3, vol)], oriented=False)
                if abs(gmsh.model.occ.getCenterOfMass(2, abs(t))[0] - x) < 1e-9)


def test_part_owner_puts_each_contact_face_on_its_own_part(session):
    a, b = _two_touching_boxes()
    contact = {"kind": "face", "centroid": (1.0, 0.5, 0.5), "area": 1.0}
    sel = _parts() + [
        (dict(contact, part_owner="Part A"), "Face A"),
        (dict(contact, part_owner="Part B"), "Face B"),
    ]

    owners = GeometricResolver().build_owner_map(sel)

    assert owners[(3, a)] == "Part A" and owners[(3, b)] == "Part B"
    assert owners[(2, _face_on(a, 1.0))] == "Face A"
    assert owners[(2, _face_on(b, 1.0))] == "Face B"


def test_part_owner_scopes_edges_and_vertices(session):
    a, b = _two_touching_boxes()
    edge_a = next(abs(t) for _d, t in gmsh.model.getBoundary(
        [(2, _face_on(a, 1.0))], oriented=False))
    samples = edge_samples(edge_a)
    vertex = {"kind": "vertex", "at": (1.0, 0.0, 0.0)}
    sel = _parts() + [
        ({"kind": "edge", "samples": samples, "part_owner": "Part B"}, "Edge B"),
        ({"kind": "edge", "samples": samples, "part_owner": "Part A"}, "Edge A"),
        (dict(vertex, part_owner="Part A"), "Vertex A"),
        (dict(vertex, part_owner="Part B"), "Vertex B"),
    ]

    owners = GeometricResolver().build_owner_map(sel)

    edges = {o: t for (d, t), o in owners.items() if d == 1}
    vertices = {o: t for (d, t), o in owners.items() if d == 0}
    assert edges["Edge A"] == edge_a and edges["Edge B"] != edge_a
    assert vertices["Vertex A"] != vertices["Vertex B"]


def test_contact_face_without_part_owner_is_loud(session):
    _two_touching_boxes()
    contact = {"kind": "face", "centroid": (1.0, 0.5, 0.5)}
    with pytest.raises(EntityResolutionError, match="two owners"):
        GeometricResolver().build_owner_map(
            [(contact, "Face A"), (contact, "Face B")])


def test_unknown_part_owner_is_loud(session):
    _two_touching_boxes()
    sel = _parts() + [({"kind": "face", "centroid": (0.0, 0.5, 0.5),
                        "part_owner": "Part C"}, "Face X")]
    with pytest.raises(EntityResolutionError, match="no part entry"):
        GeometricResolver().build_owner_map(sel)


def test_volume_tells_apart_parts_with_one_centre(session):
    """A sleeve on a rod: both have their centre of mass at the origin."""
    occ = gmsh.model.occ
    rod = occ.addCylinder(0, 0, -5, 0, 0, 10, 1)
    outer = occ.addCylinder(0, 0, -2, 0, 0, 4, 3)
    inner = occ.addCylinder(0, 0, -2, 0, 0, 4, 1)
    sleeve = occ.cut([(3, outer)], [(3, inner)])[0][0][1]
    occ.synchronize()
    v_rod = occ.getMass(3, rod)
    v_sleeve = occ.getMass(3, sleeve)
    r = GeometricResolver()

    owners = r.build_owner_map([
        ({"kind": "part", "centroid": (0, 0, 0), "volume_measure": v_rod}, "Part Rod"),
        ({"kind": "part", "centroid": (0, 0, 0), "volume_measure": v_sleeve}, "Part Sleeve"),
    ])
    assert owners == {(3, rod): "Part Rod", (3, sleeve): "Part Sleeve"}

    with pytest.raises(EntityResolutionError, match="matches 2 volumes"):
        r.build_owner_map([({"kind": "part", "centroid": (0, 0, 0)}, "Part Rod")])


def test_part_boundary_is_looked_up_once_for_each_part(session, monkeypatch):
    """Every entry of an assembly part has a part_owner; the cut index of the
    part is built once, not once per entry (second review, finding 2)."""
    a, b = _two_touching_boxes()
    r = GeometricResolver()
    calls = []
    real = gmsh.model.getBoundary
    monkeypatch.setattr(gmsh.model, "getBoundary",
                        lambda *args, **kw: calls.append(1) or real(*args, **kw))
    sel = _parts()
    for vol, owner in ((a, "Part A"), (b, "Part B")):
        for _d, f in real([(3, vol)], oriented=False):
            com = gmsh.model.occ.getCenterOfMass(2, abs(f))
            sel.append(({"kind": "face", "centroid": com, "part_owner": owner},
                        f"Face {owner} {abs(f)}"))

    owners = r.build_owner_map(sel)

    assert sum(1 for (d, _t) in owners if d == 2) == 12
    assert len(calls) == 3 * 2, "three getBoundary calls for each of the two parts"


def _pipe(r_out, r_in, h=100.0):
    return cq.Workplane("XY").circle(r_out).circle(r_in).extrude(h).val()


def _spread(face, count):
    """The surface points that the C# owner builder sends for a CAD face
    (GmshGeometricOwnerBuilder.FacePoints): up to ``count`` tessellation
    vertices, spread over the face's vertex list."""
    v = list(face.VertexLocations)
    n = len(v) // 3
    idx = range(n) if count >= n else sorted(
        {i * (n - 1) // (count - 1) for i in range(count)})
    return [tuple(v[3 * i:3 * i + 3]) for i in idx]


def _part_points(md, faces=8):
    """One point from each of up to ``faces`` faces of a Part, as
    GmshGeometricOwnerBuilder.PartSurfacePoints sends them."""
    fs = [f for f in md.FaceList if len(f.VertexLocations) >= 3]
    count = min(faces, len(fs))
    picks = [fs[0]] if count == 1 else [
        fs[i * (len(fs) - 1) // (count - 1)] for i in range(count)]
    return [_spread(f, 3)[-1] for f in picks]


def _radius(dim, tag):
    """The largest distance from the z axis of an entity (its bounding box)."""
    x0, y0, _, x1, y1, _ = gmsh.model.getBoundingBox(dim, tag)
    return max(abs(x0), abs(x1), abs(y0), abs(y1))


def test_samples_tell_apart_the_walls_of_a_thin_tube(tmp_path):
    """The inner and outer wall have one centroid and areas within 10 %:
    centroid and area alone match both (third review, finding 1). The
    samples are the converter's tessellation vertices, as the C# side sends
    them; they lie on the boundary circles, so on the end planes too."""
    tube = _pipe(50.0, 48.0)
    step = str(tmp_path / "tube.step")
    cq.exporters.export(tube, step)
    md = part_to_modeldata(cq.Workplane().add(tube), name="tube")
    anchors = []
    for f in md.FaceList:
        pts = _spread(f, 5)
        r = max(math.hypot(p[0], p[1]) for p in pts)
        zs = {round(p[2], 6) for p in pts}
        if len(zs) > 1:  # a wall spans the height; an end face does not
            anchors.append(({"kind": "face", "centroid": (0.0, 0.0, 50.0),
                             "area": f.Area, "facet_samples": pts}, r))
    assert sorted(round(r) for _, r in anchors) == [48, 50]

    with gmsh_session(step):
        r = GeometricResolver()
        for anchor, radius in anchors:
            ((_, tag),) = r.build_owner_map([(anchor, f"wall {radius}")])
            assert _radius(2, tag) == pytest.approx(radius, abs=1e-6)
        with pytest.raises(EntityResolutionError, match="extent disagrees"):
            r.resolve_face((0.0, 0.0, 50.0), area=anchors[0][0]["area"])


def test_surface_samples_tell_apart_coaxial_pipes(tmp_path):
    """Two nested pipes: one centre of mass, volumes within 10 %. The part
    samples are face corners from the converter, as the C# side sends them,
    so the trimmed-face check decides."""
    pipes = {"Part Outer": _pipe(52.0, 50.0), "Part Inner": _pipe(49.0, 47.0)}
    step = str(tmp_path / "pipes.step")
    cq.exporters.export(cq.Compound.makeCompound(list(pipes.values())), step)
    anchors = []
    for owner, solid in pipes.items():
        md = part_to_modeldata(cq.Workplane().add(solid), name=owner)
        anchors.append(({"kind": "part", "centroid": (0.0, 0.0, 50.0),
                         "volume_measure": solid.Volume(),
                         "surface_samples": _part_points(md)}, owner))
    vols = [a["volume_measure"] for a, _ in anchors]
    assert 0.9 < min(vols) / max(vols)

    with gmsh_session(step):
        owners = GeometricResolver().build_owner_map(anchors)

    by_owner = {o: t for (_, t), o in owners.items()}
    with gmsh_session(step):
        assert _radius(3, by_owner["Part Outer"]) == pytest.approx(52.0)
        assert _radius(3, by_owner["Part Inner"]) == pytest.approx(49.0)


def test_volume_tells_apart_a_rod_that_fills_a_sleeve(tmp_path):
    """A rod in a sleeve of near-equal volume: every rod sample is on the
    shared circles, so on the sleeve's faces too. The nearest volume decides
    (fifth review, finding 2)."""
    rod = cq.Workplane("XY").circle(10.0).extrude(20.0).val()
    sleeve = _pipe(14.14, 10.0, h=20.0)
    step = str(tmp_path / "sleeve.step")
    cq.exporters.export(cq.Compound.makeCompound([rod, sleeve]), step)
    anchors = []
    for owner, solid in (("Part Rod", rod), ("Part Sleeve", sleeve)):
        md = part_to_modeldata(cq.Workplane().add(solid), name=owner)
        anchors.append(({"kind": "part", "centroid": (0.0, 0.0, 10.0),
                         "volume_measure": solid.Volume(),
                         "surface_samples": _part_points(md)}, owner))
    assert 0.99 < rod.Volume() / sleeve.Volume() < 1.01

    with gmsh_session(step):
        owners = GeometricResolver().build_owner_map(anchors)
        by_owner = {o: t for (_, t), o in owners.items()}
        assert _radius(3, by_owner["Part Rod"]) == pytest.approx(10.0)
        assert _radius(3, by_owner["Part Sleeve"]) == pytest.approx(14.14)


def test_one_point_test_keeps_a_real_short_edge():
    """Only rounding counts as one point: a 0.01 mm edge in a 20 m model is
    a real edge (third review, finding 4)."""
    assert GeometricResolver._is_one_point([(1e4, 0, 0), (1e4, 3e-13, 0)])
    assert not GeometricResolver._is_one_point([(1e4, 0, 0), (1e4 + 0.01, 0, 0)])


def test_parser_reads_face_and_part_samples():
    """The YAML that the C# owner builder writes: ``samples`` on a face and
    on a part become the resolver's facet and surface samples."""
    from mesh_step_model import _parse_owners

    class Parser:
        def error(self, message):
            raise ValueError(message)

    _, selections = _parse_owners([
        {"owner": "Part 1", "kind": "part", "at": [0, 0, 0], "volume": 2,
         "samples": [[1, 0, 0]]},
        {"owner": "Face 2", "kind": "face", "at": [0, 0, 0], "area": 1,
         "samples": [[1, 2, 3], [4, 5, 6]], "part_owner": "Part 1"},
    ], Parser())

    (part, _, _), (face, _, _) = selections
    assert part["surface_samples"] == [(1.0, 0.0, 0.0)]
    assert face["facet_samples"] == [(1.0, 2.0, 3.0), (4.0, 5.0, 6.0)]
    with pytest.raises(ValueError, match="samples"):
        _parse_owners([{"owner": "Face 2", "kind": "face", "at": [0, 0, 0],
                        "samples": [[1, 2]]}], Parser())
