# Feature: Part-specific mesh controls

Status: **shipped** (2026-12-28). See `Implementation.md` for the
design and `Test.md` for the verification.

## Summary
Each part of an assembly can have its own mesh controls: the element type, the
element size, the sag tolerance, an extrusion (extruded hex) and local
refinements. The controls do not depend on each other. The STEP CLI
(`mesh_step_model.py`) reads them from the entry of the part in `mesh.parts`.

```yaml
mesh:
  elementType: tet4            # the value for a part that does not set its own
  elementSize: 5.0
  parts:
    - part: [0]                # component index path, as today
      elementSize: 4.0         # as today
      extrusion:               # new: this part is extruded hex8
        capFace: [-40.59, 0, 6]   # centroid in the model frame, or F{n}
        numLayers: 3
    - part: [1]
      elementType: hex8        # new: no extrusion is necessary
      relativeSagTolerance: 0.01
    - part: [2]
      elementType: tet10
      localRefinement:         # new: one entry, or a list
        at: [0, 0, 12]         # a vertex, or samples: [[x,y,z], ...] on an edge
        fineSize: 0.5
        radius: 4.0
```

## Why this is needed
The first driver is extruded hex meshes for specific parts of an assembly. The
parts of an assembly also differ in size, shape and role, so each part needs its
own element type, size and refinement, with or without an extrusion.

Today a part entry holds only a size and a sag tolerance:
- **The element type is global.** An `elementType` in an entry has no effect
  and gives no message.
- **The refinement is global.** The mesher refuses it when a part has its own
  size.
- **The extrusion is global.** It meshes only the part that holds the cap face.
  A single-mesh save then writes an incomplete file, and a composite save fails.

## Requirements (behavior)
- **R1 — Controls of a part.** An entry of `mesh.parts` accepts these keys, each
  one optional: `elementType`, `elementSize`, `relativeSagTolerance`,
  `extrusion` and `localRefinement`. An absent `elementType`, `elementSize` or
  `relativeSagTolerance` takes the `mesh` value. All combinations work, except
  the ones that R8 names.
- **R2 — Element type.** A part gets the element type of its entry, with or
  without an extrusion in the run. One run can hold more than one element type.
  An extruded part gets Hex8 (and Wedge6 where the cap mesh has triangles, as
  today). Its entry can omit `elementType` or set `hex8`.
- **R3 — Element size.** A part gets the size and the sag tolerance of its
  entry. The size of the part and the other parts do not change the element
  size. (Gmsh limits the element size to 1/10 of the diagonal of the model. This
  limit must not make a small part finer than its entry asks.)
- **R4 — Extrusion.** `extrusion: {capFace, numLayers, capFaceArea}` has the
  same keys and rules as `mesh.extrusion`. Two or more parts can have one.
  `capFace` is a centroid `[x, y, z]` in the model frame, or an id `F{n}`: the
  face id of that part, as in an `owners` entry with `part` and `id`. Only the
  faces of that part are searched. Thus a cap face on a contact works.
- **R5 — Local refinement.** `localRefinement` has the same keys as
  `mesh.localRefinement`, but no `part` key. It changes the mesh of that part
  only. The anchor is a vertex or an edge of that part, in the model frame. The
  size goes from `fineSize` at the anchor to the part's own `elementSize` at
  `radius`. A part can have two or more refinements. A sag tolerance on the same
  part does not limit `fineSize`. The refinement does not change the size of
  small fillets and holes outside `radius`. A hex type gives elements of about
  half of `fineSize`, because it divides each tet into hexes. As today, a strong
  refinement of a hex type can fail the validity check (R8).
- **R6 — Refinement of an extruded part.** The refinement changes the cap mesh,
  and the sweep copies it through all the layers. `numLayers` does not change.
  The anchor must touch the cap face: a vertex or an edge of the cap, or an edge
  that ends on it. This also works for the global `mesh.extrusion`.
- **R7 — No change for the current configs.** A run uses the current code path,
  with the same output, when no entry has an `extrusion`, a `localRefinement`,
  or an `elementType` that differs from `mesh.elementType`. Else each part is
  meshed alone. A part with no entry then uses the `mesh` values. The parts
  share no nodes, as today. One exception: an unknown key in an entry, which has
  no effect today, now stops the run (R8).
- **R8 — Loud errors.** The run stops with a message, and writes no file, when:
  - a part path is not in the model;
  - an entry has an `extrusion` and an `elementType` other than `hex8`;
  - an extrusion fails (a bad cap face, a part that is not a prism);
  - an extruded part is not exactly one solid with no free faces. With two
    solids, the extrusion would mesh only one. With a free face, `F{n}` could
    name another face than the converter does;
  - a refinement anchor is not on the part, or does not touch the cap face of an
    extruded part;
  - `extrusion` or `localRefinement` is present but is empty or malformed;
  - an entry has a key that is not `part` or a key of R1 (for example
    `contactRefinement`, or a typing error), or a `part` key in its
    `localRefinement`;
  - the `extrusion` or a `localRefinement` of an entry has an unknown key (for
    example `numLayer`);
  - the hex validity check of a part fails;
  - a solid of a part gets no 3D elements (Gmsh gives no error for this when the
    size is much larger than the solid);
  - a part has no geometry (Gmsh cannot mesh an empty part alone);
  - two parts share one CAD face, edge or vertex, because it would get two
    meshes;
  - a run that meshes each part alone (R7) also has the global
    `mesh.extrusion`, `mesh.localRefinement` or `mesh.contactRefinement`. The
    message tells the user to put the control into the part entries.

  A message about one part names its component path.
