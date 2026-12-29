# Feature: Nested composite mesh with local ids

Status: **shipped** (2026-12-21) — `48198f5`; identity owners `de6c996`;
an element size and sag tolerance for each part (`mesh.parts`) `4f8b146`.

This feature extends `Composite-Mesh-Export`. It is Phase 0 of the RSA plan
`RSA.Applications/docs/plans/mesh/Assembly-Meshing/` (steps 1a, 2, 3, 4 and 5).
Steps 1b and 1c of that plan (the owner faults F-S1 and F-S2) were deferred by
the user (2026-12-18) and done later with RSA Phase 5 (2026-12-19). They are not
in this feature's tests.

## Summary
- A composite mesh keeps the component structure of the assembly. A
  sub-assembly gives a child composite. A leaf instance gives a leaf mesh.
- Each leaf mesh numbers its own nodes, elements, boundary edges and boundary
  faces from 1, without gaps.
- The STEP CLI writes a composite with one leaf when the config sets
  `output.composite: true` and the model has one volume.

## Why this is needed
RSA imports an assembly mesh as a tree of `Mesh` entities that has the shape of
the RSA Assembly (RSA decisions D1, D5 and D6). Today the composite file is
flat, and its ids are global. RSA would have to rebuild the tree and renumber
each leaf. A spike (RSA `Test.md`, "Spike result") showed that the
`cq.Assembly` from a STEP file keeps the component structure, and that the
depth-first leaf order of the `cq.Assembly` gives the Gmsh volume order.

## Requirements
- **R1 — Instance tree.** When the meshed model is a `cq.Assembly`, the
  composite export builds an instance tree from it. The leaf order is the
  depth-first order of the `cq.Assembly` (an instance before its next sibling,
  children in their `add` order).
- **R2 — Volume map check.** Leaf `i` of the tree is Gmsh volume `i`
  (`getEntities(3)` order). The export checks each pair: the world centre of
  mass and the volume of the leaf solid must agree with the Gmsh volume. The
  export fails with an error that names the volume tag and the instance path
  in these cases:
  - the number of leaves is not the number of volumes,
  - a centre of mass or a volume does not agree.
- **R3 — Unsupported instances.** The export fails with an error that names the
  instance path in these cases:
  - a leaf instance has two or more solids (a multi-body part inside an
    assembly; RSA D4),
  - an instance has its own shape and also child instances,
  - an instance has no shape and no child instances.
- **R4 — Nested composite.** The composite file has the shape of the tree.
  - The root is a composite (`schema: rsa.composite_mesh`) with the model
    owner, as today.
  - A sub-assembly gives a child composite with the component name as its
    owner. Two child composites can have the same owner (one sub-assembly used
    twice).
  - A leaf gives a leaf mesh (`schema: rsa.mesh`). Its owner is the volume
    owner, with the current rule (Composite-Mesh-Export R6). Two leaves must not
    have the same owner.
  - The XML file and the JSON file have the same tree.
- **R5 — Flat when there is no tree.** When the model is not a `cq.Assembly`
  (a `cq.Workplane`), the composite has one leaf for each Gmsh volume, as today.
- **R6 — Mesh ids.** The root has the id that the caller gives. The other mesh
  nodes get the next ids in depth-first pre-order (a composite before its
  children). For a flat composite this gives the same ids as today.
- **R7 — Local ids.** Each leaf numbers its nodes, elements, boundary edges and
  boundary faces from 1 to n, without gaps, in the order of the items in the
  leaf. The leaf changes every reference to the new ids: the element nodes, the
  boundary-edge and boundary-face nodes, and the container `nodeIds`,
  `edgeIds` and `faceIds`. This replaces Composite-Mesh-Export R5 (global ids).
  The single-mesh output does not change.
- **R8 — No own items.** A composite has no nodes, fragments, boundary items or
  containers.
- **R9 — One-leaf composite (STEP CLI).** When the config sets
  `output.composite: true` explicitly, a model with one volume gives a
  composite with one leaf. When the key is absent, a model with one volume gives
  a single mesh, as today. This changes Composite-Mesh-Export R11 for the
  explicit key only.

## Out of scope
- The owner faults F-S1 and F-S2 (RSA Phase 0 steps 1b and 1c). Done 2026-12-19, with RSA
  Phase 5: `part` entries take `volume`, and `part_owner` scopes an entry to its part.
- Readers of the composite file (the app viewer, the FE solver, RSA). The RSA
  readers come in RSA Phase 2. The app viewer reads it since 2026-12-29.
- Conformal assembly meshes.
- Own items in a composite (for example connector elements). The RSA numbering
  rule for them is in RSA `Decisions.md`, D5.

## Success criteria
- A STEP file with a sub-assembly gives a composite file with the same tree.
- Each leaf has local ids 1..n, and its content equals the content of its part
  in the single mesh (compared by node position).
- A volume map mismatch or a multi-body leaf stops the export with a clear
  error.
- The single-mesh output is byte for byte unchanged.
