"""Edge-Identity-and-Picking P1 — T2 keystone: referenced E# resolves correctly.

A referenced edge's anchor (sample points along its polyline) maps through the
geometric resolver to the matching mesh curve(s) — the source-independent
identity contract both F2 (edge owners) and F3 (edge mesh controls) build on.
The coincident contact line of the line-contact assembly must resolve to exactly
one curve per touching body. A bad reference must fail loudly.

Mirrors test_t11_gui_bridge.py (the face/vertex bridge) for edges.
See docs/plans/Edge-Identity-and-Picking/.
"""
import cadquery as cq
import gmsh
import numpy as np
import pytest

from helpers import cadmodeldata, dist, edge_samples, gmsh_session, part_to_modeldata
from mesher.resolver import EntityResolutionError, GeometricResolver
from model.tessellation import anchor_for_pick, create_polydatas_per_part

# The line-contact assembly's contact line sits at x=0, z=-cylinder_radius.
_CONTACT_RADIUS = 10.0


def _edge_pids(md):
    pids = []
    for _label, pd in create_polydatas_per_part(md, with_face_index=True):
        pids += [str(v) for v in pd.field_data.get("edge_pids", [])]
    return pids


def _all_samples_on_contact_line(samples):
    return all(abs(x) < 1e-6 and abs(z + _CONTACT_RADIUS) < 1e-6
               for (x, _y, z) in samples)


def test_referenced_edges_resolve_to_matching_curves(fixtures):
    model = fixtures["cylhertz"]["model"]
    md = cadmodeldata(model)
    pids = _edge_pids(md)
    assert pids

    with gmsh_session(fixtures["cylhertz"]["step"]):
        r = GeometricResolver()
        contact_pids = []
        for pid in pids:
            a = anchor_for_pick(md, pid)
            assert a and a["kind"] == "edge"
            tags = r.resolve_edge(a["samples"])
            assert tags, pid
            # every returned curve actually passes through the sample points
            # (the samples are discretized points lying on the edge)
            for t in tags:
                for s in a["samples"]:
                    cp, _ = gmsh.model.getClosestPoint(1, t, list(s))
                    assert sum((c - x) ** 2 for c, x in zip(cp, s)) ** 0.5 < 1e-2
            if _all_samples_on_contact_line(a["samples"]):
                contact_pids.append((pid, tags))

        # The contact line is a CAD edge on BOTH bodies (cylinder + block), so
        # it is surfaced twice and each reference resolves to the two coincident
        # curves — one per touching body (Geometric-Entity-Identification R5).
        assert len(contact_pids) == 2, "contact edge surfaced on both bodies"
        for pid, tags in contact_pids:
            assert len(tags) == 2, (pid, tags)


