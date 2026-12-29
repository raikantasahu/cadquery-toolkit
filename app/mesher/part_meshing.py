"""
part_meshing - Mesh each part of an assembly alone, and put the meshes together.

Each part is meshed by ``GmshMesher`` in its own Gmsh session, as a model of its
own with its own ``MeshConfig``. So a part can have its own element type, size,
extrusion and refinements, and the other parts do not change its mesh. The
meshes are then added to a session with the full model, on the entities of the
part. The parts share no nodes.

Gmsh cannot do this in one session: the element type and the size limits are
options of the full model, and a later mesh pass clears the meshes before it.
"""

from dataclasses import dataclass, replace
from typing import List, Optional, Tuple

import cadquery as cq
import gmsh
import numpy as np
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID
from OCP.TopExp import TopExp_Explorer

from .gmsh_mesher import GmshMesher, MeshValidationError
from .identity_owners import (
    IdentityOwnerError, find_entity_tags, get_number_of_solids,
    list_model_leaves)


@dataclass
class EntityMesh:
    """The mesh of one entity: its own nodes, and its elements by type."""
    dim: int
    index: int              # in the part's own indexed map
    node_ids: np.ndarray
    coords: np.ndarray      # flat: x, y, z of each node
    elements: List[Tuple[int, np.ndarray]]   # (Gmsh type, flat node ids)


@dataclass
class PartMesh:
    """The mesh of the part at a component index path."""
    path: Tuple[int, ...]
    entities: List[EntityMesh]
    warning: Optional[str] = None


class _PartMesher(GmshMesher):
    """A mesher for one part of an assembly, with two size limits corrected.

    ``GmshMesher`` keeps both limits for a model of one part, because a
    correction there changes the meshes of current models.
    """

    def _import_geometry(self) -> None:
        super()._import_geometry()
        # Gmsh gives each point a default size of 1/10 of the model's diagonal.
        # It is an upper limit, so a small part that is alone would get finer
        # elements than its element size asks.
        gmsh.option.setNumber("Mesh.MeshSizeFromPoints", 0)

    def _apply_refinement_fields(self, refinements, element_size) -> None:
        """Let a refinement go below the lower size limit, near its anchor only.

        With a sag tolerance, ``CharacteristicLengthMin`` protects the run from
        a very fine mesh on small fillets. It is one option for the session, so
        it also stops a smaller ``fine_size``. A size callback applies the limit
        to the other sizes, and not to the refinements.
        """
        super()._apply_refinement_fields(refinements, element_size)
        option = "Mesh.CharacteristicLengthMin"
        limit = gmsh.option.getNumber(option)
        finest = min((spec.fine_size for spec in refinements or []),
                     default=limit)
        if finest >= limit:
            return
        ramps = [(self._list_anchor_points(spec), spec.fine_size, spec.radius)
                 for spec in refinements]

        def compute_size_at(_dim, _tag, x, y, z, lc):
            size = max(lc, limit)
            for points, fine_size, radius in ramps:
                offsets = points - (x, y, z)
                distance = np.sqrt((offsets * offsets).sum(axis=1).min())
                if distance < radius:
                    size = min(size, fine_size + distance / radius
                               * (element_size - fine_size))
            return float(size)

        gmsh.option.setNumber(option, finest)
        gmsh.model.mesh.setSizeCallback(compute_size_at)

    def _list_anchor_points(self, spec) -> np.ndarray:
        """The anchor vertices, or points along the anchor curves."""
        dim, tags, sampling, _ = self._resolve_refine_targets(spec)
        points = []
        for tag in tags:
            params = []
            if dim == 1:
                (first,), (last,) = gmsh.model.getParametrizationBounds(1, tag)
                params = np.linspace(first, last, sampling + 1)
            points.append(gmsh.model.getValue(dim, tag, params))
        return np.concatenate(points).reshape(-1, 3)


def build_part_meshes(model, config) -> List[PartMesh]:
    """Mesh each part of ``model`` alone. No Gmsh session may be open.

    A part uses its entry in ``config.part_configs``, or ``config`` itself when
    it has no entry. Each failure is a ``MeshValidationError`` that names the
    part.
    """
    leaves = list_model_leaves(model)
    unknown = sorted(set(config.part_configs) - {leaf.path for leaf in leaves})
    if unknown:
        raise MeshValidationError(
            f"the model has no part at component path {list(unknown[0])}.")
    default = replace(config, part_configs={})
    jobs = [(leaf, config.part_configs.get(leaf.path, default))
            for leaf in leaves]
    for leaf, part_config in jobs:
        if part_config.extrusion is not None:
            _check_one_solid(leaf)
    return [_build_part_mesh(leaf, part_config) for leaf, part_config in jobs]


