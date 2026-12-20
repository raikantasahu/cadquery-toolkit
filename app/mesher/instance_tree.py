"""
instance_tree - The component tree of a cq.Assembly, matched to Gmsh volumes.

A composite mesh keeps the structure of the assembly
(docs/plans/Nested-Composite-Mesh/). This module builds that structure from the
``cq.Assembly`` and maps each leaf instance to its Gmsh volume. It knows nothing
about MeshData.

The leaf order is the depth-first order of the ``cq.Assembly``. The STEP export
of the assembly (``exportAssembly``) gives the Gmsh volumes in the same order;
:func:`match_volumes` checks each pair by centre of mass and volume.
"""

import math
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import cadquery as cq

# Spike (RSA Assembly-Meshing Test.md): distance <= 4.4e-13, volume ratio 1.0.
_CENTER_TOL = 1e-6   # relative to the model bounding-box diagonal
_VOLUME_TOL = 1e-6   # relative difference


@dataclass
class InstanceNode:
    """One instance of the assembly: a sub-assembly or a leaf (one solid)."""
    name: str
    path: str
    children: List["InstanceNode"] = field(default_factory=list)
    center: Optional[Tuple[float, float, float]] = None   # leaf, world frame
    volume: Optional[float] = None                         # leaf
    volume_index: Optional[int] = None   # leaf: 0-based getEntities(3) index

    @property
    def is_leaf(self) -> bool:
        return not self.children


def build_instance_tree(asm: cq.Assembly) -> InstanceNode:
    """Build the instance tree of ``asm`` (no Gmsh needed).

    The root is always a composite. A root with only its own shape gives a root
    with one leaf. Raises ValueError, naming the instance path, for a leaf with
    two or more solids, an instance with its own shape and children, or an
    instance with neither.
    """
    root = _build(asm, None, ())
    if root.is_leaf:
        return InstanceNode(name=root.name, path=root.path, children=[root])
    return root


def _build(asm, parent_loc, parent_path) -> InstanceNode:
    loc = asm.loc if parent_loc is None else parent_loc * asm.loc
    path_parts = parent_path + (asm.name,)
    path = "/".join(path_parts)
    has_shape = asm.obj is not None
    if has_shape and asm.children:
        raise ValueError(
            f"Composite mesh export: instance {path!r} has its own shape and "
            f"child instances. This is not supported.")
    if asm.children:
        return InstanceNode(
            name=asm.name, path=path,
            children=[_build(ch, loc, path_parts) for ch in asm.children])
    if not has_shape:
        raise ValueError(
            f"Composite mesh export: instance {path!r} has no shape and no "
            f"child instances.")
    shapes = asm.obj.vals() if isinstance(asm.obj, cq.Workplane) else [asm.obj]
    solids = [s for shape in shapes for s in shape.Solids()]
    if len(solids) != 1:
        raise ValueError(
            f"Composite mesh export: instance {path!r} has {len(solids)} "
            f"solids. A part with more than one solid inside an assembly is "
            f"not supported.")
    solid = solids[0].moved(loc)
    return InstanceNode(name=asm.name, path=path,
                        center=solid.Center().toTuple(), volume=solid.Volume())


def leaves(node: InstanceNode) -> List[InstanceNode]:
    """The leaves of ``node`` in depth-first order."""
    if node.is_leaf:
        return [node]
    return [leaf for ch in node.children for leaf in leaves(ch)]


def match_volumes(tree: InstanceNode) -> None:
    """Set ``volume_index`` on each leaf and check it against Gmsh.

    Needs the Gmsh session with the meshed model. Leaf ``i`` is volume ``i``
    of ``gmsh.model.getEntities(3)``. Raises ValueError, naming the volume tag
    and the instance path, when the counts differ or when the centre of mass or
    the volume of a pair does not agree.
    """
    import gmsh

    leaf_list = leaves(tree)
    volumes = gmsh.model.getEntities(3)
    if len(leaf_list) != len(volumes):
        raise ValueError(
            f"Composite mesh export: the assembly has {len(leaf_list)} leaf "
            f"instances but the mesh has {len(volumes)} volumes.")
    x0, y0, z0, x1, y1, z1 = gmsh.model.getBoundingBox(-1, -1)
    center_tol = _CENTER_TOL * max(
        1.0, math.dist((x0, y0, z0), (x1, y1, z1)))
    for i, (leaf, (_dim, tag)) in enumerate(zip(leaf_list, volumes)):
        com = gmsh.model.occ.getCenterOfMass(3, tag)
        mass = gmsh.model.occ.getMass(3, tag)
        distance = math.dist(com, leaf.center)
        volume_error = abs(mass - leaf.volume) / max(abs(leaf.volume), 1e-300)
        if distance > center_tol or volume_error > _VOLUME_TOL:
            raise ValueError(
                f"Composite mesh export: volume {tag} does not match instance "
                f"{leaf.path!r} (centre distance {distance:.3g}, relative "
                f"volume difference {volume_error:.3g}).")
        leaf.volume_index = i
