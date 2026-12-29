"""
identity_owners - Map converter ids (PersistentIDs) to Gmsh entities by identity.

The converter and the mesher read the model with the same CadQuery importer and
the same OCC build. The converter numbers the entities of each part by OCC's
indexed map of the part's shape (``V{i}``, ``E{i}``, ``F{i}``, ``S{i}``: map
entry i + 1). The mesher gives Gmsh one OCC compound of all parts, and Gmsh tags
follow the indexed map of that compound. So an id maps to a Gmsh tag through
the compound's map, with no geometric matching (RSA Assembly-Meshing D11).

Vertices map through their edges: some STEP files give Gmsh a vertex order that
differs from the map, while the edge order stays the same.

Each map entry is checked by centre and measure. A mismatch stops the run with
a message; it never gives a wrong owner.
"""

import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import cadquery as cq
import gmsh
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID, TopAbs_VERTEX
from OCP.TopExp import TopExp, TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.TopTools import TopTools_IndexedMapOfShape

_KINDS = (TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID)
# The order in which Gmsh numbers a compound: solids, then shapes that are not
# part of a shape of the kind before.
_FREE_KINDS = ((TopAbs_SOLID, None), (TopAbs_FACE, TopAbs_SOLID),
               (TopAbs_EDGE, TopAbs_FACE), (TopAbs_VERTEX, TopAbs_EDGE))
_DIM_OF_LETTER = {"V": 0, "E": 1, "F": 2, "S": 3}
_TOL = 1e-6   # relative to the model size or the measure; the spike: <= 1e-9


class IdentityOwnerError(ValueError):
    """An owner entry does not map to exactly one Gmsh entity."""


@dataclass(frozen=True)
class IdentityOwner:
    """An owner entry: the owner of a part (``id`` None) or of one entity.

    ``part`` is the component index path from the top-level component; an
    empty path is the top-level part. ``id`` is a PersistentID of that part.
    """
    owner: str
    part: Tuple[int, ...]
    id: Optional[str] = None


@dataclass
class Leaf:
    """One part of the model, placed in the model frame."""
    path: Tuple[int, ...]
    shape: object   # TopoDS_Shape, located


def list_model_leaves(cq_object) -> List[Leaf]:
    """The parts of the model in depth-first order (the composite leaf order)."""
    if isinstance(cq_object, cq.Assembly):
        leaves: List[Leaf] = []
        _collect(cq_object, cq_object.loc, (), leaves)
        return leaves
    return [Leaf((), _get_shape(cq_object).wrapped)]


def _collect(asm, loc, path, leaves):
    # An instance with its own shape and children (cq.Assembly(base).add(...))
    # gives a leaf for its shape at its own path, before its children. RSA
    # gives no Part that path, so the shape is meshed with no owner, as the
    # STEP export of the assembly did.
    if asm.obj is not None:
        leaves.append(Leaf(path, _get_shape(asm.obj).moved(loc).wrapped))
    for i, child in enumerate(asm.children):
        _collect(child, loc * child.loc, path + (i,), leaves)


def _get_shape(obj):
    if isinstance(obj, cq.Workplane):
        vals = [v for v in obj.vals() if isinstance(v, cq.Shape)]
        return vals[0] if len(vals) == 1 else cq.Compound.makeCompound(vals)
    return obj


def build_compound(leaves: List[Leaf]):
    """One OCC compound of all parts, in the order that Gmsh numbers it.

    Gmsh numbers the solids (and their faces, edges and vertices) first, then
    the free faces, the free edges and the free vertices. So the compound
    holds the solids of all parts first, in leaf order, then the free shapes
    of each kind; its indexed map then follows the Gmsh tags. Solids keep the
    leaf order, so composite leaf i is still Gmsh volume i.
    """
    groups = [[], [], [], []]
    for leaf in leaves:
        for i, (kind, avoid) in enumerate(_FREE_KINDS):
            explorer = (TopExp_Explorer(leaf.shape, kind) if avoid is None
                        else TopExp_Explorer(leaf.shape, kind, avoid))
            while explorer.More():
                groups[i].append(explorer.Current())
                explorer.Next()
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    for group in groups:
        for shape in group:
            builder.Add(compound, shape)
    return compound


