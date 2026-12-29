# Test: Part-specific mesh controls

Status: **shipped** (2026-12-28). The tests verify `Feature.md`
(R1–R9).

Run them from `CadQueryApp/app` in the `cadquery` env:
`python -m pytest tests -q -p no:cacheprovider`. The new file is
`tests/test_part_meshing.py`.

## Fixtures
- **F-bolted**, **F-twocubes**, **F-hertz**: from `tests/conftest.py`.
- **F-nested:** a box at path `(0,)` and a sub-assembly with a pin at path
  `(1, 0)`, as in `test_part_sizes.py`.
- **F-twosolids:** an assembly with a part of two separate boxes at `(0,)` and
  a box at `(1,)`.
- **F-holeplate:** a plate of 40 x 20 x 4 with a hole of diameter 6.

Use these sizes: bolted 5.0, cubes 0.25. A test then takes less than 10 s, and
the new file takes about 60 s.

## Oracles
- **On its entity:** every node of a point is at that point. Every node of a
  curve, face or volume is inside the bounding box of its entity. Every element
  uses nodes that exist.
- **Volume:** the sum of the element volumes is within 2 % of the CAD volume of
  each part. The tet4 bolt at size 5 loses about 1.5 %.
- **Counts:** compare element counts, not coordinates, for an extruded part.
  Its nodes move by about 3e-5 between two equal runs today.

## Tests

### T1 — Tags of a part (`find_entity_tags`)
For F-bolted and F-hertz, open a session with the full compound.
**Pass:** for each part, the tags of each dimension have no duplicates. All the
parts together give all the Gmsh entities. For a session with the leaves in
another order than the compound of the call, the function raises
`IdentityOwnerError` (use `_Session(..., gmsh_leaves=...)` of
`test_identity_owners.py`).

### T2 — Element types with no extrusion (R1, R2)
F-bolted with tet10, hex8 and tet4 on its three parts, and with hex20, hex27 and
tet10. Use a sag tolerance of 0.01 on the plates.
**Pass:** each part holds only its own element type. The "on its entity" and the
volume oracles hold. No node id or element id is used twice.

### T3 — Extruded parts and other parts (R2, R4)
- F-bolted, both plates extruded with 3 layers, the bolt tet4. **Pass:** the
  plates hold only Hex8 (or Wedge6), and the bolt only Tet4. The oracles hold.
- One extruded plate, and the global types tet10, hex8 and hex20. **Pass:** the
  plate holds Hex8, and the other parts hold the global type.

### T4 — Cap face of the part (R4)
- F-twocubes: both cubes use the contact face as the cap face, by centroid.
  **Pass:** each cube has a Hex8 mesh.
- F-bolted: plate 2 uses `cap_face="F{n}"`, where `n` is the index of its
  largest face in the part's own map. **Pass:** the plate is Hex8.

### T5 — Own size and sag tolerance (R3)
- F-hertz, the sphere with size 3, and size 5 with a sag tolerance of 0.01; the
  block is tet10, so that each part is meshed alone. **Pass:** the element count
  of the sphere is within 3 % of a run on the current path with `part_sizes`, in
  which the sphere is next to a box that is 60 away. (With the Gmsh size limit,
  the count is more than 3 times larger.)
- F-bolted with a different size for each extruded plate. **Pass:** the plate
  with the smaller size has more elements. A part with no entry uses the global
  values.
- Change the size of one part. **Pass:** the counts of the other parts do not
  change.

### T6 — Local refinement of a part (R5)
- F-hertz, size 8, a refinement at the pole `(0, 0, -10)` on the sphere only,
  with `fineSize` 1 and `radius` 4, for tet4, tet10 and hex8. **Pass:** the
  sphere has at least 2 times more elements. The block has the same count as with
  no refinement.
- The same tet4 run. **Pass:** the sphere has fewer than 300 elements. (With the
  Gmsh size limit, the full sphere becomes fine, and it has 660.)
- The bolt, tet4, size 8, a sag tolerance of 0.01, and an edge refinement with
  `fineSize` 0.15 and `radius` 1. Measure the curve of the bolt only, because a
  plate has an edge at the same location. **Pass:** the mean length of the
  elements on that edge is below 0.25. (With the limit of the base class, it is
  0.40.)
- A box of 60 x 40 x 10 with fillets of radius 1 on its top edges, tet4, size 8,
  a sag tolerance of 0.01, and a refinement at a bottom corner with `fineSize`
  0.1 and `radius` 2. **Pass:** the number of nodes more than 10 from the corner
  is within 10 % of the run with no refinement. (With a lower option value and no
  callback, it is about 2 times larger.)
- A refinement on both parts with different sizes. **Pass:** both get finer.
- An edge anchor on the bolt, with an extruded plate in the same run.
  **Pass:** the edge has elements of about `fineSize`.
- F-twosolids, a refinement on the part with two solids. **Pass:** it works for
  a vertex of each solid.

### T7 — Refinement of an extruded part (R6)
F-holeplate, extruded with 2 layers, with and without a sag tolerance.
**Pass:**
- A refinement at a cap corner and on the cap edge of the hole gives more Hex8.
  The mesh passes the hex check, and the volume oracle holds. All the layers
  have the same number of elements.
