# Implementation: Part-specific mesh controls in the GUI

Status: **built** (2026-12-29). Requirements: `Feature.md`. Tests: `Test.md`.

## Key findings
- `create_mesh` accepts `part_configs`: component path → `MeshConfig`. A part
  with no entry uses the global config. The mesher refuses `part_configs`
  together with a global extrusion or refinement, so the app must put the global
  ones into the configs of the parts (D6).
- **Part order.** The parts of `create_polydatas_per_part` and the leaves of
  `list_model_leaves` have the same order in all the assemblies of the registry,
  in the showcase STEP file and in the NIST files. One case needs care: a leaf
  with no faces has no part label (NIST `ctc_01`, leaf 1). So part `i` is leaf
  `i` of **the leaves with faces**.
- **Prototype** (2026-12-29), each run valid:

  | Model | Part configs | Cells |
  |---|---|---|
  | Hertz sphere, size 4 | sphere tet10, block tet4 | 75 and 2587 |
  | The same, with the contact vertex refinement on both parts | | 281 and 2859 |
  | Hertz cylinder, size 4 | cylinder tet10, block tet4 | 202 and 1658 |
  | The same, with the contact edge refinement on both parts | | 1190 and 2774 |
  | Bolted joint, size 5 | bottom plate extruded, 3 layers; others tet4 | 4017 Hex8, 2613 and 717 Tet4 |

- `find_anchor_for_pick` gives the part of a vertex, but not of a face or an
  edge.

## Data
The settings dict of the Create Mesh dialog holds `{part index: controls}` in
`'parts'`, and the selected row in `'selected_part'`. A key that is absent means "same as
all parts". An empty dict is not stored.

```python
{0: {"extrusion": {"cap_face": "F4", "num_layers": 3}},
 2: {"mesh_type": "tet10", "element_size": 1.5,
     "relative_sag_tolerance": 0.01,
     "refinements": [{"scope": "local", "vertex_pid": "V9", "vertex_label": "…",
                      "fine_size": 0.5, "radius": 2.0}]}}
```

A refinement has the shape of a global region, so `RegionTable` and
`_build_refinements` work on it. The window gives the settings dict to
`AppCore.mesh`, which reads `config["parts"]`.

## Component changes

### 1. `model/tessellation.py` — the part of a pick
Add `find_part_of_pick(data, pid) -> Optional[int]`: the index of the part that
owns a face, vertex or edge id. The window calls it through a thin method of
`AppCore`, next to `find_face_anchor`. The anchors of `find_anchor_for_pick` do not
change, because the resolver reads their keys.

### 2. `part_controls.py` — new module, no GUI and no Gmsh session
One responsibility: resolve the overrides (R7).

```python
def list_part_leaves(model, count) -> List[Leaf]
def build_part_configs(defaults: MeshConfig, controls: Dict[int, PartControls],
                       leaves, extrusion_part=None) -> Dict[path, MeshConfig]
def has_anchor(leaf, spec) -> bool
```

- **`list_part_leaves`** gives the leaves with one or more faces.
  When their number is not `count` (the number of part labels), it raises an
  error, because a control could then go to the wrong part.
- **`build_part_configs`** makes one full `MeshConfig` for **each** part:
  1. type, size, sag tolerance: the own value or the global value;
  2. extrusion: the own one. Else the global one, when its cap face is on the
     part and the own type is absent or hex8. A part with an extrusion gets HEX8;
  3. refinements: the own list. Else none, when the part has an extrusion. Else
     the global local ones of this part, and the global contact ones for which
     `has_anchor` is true.

  It changes each refinement, own or global, to `scope="contact"` with no
  `part_index`, as the STEP CLI does: the part is alone in its session.
- **`has_anchor`** compares with the CAD shape of the leaf. A vertex anchor needs
  a vertex of the part within the tolerance. An edge anchor needs one edge that
  is within the tolerance of all the samples. The edge can be longer than the
  picked edge: `GeometricResolver.resolve_edge` has the same rule, so a long
  block edge at a short contact line is refined, as today. Do not compare
  lengths: the samples of a full circle give a length that is 10 % too small.
- **Tolerance:** 1e-4 of the diagonal of the **part**. It must be smaller than
  the tolerance of the resolver in the part session (up to 1e-2 of the same
  diagonal). Else `has_anchor` could accept an anchor that the session then
  refuses. A gap between two parts that is larger than this is not a contact.
