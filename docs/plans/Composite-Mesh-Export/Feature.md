# Feature: Export an assembly mesh as a single mesh or as a composite mesh

Status: **shipped** (2026-12-17) — GUI, `app_cli` and `mesh_step_model.py`
(R11); verified per `Test.md` (all new tests pass, M1 passed). Code reviewed
three times, and R11 (the STEP CLI) once more. See `Implementation.md` for the design and
`Test.md` for the verification.

## Summary
When the user saves the mesh of an **assembly**, let the user select one of two
output shapes:

- **Single mesh.** One MeshData with one node list and one fragment for each
  part. This is the current "MeshData JSON" output. It does not change.
- **Composite mesh.** One JSON file with a root and one child MeshData for each
  part. Each child holds only the nodes, elements, boundary edges, boundary
  faces and entity containers of its part.

## Why this is needed
RSA models an assembly mesh as a **composite**: a root `Mesh` with one child
`Mesh` for each part (`RSA.Applications/docs/plans/mesh/Add-GmshAdapter.md`,
Phase 2, and the "Ordered relationships for composite mesh" decision). The
current single-mesh file puts all parts into one node list. A consumer that
wants one mesh for each part must split the file itself. The composite file
gives the consumer that split directly.

The FE solver format plan already describes a composite file
(`RSA.FESolver/docs/plans/Support-RSA-Mesh-Format/Feature.md`, the paragraph
on composite files). The root has its own top-level `schema` string. The root
has a `children` array of leaf-shaped subtrees. That plan leaves the schema
name to a later plan.

**No current reader accepts a composite file.** *(The app viewer reads it since
2026-12-29.)*
- The FE solver dispatcher rejects the root schema `rsa.composite_mesh` with
  its "unknown schema" error. Thus the `children` check in `reader_rsa.py`
  (which rejects `children` under `rsa.mesh`) is never reached.
- The RSA `MeshJsonReader` requires `nodes` at the root.

Thus the composite format of this feature is **provisional**. A reader plan
can accept it or change it.

The single mesh stays available, because the current consumers read it.

## Requirements (behavior)

- **R1 — Two options in the save dialog.** The Save Mesh dialog shows a new
  file type "MeshData JSON composite (*.json)" in addition to the current
  "MeshData JSON (*.json)". The user selects the output shape through the file
  type.

- **R2 — Single mesh does not change.** The "MeshData JSON" output for an
  assembly and for a part is the same as before this feature, byte for byte.

- **R3 — Composite file shape.** The composite file is one JSON object:
  - The root has `schema`, `version`, `id`, `owner` and `children`. The root
    `schema` is `"rsa.composite_mesh"`, not `"rsa.mesh"`. The root has no
    `nodes`, `fragments`, `boundaryEdges`, `boundaryFaces` or
    `meshEntityContainers`.
  - `children` is a list with one entry for each part (Gmsh volume), in Gmsh
    volume order.
  - Each child is a complete MeshData leaf object, with the same fields as a
    single-mesh file (`schema: "rsa.mesh"`, `version`, `id`, `owner`, `nodes`,
    `fragments`, `boundaryEdges`, `boundaryFaces`, `meshEntityContainers`).

- **R4 — Each child holds only its part.** A child holds:
  - the nodes of its part,
  - the fragments of its part,
  - the boundary edges and boundary faces whose nodes are all in its part,
  - the entity containers whose nodes are all in its part.

  Every node, fragment, boundary edge, boundary face and container of the
  single mesh is in exactly one child. The composite loses no data and repeats
  no data. Where two parts touch, each part has its own curves and surfaces.
  An edge owner on the contact line gives one container on each of the two
  parts (`Edge-MeshEntityContainer` R3). Each of these containers is in the child of
  its own part. This feature makes no claim about face owners on a contact
  face.

- **R5 — Ids.** *(Changed by `Nested-Composite-Mesh` R6 and R7, 2026-12-18:
  each leaf now has local ids 1..n, and a nested tree gets mesh ids in
  depth-first pre-order.)*
  - Node, element, boundary-edge and boundary-face ids keep their global values
    from the single mesh. Thus an id is unique in the full file.
  - The root has the id that the caller gives (default 1, and the app always
    uses 1). The children have the ids root+1 to root+N, in volume order.
    Thus with the default, the children have the ids 2 to N+1.
  - No current consumer reads these mesh ids. RSA makes its own entity ids on
    import. The rule only makes the ids unique in the file.

- **R6 — Owners.**
  - The root owner is the model name (the same owner that the single mesh uses).
  - The child owner is the part owner of its volume, with the same rule that
    names the fragments: the resolved part label, or the fallback `part_{n}`
    label.
  - Two children must not have the same owner. If two volumes have the same
    owner, the export fails with an error that names the two volume tags and
    the owner. A consumer can then key the children by owner.
  - Fragment and container owners do not change.

- **R7 — A part gives one child.** For a model with one solid, the composite
  file has one child. The composite option does not change with the model type.

- **R8 — Loud on a shared node.** The split requires that no two parts share a
  node. The current mesher meshes the parts non-conformally, so this is true
  now. A check confirmed this on two assemblies (see `Implementation.md`, Key
  finding). The export fails with an error that names the item in these cases:
  - a node is in more than one part,
  - a fragment, boundary edge, boundary face or container has nodes in more
    than one part,
  - an item has a node that is in no part.

  The export does not write a wrong file.

