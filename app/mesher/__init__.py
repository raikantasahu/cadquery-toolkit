"""
mesher - Volumetric mesh generation functionality
"""

from .gmsh_mesher import (
    HAS_GMSH,
    GmshMesher,
    MeshType,
    MESH_TYPES,
    MeshValidationError,
    ExtrusionSpec,
    RefinementSpec,
    MeshConfig,
    create_mesh,
    save_mesh,
    save_mesh_json,
    save_mesh_meshdata_json,
    save_mesh_composite_meshdata_json,
    save_mesh_meshdata_xml,
    generate_pyvista_mesh,
    convert_gmsh_to_pyvista,
    convert_mesh_json_to_pyvista,
)
from .meshdata_reader import (
    convert_meshdata_to_pyvista,
    is_meshdata,
    load_meshdata_xml,
)

from . import export  # noqa: F401 — register submodule

__all__ = [
    'HAS_GMSH',
    'GmshMesher',
    'MeshType',
    'MESH_TYPES',
    'MeshValidationError',
    'ExtrusionSpec',
    'RefinementSpec',
    'MeshConfig',
    'create_mesh',
    'save_mesh',
    'save_mesh_json',
    'save_mesh_meshdata_json',
    'save_mesh_composite_meshdata_json',
    'save_mesh_meshdata_xml',
    'generate_pyvista_mesh',
    'convert_gmsh_to_pyvista',
    'convert_mesh_json_to_pyvista',
    'convert_meshdata_to_pyvista',
    'is_meshdata',
    'load_meshdata_xml',
    'export',
]
