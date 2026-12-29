"""Display constants for the CAD viewers (colors + scene background).

A leaf module imported by the picking/scene/viewer layers, so keeping the
constants here avoids an import cycle. GUI-toolkit-free.
"""
import os


DEFAULT_COLOR = '#667eea'
VOLUMETRIC_COLOR = '#4fc3f7'
# The mesh colors of the parts of an assembly, in part order.
PART_COLORS = (
    VOLUMETRIC_COLOR, '#ffb74d', '#81c784', '#e57373',
    '#ba68c8', '#fff176', '#a1887f', '#f06292',
)
# Viewer scene background. Defaults to a near-black dark grey; override with the
# VIEWER_BACKGROUND_COLOR env var (any pyvista-accepted color name or hex, e.g.
# VIEWER_BACKGROUND_COLOR=white). Read once at import, so set it before launch.
BACKGROUND_COLOR = os.environ.get('VIEWER_BACKGROUND_COLOR', '#1a1a1a')
PICK_HIGHLIGHT_COLOR = '#ffeb3b'


def get_part_color(part_index: int) -> str:
    """The mesh color of a part; the colors repeat after the last one."""
    return PART_COLORS[part_index % len(PART_COLORS)]
