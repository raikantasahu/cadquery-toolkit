# Backlog

Items are roughly priority-ordered.

## High Priority

- **Part-specific mesh controls in the GUI** — let the user set the mesh
  controls of each part in the Create Mesh dialog. The mesher already supports
  them, but only the STEP CLI (`mesh_step_model.py`) can set them, in
  `mesh.parts`
  ([Part-Mesh-Controls](plans/Part-Mesh-Controls/Feature.md#out-of-scope)).
  Today the dialog (`gui/mesh_settings.py`) has one mesh type, one element size,
  one sag tolerance and one extrusion for the full model. Its local refinements
  can refine one part, but not together with an extrusion.

  Let the user select a part and set its element type, element size, sag
  tolerance, extrusion (cap face and layer count) and local refinements. A part
  with no controls of its own uses the values for the full model. The work:
  - the dialog: a list of the parts, and the controls of the selected part;
  - `AppCore.mesh` (`app_core.py`): make a `MeshConfig` for each part that has
    controls, and give them to `create_mesh` as `part_configs`;
  - the errors of the mesher: show the part label and not only its component
    path. Where possible, prevent a combination that the mesher refuses, for
    example an extrusion with an element type other than hex8, or a contact
    refinement together with part controls.

  Decide: how the user selects a part (a list, a pick in the viewer, or both);
  and what happens to a refinement or an extrusion for the full model when the
  user adds part controls, because the mesher refuses the two together.

## Low Priority

- **Part checkboxes in the viewer** — two limits of the checkbox column
  (`viewer/scene.py`, `_add_visibility_checkboxes`):
  - All the checkboxes are green, so they do not show which mesh color belongs
    to which part. Give each checkbox the color of its part.
  - The column has one row for each part. In the default window, only the first
    30 checkboxes are visible. Start a new column when the window is full.
