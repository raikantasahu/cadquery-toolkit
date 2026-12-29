# Feature: Part-specific mesh controls in the GUI

Status: **built** (2026-12-29). The user tried it in the app before the last change (D7). See `Implementation.md` for the design and
`Test.md` for the verification.

## Summary
The Create Mesh dialog gets a **Part Settings** tab for an assembly. The user picks a
part, from a list or in the 3D viewer, and gives it its own element type,
element size, sag tolerance, extrusion and local refinements. A control of a
part overrides the global one for that part. The other parts keep the global
controls.

## Why this is needed
The mesher supports these controls ([Part-Mesh-Controls](../Part-Mesh-Controls/Feature.md)),
but only the STEP CLI can set them. In the GUI, one element type, one size, one
sag tolerance and one extrusion apply to the full model.

## Requirements (behavior)
- **R1 — Part Settings tab.** The dialog shows a Part Settings tab when the model has two or
  more parts. With one part, the dialog does not change.
- **R2 — Table.** The table is empty at first. It has one row for each part that
  the user picked, in the part order of the viewer. The columns are Part, Type, Size, Sag, Extrusion and Refinements. A
  cell shows the part's own value, or "(all)" when the part uses the global
  control. The part names are the names that the viewer shows.
- **R3 — Pick a part.** "Pick Part…" opens the 3D viewer. A click on a face adds a
  row for the part that owns it, and selects the row. "Add Part" does the same
  from a menu with the names of the parts that have no row.
- **R4 — Edit a part.** "Edit part…", or a double-click on a row, opens a dialog
  for that part:
  - the element type: "Same as all parts", or one of the five types;
  - the element size and the sag tolerance, each with a check box. No check
    means "same as all parts";
  - an extrusion: a check box, a cap face and a number of layers;
  - a table of refinements, each at a vertex or an edge, with a fine size and a
    radius.

  OK keeps the values. Cancel keeps the values that the part had before.
  Cancel in the Create Mesh dialog discards all the changes to the part controls
  since the user opened it.
- **R5 — Pick on the part only.** The cap face, vertex and edge pickers of a part
  show that part only. Thus the user can pick a face that another part covers,
  and cannot pick an entity of another part.
- **R6 — Remove a part.** "Remove Part" removes the row of the selected part and
  all its own controls.
- **R7 — Override.** For each control, the own value of a part wins over the
  global value. The app shows no message about it.

  | Control | A part with its own control | A part without it |
  |---|---|---|
  | Element type, size, sag tolerance | Its own value | The global value |
  | Extrusion | Its own extrusion. The part gets hex8, also when the global type is not hex8 | The global extrusion, if the cap face is on this part and its own type is not a type other than hex8 |
  | Refinements | Its own list, in place of the global one | The global refinements that apply to it: a local one if its anchor is on this part, a contact one if this part has a vertex or an edge at the anchor. A part with an extrusion gets none of them |

  An extruded part accepts only an anchor that touches its cap face, so a global
  refinement could stop the run. The current dialog has the same rule: with a
  global extrusion on, the global refinements are off, for all the parts.

- **R8 — No part controls, no change.** When no part has its own control, also when
  a part has a row with no values, a run
  uses the current code path and gives the current mesh.
- **R9 — Valid combinations.** The part dialog does not let the user set an
  extrusion together with an own type other than hex8. It does not accept an
  extrusion without a cap face.
- **R10 — Errors name the part.** A message of the mesher about a part shows its
  name and not its component path (`'bolt-1'`, not `[2]`). The dialog values
  stay, so the user can correct them. The run stops with a message when a global
  contact refinement has its anchor on no part.
- **R11 — Keep and reset.** The part controls stay for the next Create Mesh of
  the same model. They are removed when the model changes, as the global
  settings are today.

## User-facing scenarios
- **Bolted joint.** The global type is tet4. The user gives the bottom plate an
  extrusion with three layers, and the bolt the type tet10 and the size 1.5. The
  bottom plate gets hex8, the bolt tet10, and the top plate tet4.