def _check_one_solid(leaf) -> None:
    # The extrusion meshes one solid only. A face outside the solid can move
    # the ids of the faces: Gmsh numbers the faces of solids first.
    solids = get_number_of_solids(leaf.shape)
    if (solids != 1 or
            TopExp_Explorer(leaf.shape, TopAbs_FACE, TopAbs_SOLID).More()):
        raise MeshValidationError(
            f"part {list(leaf.path)}: an extruded part must be exactly one "
            f"solid with no other faces (it has {solids} solid(s)).")


def _build_part_mesh(leaf, part_config) -> PartMesh:
    mesher = _PartMesher(cq.Shape.cast(leaf.shape))
    # The error types differ: Gmsh raises plain Exception, the resolver a
    # RuntimeError, and the tag map a ValueError.
    try:
        stats = mesher.generate(part_config)
        return PartMesh(leaf.path, _read_part_mesh(mesher),
                        stats.get("warning"))
    except Exception as e:
        raise MeshValidationError(f"part {list(leaf.path)}: {e}") from e
    finally:
        mesher.finalize()


def _read_part_mesh(mesher) -> List[EntityMesh]:
    """The mesh of the open one-part session, by the part's own entities."""
    (leaf,) = mesher._leaves
    index_of = {(dim, tag): index for (dim, index), tag
                in find_entity_tags(leaf, mesher._compound).items()}
    result = []
    for dim, tag in gmsh.model.getEntities():
        node_ids, coords, _ = gmsh.model.mesh.getNodes(dim, tag)
        types, _, connectivity = gmsh.model.mesh.getElements(dim, tag)
        if dim == 3 and len(types) == 0:
            raise MeshValidationError(
                "Gmsh made no elements in a solid. The element size is too "
                "large for it.")
        if len(node_ids) == 0 and len(types) == 0:
            continue
        if (dim, tag) not in index_of:
            raise MeshValidationError(
                f"the Gmsh entity ({dim}, {tag}) is not in the part.")
        result.append(EntityMesh(
            dim, index_of[dim, tag], node_ids.astype(np.int64), coords,
            [(int(kind), ids.astype(np.int64))
             for kind, ids in zip(types, connectivity)]))
    return result


def add_part_meshes(part_meshes: List[PartMesh], leaves, compound) -> None:
    """Add the meshes to the open session of the full model.

    ``leaves`` and ``compound`` are those of the session's import. The nodes and
    the elements get new ids from 1, in leaf order.
    """
    shapes = {leaf.path: leaf for leaf in leaves}
    part_of = {}
    next_node = next_element = 1
    for part in part_meshes:
        try:
            tags = find_entity_tags(shapes[part.path], compound)
        except IdentityOwnerError as e:
            raise MeshValidationError(str(e)) from e
        for (dim, _), tag in tags.items():
            other = part_of.setdefault((dim, tag), part.path)
            if other != part.path:
                raise MeshValidationError(
                    f"the parts {list(other)} and {list(part.path)} share one "
                    f"CAD entity, so they cannot be meshed alone.")
        old_ids = np.sort(np.concatenate(
            [entity.node_ids for entity in part.entities] or [[]]))
        for entity in part.entities:
            if len(entity.node_ids):
                gmsh.model.mesh.addNodes(
                    entity.dim, tags[entity.dim, entity.index],
                    next_node + np.searchsorted(old_ids, entity.node_ids),
                    entity.coords)
        # The elements of an entity also use nodes of its boundary, so all the
        # nodes come first.
        for entity in part.entities:
            for kind, node_ids in entity.elements:
                per_element = gmsh.model.mesh.getElementProperties(kind)[3]
                count = len(node_ids) // per_element
                gmsh.model.mesh.addElementsByType(
                    tags[entity.dim, entity.index], kind,
                    np.arange(next_element, next_element + count),
                    next_node + np.searchsorted(old_ids, node_ids))
                next_element += count
        next_node += len(old_ids)
