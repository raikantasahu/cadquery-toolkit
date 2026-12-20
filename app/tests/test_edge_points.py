"""Edge sample points from the converter (Assembly-Meshing, ninth review).

A straight edge keeps its two end points, whatever its curve type, so the CAD
data for straight edges is as it was; a curved edge gets at least five points,
so it is not taken for its chord; a failed sampling is reported."""
import logging

import cadquery as cq
import pytest

import Part
import FreeCAD as App

from converter import part_to_modeldata
from converter import _freecad
from converter._freecad import _MIN_CURVE_SAMPLES, _edge_points


def _bspline(*pts):
    curve = Part.BSplineCurve()
    curve.interpolate([App.Vector(*p) for p in pts])
    return curve.toShape()


def test_a_straight_bspline_keeps_two_points():
    edge = _bspline((0, 0, 0), (3, 1, 2), (9, 3, 6))
    assert len(_edge_points(edge)) == 2


def test_a_flat_bspline_gets_the_minimum():
    edge = _bspline((0, 0, 0), (3, 0.001, 0), (6, 0, 0))
    assert len(_edge_points(edge)) == _MIN_CURVE_SAMPLES


def test_lines_keep_two_points_and_a_flat_arc_gets_the_minimum():
    shape = cq.Workplane().moveTo(-3, 0).lineTo(3, 0).radiusArc((-3, 0), 200).close().extrude(5)
    counts = sorted(len(e.VertexLocations) // 3
                    for e in part_to_modeldata(shape, name="m").EdgeList)
    assert counts == [2, 2, 2, 2, _MIN_CURVE_SAMPLES, _MIN_CURVE_SAMPLES]


def test_an_edge_with_no_sample_points_raises():
    class NoPoints:
        def discretize(self, **_):
            raise RuntimeError("cannot discretize")

    with pytest.raises(ValueError):
        _edge_points(NoPoints())


def test_a_failed_sampling_is_reported(monkeypatch, caplog):
    def fail(_edge):
        raise ValueError("no sample points")

    monkeypatch.setattr(_freecad, "_edge_points", fail)
    with caplog.at_level(logging.WARNING, logger=_freecad.__name__):
        md = part_to_modeldata(cq.Workplane().box(1, 1, 1), name="m")

    assert len(md.EdgeList) == 12
    assert sum("no sample points" in r.getMessage() for r in caplog.records) == 12


def _bezier(*pts):
    curve = Part.BezierCurve()
    curve.setPoles([App.Vector(*p) for p in pts])
    return curve.toShape()


@pytest.mark.parametrize("poles", [
    pytest.param([(0, 0, 0), (3.33, 0.05, 0), (6.67, -0.05, 0), (10, 0, 0)], id="symmetric"),
    pytest.param([(0, 0, 0), (2, 0.05, 0), (6, -0.02, 0), (10, 0, 0)], id="asymmetric"),
])
def test_a_small_s_curve_is_not_taken_for_straight(poles):
    """An S-shaped curve crosses its chord at its middle, so one inside
    point is not enough to call it straight (tenth review, finding 1)."""
    assert len(_edge_points(_bezier(*poles))) >= _MIN_CURVE_SAMPLES


def test_a_line_whose_deflection_sampling_fails_keeps_its_end_points():
    """The fixed count is tried for a line too, with its two end points, so
    the fallback and its warning are not used (tenth review, finding 2)."""
    line = Part.makeLine(App.Vector(0, 0, 0), App.Vector(1, 2, 3))

    class FailingDeflection:
        Curve = line.Curve
        FirstParameter = line.FirstParameter
        LastParameter = line.LastParameter

        def discretize(self, **kwargs):
            if "Deflection" in kwargs:
                raise RuntimeError("cannot discretize")
            return line.discretize(**kwargs)

    points = _edge_points(FailingDeflection())
    assert [tuple(p) for p in points] == [(0, 0, 0), (1, 2, 3)]