def import_into_gmsh(compound) -> None:
    """Give the compound to Gmsh as it is (no STEP round trip, no healing)."""
    gmsh.model.occ.importShapesNativePointer(compound._address(),
                                             highestDimOnly=False)
    gmsh.model.occ.synchronize()


def build_owner_map(owners: List[IdentityOwner], leaves: List[Leaf],
                    compound) -> Dict[Tuple[int, int], str]:
    """The ``(dim, tag) -> owner`` map of the owner entries.

    Raises IdentityOwnerError for an unknown part path or id, for an entity
    whose Gmsh counterpart has another centre or measure, and for an entity
    with two owners.
    """
    by_path = {leaf.path: leaf for leaf in leaves}
    whole = _maps(compound)
    tol = _TOL * _get_model_size()
    local_cache: Dict[Tuple[int, ...], list] = {}
    vertex_tags: Dict[Tuple[int, ...], Dict[int, int]] = {}
    result: Dict[Tuple[int, int], str] = {}

    def add(key, owner, what):
        if result.setdefault(key, owner) != owner:
            raise IdentityOwnerError(
                f"{what} has two owners: {result[key]!r} and {owner!r}.")

    for entry in owners:
        leaf = by_path.get(tuple(entry.part))
        if leaf is None:
            raise IdentityOwnerError(
                f"owner {entry.owner!r}: the model has no part at component "
                f"path {list(entry.part)}.")
        if leaf.path not in local_cache:
            local_cache[leaf.path] = _maps(leaf.shape)
        local = local_cache[leaf.path]
        what = f"owner {entry.owner!r} (part {list(entry.part)}"
        if entry.id is None:
            for i in range(1, local[3].Extent() + 1):
                tag = _find_tag(whole, 3, local[3].FindKey(i), what + ")")
                _check(3, local[3].FindKey(i), tag, tol, what + ")")
                add((3, tag), entry.owner, f"volume {tag}")
            continue
        dim, index = _parse_id(entry.id, what + ")")
        what = f"{what}, {entry.id})"
        if index >= local[dim].Extent():
            raise IdentityOwnerError(
                f"{what}: the part has {local[dim].Extent()} entities of that "
                f"kind.")
        shape = local[dim].FindKey(index + 1)
        if dim == 0:
            if not vertex_tags:
                vertex_tags.update(_find_vertex_tags(leaves, whole))
            tag = vertex_tags[leaf.path].get(index + 1)
            if tag is None:
                tag = _find_tag(whole, 0, shape, what)
        else:
            tag = _find_tag(whole, dim, shape, what)
        _check(dim, shape, tag, tol, what)
        add((dim, tag), entry.owner, f"Gmsh entity ({dim}, {tag})")
    return result


def find_part_volumes(leaves: List[Leaf], compound) -> Dict[Tuple[int, ...], List[int]]:
    """Part path -> the Gmsh volume tags of the part."""
    whole = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(compound, TopAbs_SOLID, whole)
    result = {}
    for leaf in leaves:
        solids = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(leaf.shape, TopAbs_SOLID, solids)
        result[leaf.path] = [whole.FindIndex(solids.FindKey(i))
                             for i in range(1, solids.Extent() + 1)]
    return result


def find_entity_tags(leaf: Leaf, compound) -> Dict[Tuple[int, int], int]:
    """``(dim, index in the part's own map) -> Gmsh tag`` for all entities.

    ``compound`` is the one that the open session imported. Raises
    IdentityOwnerError when an entity is not in it, has another centre or
    measure there, or shares its tag with another entity of the part.
    """
    what = f"part {list(leaf.path)}"
    whole, local = _maps(compound), _maps(leaf.shape)
    vertex_tags = _find_vertex_tags([leaf], whole)[leaf.path]
    tol = _TOL * _get_model_size()
    result: Dict[Tuple[int, int], int] = {}
    for dim, shapes in enumerate(local):
        for index in range(1, shapes.Extent() + 1):
            shape = shapes.FindKey(index)
            tag = vertex_tags.get(index) if dim == 0 else None
            if tag is None:
                tag = _find_tag(whole, dim, shape, what)
            _check(dim, shape, tag, tol, what)
            result[dim, index] = tag
    if len({(dim, tag) for (dim, _), tag in result.items()}) != len(result):
        raise IdentityOwnerError(
            f"{what}: two entities have one Gmsh entity.")
    return result