- **R9 — Loud on an empty item or an empty part.** The export fails with an
  error that names the item or the part in these cases:
  - an item (a fragment, a boundary edge, a boundary face or a container) has
    no nodes,
  - a part (volume) has no nodes or no fragments.

  An empty item fits every part, so the split cannot place it. An empty child
  is not a valid leaf for the FE solver. Thus the export does not write either.
  In a normal mesh, only a container can be empty.

  This case can occur now. The extruded-hex mesher meshes in 3D only the
  volume with the cap face. It never meshes the other volumes in 3D, and it
  clears their surface, curve and point meshes (`mesher/extruded_hex.py`,
  `_clear_non_cap_mesh`). Nothing stops the extrusion on an assembly. For such
  a mesh, the user can still save the single mesh.

- **R10 — CLI parity for `app_cli`.** `app_cli` accepts
  `output: {format: meshdata_json_composite}` and writes the same composite
  file.

- **R11 — STEP CLI.** *(Changed by `Nested-Composite-Mesh` R9, 2026-12-18:
  an explicit `composite: true` gives a composite with one leaf for a model
  with one volume.)* `mesh_step_model.py` accepts
  `output: {format: json|xml, composite: true|false}`.
  - `composite` applies to `format: json` and `format: xml`, not to `msh`.
    If it is not given, it is
    `true`. Thus a STEP model with two or more parts gives a composite file by
    default. Set `composite: false` to get the single mesh.
  - A model with one Gmsh volume always gives the single mesh. The flag has
    no effect on it, and its output does not change. A part is a Gmsh volume:
    one CAD part made of two separate solids gives two volumes, so it gives a
    composite.
  - A `composite` value that is not `true` or `false` stops the CLI with an
    error. An empty `composite:` (a YAML null) is such a value: it is an
    error, not the default.
  - The `-o` extension sets the format as before.
  - A split error stops the CLI with a non-zero exit and the message.
  - The composite XML has the same shape as the composite JSON: a root
    `<Mesh schema="rsa.composite_mesh" version id owner>` with no `<Nodes>`,
    which holds one full child `<Mesh schema="rsa.mesh">` for each part. No
    RSA reader accepts it yet. The single XML output does not change.

## User-facing scenarios
- **GUI, assembly:** The user meshes the bolted lap joint (two plates and one
  bolt). The user selects Mesh > Save Mesh and the file type
  "MeshData JSON composite". The file has three children: one for each plate
  and one for the bolt.
- **GUI, single mesh:** The user selects "MeshData JSON". The file is the same
  as before.
- **CLI:** An `app_cli` YAML config with
  `output: {format: meshdata_json_composite}` writes the composite file.

## Out of scope
- **Readers.** *(The app viewer reads it since 2026-12-29.)* The app's `meshdata_reader.py`, the FE solver reader
  `reader_rsa.py` and the RSA `MeshJsonReader` do not read the composite file
  in this feature. A reader is a follow-up feature. That plan sets the final
  root schema name.
- **A composite file in the app viewer.** *(Done later, 2026-12-29: the viewer
  reads both shapes.)* The viewer (`model_viewer.py`,
  `visualize.py`) does not know the composite shape. A composite JSON gives
  "JSON file does not look like a CAD model or mesh". A composite XML gives
  `ValueError: MeshData has no nodes`. This feature does not change that. The
  STEP CLI writes a composite by default for a multi-part model (R11), so this
  is a high-priority backlog item (`docs/BACKLOG.md`).
- **MeshData XML in the GUI and `app_cli`.** The Save Mesh dialog does not
  offer XML, so their composite option is for JSON only. Only the STEP CLI
  writes the composite XML (R11).
- **Conformal (shared-node) assembly meshes.** This feature does not change the
  meshing step. RSA Phase 3 (one continuous mesh with shared interface nodes)
  is a separate feature. R8 guards against it.
- **A sub-assembly tree.** *(Done in `Nested-Composite-Mesh`, 2026-12-18.)*
  The children are flat: one level, one child for each
  solid. The app cannot save a nested assembly as MeshData yet, in either
  format. When it can, a nested assembly gives one child for each leaf solid.
- **The `mesh: {instance, sourcePart, id}` child header.** The FE solver format
  plan mentions this header for composite children. The current leaf files do
  not use it. The reader follow-up decides about it.

## Decisions
- **One file with `children`** (user decision, 2026-12-17). Not one file for
  each part and not a manifest file.
- **Single mesh keeps the current output** (user decision, 2026-12-17). It is
  not a conformal mesh.
- **The root has its own schema string, `rsa.composite_mesh`.** The FE solver
  format plan requires a composite to declare its own top-level schema. A
  `children` list under `rsa.mesh` is the case that it calls misdeclared. The
  name is provisional (see "Why this is needed").
- **Each child carries `schema: "rsa.mesh"` and `version`.** Then a child that
  a consumer cuts out of the file is a valid standalone leaf file (Liskov: a
  child is a normal MeshData). R9 makes sure that no child is empty, so this
  is true for every child that the export writes.
- **An empty item or an empty part raises an error** (R9). The alternatives
  were to skip empty children, or to place an empty container by the volume of
  its Gmsh entity. An error is the simplest rule, and it does not hide a
  partial mesh.
- **Split after collection.** The composite export collects the single mesh
  with the same collection code as `collect()` and then splits it by part. Thus the two options
  use the same collection code, and the composite cannot differ from the single
  mesh in content.
- **Global ids.** The children keep the global ids. A renumber for each child
  is not necessary for uniqueness, and it would make a comparison with the
  single mesh harder.
- **The new file type goes at the end of the filter list.** Then the indexes of
  the current entries do not change. The trade-off: in the dialog, the new
  entry is not next to "MeshData JSON". It comes after "Simple JSON".

## Success criteria (behavioral)
- The save dialog offers both options. Each option writes its shape.
- The single-mesh output is unchanged.
- For the bolted assembly, the composite file has three children. The union of
  their nodes, fragments, boundary items and containers equals the single mesh.
  No item is in two children.
- A shared node, an empty container or an empty part makes the export fail
  with a clear error.
