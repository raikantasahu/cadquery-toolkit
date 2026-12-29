# Backlog

Items are roughly priority-ordered.

## Low Priority

- **Part checkboxes in the viewer** — two limits of the checkbox column
  (`viewer/scene.py`, `_add_visibility_checkboxes`):
  - All the checkboxes are green, so they do not show which mesh color belongs
    to which part. Give each checkbox the color of its part.
  - The column has one row for each part. In the default window, only the first
    30 checkboxes are visible. Start a new column when the window is full.
