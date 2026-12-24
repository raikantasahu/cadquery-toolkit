"""
part_sizes - Give each part of an assembly its own element size and sag
tolerance.

Gmsh's size options are global. One size for a whole assembly is too large for
its small parts, and it also lifts the lower size bound, which then cancels the
sag tolerance on their small radii. A size callback applies the limits of the
part that owns each entity, so each part gets the mesh it would get alone.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

import gmsh

from .identity_owners import find_part_volumes


class PartSizeError(ValueError):
    """A part size entry does not name a part of the model."""


@dataclass(frozen=True)
class PartSize:
    """The size settings of the part at a component index path."""
    part: Tuple[int, ...]
    element_size: float
    relative_sag_tolerance: Optional[float] = None


def apply_part_sizes(part_sizes: List[PartSize], leaves, compound,
                     default: PartSize, elements_per_circle, min_size) -> None:
    """Set the Gmsh size options and the size callback for the parts.

    ``default`` holds the settings of a part with no entry. The two functions
    are the mesher's own rules for one part: ``elements_per_circle(sag)`` and
    ``min_size(element_size, sag)``.
    """
    by_path = {size.part: size for size in part_sizes}
    volumes = find_part_volumes(leaves, compound)
    unknown = sorted(set(by_path) - set(volumes))
    if unknown:
        raise PartSizeError(
            f"mesh.parts: the model has no part at component path "
            f"{list(unknown[0])}.")

    used = [by_path.get(path, default) for path in volumes]
    circles = {size: (elements_per_circle(size.relative_sag_tolerance)
                      if size.relative_sag_tolerance else 0.0)
               for size in [*used, default]}
    finest = max(circles.values())

    def limits(size):
        # Gmsh computes its curvature size for `finest`; the last value scales
        # it to this part. None: the part has no sag tolerance.
        n = circles[size]
        return (min_size(size.element_size, size.relative_sag_tolerance),
                size.element_size, finest / n if n else None)

    by_entity = {}
    for size, tags in zip(used, volumes.values()):
        for dim_tag in _compute_closure([(3, tag) for tag in tags]):
            by_entity[dim_tag] = limits(size)
    fallback = limits(default)

    def compute_size_at(dim, tag, x, y, z, lc):
        low, high, scale = by_entity.get((dim, tag), fallback)
        if dim == 3 or scale is None:
            return high
        return max(low, min(high, lc * scale))

    every = [*by_entity.values(), fallback]
    gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", finest)
    gmsh.option.setNumber("Mesh.CharacteristicLengthMin",
                          min(low for low, _, _ in every))
    gmsh.option.setNumber("Mesh.CharacteristicLengthMax",
                          max(high for _, high, _ in every))
    gmsh.model.mesh.setSizeCallback(compute_size_at)


def _compute_closure(dim_tags):
    """The entities and all their boundary entities."""
    found = set(dim_tags)
    while dim_tags:
        dim_tags = gmsh.model.getBoundary(dim_tags, combined=False,
                                          oriented=False)
        found.update(dim_tags)
    return found
