"""The viewer reads composite meshes (rsa.composite_mesh), JSON and XML.

A composite gives the same part-tagged grid as a single mesh: one part for each
leaf, so the viewer shows one colored actor and one checkbox for each part.
"""
import json

import gmsh
import numpy as np
import pytest
import pyvista as pv

import viewer.model_viewer as mv
import viewer.viewers as viewers
import visualize
from app_core import AppCore
from mesh_parts import (
    list_mesh_part_labels, set_mesh_part_labels, split_grid_by_part,
)
from mesher import convert_meshdata_to_pyvista, create_mesh
from viewer.style import PART_COLORS, VOLUMETRIC_COLOR, get_part_color

_TET_POINTS = [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)]


def _build_leaf(owner, x):
    """One Tet4 leaf at offset ``x``, with local ids from 1."""
    return {
        "schema": "rsa.mesh", "version": 1, "id": 1, "owner": owner,
        "nodes": [{"id": i + 1, "location": [px + x, py, pz]}
                  for i, (px, py, pz) in enumerate(_TET_POINTS)],
        "fragments": [{"elementType": "Tet4", "owner": owner,
                       "elements": [{"id": 1, "nodes": [1, 2, 3, 4]}]}],
    }


def _build_composite(owner, *children):
    return {"schema": "rsa.composite_mesh", "version": 1, "id": 1,
            "owner": owner, "children": list(children)}


def _build_nested():
    return _build_composite(
        "asm", _build_leaf("a", 0),
        _build_composite("sub", _build_leaf("b", 10), _build_leaf("c", 20)))


def _convert_to_xml(mesh):
    """The XML text of a composite or leaf dict (the exporter's layout)."""
    head = f'<Mesh schema="{mesh["schema"]}" version="1" id="1" owner="{mesh["owner"]}">'
    if "children" in mesh:
        body = "".join(_convert_to_xml(c) for c in mesh["children"])
        return f"{head}{body}</Mesh>"
    nodes = "".join(
        f'<N id="{n["id"]}" location="{" ".join(map(str, n["location"]))}" />'
        for n in mesh["nodes"])
    frags = "".join(
        f'<Fragment elementType="{f["elementType"]}" owner="{f["owner"]}">'
        + "".join(f'<E id="{e["id"]}" nodes="{" ".join(map(str, e["nodes"]))}" />'
                  for e in f["elements"]) + "</Fragment>"
        for f in mesh["fragments"])
    return f'{head}<Nodes count="{len(mesh["nodes"])}">{nodes}</Nodes>{frags}</Mesh>'


def _assert_nested_grid(grid):
    assert (grid.n_points, grid.n_cells) == (12, 3)
    assert list_mesh_part_labels(grid) == ["a", "b", "c"]
    # The local ids repeat in each leaf, so each part must keep its own points.
    x_starts = [sub.bounds[0] for _label, sub in split_grid_by_part(grid)]
    assert x_starts == [0, 10, 20]


def test_nested_composite_gives_one_part_per_leaf():
    _assert_nested_grid(convert_meshdata_to_pyvista(_build_nested()))


def test_leaves_with_the_same_owner_stay_separate_parts():
    grid = convert_meshdata_to_pyvista(_build_composite(
        "asm", _build_leaf("plate", 0), _build_leaf("plate", 10)))
    assert list_mesh_part_labels(grid) == ["plate", "plate"]
    assert np.asarray(grid.cell_data["part_index"]).tolist() == [0, 1]


def test_leaf_with_no_nodes_is_named_in_the_error():
    empty = dict(_build_leaf("bolt", 0), nodes=[])
    with pytest.raises(ValueError, match="'bolt' has no nodes"):
        convert_meshdata_to_pyvista(
            _build_composite("asm", _build_leaf("a", 0), empty))


def test_composite_with_no_children_is_an_error():
    with pytest.raises(ValueError, match="no nodes"):
        convert_meshdata_to_pyvista(_build_composite("asm"))


@pytest.mark.parametrize("name, convert", [
    ("mesh.json", json.dumps), ("mesh.xml", _convert_to_xml)])
def test_visualize_loads_a_nested_composite(tmp_path, name, convert):
    path = tmp_path / name
    path.write_text(convert(_build_nested()), encoding="utf-8")

    grid, title, volumetric = visualize.load_file(str(path))

    _assert_nested_grid(grid)
    assert title == "asm" and volumetric


def test_model_viewer_opens_a_composite_as_a_volumetric_mesh(monkeypatch):
    shown = []
    monkeypatch.setattr(mv, "show_volumetric_viewer",
                        lambda mesh, title: shown.append(mesh))
    errors = []
    viewer = mv.ModelViewer(on_error=lambda _v, message: errors.append(message))

    assert viewer.set_mesh_from_dict(_build_nested()), errors
    viewer.show_viewer()

    _assert_nested_grid(shown[0])