def test_surfaced_edges_are_in_assembly_space(fixtures):
    """Placed-part assembly: every surfaced edge lands on a gmsh curve, which is
    in assembly/world space (from the baked STEP). Guards the per-part ->
    assembly transform for edges specifically: the bolted joint places its parts
    off-identity (translation + a 180deg rotation), so an edge left in part-local
    space would sit far from its world curve and fail here. (cylhertz can't catch
    this — its parts are placed at identity, so part space == assembly space.)"""
    md = cadmodeldata(fixtures["bolted"]["model"])
    with gmsh_session(fixtures["bolted"]["step"]):
        curves = [t for _d, t in gmsh.model.getEntities(1)]
        assert curves
        checked = 0
        for _label, pd in create_polydatas_per_part(md, with_face_index=True):
            fd = pd.field_data
            pts = np.asarray(fd.get("edge_points", [])).reshape(-1, 3)
            offs = np.asarray(fd.get("edge_offsets", []))
            for i, pid in enumerate(str(v) for v in fd.get("edge_pids", [])):
                seg = pts[offs[i]:offs[i + 1]]
                mid = seg[len(seg) // 2]
                d = min(
                    sum((c - x) ** 2 for c, x in
                        zip(gmsh.model.getClosestPoint(1, t, list(mid))[0], mid))
                    ** 0.5
                    for t in curves)
                assert d < 0.1, (pid, tuple(mid), d)
                checked += 1
        assert checked, "no edges surfaced on the placed assembly"


def test_unresolvable_reference_is_loud(fixtures):
    with gmsh_session(fixtures["cylhertz"]["step"]):
        r = GeometricResolver()
        far = [(1000.0, 1000.0, 1000.0), (1001.0, 1000.0, 1000.0)]
        with pytest.raises(EntityResolutionError):
            r.resolve_edge(far)


def _small_box_on_large_plate():
    """A 400 x 400 x 2 plate with a 1 mm cube fused on top: the cube's edges are
    short against the model diagonal (about 566 mm), so 1 % of it (_tol_max)
    reaches the neighbouring edges."""
    occ = gmsh.model.occ
    plate = occ.addBox(-200, -200, -2, 400, 400, 2)
    cube = occ.addBox(0, 0, 0, 1, 1, 1)
    occ.fuse([(3, plate)], [(3, cube)])
    occ.synchronize()
    return [t for _d, t in gmsh.model.getEntities(1)
            if gmsh.model.occ.getMass(1, t) <= 1.0 + 1e-9]


def test_short_edge_in_large_model_resolves_to_itself():
    """The edge tolerance grows from the base value and stops at the first
    match. A fixed 1 % of the diagonal let a short edge's samples project
    onto its neighbours too (Assembly-Meshing Phase 4 finding)."""
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    try:
        gmsh.model.add("short_edges")
        short = _small_box_on_large_plate()
        assert len(short) == 12
        r = GeometricResolver()
        for t in short:
            assert r.resolve_edge(edge_samples(t)) == [t]
    finally:
        gmsh.finalize()


def test_two_owners_on_one_edge_is_loud():
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    try:
        gmsh.model.add("two_owners")
        t = _small_box_on_large_plate()[0]
        samples = edge_samples(t)
        r = GeometricResolver()
        anchor = {"kind": "edge", "samples": samples}
        # One owner given twice is fine; two owners for one curve are not.
        assert r.build_owner_map([(anchor, "Edge 1"), (anchor, "Edge 1")]) \
            == {(1, t): "Edge 1"}
        with pytest.raises(EntityResolutionError, match="two owners"):
            r.build_owner_map([(anchor, "Edge 1"), (anchor, "Edge 2")])
    finally:
        gmsh.finalize()


def _edge_selections(md):
    """One required edge owner for each CAD edge, from its converter samples,
    as GmshGeometricOwnerBuilder sends them: an edge with two points is
    straight and gets its midpoint too."""
    out = []
    for i, edge in enumerate(md.EdgeList):
        v = list(edge.VertexLocations)
        samples = [tuple(v[k:k + 3]) for k in range(0, len(v), 3)]
        if len(samples) == 2 and not GeometricResolver._is_one_point(samples):
            mid = tuple((a + b) / 2 for a, b in zip(*samples))
            samples = [samples[0], mid, samples[1]]
        out.append(({"kind": "edge", "samples": samples}, f"Edge {i}"))
    return out


@pytest.mark.parametrize("shape", [
    pytest.param(lambda: cq.Workplane().sphere(5), id="sphere"),
    pytest.param(lambda: cq.Workplane().add(cq.Solid.makeCone(5, 0, 10)), id="cone"),
])
def test_degenerate_edges_do_not_take_a_real_edge(shape, tmp_path):
    """A sphere pole or a cone tip is a degenerate CAD edge: all its samples
    are one point, which is on the seam edge too. It is skipped, so the seam
    keeps its own owner (Assembly-Meshing second review, finding 1)."""
    model = shape()
    step = str(tmp_path / "shape.step")
    cq.exporters.export(model, step)
    md = part_to_modeldata(model, name="m")
    selections = _edge_selections(md)
    degenerate = [o for a, o in selections
                  if all(dist(p, a["samples"][0]) < 1e-9 for p in a["samples"])]
    assert degenerate, "the fixture must have a degenerate edge"

    with gmsh_session(step):
        owners = GeometricResolver().build_owner_map(selections)

    assert not set(owners.values()) & set(degenerate)
    real = {o for _a, o in selections} - set(degenerate)
    assert set(owners.values()) == real


def _is_straight(samples):
    """True for the samples of a straight edge as the owner builder sends
    them: the end points and the midpoint."""
    if len(samples) != 3:
        return False
    mid = tuple((a + b) / 2 for a, b in zip(samples[0], samples[2]))
    return dist(mid, samples[1]) < 1e-9


@pytest.mark.parametrize("shape", [
    pytest.param(lambda: cq.Workplane().moveTo(-5, 0)
                 .threePointArc((0, 5), (5, 0)).close().extrude(10), id="halfcyl"),
    pytest.param(lambda: cq.Workplane().circle(5).extrude(20)
                 .cut(cq.Workplane().box(20, 20, 40).translate((0, 14, 0))), id="dshaft"),
    # An arc of R200 over a 6 mm chord: its sagitta (0.02 mm) is below the
    # converter's 0.05 mm deflection (sixth review, finding 1).
    pytest.param(lambda: cq.Workplane().moveTo(-3, 0).lineTo(3, 0)
                 .radiusArc((-3, 0), 200).close().extrude(5), id="shallow-arc"),
    # The same arc in a 300 mm part: the arc is only 0.0002 mm longer than
    # its chord, below the length tolerance of a large model, so only the
    # straight edge's midpoint (added by the owner builder) tells them apart
    # (seventh review, finding 1).
    pytest.param(lambda: cq.Workplane().moveTo(-3, 0).lineTo(3, 0)
                 .radiusArc((-3, 0), 200).close().extrude(300), id="shallow-arc-300"),
])
def test_a_line_and_an_arc_with_one_pair_of_end_points(shape, tmp_path):
    """The end points of a straight edge are on the arc with the same end
    points too. Each CAD edge gets its own gmsh edge, and the straight one
    gets the straight edge (fifth review, finding 1)."""
    model = shape()
    step = str(tmp_path / "shape.step")
    cq.exporters.export(model, step)
    md = part_to_modeldata(model, name="m")
    selections = [(a, o) for a, o in _edge_selections(md)
                  if not GeometricResolver._is_one_point(a["samples"])]
    lines = {o for a, o in selections if _is_straight(a["samples"])}
    assert lines, "the fixture must have a straight edge"

    with gmsh_session(step):
        owners = GeometricResolver().build_owner_map(selections)
        straight = {o for (_, t), o in owners.items()
                    if gmsh.model.getType(1, t) == "Line"}

    assert sorted(owners.values()) == sorted(o for _, o in selections)
    assert lines <= straight


def test_a_tiny_circle_is_not_one_point(tmp_path):
    """A circle smaller than the converter's deflection still gets points
    around it, so it is not skipped as a degenerate edge and keeps its owner
    (sixth review, finding 2). FreeCAD already gives a closed curve four
    points; this test guards that the converter keeps more than one."""
    model = cq.Workplane().circle(0.01).extrude(0.05)
    step = str(tmp_path / "pin.step")
    cq.exporters.export(model, step)
    md = part_to_modeldata(model, name="m")
    selections = _edge_selections(md)
    circles = [o for a, o in selections if not _is_straight(a["samples"])]
    assert len(circles) == 2
    assert not any(GeometricResolver._is_one_point(a["samples"])
                   for a, o in selections if o in circles)

    with gmsh_session(step):
        owners = GeometricResolver().build_owner_map(selections)

    assert set(circles) <= set(owners.values())
