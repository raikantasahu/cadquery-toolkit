# Implementation Plan: Export an assembly mesh as a single mesh or as a composite mesh

Status: **shipped** (2026-12-17) — all components (§1–§7, §6b) implemented.
Code reviewed three times and updated with the review fixes.

Implements `Feature.md`. Verified by `Test.md`. One phase.

## Key finding: the data is already split by part

| Layer | Now | Gap |
|---|---|---|
| Collection | `meshdata.collect()` gives one `MeshData`. It writes one fragment for each (volume, element type), with the part owner. | No change to its signature or output. Its body moves into `_collect_with`, and `_collect_fragments` calls the new `_volume_owner` (§1). |
| Part identity | Gmsh volumes. `_import_geometry` only merges the STEP (no fragment, no duplicate removal), so Gmsh meshes the parts non-conformally. The node sets of two volumes do not overlap. A check with gmsh 4.15.0 confirmed this for twocubes (tet4, tet10, hex8, hex20), bolted (tet4, tet10, hex8) and a box, at the default test element sizes. Bolted with hex20 at element size 6.0 fails the hex validity check (6 inverted elements), so the check did not cover that case. | A function that reads the node set and the owner of each volume. |
| Split | None. | **New:** a pure function that splits one `MeshData` into one `MeshData` for each volume. |
| JSON writer | `meshdata_json_exporter.save_as_meshdata_json` builds the dict inline. | **New:** a composite writer. Move the dict code into a helper that both writers use. |
| Save path | `GmshMesher.save_as_meshdata_json` → module `save_mesh_meshdata_json` → `AppCore.save_mesh` (`fmt == "meshdata_json"`). An unknown format falls through to the native `.msh` save. | **New:** the same chain for `meshdata_json_composite`. |
| GUI / CLI | `MESH_FILTERS` lists the save formats. `app_cli._EXT` maps a format to an extension. | **New:** one entry in each. |

## Component changes

### 1. `mesher/export/meshdata.py` — split by part
- Add `Set` to the `typing` import (`VolumePart` needs it). Add `replace`
  to the `dataclasses` import (`collect_composite` needs it).
- Add a schema constant for the root: `COMPOSITE_SCHEMA = "rsa.composite_mesh"`
  (provisional, see Feature "Why this is needed").
- Add two small dataclasses:
  ```python
  @dataclass
  class VolumePart:
      tag: int          # gmsh volume tag
      owner: str        # part owner (resolved label or part_{n})
      node_ids: Set[int]

  @dataclass
  class MeshDataTree:
      mesh_id: int
      owner: str
      children: List[MeshData]
  ```
  `MeshData` does not change (interface segregation: the single-mesh path does
  not see the composite). The name is `MeshDataTree`, not
  `CompositeMeshData`, because RSA removed a C# class with that name
  (DECISIONS.md, "Ordered relationships for composite mesh").
- Add `_collect_volume_parts(owner_fn) -> List[VolumePart]`. For each Gmsh
  volume, in `getEntities(dim=3)` order (index `n`):
  - `owner = _volume_owner(owner_fn, n, tag)`. This new helper holds the rule
    `owner_fn(3, tag, f"part_{n + 1}")`. `_collect_fragments` also calls it,
    so the child owner equals its fragment owner (Feature R6).
  - `node_ids = set(gmsh.model.mesh.getNodes(3, tag, includeBoundary=True)[0])`.
    With `includeBoundary=True`, Gmsh also returns the nodes on the surfaces,
    curves and points of the volume.

  This is the only new code that reads Gmsh.
- Add `split_by_volume(data: MeshData, parts: List[VolumePart]) -> List[MeshData]`.
  It is pure (no Gmsh).
  - First check the owners. If two parts have the same owner, raise
    `ValueError` that names the two volume tags and the owner (Feature R6).
  - Then check each part. If a part has no nodes, raise `ValueError` that
    names the volume tag and the owner (Feature R9).
  - Then build one map `node_id -> part index` from `parts`. If a node id is
    in two parts, raise `ValueError` that names the node id and the two volume
    tags (Feature R8).
  - Then find the part of each item through the map:
    - a node: its id,
    - a fragment: the nodes of all its elements,
    - a boundary edge or boundary face: its nodes,
    - a container: its `node_ids`.
  - If the nodes of an item map to more than one part, or a node is not in the
    map, raise `ValueError` that names the item kind and its id or owner
    (Feature R8).
  - If an item (a fragment, a boundary edge, a boundary face or a container)
    has no nodes, raise `ValueError` that names the item kind and its id or
    owner (Feature R9). Do not place it in a child. In a normal mesh, only a
    container can be empty.
  - After the split, if a child has no fragments, raise `ValueError` that names
    the volume tag and the owner (Feature R9).
  - Keep the order of `data` inside each child. Child `i` gets
    `owner = parts[i].owner` and `mesh_id = 0`. The split does not assign the
    mesh ids: that is the job of `collect_composite`.
