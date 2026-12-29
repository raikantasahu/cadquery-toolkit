# Implementation: Part-specific mesh controls

Status: **shipped** (2026-12-28). Requirements: `Feature.md`.
Tests: `Test.md`.

## Key findings
**A part is a model.** `GmshMesher` already meshes a model of one part, with all
the controls of a `MeshConfig`: the element type, the size, the sag tolerance,
an extrusion and refinements. So each part goes through `GmshMesher.generate` as
its own model with its own `MeshConfig`. The new code copies each mesh out, and
adds it to the full model.

**Gmsh limits the size of a small model.** The default point size in Gmsh is
1/10 of the diagonal of the bounding box, and it is an upper limit. In a session
with one small part, this limit is below `elementSize`:

| Hertz sphere (diagonal 17.3), tet4, elements | With the limit | Limit off | Next to a large part |
|---|---|---|---|
| Size 3 | 663 | 192 | 192 |
| Size 5, sag tolerance 0.01 | 663 | 161 | 161 |
| Size 8, a refinement at one vertex | 660 | 93 | 102 |

The option `Mesh.MeshSizeFromPoints = 0` removes the limit. The part sessions
must set it (R3).

**Prototype** (2026-12-28, gmsh 4.15.0). Each row is a run on the design below.

| Checked | Result |
|---|---|
| Bolted joint: tet10, hex8 and tet4; hex20, hex27 and tet10; no extrusion | Valid |
| Bolted joint: 2 extruded plates and a tet4 bolt | Valid: 3981 and 4023 Hex8, 717 Tet4 |
| One extruded plate, the others hex8, hex20 or hex27, with and without a sag tolerance | Valid |
| Refinement of one Hertz sphere: tet4, tet10, hex8, hex20, with and without a sag tolerance | Valid. The block does not change |
| An extruded plate, and a bolt with a refined edge (tet4, hex8) | Valid |
| An extruded plate with a hole, refined at a cap vertex or a cap edge, with and without a sag tolerance | Valid: 438 Hex8, and 690 or 2206 with a refinement |
| Cap face by `F{n}` of the part; 2 cubes with the cap face on the contact | Valid |
| Foreign NIST STEP part next to an extruded box | 256 of 256 vertices give a container |
| 30 copies of one plate, tet4 | 1.5 s (1.4 s with the current path) |
| An extruded part with 2 solids | One solid has no mesh. Hence the check in R8 |

A size much larger than the part (a pin of radius 1 with size 3 or more) can make
Gmsh fail, or give no elements. The current path has the same limit.

## Component changes

### 1. `mesher/identity_owners.py` — tags of a part
Add:

```python
def find_entity_tags(leaf, compound) -> Dict[Tuple[int, int], int]:
    """``(dim, index in the part's own map) -> tag`` in the open session."""
```

- `compound` is the compound that the open session imported.
- Dimensions 1 to 3: look up each shape of `_maps(leaf.shape)` in
  `_maps(compound)` with `_find_tag`.
- Dimension 0: use `_find_vertex_tags([leaf], whole)`, because some STEP files
  give Gmsh another vertex order. A vertex on no edge maps by its index, as in
  `build_owner_map`.
- Compare each shape with its Gmsh entity by `_check` (centre and measure), as
  `build_owner_map` does. A numbering difference then stops the run. All the
  entities of the seven test models pass, in less than 0.1 s for each model.
- Raise `IdentityOwnerError` when two indexes give one tag.

`build_owner_map` does not change. It looks up only the shapes that an owner
names.

### 2. `mesher/part_meshing.py` — new module
It has one responsibility: mesh each part alone, and put the meshes together.

```python
@dataclass
class EntityMesh:
    """The mesh of one entity: its own nodes and its elements by type."""
    dim: int
    index: int                 # in the part's own map
    node_ids: np.ndarray
    coords: np.ndarray
    elements: List[Tuple[int, np.ndarray]]   # (Gmsh type, flat node ids)

@dataclass
class PartMesh:
    path: Tuple[int, ...]
    entities: List[EntityMesh]
    warning: Optional[str]

def build_part_meshes(model, config) -> List[PartMesh]
def add_part_meshes(part_meshes, leaves, compound) -> None
```

