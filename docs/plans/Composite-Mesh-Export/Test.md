# Test Plan: Export an assembly mesh as a single mesh or as a composite mesh

Status: **shipped** (2026-12-17) — all automated tests pass; manual check M1
passed.

The tests verify `Feature.md` (R1–R11). Run them headless in the `cadquery`
conda env. New file: `app/tests/test_composite_mesh_export.py`. Some cases go
into current test files (T9, T11 and the updates in "Current tests to update").
Only the GUI click path (M1) is manual.

## Oracle — how we know a composite file is correct
- **Reference.** The single-mesh MeshData JSON of the same mesh. Save both
  files from one meshing run, so the ids are the same.
- **Partition.** For each of `nodes`, `fragments`, `boundaryEdges`,
  `boundaryFaces` and `meshEntityContainers`, the union of the children's
  lists equals the single-mesh list **as a multiset**. Do not compare the
  lists in order: the single mesh lists the nodes in Gmsh entity order (mixed
  volumes) and the containers by dimension, not by volume. Key nodes, boundary
  edges and boundary faces by `id`. Compare fragments and containers as
  canonical dicts, sorted. No item is in two children.
- **Closure.** Every node id that a child's element, boundary item or
  container uses is in that child's `nodes`.
- **Volume cross-check.** The node set of each child equals
  `gmsh.model.mesh.getNodes(3, tag, includeBoundary=True)` for its volume.
  This is not an independent oracle, because the code uses the same Gmsh call.
  The partition and closure oracles are the proof.
  The test reads these node sets while the Gmsh session is open: after the
  saves and before `core.finalize()` (which closes the session). Call
  `core.finalize()` in a `finally` block. T4, T5, T6 and T10 use this check.

## Fixtures
- **F-bolted:** `fixtures["bolted"]` from `tests/conftest.py`
  (`bolted_single_lap_joint`). Three solids: two plate instances and one bolt.
  The parts do not share faces.
- **F-twocubes:** `fixtures["twocubes"]` from `tests/conftest.py`. Two unit
  cubes that touch at the x=1 face. Each cube has its own contact face, edges
  and vertices.
- **F-box:** `cq.Workplane("XY").box(10, 20, 30)`. One solid.
- **F-hertz:** `fixtures["hertz"]["step"]` from `tests/conftest.py`: the
  STEP file of the Hertz sphere-on-block assembly. Two solids.
- **F-synthetic:** small hand-built `MeshData` and `VolumePart` objects for the
  pure tests. No Gmsh.

`AppCore.mesh` reads `config["element_size"]` and has no default. Thus every
test that meshes through `AppCore` gives `mesh_type` and `element_size`. Use
these sizes: F-bolted 5.0 (as in `test_p1_part_tagging.py`), F-twocubes 0.25,
F-box 5.0.

## Test groups

### T1 — Split: partition and closure (pure)
Build a F-synthetic `MeshData` with two disjoint node sets, and a fragment, a
boundary edge, a boundary face and a container in each. Call
`split_by_volume` with two `VolumePart` objects.
**Pass:** two children. Each child holds exactly its own items. The order
inside each child is the order in the input.

### T2 — Split: loud on a shared or missing node (R8, pure)
- Two `VolumePart` objects that share a node id → `ValueError` that names the
  node id and the two volume tags.
- A fragment with nodes in both parts → `ValueError` that names the fragment
  owner.
- A boundary face with a node in no part → `ValueError` that names the face id.
- A mesh node in no part → `ValueError` "node N is in no volume".

**Pass:** all four raise. No partial output is returned.

### T2b — Split: loud on an empty item or an empty part (R9, pure)
- A container with empty `node_ids` → `ValueError` that names the container
  owner.
- A boundary face with no nodes → `ValueError` that names the face id.
- A `VolumePart` with no node ids → `ValueError` that names its volume tag and
  owner.
- A `VolumePart` with nodes but no fragment in the input → `ValueError` that
  names its volume tag and owner.

**Pass:** all four raise. No partial output is returned. T12 tests R9 end
to end.

The R8 failure has no end-to-end test. The current mesher cannot make a
shared node (see `Implementation.md`, Key finding), so a real mesh cannot
trigger it. The pure test is the only test that can.

### T3 — Split: owners and global ids (R5, R6, pure)
Reuse the T1 input and the result of `split_by_volume`.
**Pass:** each child owner equals the owner of its `VolumePart`. The node,
element, edge and face ids are the same as in the input. Each child has
`mesh_id == 0`, because the split does not assign mesh ids. T4 tests the mesh
ids that `collect_composite` assigns.
Also: two `VolumePart` objects with the same owner → `ValueError` that names
the two volume tags and the owner.

### T4 — Composite end to end, assembly (R3, R4, R6)
Mesh F-bolted through `AppCore` (tet4, element size 5.0). Save `meshdata_json` and
`meshdata_json_composite` to two files.
**Pass:**
- The root keys are exactly `schema`, `version`, `id`, `owner` and
  `children`, in this order, with `schema == "rsa.composite_mesh"`,
  `version == 1` and `id == 1`.
