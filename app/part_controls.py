"""part_controls - Resolve the mesh controls of single parts against the global ones.

GUI-toolkit-free, and no Gmsh session is open here. A control of a part overrides
the global control for that part. The mesher needs one full ``MeshConfig`` for
each part (``MeshConfig.part_configs``) and refuses a global extrusion or
refinement next to them, so this module puts the global controls into the configs
of the parts. See docs/plans/Part-Mesh-Controls-GUI/ (R7).
"""
from dataclasses import dataclass, replace
from typing import Dict, List, Optional, Tuple

import cadquery as cq

from mesher import (
    ExtrusionSpec, MeshConfig, MeshType, MeshValidationError, RefinementSpec,
)
from mesher.identity_owners import Leaf, list_model_leaves

# Relative to the diagonal of the part. It must be smaller than the tolerance of
# the resolver in the part's session, else that session refuses the anchor.
_ANCHOR_TOL = 1e-4


@dataclass
class PartControls:
    """The own controls of one part; None means "use the global control"."""
    mesh_type: Optional[MeshType] = None
    element_size: Optional[float] = None
    relative_sag_tolerance: Optional[float] = None
    extrusion: Optional[ExtrusionSpec] = None
    refinements: Optional[List[RefinementSpec]] = None


def list_part_leaves(model, count: int) -> List[Leaf]:
    """The leaf of each part of ``model``, in the order of the part labels.

    A leaf with no faces has no part label, so it is left out. ``count`` is the
    number of labels. A difference is an error, because a control could then go
    to the wrong part.
    """
    leaves = [leaf for leaf in list_model_leaves(model)
              if cq.Shape.cast(leaf.shape).Faces()]
    if len(leaves) != count:
        raise MeshValidationError(
            f"the model has {count} part names but {len(leaves)} parts with "
            f"faces, so the part controls cannot be used.")
    return leaves


def build_part_configs(
        defaults: MeshConfig, controls: Dict[int, PartControls],
        leaves: List[Leaf], extrusion_part: Optional[int] = None,
) -> Dict[Tuple[int, ...], MeshConfig]:
    """One full ``MeshConfig`` for each part, by its component path.

    ``defaults`` holds the global controls. ``extrusion_part`` is the index of
    the part with the global cap face. A global local refinement has its part in
    ``part_index``.
    """
    unused = [spec for spec in defaults.refinements
              if spec.scope == "contact"
              and not any(has_anchor(leaf, spec) for leaf in leaves)]
    if unused:
        anchor = unused[0].at or unused[0].edge_samples[0]
        raise MeshValidationError(
            f"the contact refinement at {tuple(anchor)} is on no part.")

    configs = {}
    for index, leaf in enumerate(leaves):
        own = controls.get(index, PartControls())
        extrusion = own.extrusion
        if (extrusion is None and index == extrusion_part
                and own.mesh_type in (None, MeshType.HEX8)):
            extrusion = defaults.extrusion
        if own.refinements is not None:
            refinements = own.refinements
        elif extrusion is not None:
            refinements = []   # an anchor off the cap face would stop the run
        else:
            refinements = [spec for spec in defaults.refinements
                           if _is_for_part(spec, index, leaf)]
        configs[leaf.path] = MeshConfig(
            mesh_type=(MeshType.HEX8 if extrusion is not None
                       else own.mesh_type or defaults.mesh_type),
            element_size=own.element_size or defaults.element_size,
            relative_sag_tolerance=(own.relative_sag_tolerance
                                    or defaults.relative_sag_tolerance),
            extrusion=extrusion,
            # "contact" refines all of the part: it is alone in its session.
            refinements=[replace(spec, scope="contact", part_index=None)
                         for spec in refinements])
    return configs


def _is_for_part(spec: RefinementSpec, index: int, leaf: Leaf) -> bool:
    if spec.scope == "local":
        return spec.part_index == index
    return has_anchor(leaf, spec)


def has_anchor(leaf: Leaf, spec: RefinementSpec) -> bool:
    """True if the part has a vertex, or one edge, at the refinement's anchor.

    The edge can be longer than the anchor, as in ``GeometricResolver``.
    """
    shape = cq.Shape.cast(leaf.shape)
    tolerance = _ANCHOR_TOL * shape.BoundingBox().DiagonalLength
    if spec.edge_samples is not None:
        points, entities = spec.edge_samples, shape.Edges()
    else:
        points, entities = [spec.at], shape.Vertices()
    vertices = [cq.Vertex.makeVertex(*point) for point in points]
    return any(all(entity.distance(vertex) <= tolerance for vertex in vertices)
               for entity in entities)