- **`build_part_meshes(model, config)`** runs with no open Gmsh session.
  1. `leaves = list_model_leaves(model)`. Raise `MeshValidationError` for a key
     of `config.part_configs` that is not a leaf path.
  2. Before the first mesh, check each part that has an extrusion. Its shape
     must have exactly one solid, and no face outside that solid. Else raise
     `MeshValidationError`.
  3. For each leaf, take `config.part_configs[path]`. For a part with no entry,
     take `dataclasses.replace(config, part_configs={})`.
  4. Run `_PartMesher(cq.Shape.cast(leaf.shape)).generate(part_config)`. The
     shape is already placed in the model frame, so a centroid or a refinement
     anchor needs no transform.
  5. Read the mesh with `_read_part_mesh`. Always call `finalize()`.
  6. Put one `except Exception as e` around the steps 4 and 5 of a part, and
     raise `MeshValidationError(f"part {list(path)}: {e}") from e`. The catch
     is broad because the error types differ: a bad `F{n}` gives
     `MeshValidationError`, a bad cap centroid gives `EntityResolutionError` (a
     `RuntimeError`), the tag map gives `IdentityOwnerError`, and Gmsh raises
     plain `Exception`. The CLI already catches `MeshValidationError`.
- **`_PartMesher(GmshMesher)`** corrects two size limits for a part session. The
  base class does not change, so a model of one part gets the same mesh as
  today. It overrides:
  - `_import_geometry`: call the base method, and then set
    `Mesh.MeshSizeFromPoints` to 0 (R3);
  - `_apply_refinement_fields`: call the base method, and then correct the lower
    limit of the size (R5). With a sag tolerance, the base class sets
    `Mesh.CharacteristicLengthMin` to 5 % of `elementSize`. This limit protects
    the run from a very fine mesh on small fillets, but it also stops a smaller
    `fine_size`. The option applies to the full session, so a lower value alone
    makes each small fillet very fine, and the run can fail to finish.
    1. Read the limit. If no `fine_size` is below it, stop here.
    2. Set `CharacteristicLengthMin` to the smallest `fine_size`.
    3. Set a size callback, as `part_sizes.py` does. It returns
       `min(max(lc, limit), ramp)`. `lc` is the size from Gmsh. `ramp` is the
       smallest value of the refinements at that point: `fine_size` at the
       anchor, and a linear change to `element_size` at `radius`. Outside
       `radius`, a refinement has no value.
    4. The distance to an anchor is the distance to the nearest anchor point. An
       edge gives points along its curve, as many as the `sampling` value of
       `_resolve_edge_refine_targets`.

    | Tet4, size 8, sag tolerance 0.01 | No refinement | With a refinement |
    |---|---|---|
    | Box with fillets of radius 0.3, a corner with `fineSize` 0.1 | 93070 elements, 2.9 s | 98567 elements, 3.5 s |
    | The same, with a lower option value and no callback | | Not complete after 110 s |
    | The bolt, an edge with `fineSize` 0.15 | | Edge length 0.18 (0.40 with the base limit) |

    **Cost:** the callback compares each point with all the anchor points. A
    refinement of a long edge with a small `fineSize` is thus slow. Example: an
    edge of 200 with `fineSize` 0.3 takes about 20 s, and 1 s with no sag
    tolerance (no callback). With `fineSize` 0.15, it takes about 60 s. Do not
    return `lc` early when it is above the limit: this changes the mesh.