- An anchor on the opposite face only raises `MeshValidationError`.
- A global `extrusion` with a refinement on `create_mesh`, size 4, gives the same
  counts. (Above size 4.4, the Gmsh size limit changes the global run.)
- With no refinement, the element count is the same as before the change.

### T8 — Outputs and owners (R9)
F-nested: the box is extruded, and the pin is tet10. Give an owner to a face, an
edge and a vertex of each part, with `IdentityOwner`.
**Pass:**
- The composite has one leaf for each part, with the element type of the part.
- Each owner gives one container in the leaf of its part, with nodes.
- The single JSON has the sum of the nodes and the elements of the leaves.
- The single and the composite XML have the same node and element counts as the
  JSON.
- The `.msh` file opens in Gmsh with the same element counts.
- With a warning in one `PartMesh` (set by a monkeypatch of `build_part_meshes`),
  `stats["warning"]` has the text and the part path.

### T9 — Loud errors (R8)
Each case raises `MeshValidationError`, and `gmsh.isInitialized()` is false
after it:
- a path that is not in the model;
- a cap-face centroid that is not in the part;
- a cap face `F99`, which the part does not have;
- an extrusion on the bolt, which is not a prism;
- an extrusion on the part with two solids;
- an extrusion on a part that is a compound of a free face and a box;
- a refinement anchor that is a vertex of another part;
- a part that fails the hex validity check: `cylinder(20, 1.0)`, hex8, size 2;
- a part that gets no elements: `cylinder(20, 1.0)`, tet4, size 8;
- a part with two solids, of which one gets no elements: a box of 20 and that
  cylinder, tet4, size 8;
- a part with an empty shape (an empty `cq.Compound` is false in Python, so do
  not select it with `or`);
- two parts that share one face (two solids of one `cq` compound, split from
  one box, each in its own component);
- `part_configs` together with an extrusion, a refinement or `part_sizes`.

The message has the path of the part in each case that concerns one part.

A normal mesh of the part with two solids works when another part is extruded.

### T10 — CLI parser (R1, R7, R8)
Call `_parse_part_sizes`, `_parse_part_configs` and `_needs_part_meshing`
directly, in the order of `main`.
**Pass:**
- An absent key takes the `mesh` value.
- `_needs_part_meshing` is false for entries with only sizes, and for an
  `elementType` equal to the global one. It is true for each of these alone:
  another `elementType`, an `extrusion`, a `localRefinement`.
- An entry with an extrusion gives `HEX8` with a global type of tet4. With
  `elementType: tet10` in the entry, it stops.
- A `localRefinement` can be one entry or a list, with `at` or `samples`.
- These stop with a message that names the part: a missing `capFace`;
  `numLayers` below 1; `numLayers: x`; `capFace: [a, b, c]`; `extrusion: F4`; an
  empty `extrusion` or `localRefinement`; a `contactRefinement`; the unknown key
  `localrefinement`; `numLayer` in an `extrusion`; a `part` key in a refinement; a refinement with no
  `radius`; `elementType: hexx`; `elementSize: x`; `relativeSagTolerance: x`; a
  negative `elementSize`.
- A `capFace` centroid with a `capFaceArea` gives an `ExtrusionSpec` with both.

### T11 — CLI end to end (R1, R8, R9)
Run `mesh_step_model.py` in a subprocess on the F-bolted STEP file, with
`format: json`, an extruded plate, a hex8 plate, and a tet10 bolt with a refined
edge.
**Pass:** exit 0, a composite with the leaf types Hex8, Hex8 and Tet10. With a
centroid that is on no face: a non-zero exit, a message with the part path, no
traceback, and no file. With a global `mesh.extrusion` or a refinement added: a
message that tells the user to use the part entries, also with
`elementType: tet4`.

Run the CLI also on F-holeplate with a global `mesh.extrusion` and a global
`mesh.localRefinement` at a cap corner. **Pass:** exit 0, with more Hex8 than
with no refinement.

### T12 — No change for the current configs (R7)
- The current suite passes, and no expected value changes. One test is flaky
  before this feature: `test_edge_identity.py::test_edge_ids_repeatable`. It
  compares coordinates exactly.
- Monkeypatch `part_meshing.build_part_meshes` so that it raises. Run a config with
  `part_sizes`, and a config with a global extrusion. **Pass:** both work.
- One time, by hand: run the CLI at HEAD and with the change on F-bolted, with
  `mesh.parts` sizes only, and on one plate with a global extrusion and a sag
  tolerance. **Pass:** the files of the first run are identical. The second run
  gives the same counts.

## Manual check
### M1 — Bolted lap joint
Mesh `ShowcaseModels/Bolted-Single-Lap-Joint` with the config of T11 and
`format: msh`. Open the file with `visualize.py`.
**Pass:** one plate shows hex layers, the other plate shows hexes, and the bolt
shows tets that are fine at the refined edge.

## Build record
2026-12-28: The new file has 82 tests, and all pass. The current suite passes
with no changed value. The output of a run with only sizes, and of a global
refinement, is byte-identical to the commit before. A picture of the showcase
model with the config of M1 shows the expected mesh.

One code review by a sub-agent found no significant issue. Its minor findings
are corrected, except one gap: two safety checks of the entity map have no test,
because a normal model does not reach them.
