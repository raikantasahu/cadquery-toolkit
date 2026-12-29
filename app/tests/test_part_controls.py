"""Own mesh controls for single parts, through the app core (no GUI).

Covers T1 to T5 of docs/plans/Part-Mesh-Controls-GUI/Test.md.
"""
import json
from collections import Counter

import cadquery as cq
import numpy as np
import pytest

import app_core
from app_core import AppCore
from mesher import (
    ExtrusionSpec, MeshConfig, MeshType, MeshValidationError, RefinementSpec,
)
from model.tessellation import create_polydatas_per_part
from part_controls import (
    PartControls, build_part_configs, has_anchor, list_part_leaves,
)

TET4, TET10, HEX8 = MeshType.TET4, MeshType.TET10, MeshType.HEX8
VTK_TET4, VTK_HEX8, VTK_TET10 = 10, 12, 24
_CAP = ExtrusionSpec(cap_face="F1", num_layers=2)


def _create_core(model):
    core = AppCore()
    core.set_model(model, "m")
    return core


@pytest.fixture
def bolted(fixtures):
    core = _create_core(fixtures["bolted"]["model"])
    yield core
    core.finalize()


def _list_picks(core, part, kind):
    """The PIDs of one part: kind is "face", "vertex" or "edge"."""
    parts = create_polydatas_per_part(
        core.get_model_data(), with_face_index=True)
    return [str(p) for p in parts[part][1].field_data[f"{kind}_pids"]]


def _find_plate_face(core, part, z_side):
    """The large face of a plate at its lowest (-1) or highest (1) z."""
    anchors = {pid: core.find_face_anchor(pid)
               for pid in _list_picks(core, part, "face")}
    largest = max(a["area"] for a in anchors.values())
    large = [pid for pid, a in anchors.items() if a["area"] > 0.9 * largest]
    return max(large, key=lambda pid: z_side * anchors[pid]["centroid"][2])


def _find_vertex(core, part, z_side):
    return max(_list_picks(core, part, "vertex"),
               key=lambda pid: z_side * core.find_vertex_anchor(pid)[0][2])


def _build_region(pid, scope, fine_size=0.5, radius=3.0):
    kind = "edge" if pid.startswith("E") else "vertex"
    return {"scope": scope, f"{kind}_pid": pid, f"{kind}_label": pid,
            "fine_size": fine_size, "radius": radius}


def _list_cell_counts(core):
    """``[{VTK type: cells}]`` for each part."""
    grid = core.mesh_object.get_pyvista_mesh()
    part_index = np.asarray(grid.cell_data["part_index"])
    return [dict(Counter(grid.celltypes[part_index == i].tolist()))
            for i in range(part_index.max() + 1)]


# ---- T1: the override table ---------------------------------------------------

def _resolve(core, controls, extrusion_part=None, **defaults):
    leaves = list_part_leaves(core._model, 3)
    configs = build_part_configs(
        MeshConfig(**{"mesh_type": TET4, "element_size": 5.0,
                      "relative_sag_tolerance": 0.02, **defaults}),
        controls, leaves, extrusion_part)
    assert list(configs) == [(0,), (1,), (2,)]
    return list(configs.values())


def test_own_values_override_and_the_others_are_global(bolted):
    plate, other, bolt = _resolve(bolted, {
        0: PartControls(mesh_type=TET10),
        2: PartControls(element_size=1.5, relative_sag_tolerance=0.01)})
    assert (plate.mesh_type, plate.element_size,
            plate.relative_sag_tolerance) == (TET10, 5.0, 0.02)
    assert (other.mesh_type, other.element_size,
            other.relative_sag_tolerance) == (TET4, 5.0, 0.02)
    assert (bolt.mesh_type, bolt.element_size,
            bolt.relative_sag_tolerance) == (TET4, 1.5, 0.01)


def test_own_extrusion_gives_hex8_in_a_tet4_model(bolted):
    configs = _resolve(bolted, {0: PartControls(extrusion=_CAP)})
    assert [c.mesh_type for c in configs] == [HEX8, TET4, TET4]
    assert [c.extrusion for c in configs] == [_CAP, None, None]


@pytest.mark.parametrize("own, kept", [
    (PartControls(element_size=2.0), True),
    (PartControls(mesh_type=HEX8), True),
    (PartControls(mesh_type=TET10), False),
])
def test_global_extrusion_stays_on_its_part(bolted, own, kept):
    configs = _resolve(bolted, {1: own}, extrusion_part=1,
                       mesh_type=HEX8, extrusion=_CAP)
    assert [c.extrusion for c in configs] == [None, _CAP if kept else None, None]
    assert configs[1].mesh_type == (HEX8 if kept else TET10)