- Add `collect_composite(mesh_id=1, owner="model", entity_owners=None,
  owner_by_tag=None) -> MeshDataTree`. It builds `owner_fn` once with
  `_make_owner_fn`. It calls `_collect_with(owner_fn, mesh_id, owner)`, which
  is the body of `collect()` moved into a helper (`collect()` builds `owner_fn`
  and calls it too). Then it calls `_collect_volume_parts(owner_fn)` and
  `split_by_volume(...)`. The root gets `mesh_id` and `owner`. Child `i` gets
  `mesh_id + 1 + i` through `dataclasses.replace` (Feature R5).

### 2. `mesher/export/meshdata_json_exporter.py` — composite writer
- Move the body of the `mesh = {...}` literal into `_mesh_to_dict(data) -> dict`.
  Keep the key order. `save_as_meshdata_json` calls it. The output does not
  change (Feature R2).
- Move the file write (`open(..., "w", encoding="utf-8", newline="\n")`,
  `json.dump(..., indent=2)`, final `"\n"`) into `_write_json(filename, obj)`.
  Both writers call it.
- Add `save_as_composite_meshdata_json(filename, mesh_id=1, owner="model",
  entity_owners=None, owner_by_tag=None)`. It calls `collect_composite(...)` and
  writes:
  ```python
  {"schema": COMPOSITE_SCHEMA, "version": VERSION, "id": t.mesh_id,
   "owner": t.owner,
   "children": [_mesh_to_dict(child) for child in t.children]}
  ```
- Export the new function in `mesher/export/__init__.py`, next to
  `save_as_meshdata_json` and `save_as_meshdata_xml`. Then the package lists
  all MeshData writers in one place. (`gmsh_mesher` imports the exporter
  module directly, so it does not need this export.)

### 3. `mesher/gmsh_mesher.py` and `mesher/__init__.py` — save chain
- Add `GmshMesher.save_as_composite_meshdata_json(filename, mesh_id=1,
  owner=None, entity_owners=None, selections=None)`. Copy the shape of
  `save_as_meshdata_json`: the same initialized check, the same
  `owner_by_tag` build from `selections`.
- Add the module function `save_mesh_composite_meshdata_json(mesher, filename,
  owner=None, entity_owners=None, selections=None)`, the same shape as
  `save_mesh_meshdata_json`.
- In `mesher/__init__.py`, add it to the `from .gmsh_mesher import (...)`
  list and to `__all__`.

### 4. `app_core.py` — save dispatch
- In `save_mesh`, add a branch for `fmt == "meshdata_json_composite"` before
  the native fallthrough. It calls `selection_anchors()` and
  `save_mesh_composite_meshdata_json(...)` with the same arguments as the
  `meshdata_json` branch.
- Add `save_mesh_composite_meshdata_json` to the `from mesher import (...)`
  list at the top of `app_core.py`.

### 5. `gui/file_formats.py`, `gui/main_window.py` and `gui/file_dialogs.py` — the option
- Append to `MESH_FILTERS`:
  `("MeshData JSON composite (*.json)", ["*.json"], "meshdata_json_composite")`.
  The name has no comma, as the comment in `file_formats.py` requires.
  Append at the end, so the indexes of the current entries do not change.
  Trade-off: the new entry is after "Simple JSON" in the dialog (Feature
  Decisions).
- In `main_window.py` `_on_menu_save_mesh`, change `if fmt == "meshdata_json":` to
  `if fmt in ("meshdata_json", "meshdata_json_composite"):`, so the picked
  owners are synced for both formats.
- In `file_dialogs.py`, update the `ask_save_mesh_file` docstring: add the new format value.

### 6. `app_cli.py` — CLI parity
- Add `"meshdata_json_composite": ".json"` to `_EXT`.
- Update the `output` comment in the module docstring.

### 6a. `mesher/export/meshdata_xml_exporter.py` — composite XML (Feature R11)
- Move the body that builds the `<Mesh>` element into `_mesh_element(data)`,
  and the indent and file write into `_write_xml(filename, root)`. The single
  XML output does not change (T7b).
- Add `save_as_composite_meshdata_xml(...)`, with the same arguments as
  `save_as_meshdata_xml`. It calls `collect_composite`, builds the root
  `<Mesh schema="rsa.composite_mesh">`, and appends `_mesh_element(child)` for
  each child.
- Export it from `mesher/export/__init__.py`. Add the method
  `GmshMesher.save_as_composite_meshdata_xml`, as a copy of
  `save_as_meshdata_xml`.

### 6b. `mesh_step_model.py` — STEP CLI (Feature R11)
- Read `output.composite` (default `true`). If it is not a bool, call
  `parser.error`. The format table and the `-o` extension rule do not change.
- Add `"volume_count": len(gmsh.model.getEntities(3))` to the stats dict of
  `GmshMesher`. The CLI reads it from the stats of `create_mesh` and does not
  import Gmsh. The current stats keys do not change.