- **`_read_part_mesh`** gets the nodes and the elements of each entity
  (`getNodes(dim, tag)` gives only the entity's own nodes). It turns each tag
  into an index with the inverse of `find_entity_tags`. An entity that has a
  mesh but no index raises `MeshValidationError`. A volume with no 3D elements
  also raises it: the size is too large for the solid. The check is for each
  volume, because a part can have two or more solids.
- **`add_part_meshes`** runs in the open session of the full model.
  1. For each part, get `find_entity_tags(leaf, compound)`. Raise
     `MeshValidationError` for an `IdentityOwnerError`, and when two parts give
     one tag.
  2. Give the nodes and the elements new ids, in leaf order, with no gaps.
  3. Add all the nodes of the part with `addNodes`, and then its elements with
     `addElementsByType`. An element can use nodes of a lower entity.

`part_meshing.py` imports `GmshMesher` at the top. `gmsh_mesher.py` imports
`part_meshing` inside `generate`, as it does for `extruded_hex`.

### 3. `mesher/gmsh_mesher.py` — config and dispatch
- `MeshConfig` gets `part_configs: Dict[Tuple[int, ...], MeshConfig]`, empty by
  default. `create_mesh` gets the same optional argument.
- `generate(config)`:
  1. If `part_configs` is set, refuse `extrusion`, `refinements` and
     `part_sizes` on the same config with `MeshValidationError`. The message
     points to the part entries. Then call
     `build_part_meshes(self.cq_object, config)`. This comes before
     `gmsh.initialize()`, because one process has one Gmsh session.
  2. Open the session, as today.
  3. With part meshes: call the new method `_merge_part_meshes(part_meshes)`.
     It sets the terminal option, adds the model, calls `_import_geometry()`
     and `add_part_meshes(...)`, and returns the statistics. Without part
     meshes: call `_run_generate`, unchanged.
- The statistics of the merged mesh come from `_collect_mesh_info()` with no
  mesh type, because one type is not expected for all the parts. The warnings
  of the parts go into `stats["warning"]`, one line for each part, with the
  part path.
- The hex validity check has run in each part session, so the merged mesh does
  not repeat it.
- `_run_generate`: remove the refusal of an extrusion with refinements, and pass
  the refinements to `_generate_extruded`.
- Split `_apply_refinement_fields`: the new `_build_refinement_fields` returns
  the field tags of the specs, and `_apply_refinement_fields` combines them, as
  today.
- Move the choice between the edge and the point anchor out of
  `_build_refinement_field` into `_resolve_refine_targets(spec)`.
- `_generate_extruded` builds the fields with `_build_refinement_fields`, and
  gives them to `ExtrudedHexBuilder` with the anchor entities of each spec
  (from `_resolve_refine_targets`).
- Correct the docstrings of `GmshMesher.generate`, `RefinementSpec` and
  `MeshConfig.refinements`. They say that a refinement does not work with an
  extrusion.

### 4. `mesher/extruded_hex.py` — refinement of the cap (R6)
- `ExtrudedHexBuilder` gets two optional arguments, both empty by default:
  `refinement_fields` (Gmsh field tags) and `anchors` (one list of `(dim, tag)`
  for each field).
- `build` checks each anchor list. At least one of its entities, or a point on
  the boundary of one, must be an edge or a vertex of the cap face. Else raise
  `MeshValidationError`: the refinement must touch the cap face.
- Rename `_apply_cap_sag_field` to `_build_cap_sag_field`. It returns its field
  tag, or `None` when no cap edge is curved. It does not set the background
  field.
- `build` sets the background field: no field, the one field, or a `Min` field
  of all of them. It sets `Mesh.CharacteristicLengthMin` to 0 when there is a
  sag tolerance or a refinement. With no refinement, the calls to Gmsh are the
  same as today.

### 5. `mesh_step_model.py` — config
- Move the code that reads `mesh.extrusion` out of `main` into
  `_parse_extrusion(extrusion_cfg, what, parser) -> ExtrusionSpec`. `what` is
  the config name for the messages. The check that `elementType` is `hex8`
  stays in `main`. `_parse_extrusion` stops when the value is not a mapping, and
  when a number in `capFace`, `capFaceArea` or `numLayers` is not a number
  (today a traceback, also for `mesh.extrusion`). `main` still skips an empty
  `mesh.extrusion`, as today.
- `main`: remove the refusal of `mesh.extrusion` with a refinement (R6).
- `_parse_refinements(mesh_cfg, parser, prefix="mesh.")`: `prefix` replaces
  `mesh.` in the messages. A part entry gives `mesh.parts, part [i, j]: `. No
  other change.
- `_parse_part_sizes`: an unknown key in an entry stops the run. The messages of
  an entry, also those of `parse_mesh_basics`, start with
  `mesh.parts, part [i, j]: `. For this, give `parse_mesh_basics` an `error`
  function that adds the text. An `elementSize` or a `relativeSagTolerance` that
  is not a number stops with a message too.
- Add `_parse_part_configs(mesh_cfg, part_sizes, parser)`. It returns one
  `MeshConfig` for each entry of `mesh.parts`:
  - the size and the sag tolerance come from the `PartSize` of the entry;
  - the element type comes from `parse_mesh_basics({**mesh_cfg, **entry}, ...)`.
    With an `extrusion` in the entry, it is `HEX8`, and an `elementType` in the
    entry other than `hex8` stops the run;
  - the extrusion comes from `_parse_extrusion`, for an entry with that key;
  - the refinements come from `_parse_refinements` on a dictionary that holds
    only the `localRefinement` of the entry. Then
    `dataclasses.replace(spec, scope="contact")`: in a session with one part,
    this scope means "all the solids of the part". The scope `local` would
    select only one solid of a part with two solids.
  - Read `extrusion` and `localRefinement` from the entry only, never from
    `mesh_cfg`. An empty value of one of them, and an unknown key in one of them
    (also `part` in a refinement), stop the run. The global blocks do not get
    this check.
- Add `_needs_part_meshing(part_configs, mesh_type) -> bool`: true when a config
  has an extrusion or a refinement, or another element type than `mesh_type`
  (R7).
- In `main`:
  - When it is true: stop if `mesh.extrusion`, `mesh.localRefinement` or
    `mesh.contactRefinement` is set. Do this before the `hex8` check, because
    that check gives the wrong advice here. Then pass `part_configs` and no
    `part_sizes` to `create_mesh`.
  - Else pass `part_sizes`, as today.
- Update the module docstring.

### 6. Documents
- `README.md`: add `mesh.parts` with the new keys after the `mesh.extrusion`
  block.
- `docs/BACKLOG.md`: remove the item when the feature is done.

### No change
`part_sizes.py`, the normal mesh path, the exporters, `app_core.py`,
`app_cli.py` and the GUI. One effect reaches `app_cli.py`: a config with an
extrusion and a refinement gives a mesh, not an error. The GUI already ignores
the refinements of an extruded mesh.

## Options and SOLID check
| | A: a part is a model with its own `MeshConfig` (chosen) | B: extend `PartSize` with each control, and branch in `_run_generate` |
|---|---|---|
| Single responsibility | Meets: `part_meshing.py` splits and merges; `generate` meshes one model | Breaks: `_run_generate` also mixes methods |
| Open/closed | Meets: each control of a part is already a field of `MeshConfig` | Breaks: each control needs a new branch |
| Liskov substitution | Meets: a part config and a model config are one type with one meaning. `_PartMesher` keeps the contract of `GmshMesher` | Breaks: a control means one thing for a model and another for a part |
| Interface segregation | The size limit is not an option in `MeshConfig`, because only the part sessions need it. One cost: `part_configs` inside a part config has no use | Breaks: the size code would see all the controls |
| Dependency inversion | Meets: the merge depends on entity meshes, not on a mesh method | Breaks: the mesher depends on the details of each control |

Option B also cannot give two element types, because the type is a Gmsh option
of the full model.

`part_sizes` stays next to `part_configs`. A run with only sizes must keep its
output exactly (R7), and a part meshed alone can differ by a few elements.

## Build order and verification
1. `find_entity_tags` → verify: T1.
2. `part_meshing.py`, `MeshConfig.part_configs` and the dispatch → verify: T2
   to T6, T8 and T9.
3. The refinement of an extruded cap → verify: T7.
4. The CLI → verify: T10 and T11.
5. The full suite and the comparison with HEAD → verify: T12.
6. The documents.
