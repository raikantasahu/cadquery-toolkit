"""Each part of an assembly gets its own element size and sag tolerance
(RSA Assembly-Meshing D8): a small part next to a large one is meshed as if it
were alone."""

import argparse

import cadquery as cq
import gmsh
import pytest

from mesh_step_model import _parse_part_sizes
from mesher import create_mesh
from mesher.gmsh_mesher import (
    MeshValidationError, RefinementSpec, convert_sag_tol_to_elements_per_circle)
from mesher.part_sizes import PartSize, PartSizeError


def _build_plate():
    return cq.Workplane("XY").box(200, 60, 6)


def _build_pin():
    return cq.Workplane("XY").cylinder(20, 1.0)


def _build_plate_and_pin():
    # The pin is in a sub-assembly, at path (1, 0).
    sub = cq.Assembly(name="sub").add(_build_pin(), name="pin")
    return (cq.Assembly(name="root").add(_build_plate(), name="plate")
            .add(sub, name="sub", loc=cq.Location((0, 0, 50))))


def _count_elements_and_segments(model, size, sag, part_sizes=None, mesh_type="tet4"):
    """The elements of each volume, and the segments of its smallest circle."""
    mesher, _ = create_mesh(model, mesh_type, size, relative_sag_tolerance=sag,
                            part_sizes=part_sizes)
    try:
        result = []
        for _, volume in gmsh.model.getEntities(3):
            elements = sum(len(t) for t in gmsh.model.mesh.getElements(3, volume)[1])
            curves = gmsh.model.getBoundary(
                gmsh.model.getBoundary([(3, volume)], oriented=False),
                combined=False, oriented=False)
            circles = [sum(len(t) for t in gmsh.model.mesh.getElements(1, c)[1])
                       for _, c in curves
                       if gmsh.model.getType(1, c) == "Circle"]
            result.append((elements, min(circles, default=0)))
        return result
    finally:
        mesher.finalize()


PIN = PartSize((1, 0), 2.0, 0.01)


@pytest.mark.parametrize("mesh_type", ["tet4", "tet10"])
def test_each_part_gets_the_mesh_that_it_gets_alone(mesh_type):
    plate, pin = _count_elements_and_segments(_build_plate_and_pin(), 20.0, 0.01, [PIN], mesh_type)

    # The count varies by a few elements with the rest of the model.
    assert plate[0] == pytest.approx(
        _count_elements_and_segments(_build_plate(), 20.0, 0.01, mesh_type=mesh_type)[0][0], rel=0.1)
    alone = _count_elements_and_segments(_build_pin(), 2.0, 0.01, mesh_type=mesh_type)[0]
    assert pin[0] == pytest.approx(alone[0], rel=0.1)
    assert pin[1] == alone[1] >= convert_sag_tol_to_elements_per_circle(0.01)


def test_one_size_for_the_assembly_loses_the_sag_tolerance_of_a_small_part():
    # The fault that the part sizes fix: the lower bound (5 % of the size)
    # is larger than the edge length that the tolerance needs.
    _, pin = _count_elements_and_segments(_build_plate_and_pin(), 20.0, 0.01)

    assert pin[1] < convert_sag_tol_to_elements_per_circle(0.01)


def test_the_parts_can_have_different_sag_tolerances():
    asm = (cq.Assembly(name="root").add(_build_pin(), name="a")
           .add(_build_pin(), name="b", loc=cq.Location((10, 0, 0)))
           .add(_build_pin(), name="c", loc=cq.Location((20, 0, 0))))

    a, b, c = _count_elements_and_segments(asm, 2.0, None, [
        PartSize((0,), 2.0, 0.005), PartSize((1,), 2.0, 0.03)])

    assert a[1] == _count_elements_and_segments(_build_pin(), 2.0, 0.005)[0][1]
    assert b[1] == _count_elements_and_segments(_build_pin(), 2.0, 0.03)[0][1]
    assert c[1] == _count_elements_and_segments(_build_pin(), 2.0, None)[0][1], "no entry: the default"
    assert a[1] > b[1] > c[1]


def test_an_unknown_part_stops_the_run():
    with pytest.raises(PartSizeError, match=r"no part at component path \[7\]"):
        _count_elements_and_segments(_build_plate_and_pin(), 20.0, 0.01, [PartSize((7,), 1.0)])
    assert not gmsh.isInitialized()


def test_part_sizes_with_a_refinement_are_refused():
    with pytest.raises(MeshValidationError, match="not supported"):
        create_mesh(_build_plate_and_pin(), "tet4", 20.0, part_sizes=[PIN],
                    refinements=[RefinementSpec(at=(0, 0, 0), fine_size=1,
                                                radius=5)])


def _parse(parts, **mesh):
    parser = argparse.ArgumentParser()
    return _parse_part_sizes(
        {"elementType": "tet4", "elementSize": 5.0, **mesh, "parts": parts}, parser)


def test_the_cli_reads_the_part_sizes_and_fills_absent_keys_from_the_mesh():
    assert _parse([{"part": [0], "elementSize": 1.5},
                   {"part": [1, 0], "relativeSagTolerance": 0.02}],
                  relativeSagTolerance=0.01) == [
        PartSize((0,), 1.5, 0.01), PartSize((1, 0), 5.0, 0.02)]
    assert _parse(None) == []


@pytest.mark.parametrize("parts", [
    {"part": [0]},
    [{"elementSize": 1.0}],
    [{"part": "0", "elementSize": 1.0}],
    [{"part": [0], "elementSize": 0}],
    [{"part": [0]}, {"part": [0]}],
])
def test_the_cli_refuses_a_bad_part_list(parts):
    with pytest.raises(SystemExit):
        _parse(parts)
