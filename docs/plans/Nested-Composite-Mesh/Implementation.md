# Implementation: Nested composite mesh with local ids

Paths are relative to `app/`. The requirements are in `Feature.md`.

## Design
- **`mesher/instance_tree.py` (new).** It knows the `cq.Assembly` structure.
  It does not know MeshData.
  - `InstanceNode(name, path, children, center, volume, volume_index)`.
  - `build_instance_tree(asm)`: walks the `cq.Assembly` with the world
    location of each instance. Fails on R3.
  - `leaves(tree)`: the leaves in depth-first order.
  - `match_volumes(tree)`: needs the open Gmsh session. Sets `volume_index`
    on each leaf and checks R2.
- **`mesher/export/meshdata.py`.** It knows MeshData. It does not know CadQuery.
  - `MeshDataTree.children` holds `MeshData` (a leaf) or `MeshDataTree`.
  - `split_by_volume` does not change. It keeps the global ids, so the split
    stays easy to test.
  - `localize_ids(child)` (new, pure): R7.
  - `collect_composite(..., tree=None)`: split, then `localize_ids` on each
    leaf, then build the tree (flat when `tree` is None), then the mesh ids
    (R6). The tree argument is any object with `children` and, on a leaf,
    `volume_index` (duck typed), so `meshdata.py` does not import
    `instance_tree.py`.
- **Writers.** `meshdata_xml_exporter.py` and `meshdata_json_exporter.py`
  write a `MeshDataTree` recursively. A leaf is written as today.
- **`GmshMesher.save_as_composite_meshdata_xml/json`.** When `cq_object` is a
  `cq.Assembly`, build the instance tree, match it to the volumes and pass it
  to the writer. Thus the GUI, `app_cli` and the STEP CLI give the same tree.
- **`mesh_step_model.py`.** R9: a composite is written when `composite` is
  true and the model has two or more volumes, or when the key is set
  explicitly to true.

SOLID: `instance_tree.py` has one reason to change (the CadQuery assembly
model). `meshdata.py` has one (the MeshData layout). The writers depend on the
`MeshDataTree` shape only.

## Tolerances (R2)
- Centre of mass: distance at most `1e-6 * L`, where `L` is the diagonal of
  the model bounding box. The spike found at most 4.4e-13.
- Volume: relative difference at most `1e-6`. The spike found a ratio of
  1.000000.

## Steps
1. `instance_tree.py` and its pure tests (a hand-built `cq.Assembly`).
2. `localize_ids` and the `MeshDataTree` recursion in `collect_composite`.
3. Recursive writers.
4. `GmshMesher` wiring and `mesh_step_model.py` R9.
5. Update the current composite tests: the partition oracle compares by node
   position, not by id (R7). Update `test_step_cli_one_part_writes_single`
   (R9).
6. New end-to-end tests (`Test.md`).
7. Update `Composite-Mesh-Export/Feature.md` R5 and R11 with a pointer to this
   feature.

## Identity owners (2026-12-20)

RSA Assembly-Meshing D11 replaces the geometric owners with identity owners
(`mesher/identity_owners.py`). The mesher gives Gmsh the OCC compound of the parts directly
(`importShapesNativePointer`), in the depth-first leaf order that `instance_tree` uses, so the
composite leaves and the owner map follow one order. The geometric resolver additions of this
feature are undone.
