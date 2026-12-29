#!/usr/bin/env python3
"""
visualize.py - Standalone CLI for viewing CAD models and volumetric meshes.

Accepts a file path and auto-detects the format:
  - .json with "faceList"            → CAD_ModelData (surface view)
  - .json with "fragments"           → MeshData JSON (volumetric view)
  - .json with "children"            → composite MeshData JSON (volumetric view)
  - .json with "nodes"/"elements"    → legacy mesh JSON (volumetric view)
  - .xml with <Mesh> root            → MeshData XML, single or composite
                                       (volumetric view)
  - .msh                             → Gmsh mesh     (volumetric view)
  - .step / .stp                     → STEP model    (surface view)

Usage:
    python visualize.py model.json
    python visualize.py mesh.json
    python visualize.py mesh.xml
    python visualize.py mesh.msh
    python visualize.py part.step
    python visualize.py              # opens a file selection dialog
"""

import argparse
import json
import sys

import gmsh

from converter import convert_step_model_to_cadmodeldata
from importer import step_importer
from mesher import (
    convert_gmsh_to_pyvista,
    convert_mesh_json_to_pyvista,
    convert_meshdata_to_pyvista,
    is_meshdata,
    load_meshdata_xml,
)
from model.tessellation import create_polydata_from_model_data
from viewer import show_pyvista, show_volumetric_viewer


def _starts_with_xml(path):
    """True if the file's first non-blank character is '<'."""
    with open(path, "rb") as f:
        head = f.read(64).lstrip(b"\xef\xbb\xbf \t\r\n")
    return head.startswith(b"<")


def load_file(path):
    """Load a file and return (pyvista_mesh, title, is_volumetric)."""
    ext = path.rsplit('.', 1)[-1].lower() if '.' in path else ''

    if ext == 'msh':
        gmsh.initialize()
        gmsh.option.setNumber("General.Terminal", 0)
        try:
            gmsh.open(path)
            return convert_gmsh_to_pyvista(), path, True
        finally:
            gmsh.finalize()

    if ext in ('step', 'stp'):
        model = step_importer.read(path)
        model_data = convert_step_model_to_cadmodeldata(model, name=path)
        return create_polydata_from_model_data(model_data.to_dict()), path, False

    if ext == 'xml':
        # MeshData XML — volumetric mesh emitted by save_as_meshdata_xml
        data = load_meshdata_xml(path)
        title = data.get('owner') or path
        return convert_meshdata_to_pyvista(data), title, True

    if ext == 'json':
        if _starts_with_xml(path):
            print(f"WARNING: {path} contains XML, not JSON (a MeshData XML file "
                  "saved with a .json extension?); reading it as MeshData XML.",
                  file=sys.stderr)
            data = load_meshdata_xml(path)
            return convert_meshdata_to_pyvista(data), data.get('owner') or path, True

        with open(path, encoding="utf-8") as f:
            data = json.load(f)

        # MeshData JSON: nodes + fragments, or a composite with children
        if is_meshdata(data):
            title = data.get('owner') or path
            return convert_meshdata_to_pyvista(data), title, True

        # Legacy mesh JSON: flat nodes-dict + elements-list
        if 'nodes' in data and 'elements' in data:
            return convert_mesh_json_to_pyvista(data), data.get('title', path), True

        # CAD_ModelData envelope: { rootIndex, models: [...] }
        # (case-insensitive so PascalCase from a C# writer works too)
        models = data.get('models') or data.get('Models')
        if isinstance(models, list) and models:
            root_index = int(data.get('rootIndex', data.get('RootIndex', 0)) or 0)
            root = models[root_index] if 0 <= root_index < len(models) else {}
            title = root.get('modelName') or root.get('ModelName') or path
            return create_polydata_from_model_data(data), title, False

        # Legacy flat single-model CAD_ModelData
        if 'faceList' in data or 'FaceList' in data:
            title = data.get('modelName') or data.get('ModelName') or path
            return create_polydata_from_model_data(data), title, False

        print("Error: JSON file does not look like a CAD model or mesh")
        print("  Expected 'models' (CAD_ModelData envelope), 'faceList' "
              "(CAD_ModelData flat), 'fragments' (MeshData), 'children' "
              "(composite MeshData), or 'nodes'+'elements' (legacy mesh)")
        sys.exit(1)

    print(f"Error: unsupported file extension '.{ext}'")
    print("Supported formats: .json, .xml, .msh, .step, .stp")
    sys.exit(1)


def main():
    parser = argparse.ArgumentParser(
        description="Visualize a CAD model or mesh file.",
    )
    parser.add_argument(
        'file', nargs='?', default=None,
        help="Path to a .json, .xml, .msh, .step, or .stp file "
             "(opens dialog if omitted)",
    )
    args = parser.parse_args()

    path = args.file
    if not path:
        # Only the no-argument case needs a GUI toolkit.
        from gui.file_dialogs import ask_open_file
        path = ask_open_file()
    if not path:
        print("No file selected.")
        sys.exit(0)

    mesh, title, volumetric = load_file(path)
    if volumetric:
        show_volumetric_viewer(mesh, title=title)
    else:
        show_pyvista(mesh, title=title)


if __name__ == '__main__':
    main()