- When `has_anchor` is false for every part, `build_part_configs` raises an error
  that names the refinement. This is a check on the tolerance, because the anchor
  is a picked entity. A part that ignores the refinement (own list or extrusion)
  still counts as a part with the anchor.

The part of a global extrusion and of a global local refinement comes from
`find_part_of_pick`.

### 3. `app_core.py`
- `mesh(config)`: with no `config["parts"]`, no change (R8). Else build the specs
  as today, call `build_part_configs`, and call `create_mesh` with
  `part_configs` and with no global extrusion or refinement.
- `_build_extrusion` and `_build_refinements` also build the specs of a part. Their
  output does not change. `build_part_configs` resets the scope.
- Put the part names into the messages (R10): in the text of a
  `MeshValidationError` and in `stats["warning"]`, replace each component path of
  the model (`[2]`) by the part label (`'bolt-1'`). Replace it only after `part `,
  `parts ` or `and `, because other messages print lists of Gmsh tags.

### 4. `gui/part_settings.py` — new module
- **`PartSettingsDialog`**: the dialog of R4 for one part. It uses `RegionTable`,
  `add_labeled_row` and `build_double_spin` of `gui/mesh_settings.py`. These two
  helpers lose their underscore, because a second module now imports them.
- **`ask_part_settings(parent, label, controls, defaults)`** gives the controls and an
  action: `ok`, `pick_cap`, `add_vertex` or `add_edge`, or None on Cancel. It has
  the round-trip pattern of `ask_mesh_settings`.
- `done()` calls `commit_open_editor()` of the table, as `MeshSettingsDialog.done`
  does. Else a size that the user still types is lost.
- Between two round trips, the extrusion can be on with `cap_face` None. This
  state stays in the loop, because OK is off.
- OK is off while the extrusion is on and has no cap face (R9).
- The scope column of `RegionTable` is hidden, because each region is local.

### 5. `gui/mesh_settings.py` — the Part Settings tab
- `MeshSettingsDialog` and `ask_mesh_settings` get an optional `part_labels`. The
  controls come in `initial`. The dialog works on a copy of them. It
  adds the tab for two or more labels.
- New result codes and actions: `edit_part` and `pick_part`. The result has
  `'parts'` and `'selected_part'`.
- `PartTable` has a row for each key of its controls, also for an empty one.
- "Add Part" and "Remove Part" change the table in the open dialog. They need no round trip.
- Correct the module docstring: it points to a plan document that does not exist.
- The text of a row comes from a function with no Qt, `build_part_row(label,
  controls)`, in `gui/refinements.py`, next to `convert_region_to_row`.

### 6. `gui/entity_picker.py` and `viewer/model_viewer.py` — one part only
`pick_entities` and `set_mesh_from_dict` get `only_part=None`. With an index, the
viewer keeps only that part in `_parts`. The ids do not change, because they are
numbered before the filter.

### 7. `gui/main_window.py`
- No new state: the controls are in `_mesh_settings`. `_invalidate_selections`
  already removes it (R11).
- **Before the loop,** call `_get_current_model_data()` and stop when it is None.
  Then read `AppCore.get_part_labels()`. Today the window syncs the model only
  after the loop, so the labels would be None at the first use, or those of the
  last model.
- The loop stores `_mesh_settings` only at OK, so Cancel discards the changes (R4).
- The Create Mesh loop handles two more actions:
  - `pick_part`: `pick_entities(kind="face", title="Pick Part")`, then
    `find_part_of_pick`. The dialog opens again with a row for that part, selected;
  - `edit_part`: a new method `_edit_part_controls(part, label, mesh_config)` with its
    own loop of dialog and picker. It gives the controls of all the parts,
    unchanged on Cancel. Only
    these pickers use `only_part`; the calls of the global pickers do not change.
    Then the mesh dialog opens again on the Part Settings tab.
- After an error, the next Create Mesh has the values again, as today (R10).

## SOLID check
- **Single responsibility:** the overrides are in one module without GUI. The
  dialogs only collect values.
- **Open/closed:** the mesher does not change. A new part control needs a field in
  the part dialog and a line in `build_part_configs`.
- **Interface segregation:** `only_part` and the two new dialog arguments are
  optional, so the current callers do not change.
- **Dependency inversion:** the GUI gives plain data to `AppCore`. It knows no
  component path and no `MeshConfig`.

## Phases
1. `find_part_of_pick`, `part_controls.py`, `app_core.py` → T1 to T5.
2. `only_part` in the picker → T6.
3. The part dialog, the Part Settings tab and the window loop → T7 to T9.
4. README, backlog, and the manual check M1.
