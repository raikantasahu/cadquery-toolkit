# Test Plan: Part-specific mesh controls in the GUI

Tests run in the `cadquery` environment with no display. The Qt tests use the
offscreen platform and a fake picker, as `test_qt_p4_mesh_flow.py` does.

## Core (`tests/test_part_controls.py`)
- **T1 — Override table (R7).** `build_part_configs` on the bolted joint, with no
  mesh. One case for each cell of the table:
  - an own type, size and sag tolerance; a part with none of them;
  - an own extrusion with the global type tet4 gives HEX8;
  - a global extrusion stays on its part, also with an own size or with the own
    type hex8. An own type tet10 removes it. The other parts do not get it;
  - an own refinement list replaces the global one;
  - a part with an extrusion, own or global, gets no global refinement. It keeps
    its own list;
  - a global local refinement goes to its part only.
- **T2 — Contact refinement.** On the Hertz sphere (vertex) and the Hertz cylinder
  (edge), both parts get it. A contact vertex of one plate only goes to that
  plate. A full circle (the edge of a bolt hole) goes to its plate. With two
  boxes, a short contact edge also goes to the part whose edge there is longer.
  An anchor on no part raises the error.
- **T3 — Meshes.** The scenarios "Bolted joint" and "Hertz contact" of
  `Feature.md` through `AppCore.mesh`:
  - each part has the element type of the scenario, read from the part tags of
    the grid;
  - with the refinement, both Hertz parts have more elements than without it;
  - a plate extruded from its outer face, with a global contact refinement at a
    vertex of the opposite face, gives a mesh;
  - the composite save works and has one child for each part.
- **T4 — No change (R8).** `AppCore.mesh` with no part controls calls
  `create_mesh` with the same arguments as before.
- **T5 — Messages and mapping (R10).** An extrusion that fails names the part by
  its label. `list_part_leaves` skips a leaf with no faces, and raises an error
  when the numbers differ. `find_part_of_pick` gives the part of a face, a vertex
  and an edge, and None for an unknown id.

## Viewer (`tests/test_qt_part_settings.py`)
- **T6 — One part only (R5).** `set_mesh_from_dict(only_part=1)` keeps one part.
  Its face ids are the same as in the full model.

## GUI (`tests/test_qt_part_settings.py`)
- **T7 — Part dialog (R4, R9).** The defaults; the values that come back; an
  absent key for each "same as all parts"; an own type other than hex8 turns the
  extrusion off; no OK without a cap face; a round trip keeps the values,
  also a size that is still in an open cell editor.
- **T8 — Part Settings tab (R1, R2, R3, R6).** No tab for one part. No row at first.
  The cell texts. "Add Part" and "Remove Part". A double-click asks for `edit_part`.
- **T9 — Window loop (R3, R4, R5, R11).** Pick part adds and selects the row. Edit part
  stores the controls and gives them to the core. Cancel in the part dialog
  keeps the old ones. "Edit part" or "Remove Part", and then Cancel in the mesh
  dialog, also keeps the old ones. The pickers of a part get `only_part`. A model
  change removes the controls. In a new window, the first Create Mesh of the
  bolted joint gives three labels to the dialog.

## Manual
- **M1.** In the app, do the scenario "Bolted joint" with a pick in the viewer
  for one part, and open the mesh in the viewer. Then do "Covered cap face".

## Regression
- The full suite passes, and no expected value changes. The fake
  `ScriptedSettings` in `test_qt_p4_mesh_flow.py` gets the new argument. One test is flaky before
  this feature: `test_edge_identity.py::test_edge_ids_repeatable`.