def test_refinements_of_a_part_replace_the_global_ones(bolted):
    a, b, own = (RefinementSpec(at=(0, 0, 0), fine_size=size, radius=1.0,
                                scope="local", part_index=part)
                 for size, part in ((0.1, 0), (0.2, 1), (0.3, 0)))
    configs = _resolve(bolted, {0: PartControls(refinements=[own])},
                       refinements=[a, b])
    assert [[r.fine_size for r in c.refinements] for c in configs] == [
        [0.3], [0.2], []]
    # The part is alone in its session.
    assert all(r.scope == "contact" and r.part_index is None
               for c in configs for r in c.refinements)


@pytest.mark.parametrize("is_own", [True, False])
def test_an_extruded_part_gets_no_global_refinement(bolted, is_own):
    spec = RefinementSpec(at=(0, 0, 0), fine_size=0.1, radius=1.0,
                          scope="local", part_index=0)
    controls = {0: PartControls(extrusion=_CAP if is_own else None)}
    configs = _resolve(bolted, controls, extrusion_part=0, mesh_type=HEX8,
                       extrusion=None if is_own else _CAP, refinements=[spec])
    assert configs[0].extrusion == _CAP and configs[0].refinements == []

    controls[0].refinements = [spec]
    configs = _resolve(bolted, controls, extrusion_part=0, mesh_type=HEX8,
                       extrusion=None if is_own else _CAP)
    assert len(configs[0].refinements) == 1


# ---- T2: the parts of a contact refinement ------------------------------------

def _list_parts_with_anchor(core, pid):
    (spec,) = core._build_refinements([_build_region(pid, "contact")])
    labels = core.get_part_labels()
    return [i for i, leaf in enumerate(list_part_leaves(core._model, len(labels)))
            if has_anchor(leaf, spec)]


def test_contact_anchors_are_on_both_hertz_parts(fixtures):
    sphere = _create_core(fixtures["hertz"]["model"])
    assert any(_list_parts_with_anchor(sphere, pid) == [0, 1]
               for pid in _list_picks(sphere, 0, "vertex"))
    cylinder = _create_core(fixtures["cylhertz"]["model"])
    assert any(_list_parts_with_anchor(cylinder, pid) == [0, 1]
               for pid in _list_picks(cylinder, 0, "edge"))


def test_each_edge_and_vertex_of_a_plate_is_on_the_plate(bolted):
    """Also the full circles of the hole, whose samples give a short length."""
    for kind in ("edge", "vertex"):
        for pid in _list_picks(bolted, 0, kind):
            assert 0 in _list_parts_with_anchor(bolted, pid), pid
    outer = _find_vertex(bolted, 0, -1)
    assert _list_parts_with_anchor(bolted, outer) == [0]


def _build_short_on_long_box():
    """A short box on a long one; their front edges are on one line."""
    return (cq.Assembly()
            .add(cq.Workplane().box(10, 10, 10, centered=False), name="short",
                 loc=cq.Location((10, 0, 10)))
            .add(cq.Workplane().box(30, 20, 10, centered=False), name="long"))


def test_a_longer_edge_at_the_anchor_counts():
    core = _create_core(_build_short_on_long_box())
    shared = [pid for pid in _list_picks(core, 0, "edge")
              if _list_parts_with_anchor(core, pid) == [0, 1]]
    assert len(shared) == 1


def test_a_contact_anchor_on_no_part_is_an_error(bolted):
    spec = RefinementSpec(at=(0, 0, 999), fine_size=0.1, radius=1.0)
    with pytest.raises(MeshValidationError, match="is on no part"):
        _resolve(bolted, {0: PartControls(element_size=1.0)},
                 refinements=[spec])


# ---- T3: meshes ---------------------------------------------------------------

def test_bolted_joint_scenario(bolted, tmp_path):
    bolted.mesh({
        "mesh_type": "tet4", "element_size": 5.0, "parts": {
            0: {"extrusion": {"cap_face": _find_plate_face(bolted, 0, -1),
                              "num_layers": 3}},
            2: {"mesh_type": "tet10", "element_size": 2.5}}})
    assert [set(cells) for cells in _list_cell_counts(bolted)] == [
        {VTK_HEX8}, {VTK_TET4}, {VTK_TET10}]

    path = tmp_path / "c.json"
    bolted.save_mesh(str(path), "meshdata_json_composite")
    children = json.loads(path.read_text(encoding="utf-8"))["children"]
    assert [c["owner"] for c in children] == bolted.get_part_labels()


