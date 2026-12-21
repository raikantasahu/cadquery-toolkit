# Test plan: Nested composite mesh with local ids

Run in the `cadquery` conda env: `python -m pytest tests -q` from `app/`.
New file: `app/tests/test_nested_composite_mesh.py`. Current composite tests
are in `app/tests/test_composite_mesh_export.py`.

## Oracle
- **Partition by position.** Replace each node id in a leaf by the node
  position. Then the multiset of the leaves' nodes, elements (with type and
  owner), boundary edges, boundary faces and containers equals that of the
  single mesh. Container `edgeIds` and `faceIds` become the node positions of
  those edges and faces.
- **Local ids.** In each leaf, the node, element, boundary-edge and
  boundary-face ids are 1..n in list order. Every reference is in range.

## Fixtures
- **N-nested:** `top` → sub-assembly `plates` (`plate_a`, `plate_b`, one box
  used twice) + `pin` (a cylinder). Built in the test, as in the spike.
- **N-concentric:** a sleeve and a rod with the same centre of mass, in a
  sub-assembly. The volume check passes, because the volumes differ.
- **N-multibody:** an assembly with a leaf that is a compound of two boxes.
- **N-mixed:** an instance with its own shape and a child instance.
- F-bolted, F-twocubes, F-hertz from `tests/conftest.py`.

## Tests
- **T1 — instance tree (pure CadQuery, no Gmsh).** N-nested gives the tree
  `top/{plates/{plate_a, plate_b}, pin}`, with world centres that include the
  sub-assembly location. N-multibody and N-mixed raise `ValueError` that names
  the instance path.
- **T2 — `localize_ids` (pure).** A leaf with global ids gives ids 1..n and
  remapped references. A reference to a node outside the leaf raises.
- **T3 — volume map.** N-nested and N-concentric match. A tree with a swapped
  pair of leaves raises `ValueError` that names the volume tag and the instance
  path. A tree with one leaf too many raises.
- **T4 — nested composite end to end (JSON and XML).** N-nested through the
  STEP CLI: the tree, the owners (`plates` for the sub-composite), the mesh ids
  in pre-order, local ids, and the partition by position against the single
  mesh. The XML file has the same tree as the JSON file.
- **T5 — flat cases.** F-bolted and F-twocubes: the same owners and mesh ids as
  before; local ids; partition by position. A `cq.Workplane` gives a flat
  composite.
- **T6 — one-leaf composite (R9).** A box STEP with `composite: true` gives a
  composite with one leaf. Without the key, it gives a single mesh.
- **T7 — the single mesh does not change.** The current byte checks pass.