- **Hertz contact.** The user has a global contact refinement, and then gives the
  sphere the type tet10. Both parts keep the refinement at the contact.
- **Covered cap face.** The cap face of a plate is on a contact. The picker shows
  the plate alone, so the user can click the face.

## Out of scope
- **A part that turns off a global control.** A part can replace the global sag
  tolerance or the global refinements, but it cannot have none of them.
- **A contact refinement for one part.** A contact refinement is global. A part
  has local refinements only.
- **A contact refinement on a part with no vertex or edge at the anchor.** With
  no part controls, such a refinement also refines the other part near the
  anchor. With part controls, that part is alone and has no anchor, so it is not
  refined. The user can give it an own refinement.
- **A global extrusion of an assembly with no part controls.** Today it meshes
  only the part with the cap face, and the mesh is incomplete. R8 keeps this.
  With part controls, the other parts are meshed too.
- **Nested assemblies.** The GUI does not support them today.
- **`app_cli`.** Its config gets no part controls.
- **Other changes to the mesher.** It already has all that this feature needs.
- **Save the controls to a file.**

## Decisions
| # | Decision | Reason | By |
|---|---|---|---|
| D1 | A new tab (Part Settings) with a table, and not a selector above the current tabs. | The user sees the controls of all the parts together. | User, 2026-12-29 |
| D2 | The user selects a part in the list or in the 3D viewer. | Copies of one part are hard to tell apart by name. | User, 2026-12-29 |
| D3 | A part control overrides the global control, with no message. | A tet4 model with one hex8 part is natural. | User, 2026-12-29 |
| D7 | The table shows no part by default; the user picks the parts. The tab label is "Part Settings". | The table then shows only the parts that differ. "Add Part" (by name) keeps the list of D2, also for a part that is hidden in the 3D view. | User, 2026-12-29; "Add Part" proposed |
| D4 | A global refinement still applies to the parts that have no own refinements. | This is D3 for one control at a time. Else a new type for one part would remove the refinement of all the parts. | Proposed |
| D5 | When a part has an own control, all the parts are meshed alone (`part_configs`), also for a size only. | One path in the GUI. The STEP CLI uses `part_sizes` for sizes only, but that path refuses a global extrusion or refinement. The cost: a part with no own control can also get another mesh (see below). | Proposed |
| D6 | The app resolves the overrides, not the mesher. | The mesher contract stays: each part has one full `MeshConfig`. | Proposed |

**The cost of D5.** Gmsh limits the element size to 1/10 of the diagonal of the
model. The part sessions do not have this limit. So when the global size is large,
one part control also makes the other parts coarser, near to the size that the
user asked for. Hertz sphere with block, tet4: at size 10, the block goes from
1101 to 204 elements. At size 4, the difference is about 1 %.

## Success criteria (behavioral)
- The three scenarios give the result that they describe.
- A mesh with no part controls is the same as before.
- The test suite passes with no change to an expected value.

## Review record
2026-12-29: 2 reviews of the plan by sub-agents. Review 2 built the core of the
plan as a prototype and found no significant issue.

| Review | Significant finding | Change |
|---|---|---|
| 1 | An extruded part inherits a global refinement that is off its cap face, and the run stops. | A part with an extrusion gets no global refinement (R7). |
| 1 | The length check of an edge anchor rejects a full circle, with no message. | No length check. An error when the anchor is on no part. |
| 1 | The length check leaves out a part whose edge at the contact is longer. | No length check, as in the resolver. |
| 2 | None. | |

2026-12-29: 1 review of the code by a sub-agent, with no significant finding.
Minor changes after it: a pick keeps an extrusion that the mesh type turns off,
and the Refinements cell of an extruded part shows "none" in place of "(all)".

Along the side edge of a cone, a refinement of 0.5 gives a node distance of about
0.27 with no part controls, and about 0.55 with them. So a refined part can get
fewer elements when a part control is set. The value with part controls is the
nearer one to the requested size.