def test_exported_composite_matches_the_single_mesh(fixtures, tmp_path):
    """The bolted joint, through the real exporters: same parts, same cells."""
    core = AppCore()
    core.set_model(fixtures["bolted"]["model"], "bolted")
    core.mesh({"mesh_type": "tet10", "element_size": 8.0})
    single, composite = str(tmp_path / "s.json"), str(tmp_path / "c.json")
    try:
        core.save_mesh(single, "meshdata_json")
        core.save_mesh(composite, "meshdata_json_composite")
    finally:
        core.finalize()

    parts_s, parts_c = [
        [(label, sub.n_cells, sub.volume) for label, sub in
         split_grid_by_part(visualize.load_file(path)[0])]
        for path in (single, composite)]

    assert len(parts_c) == 3
    assert [p[:2] for p in parts_c] == [p[:2] for p in parts_s]
    assert [p[2] for p in parts_c] == pytest.approx([p[2] for p in parts_s])


def _replace_plotter(monkeypatch):
    """Replace the plotter; return the lists of actor colors and labels."""
    colors, labels = [], []

    class FakePlotter:
        def add_mesh(self, _mesh, color=None, **_kwargs):
            colors.append(color)

        def __getattr__(self, _name):
            return lambda *args, **kwargs: None

    monkeypatch.setattr(viewers.pv, "Plotter", lambda **_kwargs: FakePlotter())
    monkeypatch.setattr(viewers, "_setup_scene", lambda *_args: None)
    monkeypatch.setattr(
        viewers, "_add_visibility_checkboxes",
        lambda _plotter, entries: labels.extend(e[0] for e in entries))
    return colors, labels


def test_visualize_shows_each_part_in_its_color(tmp_path, monkeypatch):
    path = tmp_path / "mesh.json"
    path.write_text(json.dumps(_build_nested()), encoding="utf-8")
    colors, labels = _replace_plotter(monkeypatch)
    monkeypatch.setattr("sys.argv", ["visualize.py", str(path)])

    visualize.main()

    assert labels == ["a", "b", "c"]
    assert colors == list(PART_COLORS[:3])


def test_a_single_part_keeps_the_mesh_color_and_no_checkboxes(monkeypatch):
    colors, labels = _replace_plotter(monkeypatch)
    viewers.show_volumetric_viewer(
        convert_meshdata_to_pyvista(_build_leaf("a", 0)))
    assert (colors, labels) == ([VOLUMETRIC_COLOR], [])


def test_part_colors_are_distinct_and_repeat_after_the_last():
    assert len(set(PART_COLORS)) == len(PART_COLORS)
    assert get_part_color(len(PART_COLORS)) == PART_COLORS[0]


def test_a_part_with_no_elements_is_not_shown():
    """An empty sub-grid has no actor: PyVista raises an error for it."""
    data = _build_nested()
    data["children"][0]["fragments"][0]["elements"] = []
    parts = split_grid_by_part(convert_meshdata_to_pyvista(data))
    assert [(label, sub.n_cells) for label, sub in parts] == [("b", 1), ("c", 1)]


def test_a_leaf_with_no_volumetric_elements_gives_a_warning(capsys):
    data = _build_nested()
    data["children"][0]["fragments"][0]["elementType"] = "Tri3"
    grid = convert_meshdata_to_pyvista(data)
    assert list_mesh_part_labels(grid) == ["b", "c"]
    assert "'a' has no supported volumetric elements" in capsys.readouterr().err


def test_visualize_opens_a_msh_with_one_unmeshed_part(tmp_path, monkeypatch):
    """Gmsh saves only the elements of a physical group, if there is one."""
    path = str(tmp_path / "mesh.msh")
    gmsh.initialize()
    try:
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.model.occ.addBox(0, 0, 0, 1, 1, 1)
        gmsh.model.occ.addBox(5, 0, 0, 1, 1, 1)
        gmsh.model.occ.synchronize()
        gmsh.model.addPhysicalGroup(3, [1])
        gmsh.model.mesh.generate(3)
        gmsh.write(path)
    finally:
        gmsh.finalize()
    colors, labels = _replace_plotter(monkeypatch)
    monkeypatch.setattr("sys.argv", ["visualize.py", path])

    visualize.main()

    assert (colors, labels) == ([VOLUMETRIC_COLOR], [])


def test_a_grid_with_no_cells_is_not_an_empty_part_list():
    """The viewer then reports the empty grid, not an empty window."""
    grid = pv.UnstructuredGrid()
    grid.cell_data["part_index"] = np.array([], dtype=np.int32)
    set_mesh_part_labels(grid, ["a", "b"])
    assert split_grid_by_part(grid) == [("a", grid)]


_NAMES = ["Trägerplatte", "ボルト"]


def test_non_ascii_part_names_in_a_loaded_mesh():
    """VTK string arrays accept ASCII only."""
    grid = convert_meshdata_to_pyvista(_build_composite(
        "asm", *(_build_leaf(name, 10 * i) for i, name in enumerate(_NAMES))))
    assert [label for label, _sub in split_grid_by_part(grid)] == _NAMES


def test_non_ascii_part_names_in_a_live_mesh(fixtures):
    """The GUI's View Mesh gives the part names to the live grid."""
    mesher, _stats = create_mesh(fixtures["twocubes"]["model"], "tet4", 1.0)
    try:
        grid = mesher.get_pyvista_mesh(part_labels=_NAMES)
    finally:
        mesher.finalize()
    assert list_mesh_part_labels(grid) == _NAMES