- **R9 — Output.** The merged mesh goes to all current outputs: the single and
  composite XML and JSON, and `.msh`. The owners resolve as today.

## Out of scope
- **The GUI, `app_core` and `app_cli`.** *(The GUI and `app_core`: done later, in
  `Part-Mesh-Controls-GUI`.)* `mesh.parts` exists only in the STEP
  CLI. RSA uses this CLI.
- **A contact refinement together with part controls.** To refine both sides of
  a contact, give each of the two parts a `localRefinement` at the contact.
- **New anchor types.** A face anchor and an id anchor (`V{n}`, `E{n}`) are not
  in this feature.
- **The size limit of 1/10 of the diagonal for a model of one part.** Today it
  makes a single part finer than `elementSize` when the size is large, and it
  makes the full part fine when a refinement or a sag tolerance is set. A
  correction would change the current meshes, so it needs its own decision.
- **The lower limit of `fineSize` in the global refinement.** With a sag
  tolerance, the global `mesh.localRefinement` and `mesh.contactRefinement` do
  not go below 5 % of `elementSize`. The current path keeps this fault, because
  a correction changes the current meshes.
- **A global `localRefinement` with a global extrusion in an assembly.** At a
  contact, the anchor can select the vertex of the other part, and the check of
  R6 then stops the run. The `part` key in the refinement selects the part. Such
  a run gives an incomplete mesh today, so use the part entries.
- **Hex20 extrusion, and conformal (shared-node) meshes.**
- **The RSA side.** RSA writes only sizes in `parts` today, and it refuses an
  Assembly with two element types. Its own backlog items can use this feature.

## Decisions
| # | Decision | Reason | By |
|---|---|---|---|
| D1 | Infrastructure first, then the controls that use it. | The infrastructure is the same for all the controls. | User, 2026-12-28 |
| D2 | A Gmsh session holds one part only. | Gmsh cannot mesh one part in place and keep the others. The element type is a Gmsh option of the full model. A second extrusion in one session crashes Gmsh. | User, 2026-12-28 |
| D3 | A part can have its own element type and element size, with or without an extrusion. | The parts of an assembly differ. | User, 2026-12-28 |
| D4 | A part can have its own local refinements. | A part can need a fine mesh at one location only. | User, 2026-12-28 |
| D5 | An extruded part can also have local refinements, in the plane of the cap (R6). | D4 is for each part, and the extrusion is the first driver. The mesher refuses it today, so this needs a small change in the extrusion code. | Proposed |
| D6 | Two touching parts mesh their contact faces alone. | The meshes are non-conformal already. | Proposed |
| D7 | When one part needs its own method, all the parts are meshed alone. | One rule is simpler than two groups. With R3, the other parts get almost the same mesh as today (the tet4 bolt: 717 elements, and 718 today). | Follows from D2 |
| D8 | An `elementType` that is equal to the global one does not change the path. | A redundant key must not change the output. | Proposed |

## Success criteria (behavioral)
- The bolted lap joint gives one valid composite file with an extruded plate, a
  hex8 plate and a tet10 bolt with a refined edge.
- Two cubes in contact can both use the contact face as the cap face.
- A small part with its own size gets the same mesh, with or without a large
  part next to it.
- The current test suite passes with no change to an expected value. The flaky
  test in `Test.md` T12 is the one exception.

## Review record
2026-12-28: 5 reviews by sub-agents. The scope changed after review 2 (D3 to
D5). Review 5 built the plan in a scratch copy, ran T1 to T12 there, and found no
significant issue.

| Review | Significant finding | Change |
|---|---|---|
| 1 | A bad cap-face centroid would give a traceback with no part path. | `build_part_meshes` turns each error of a part into a `MeshValidationError` with the part path. |
| 2 | None. | |
| 3 | A sag tolerance limits `fineSize` to 5 % of `elementSize`, with no message. | The part sessions correct the lower limit (R5). |
| 3 | A part with two solids passes when one solid gets no elements. | The check is for each volume. |
| 4 | The correction from review 3 made all small fillets very fine. One run did not finish. | A size callback keeps the limit for the curvature, and applies the refinement only inside `radius`. |
| 5 | None. | |

The author found one more fault, between reviews 2 and 3: Gmsh makes a small part
that is alone finer than its size asks (R3).
