"""refinements.py - Mesh Settings dialog data: refinement rows and the result dict.

Toolkit-free: converts refinement-region dicts to and from the string rows of
the dialog's region table, and assembles the dict the dialog returns to the
window's Create Mesh loop (and on to ``AppCore.mesh``).
"""

# Round-trip actions: the dialog closes with one of these, the window runs a
# picker, and reopens the dialog with every setting preserved.
ROUND_TRIP_ACTIONS = (
    'pick_cap',          # pick the extruded-hex cap face
    'add_local',         # pick a vertex, add a local refinement region
    'add_contact',       # pick a vertex, add a contact refinement region
    'add_local_edge',    # pick an edge, add a local refinement region
    'add_contact_edge',  # pick an edge, add a contact refinement region
    'pick_part',         # pick a part, add its row in the Part Settings tab
    'edit_part',         # edit the own controls of the selected part
)

# Refinement-region table columns. The anchor is a vertex (V#) or edge (E#)
# PID; COL_KIND records which so a region serializes to vertex_pid/edge_pid.
COL_SCOPE, COL_ANCHOR, COL_FINE, COL_RADIUS, COL_LABEL, COL_KIND = range(6)


def convert_region_to_row(region):
    """A refinement-region dict as the table's six string cells."""
    is_edge = bool(region.get('edge_pid'))
    return [
        region.get('scope', ''),
        region.get('edge_pid') or region.get('vertex_pid', ''),
        f"{float(region.get('fine_size', 0.5)):g}",
        f"{float(region.get('radius', 2.0)):g}",
        region.get('edge_label') or region.get('vertex_label', ''),
        'edge' if is_edge else 'vertex',
    ]


def parse_positive(text):
    """Normalized text for a valid Fine Size / Refine Radius edit, else None.

    Non-numeric and non-positive values are rejected; the caller keeps the
    cell's prior value.
    """
    try:
        value = float(text)
    except (TypeError, ValueError):
        return None
    return f"{value:g}" if value > 0 else None


def convert_row_to_region(row):
    """The table row back as a region dict, or None if a size isn't numeric."""
    try:
        fine = float(row[COL_FINE])
        radius = float(row[COL_RADIUS])
    except (TypeError, ValueError):
        return None
    region = {'scope': row[COL_SCOPE], 'fine_size': fine, 'radius': radius}
    if row[COL_KIND] == 'edge':
        region['edge_pid'] = row[COL_ANCHOR]
        region['edge_label'] = row[COL_LABEL]
    else:
        region['vertex_pid'] = row[COL_ANCHOR]
        region['vertex_label'] = row[COL_LABEL]
    return region


def build_part_row(label, controls):
    """The Part Settings table cells of one part: Part, Type, Size, Sag, Extrusion and
    Refinements. "(all)" means the control for all parts. An extruded part does
    not use the refinements for all parts."""
    def _format_number(key):
        return f"{controls[key]:g}" if key in controls else "(all)"
    extrusion = controls.get('extrusion')
    regions = controls.get('refinements')
    return [
        label,
        controls.get('mesh_type') or ("hex8" if extrusion else "(all)"),
        _format_number('element_size'),
        _format_number('relative_sag_tolerance'),
        (f"{extrusion['cap_face']}, {extrusion['num_layers']} layers"
         if extrusion else "(all)"),
        str(len(regions)) if regions else "none" if extrusion else "(all)",
    ]


def build_mesh_settings_values(*, action, mesh_type, element_size, sag_enabled,
                         sag_value, extrude_checked, num_layers, rows,
                         active_tab, cap_face_pid):
    """Assemble the Mesh Settings result dict.

    Args:
        action: ``'ok'``, one of ``ROUND_TRIP_ACTIONS``, or None (cancelled).
        rows: The region table's rows (six-string lists, see ``convert_region_to_row``).
        extrude_checked: The extrusion checkbox; it only counts for hex8.
        cap_face_pid: PersistentID of the cap face, or None.

    Returns:
        None if cancelled, otherwise the field values plus ``'refinements'``,
        ``'_all_refinements'``, ``'active_tab'`` and ``'_action'``; ``'ok'``
        also carries ``'extrusion'``.
    """
    if action is None:
        return None
    extrude_enabled = mesh_type == "hex8" and extrude_checked
    regions = [r for r in map(convert_row_to_region, rows) if r is not None]
    values = {
        'mesh_type': mesh_type,
        'element_size': element_size,
        'sag_enabled': sag_enabled,
        'sag_value': sag_value,
        'relative_sag_tolerance': sag_value if sag_enabled else None,
        'extrude_enabled': extrude_enabled,
        'num_layers': int(num_layers),
        # Refinement is suppressed while extruding (mutually exclusive), but the
        # rows are kept so they survive a toggle / round-trip.
        'refinements': [] if extrude_enabled else regions,
        '_all_refinements': regions,
        'active_tab': active_tab,
        '_action': action,
    }
    if action == 'ok':
        values['extrusion'] = (
            {'cap_face': cap_face_pid, 'num_layers': values['num_layers']}
            if extrude_enabled else None
        )
    return values