- When `composite` is true and `volume_count > 1`, the `xml` and `json`
  formats use the composite save methods; else they use the single ones. All
  four take the same arguments. On a `ValueError`, finalize the mesher and
  call `parser.error`. The `msh` format does not change.
- Update the module docstring. The `--output` help does not change.

### 7. Current tests to update
Four tests mesh a two-part STEP through `mesh_step_model.py` with
`format: json` and read a single mesh. The composite default changes their
output, so their configs get `composite: false`: `test_edge_container.py`,
`test_edge_refinement.py`, `test_t11_cli_owners.py` and `test_wp_text_io.py`.

The append to `MESH_FILTERS` breaks two tests that check the exact list. Update
them in the same change:
- `tests/test_qt_p1_helpers.py:99` (`test_filter_tables`): the expected list
  becomes `["msh", "meshdata_json", "json", "meshdata_json_composite"]`.
- `tests/test_qt_p2_file_dialogs.py:33` (`test_filters_and_defaults`): the
  expected `nameFilters()` becomes `["Gmsh files (*.msh)",
  "MeshData JSON (*.json)", "Simple JSON (*.json)",
  "MeshData JSON composite (*.json)", f"{ALL_SUPPORTED} (*.msh *.json)"]`.

The work also found a Windows path fault in `tests/test_qt_p2_file_dialogs.py`.
It is not caused by this feature: the HEAD version of the file fails on
Windows too. Qt gives paths with `/`, and five assertions expected
`str(tmp_path / ...)`, which uses `\` on Windows. The new helper `_qt_path()`
compares with `Path.as_posix()`. Only the test changes.

### No change
- The signature and output of `collect()`, `MeshData` and its parts, the
  single XML output,
  the mesher, the resolver, the readers, the viewer
  (Feature Out of scope).

## SOLID check
- **Single responsibility.** `split_by_volume` only partitions data. The JSON
  writer only serializes. `_collect_volume_parts` is the only new Gmsh read.
  The GUI change is one list entry and one condition.
- **Open/closed.** The new format is a new entry in the existing `MESH_FILTERS`
  and `_EXT` registries. `save_mesh` gets one more branch, the same way
  as the other formats. `collect()` keeps its signature and output. Its body
  moves into `_collect_with`, so that `collect_composite` builds the owner
  lookup once.
- **Liskov substitution.** Each child is a normal `MeshData` and serializes to
  a normal leaf dict with `schema: "rsa.mesh"`. Code that reads a single mesh
  can read a child.
- **Interface segregation.** `MeshData` gets no new field. Only the composite
  path uses `VolumePart` and `MeshDataTree`.
- **Dependency inversion.** The split and the writer depend on `MeshData`, not
  on the GUI or on Gmsh (except the one node-set read).

## Codebase touchpoints
- `mesher/export/meshdata.py` — `COMPOSITE_SCHEMA`, `VolumePart`,
  `MeshDataTree`, `_collect_volume_parts`, `split_by_volume`,
  `collect_composite`.
- `mesher/export/meshdata_json_exporter.py` — `_mesh_to_dict`, `_write_json`,
  `save_as_composite_meshdata_json`.
- `mesher/export/__init__.py`, `mesher/__init__.py` — exports.
- `mesher/gmsh_mesher.py` — method and module function.
- `app_core.py` — `save_mesh` branch.
- `gui/file_formats.py`, `gui/main_window.py`, `gui/file_dialogs.py` (docstring).
- `app_cli.py` — `_EXT` entry and docstring.
- `mesher/export/meshdata_xml_exporter.py` — `_mesh_element`, `_write_xml`,
  `save_as_composite_meshdata_xml`.
- `mesh_step_model.py` — `output.composite` flag and save dispatch.
- `mesher/gmsh_mesher.py` — `volume_count` in the mesh stats, and the method
  `save_as_composite_meshdata_xml`.
- `app/tests/test_composite_mesh_export.py` — new (see `Test.md`).
- `app/tests/test_qt_p1_helpers.py`, `app/tests/test_qt_p2_file_dialogs.py`,
  `app/tests/test_qt_p4_mesh_flow.py` — updated or extended (see §7 and
  `Test.md`).

## Build order and verification
1. Write T7 (single mesh unchanged) against the **current** exporter: take
   the expected literal string from the current output. Run T7. It passes.
2. Write T1, T2, T2b and T3 (the split, pure). Run them. They fail.
3. Do §1. Run T1, T2, T2b and T3. They pass.
4. Do §2. Run T7 and the current exporter tests (`test_wp_text_io.py`,
   `test_p1_part_tagging.py`). They pass.
5. Do §3 and §4. Write and run T4–T6, T10 and T12 (end to end through
   `AppCore`).
6. Do §5, §6 and §7. Write and run T8 (CLI), T9 (save-dialog filter) and T11
   (GUI save flow). Run the full suite in the `cadquery` env.
7. Do the manual GUI check (`Test.md`, M1).