- There are three children, with `id` 2, 3 and 4. Each child has all leaf
  fields and `schema == "rsa.mesh"`.
- The partition and closure oracles hold against the single-mesh file.
- Each child's node set equals Gmsh's node set for its volume. Child `i` maps
  to the volume tag `gmsh.model.getEntities(3)[i][1]` (`getEntities` gives
  `(dim, tag)` pairs).
- The child owners are `bottom-plate`, `top-plate` and `bolt-1`, in volume
  order. Assert these literal values.

### T5 — Composite with owned entities on two parts in contact (R4)
Mesh F-twocubes through `AppCore` (tet4, element size 0.25).
- Find the `E#` PIDs of the contact edge. Use the same method as
  `test_edge_container.py`:
  1. Loop over `create_polydatas_per_part(md, with_face_index=True)`.
  2. Read the `edge_pids` field data.
  3. Call `anchor_for_pick(md, pid)` and read its `samples`.
- Do not reuse `_contact_edge_pids`. It is private, and it only finds the
  cylinder contact line. Write a new predicate in the new test file: all
  samples have x≈1 and z≈0. This edge runs along y. The predicate gives one
  PID on each cube (`E7` on c1, `E15` on c2).
- Pass one of the two PIDs: `core.set_edge_owners([(pid, "contact-line")])`.
  The resolver finds both coincident curves, so the export gives one container
  on each cube.
- Set a face owner and a vertex owner on c1, away from the contact. Find the
  PIDs in the same way as the edge: read the `face_pids` and `vertex_pids`
  field data of c1, and call `anchor_for_pick(md, pid)`.
  - Face: the face whose anchor `centroid` has x≈0 (the x=0 face of c1).
    `core.set_face_owners([(pid, "face-x0")])`.
  - Vertex: the vertex whose anchor `at` is (0, 0, 0).
    `core.set_vertex_owners([(pid, "vertex-origin")])`.

Save both formats.
**Pass:**
- The single mesh has one contact-edge container for each cube.
- In the composite, each child has exactly one container with the contact-edge
  label. Check its node ids in three ways:
  - all of them are in that child's `nodes`,
  - the two children have no node id in common,
  - each node has x≈1 and z≈0 in the child's node coordinates.
- The face and vertex containers are each in exactly one child: the child of
  the cube that holds the face or vertex. Each container is the same as in the
  single mesh.

### T6 — A part gives one child (R7)
Call `core.set_model(box, "box")` with F-box. Mesh it through `AppCore` (tet4,
element size 5.0). Save both formats.
**Pass:** the composite has one child. The child equals the single mesh,
except for `id`: it is 2, not 1. The child `owner` is the part owner. Through
`AppCore`, the part label comes from `enumerate_part_labels`. For a box set as
`"box"`, the child owner is `"box"`, the same as the root owner. Assert this
literal value.

### T6b — Fallback owner and mesh ids (R5, R6)
Mesh F-twocubes through `AppCore` (tet4, element size 0.25). Call
`collect_composite(mesh_id=10)` with no owners, before `core.finalize()`.
**Pass:** the root `mesh_id` is 10, and the child mesh ids are 11 and 12. The
child owners are `part_1` and `part_2`. In each child, every
fragment owner equals the child owner.

### T7 — Single mesh does not change (R2)
Monkeypatch `meshdata_json_exporter.collect` to return a small F-synthetic
`MeshData` (with one item in each list and one container with `edgeIds` and
`faceIds`). Call `save_as_meshdata_json`. Compare the file text with a literal
expected string in the test.
Write this test **before** the refactor, and take the literal string from the
current exporter. Then the same test proves that the refactor does not change
the output.
**Pass:** the text is the same, also the final newline and the LF line ends.

### T7b — Single XML does not change (R11)
Monkeypatch `meshdata_xml_exporter.collect` to return the F-synthetic
`MeshData`. Call `save_as_meshdata_xml`. Compare the file text with a literal
taken from the HEAD exporter.
**Pass:** the text is the same.

### T8 — CLI (R10)
Write a YAML config file in `tmp_path`. Pass its path as a string:
`cfg = str(tmp_path / "cfg.yaml")` (`argparse` fails on a `Path` in the list).
The config has
`mesh: {elementType: tet4, elementSize: 5.0}` and
`output: {format: meshdata_json_composite}`. `app_cli` reads the mesh settings
only from the `mesh:` section (`app_cli.py`, `meshconfig.parse_mesh_basics`).
The keys `mesh_type` and `element_size` are for `AppCore.mesh`, not for the
CLI. Call
`monkeypatch.chdir(tmp_path)`. Then call `app_cli.main` in-process:
```python
app_cli.main(["bolted_single_lap_joint", "--kind", "assembly", "-c", cfg])
```
The model name is a positional argument, and `--kind assembly` is necessary
(the default kind is `part`). Do not pass `-o`, so the code that picks the
extension from `_EXT` runs. The output goes to `tmp_path`, not to the app
folder.
**Pass:** `main(...)` returns 0. The file
`tmp_path / "bolted_single_lap_joint.json"` exists and has `children` with
three entries.

