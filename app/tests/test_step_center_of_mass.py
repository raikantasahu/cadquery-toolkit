"""The STEP converter gives the true centre of mass of a Part.

A shape read from STEP can be a generic FreeCAD ``Part.Shape`` with no
``CenterOfMass``. The converter used the bounding-box centre for it; it now
uses the volume-weighted centre of mass of the solids (Assembly-Meshing
Phase 5: ``part`` owner entries are found by their centre of mass).
"""
import cadquery as cq
import pytest

from converter import convert_step_model_to_cadmodeldata
from importer import step_importer


def test_step_part_center_of_mass_is_not_the_bounding_box_centre(tmp_path):
    # An L-shaped solid: its centre of mass is not its bounding-box centre.
    shape = (cq.Workplane().box(10, 2, 2, centered=False)
             .union(cq.Workplane().box(2, 10, 2, centered=False)))
    path = tmp_path / "l_shape.step"
    cq.exporters.export(shape, str(path))
    expected = shape.val().Center()

    md = convert_step_model_to_cadmodeldata(step_importer.read(str(path)), name="l")

    assert md.CenterOfMass == pytest.approx(
        [expected.x, expected.y, expected.z], abs=1e-9)
    assert md.CenterOfMass[0] != pytest.approx(5.0)