def get_number_of_solids(shape) -> int:
    """The number of different solids in the shape."""
    return _maps(shape)[3].Extent()


def _parse_id(pid, what):
    dim = _DIM_OF_LETTER.get(pid[:1])
    if dim is None or not pid[1:].isdigit():
        raise IdentityOwnerError(
            f"{what}: the id must be V, E, F or S and an index.")
    return dim, int(pid[1:])


def _maps(shape):
    maps = []
    for kind in _KINDS:
        m = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(shape, kind, m)
        maps.append(m)
    return maps


def _find_tag(whole, dim, shape, what):
    tag = whole[dim].FindIndex(shape)
    if tag == 0:
        raise IdentityOwnerError(f"{what}: the entity is not in the model.")
    return tag


def _find_vertex_tags(leaves, whole) -> Dict[Tuple[int, ...], Dict[int, int]]:
    """Part path -> (local vertex index -> Gmsh vertex tag).

    A vertex maps through the first or last vertex of an edge that holds it.
    A vertex on no edge is not in the result; it maps by its index in the
    compound's map, like the other kinds.
    """
    result: Dict[Tuple[int, ...], Dict[int, int]] = {}
    for leaf in leaves:
        local = _maps(leaf.shape)
        tags: Dict[int, int] = {}
        for e in range(1, local[1].Extent() + 1):
            edge = TopoDS.Edge_s(local[1].FindKey(e))
            ends = [abs(t) for _, t in gmsh.model.getBoundary(
                [(1, whole[1].FindIndex(edge))], combined=False, oriented=True)]
            if len(ends) == 1:      # a closed edge
                ends = ends * 2
            if len(ends) != 2:
                continue            # a degenerate edge has no Gmsh boundary
            firsts = (TopExp.FirstVertex_s(edge), TopExp.LastVertex_s(edge))
            for vertex, tag in zip(firsts, ends):
                tags.setdefault(local[0].FindIndex(vertex), tag)
        result[leaf.path] = tags
    return result


def _get_model_size():
    x0, y0, z0, x1, y1, z1 = gmsh.model.getBoundingBox(-1, -1)
    return max(1.0, math.dist((x0, y0, z0), (x1, y1, z1)))


def _check(dim, shape, tag, tol, what):
    """The OCC entity and the Gmsh entity must have one centre and measure."""
    if dim == 0:
        p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(shape))
        center, measure = (p.X(), p.Y(), p.Z()), None
        gmsh_center = gmsh.model.getValue(0, tag, [])
    else:
        props = GProp_GProps()
        (BRepGProp.LinearProperties_s, BRepGProp.SurfaceProperties_s,
         BRepGProp.VolumeProperties_s)[dim - 1](shape, props)
        c = props.CentreOfMass()
        center, measure = (c.X(), c.Y(), c.Z()), props.Mass()
        gmsh_center = gmsh.model.occ.getCenterOfMass(dim, tag)
    distance = math.dist(center, gmsh_center)
    measure_error = (0.0 if measure is None else
                     abs(measure - gmsh.model.occ.getMass(dim, tag)))
    if distance > tol or measure_error > _TOL * max(1.0, abs(measure or 0.0)):
        raise IdentityOwnerError(
            f"{what}: Gmsh entity ({dim}, {tag}) is not the same entity "
            f"(centre distance {distance:.3g}, measure difference "
            f"{measure_error:.3g}). The Gmsh numbering differs from OCC's.")