### T8b — STEP CLI (R11)
Run `mesh_step_model.py` in a subprocess with
`mesh: {elementType: tet4, elementSize: 8.0}` and `-o out.json`.
- F-hertz (two solids), `output: {format: json}` (no `composite`) → exit 0.
  The root keys are `schema`, `version`, `id`, `owner` and `children`, with
  `schema == "rsa.composite_mesh"`. The children have ids 2 and 3, have
  `schema == "rsa.mesh"`, and pass the closure oracle.
- F-hertz, `composite: false` → exit 0. The file is a single mesh with the
  leaf keys and two fragment owners.
- A one-box STEP written in `tmp_path`, `composite: true` → exit 0. The file
  is a single mesh with the leaf keys.
- F-hertz, `composite: "yes"` → non-zero exit, the message names
  `output.composite`, and no file.
- F-hertz, `format: xml`, `-o out.xml` (no `composite`) → exit 0. The root
  `<Mesh>` has `schema="rsa.composite_mesh"`, `version="1"`, `id="1"` and no
  `<Nodes>`. Compare it with the composite JSON from the same config: the
  root owner, and for each child the id, the owner, the node ids in order and
  the element count of each fragment are the same.
- F-hertz, `format: xml`, `composite: false` → exit 0. The root has
  `schema="rsa.mesh"`, a `<Nodes>` element and no child `<Mesh>`.
- F-hertz, `owners: {P0: same, P1: same}`, `format: json` → non-zero exit,
  the message names the same owner, and no file.
- F-hertz, `format: json`, `-o out.xml` → the extension sets the format, and
  the file is a composite XML with two child `<Mesh>` elements.
- F-hertz, `format: msh`, `composite: true`, `-o out.msh` → a Gmsh file. The
  flag has no effect on `msh`.

The current tests in `test_output_format_mismatch.py` still pass.

### T9 — Save-dialog filter (R1)
In `test_qt_p2_file_dialogs.py`, add a row to the parametrize list of
`test_file_type_decides_extension_and_format`:
`(3, "box.json", "meshdata_json_composite", "json")`.
**Pass:** the new row passes. The current rows (indexes 0–2) still pass.

### T10 — Other element types (R4)
Mesh F-twocubes with tet10 and with hex8 (element size 0.25). Save the
composite.
**Pass:** the partition, closure and part-identity oracles hold. These types
add mid-edge and subdivision nodes, which tet4 does not have.

### T11 — GUI save flow (R1, owner sync)
In `test_qt_p4_mesh_flow.py`:
- Add `("box.json", "meshdata_json_composite")` to the parametrize list of
  `test_save_mesh`.
- Add a composite case beside `test_save_meshdata_carries_the_picked_owners`.
  It picks an owner, saves with `meshdata_json_composite`, and finds the
  container in a child.

**Pass:** both pass. The second case fails if the `main_window.py` condition
does not include the new format.

### T12 — Empty part end to end (R9)
Mesh F-twocubes through `AppCore` with this config: `mesh_type: hex8`,
`element_size: 0.25`, `extrusion: {cap_face: F4, num_layers: 2}`. `F4` is a
face of c1. The extruded-hex mesher meshes only c1 in 3D, so volume 2 (c2)
has no nodes.
**Pass:**
- The `meshdata_json_composite` save raises `ValueError`. The message names
  volume 2 and `c2`. No file is written.
- The `meshdata_json` save of the same mesh still succeeds. Its fragments
  are all owned by `c1`.

## Current tests to update
The new `MESH_FILTERS` entry breaks two tests that check the exact list.
Update them in the same change (`Implementation.md` §7):
- `test_qt_p1_helpers.py::test_filter_tables` — expected
  `["msh", "meshdata_json", "json", "meshdata_json_composite"]`.
- `test_qt_p2_file_dialogs.py::test_filters_and_defaults` — expected
  `nameFilters()`: `["Gmsh files (*.msh)", "MeshData JSON (*.json)",
  "Simple JSON (*.json)", "MeshData JSON composite (*.json)",
  f"{ALL_SUPPORTED} (*.msh *.json)"]`.

## Regression
Run the full suite. These files touch the changed code:
`test_wp_text_io.py`, `test_p1_part_tagging.py`, `test_app_core.py`,
`test_app_cli.py`, `test_edge_container.py`, `test_qt_p1_helpers.py`,
`test_qt_p2_file_dialogs.py`, `test_qt_p4_mesh_flow.py`.

## Manual check
### M1 — GUI save
Open the app. Load the bolted assembly. Mesh it. Select Mesh > Save Mesh.
Select "MeshData JSON composite (*.json)". Save.
**Pass:** the status bar says the mesh is saved. The file has
`schema: "rsa.composite_mesh"` and three children.
Save again with "MeshData JSON". The file has no `children`.
