"""file_formats.py - File-type filters and extension rules for file dialogs.

Toolkit-free: the dialogs show these filters and route on the chosen filter's
format key; the helpers here fix up the typed filename to match.
"""

# Each filter entry is (display_name, [glob_patterns...], format_key). The
# display name ends in "(<patterns separated by spaces>)" — Qt parses the
# patterns out of it, so no commas.
# format_key disambiguates filters that share an extension (e.g. two .json
# variants); callers route on this key rather than the file extension.
MESH_FILTERS = [
    ("Gmsh files (*.msh)", ["*.msh"], "msh"),
    ("MeshData JSON (*.json)", ["*.json"], "meshdata_json"),
    ("Simple JSON (*.json)", ["*.json"], "json"),
]

EXPORT_FILTERS = [
    ("STEP files (*.step *.stp)", ["*.step", "*.stp"], "step"),
    ("JSON files (*.json)", ["*.json"], "json"),
]

OPEN_FILTERS = [
    ("JSON files (*.json)", ["*.json"]),
    ("MeshData XML (*.xml)", ["*.xml"]),
    ("Gmsh mesh (*.msh)", ["*.msh"]),
    ("STEP files (*.step *.stp)", ["*.step", "*.stp"]),
]

ALL_SUPPORTED = "All supported formats"


def all_patterns(filters):
    """Every distinct glob pattern in ``filters``, in order (the "All supported"
    filter)."""
    return list(dict.fromkeys(p for entry in filters for p in entry[1]))


def default_extension(entry):
    """The extension a filter entry appends, e.g. ``".msh"``."""
    return entry[1][0].lstrip("*")


def swap_extension(name, entry):
    """Return ``name`` with its extension replaced by ``entry``'s default one.

    Used when the user switches filter in a save dialog. A name with no stem
    before its last dot (empty, or no dot at all) is returned unchanged.
    """
    stem, _, _ = (name or "").rpartition(".")
    if not stem:
        return name
    return stem + default_extension(entry)


def ensure_extension(filters, filename, selected_idx):
    """Append a default extension if the filename lacks a recognised one.

    Returns (filename, fmt_key) where fmt_key is the third element of the
    selected filter entry (e.g. "msh", "json", "meshdata_json").

    When several filters share an extension the user-selected filter
    decides; if the user picked the "All supported" catch-all
    (selected_idx is None) we fall back to the first filter that matches
    the extension on disk, then to the first filter overall.
    """
    lower = filename.lower()

    if selected_idx is not None:
        # User picked a specific filter — append its default extension
        # if missing, but trust the user's choice for the format key.
        entry = filters[selected_idx]
        if not any(lower.endswith(p.lstrip("*")) for p in entry[1]):
            filename = filename + default_extension(entry)
        return filename, entry[2]

    # "All supported" was active — pick the first filter whose extension
    # matches the typed filename; otherwise fall back to the first filter.
    for entry in filters:
        for pat in entry[1]:
            if lower.endswith(pat.lstrip("*")):
                return filename, entry[2]
    entry = filters[0]
    return filename + default_extension(entry), entry[2]