def test_hertz_scenario_keeps_the_contact_refinement(fixtures):
    core = _create_core(fixtures["hertz"]["model"])
    contact = next(pid for pid in _list_picks(core, 0, "vertex")
                   if _list_parts_with_anchor(core, pid) == [0, 1])
    config = {"mesh_type": "tet4", "element_size": 4.0,
              "parts": {0: {"mesh_type": "tet10"}}}
    try:
        core.mesh(config)
        plain = _list_cell_counts(core)
        core.mesh({**config, "refinements": [_build_region(contact, "contact")]})
        refined = _list_cell_counts(core)
    finally:
        core.finalize()
    assert [set(cells) for cells in refined] == [{VTK_TET10}, {VTK_TET4}]
    assert refined[0][VTK_TET10] > plain[0][VTK_TET10]
    assert refined[1][VTK_TET4] > plain[1][VTK_TET4]


@pytest.mark.parametrize("scope", ["contact", "local"])
def test_extruded_plate_with_a_global_refinement_off_the_cap(bolted, scope):
    bolted.mesh({
        "mesh_type": "tet4", "element_size": 8.0,
        "refinements": [_build_region(_find_vertex(bolted, 0, 1), scope)],
        "parts": {0: {"extrusion": {
            "cap_face": _find_plate_face(bolted, 0, -1), "num_layers": 2}}}})
    assert set(_list_cell_counts(bolted)[0]) == {VTK_HEX8}


def test_global_local_edge_refinement_stays_on_its_part(bolted):
    edge = _list_picks(bolted, 1, "edge")[0]
    config = {"mesh_type": "tet4", "element_size": 8.0,
              "parts": {2: {"element_size": 4.0}}}
    bolted.mesh(config)
    plain = _list_cell_counts(bolted)
    bolted.mesh({**config, "refinements": [_build_region(edge, "local", 1.0)]})
    refined = _list_cell_counts(bolted)
    assert refined[1][VTK_TET4] > plain[1][VTK_TET4]
    assert (refined[0], refined[2]) == (plain[0], plain[2])


# ---- T4: no part controls, no change ------------------------------------------

@pytest.mark.parametrize("extra", [{}, {"parts": {}}, {"parts": {1: {}}}])
def test_no_part_controls_keep_the_current_call(bolted, monkeypatch, extra):
    calls = []
    monkeypatch.setattr(
        app_core, "create_mesh",
        lambda *args, **kwargs: calls.append((args[1:], kwargs)) or (None, {}))
    bolted.mesh({"mesh_type": "tet4", "element_size": 5.0, **extra})
    assert calls == [(("tet4", 5.0), {
        "model_name": "m", "relative_sag_tolerance": None, "extrusion": None,
        "refinements": []})]


# ---- T5: messages and the mapping of the parts --------------------------------

def test_a_mesher_error_names_the_part(bolted):
    side = min(_list_picks(bolted, 2, "face"),
               key=lambda pid: bolted.find_face_anchor(pid)["area"])
    with pytest.raises(MeshValidationError, match="^part 'bolt-1': "):
        bolted.mesh({"mesh_type": "tet4", "element_size": 5.0, "parts": {
            2: {"extrusion": {"cap_face": side, "num_layers": 1}}}})


def test_a_mesher_warning_names_the_part(bolted, monkeypatch):
    monkeypatch.setattr(app_core, "create_mesh", lambda *_args, **_kwargs: (
        None, {"warning": "part [2]: 3 bad elements"}))
    stats = bolted.mesh({"mesh_type": "tet4", "element_size": 5.0,
                         "parts": {2: {"element_size": 2.0}}})
    assert stats["warning"] == "part 'bolt-1': 3 bad elements"


def test_labels_replace_component_paths_only():
    label_of = {(0,): "a", (2,): "b"}
    assert app_core._put_part_labels(
        "the parts [0] and [2] share; part [1]: resolved to [2]",
        label_of) == "the parts 'a' and 'b' share; part [1]: resolved to [2]"


def test_a_leaf_with_no_faces_has_no_part():
    box = cq.Workplane().box(1, 1, 1)
    model = (cq.Assembly().add(box, name="a")
             .add(cq.Vertex.makeVertex(9, 9, 9), name="point")
             .add(box, name="b", loc=cq.Location((5, 0, 0))))
    assert [leaf.path for leaf in list_part_leaves(model, 2)] == [(0,), (2,)]
    with pytest.raises(MeshValidationError, match="3 part names but 2 parts"):
        list_part_leaves(model, 3)


def test_find_part_index_for_each_kind(bolted):
    for part in range(3):
        for kind in ("face", "vertex", "edge"):
            assert {bolted.find_part_index(pid)
                    for pid in _list_picks(bolted, part, kind)[:2]} == {part}
    assert bolted.find_part_index("F9999") is None
