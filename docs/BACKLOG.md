# Backlog

Items are roughly priority-ordered.

## High Priority

- **The viewer must show part meshes and composite meshes** — `visualize.py`
  and the app viewer (`model_viewer.py`) read only single MeshData files. The
  STEP CLI (`mesh_step_model.py`) now writes a composite file by default for a
  model with two or more parts, so its default output does not open in the
  viewer:
  - a composite JSON gives "JSON file does not look like a CAD model or mesh"
    (exit 1);
  - a composite XML gives `ValueError: MeshData has no nodes`.

  Make the viewer read both shapes. For a composite file, show each child
  (part) mesh, for example with one color for each part. Then the viewer can
  show a whole assembly or one part
  ([Composite-Mesh-Export](plans/Composite-Mesh-Export/Feature.md#out-of-scope)).

- **Extruded meshing of individual parts in an assembly** — the extruded-hex
  mesher (`mesher/extruded_hex.py`) takes one cap face and meshes in 3D only
  the volume that holds it. It clears the surface, curve and point meshes of
  the other volumes and does not mesh them in 3D. Thus an assembly gives a mesh
  for one part only: a single-mesh save writes an incomplete file without an
  error, and a composite save fails ("volume N has no nodes"). Support an
  extrusion for each part (for example one cap face and layer count for each
  part), and mesh the other parts with the normal mesher
  ([Composite-Mesh-Export](plans/Composite-Mesh-Export/Feature.md), R9).
