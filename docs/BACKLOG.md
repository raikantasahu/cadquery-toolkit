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
