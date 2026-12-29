#!/usr/bin/env python3
"""
mesh_step_model.py - Generate a volumetric mesh from a STEP file.

Reads a STEP file and generates a volumetric mesh using Gmsh.  Mesh
controls and output format are specified in a YAML config file.

Usage:
    python mesh_step_model.py input.step mesh_config.yaml
    python mesh_step_model.py input.step mesh_config.yaml -o output.json
    python mesh_step_model.py input.step mesh_config.yaml --name my_part

Example config (mesh_config.yaml):

    mesh:
      elementType: tet4             # tet4, tet10, hex8, hex20, hex27
      elementSize: 5.0
      relativeSagTolerance: 0.01    # optional; max sag/radius on curved faces
      # Optional refinement (tet/recombined-hex), anchored by coordinate
      # (portable across the CAD->gmsh boundary): 'at' = a point/vertex,
      # 'samples' = points along an edge (refine from the whole curve).
      localRefinement:              # refine only one part near the anchor
        at: [0, 0, -10]
        fineSize: 0.1
        radius: 2.0
        part: 0                     # optional: 0-based part to confine to
      contactRefinement:            # refine all parts near the anchor
        samples: [[0, 0, -10], [0, 20, -10]]   # an edge (contact line)
        fineSize: 0.05
        radius: 1.0
      # Optional: the controls of single parts of an assembly, by component
      # index path. An elementType, elementSize or relativeSagTolerance that is
      # absent takes the value above. When an entry has another elementType, an
      # extrusion or a localRefinement, each part is meshed alone. Then the
      # localRefinement, contactRefinement and extrusion of the mesh block
      # (as above) are not permitted.
      parts:
        - part: [1, 0]
          elementType: hex8
          elementSize: 1.0
          relativeSagTolerance: 0.01
          localRefinement:          # one entry or a list; no 'part' key
            at: [0, 0, -10]
            fineSize: 0.1
            radius: 2.0
        - part: [0]                 # extruded hex8
          extrusion:
            capFace: [0, 0, 5]      # centroid, or a face id of the part (F4)
            capFaceArea: 100.0      # optional check of the centroid
            numLayers: 3

    output:
      format: xml             # xml, json (MeshData formats), or msh;
                              # an -o extension overrides it
      composite: true         # optional, xml/json only: true or false
                              # (an empty value is an error). One child
                              # mesh per part, nested by sub-assembly.
                              # When the key is absent: a composite for
                              # two or more volumes, else a single mesh.
                              # When it is true: always a composite
"""

import argparse
import logging
import sys
from dataclasses import replace
from pathlib import Path

import yaml

from importer import step_importer
from mesher.gmsh_mesher import (
    MeshConfig, MeshType, MeshValidationError, ExtrusionSpec, RefinementSpec,
)
from mesher import create_mesh, HAS_GMSH, MESH_TYPES
from meshconfig import parse_mesh_basics

_FORMAT_EXTENSIONS = {
    "xml": ".xml",
    "json": ".json",
    "msh": ".msh",
}
_EXTENSION_FORMATS = {ext: fmt for fmt, ext in _FORMAT_EXTENSIONS.items()}

_PART_KEYS = {"part", "elementType", "elementSize", "relativeSagTolerance",
              "extrusion", "localRefinement"}
_EXTRUSION_KEYS = {"capFace", "capFaceArea", "numLayers"}
_REFINEMENT_KEYS = {"at", "samples", "fineSize", "radius"}


def _parse_refinements(mesh_cfg, parser, prefix="mesh."):
    """Build RefinementSpec list from mesh.localRefinement / contactRefinement.

    Each key may hold one entry (a dict) or several (a list of dicts). Every
    entry needs positive ``fineSize`` and ``radius`` plus an anchor: ``at:
    [x, y, z]`` for a vertex (point) refinement, or ``samples: [[x,y,z], ...]``
    (>= 2 points) for an edge (curve) refinement. ``localRefinement`` may add
    ``part`` (0-based volume index) to pick the body to confine it to.
    ``prefix`` is the text before the key in a message.
    """
    specs = []
    for key, scope in (("localRefinement", "local"),
                       ("contactRefinement", "contact")):
        cfg = mesh_cfg.get(key)
        if not cfg:
            continue
        entries = cfg if isinstance(cfg, list) else [cfg]
        for entry in entries:
            if not isinstance(entry, dict):
                parser.error(f"{prefix}{key} must be a mapping (or list of them)")
            try:
                fine_size = float(entry["fineSize"])
                radius = float(entry["radius"])
            except (KeyError, TypeError, ValueError):
                parser.error(f"{prefix}{key} requires numeric 'fineSize', 'radius'")
            if fine_size <= 0 or radius <= 0:
                parser.error(
                    f"{prefix}{key}: 'fineSize' and 'radius' must be positive")
            part = _parse_refine_part(entry, key, parser)

            samples = entry.get("samples")
            if samples is not None:
                if not (isinstance(samples, list) and len(samples) >= 2):
                    parser.error(
                        f"{prefix}{key}: 'samples' must be a list of >= 2 [x,y,z]")
                try:
                    samples = [tuple(float(c) for c in s) for s in samples]
                except (TypeError, ValueError):
                    parser.error(f"{prefix}{key}: 'samples' must be [x,y,z] points")
                specs.append(RefinementSpec(
                    edge_samples=samples, fine_size=fine_size, radius=radius,
                    scope=scope, part_index=part))
                continue

            at = entry.get("at")
            if not (isinstance(at, (list, tuple)) and len(at) == 3):
                parser.error(
                    f"{prefix}{key} requires 'at: [x, y, z]' (or 'samples' for an "
                    f"edge)")
            try:
                at = tuple(float(v) for v in at)
            except (TypeError, ValueError):
                parser.error(f"{prefix}{key}: 'at' must be numeric [x, y, z]")
            specs.append(RefinementSpec(
                at=at, fine_size=fine_size, radius=radius, scope=scope,
                part_index=part))
    return specs


def _parse_refine_part(entry, key, parser):
    """Optional 0-based ``part`` (volume index) for a refinement entry, or None."""
    part = entry.get("part")
    if part is None:
        return None
    try:
        return int(part)
    except (TypeError, ValueError):
        parser.error(f"mesh.{key}: 'part' must be an integer index")


def _is_part_path(part):
    """True for a component index path: a list of integers >= 0."""
    return isinstance(part, list) and all(
        isinstance(i, int) and i >= 0 for i in part)


def _format_part_prefix(path):
    """The text before a message about one ``mesh.parts`` entry."""
    return f"mesh.parts, part {list(path)}: "


def _check_known_keys(cfg, known, prefix, parser):
    unknown = sorted(str(key) for key in set(cfg) - known)
    if unknown:
        parser.error(f"{prefix}unknown key '{unknown[0]}' (expected one of: "
                     f"{', '.join(sorted(known))})")


def _parse_part_sizes(mesh_cfg, parser):
    """Build the PartSize list from ``mesh.parts``, in the entry order."""
    from mesher.part_sizes import PartSize
    entries = mesh_cfg.get("parts") or []
    if not isinstance(entries, list):
        parser.error("mesh.parts must be a list")
    sizes = {}
    for entry in entries:
        if not isinstance(entry, dict) or not _is_part_path(entry.get("part")):
            parser.error("each mesh.parts entry needs 'part': a list of "
                         "component indexes")
        path = tuple(entry["part"])
        if path in sizes:
            parser.error(f"mesh.parts has two entries for part {list(path)}")
        prefix = _format_part_prefix(path)
        _check_known_keys(entry, _PART_KEYS, prefix, parser)
        try:
            _, size, sag = parse_mesh_basics(
                {**mesh_cfg, **entry},
                lambda message: parser.error(prefix + message))
        except (TypeError, ValueError):
            parser.error(f"{prefix}elementSize and relativeSagTolerance must "
                         f"be numbers")
        if size <= 0:
            parser.error(f"{prefix}elementSize must be positive (got {size})")
        sizes[path] = PartSize(path, size, sag)
    return list(sizes.values())


def _parse_extrusion(cfg, name, parser):
    """Build the ExtrusionSpec of an ``extrusion`` block.

    The cap face and the number of layers always travel together. ``name`` is
    the block's name in a message.
    """
    if not isinstance(cfg, dict):
        parser.error(f"{name} must be a mapping")
    cap_face = cfg.get("capFace")
    if not cap_face:
        parser.error(f"{name} requires 'capFace' (e.g. F4)")
    area = cfg.get("capFaceArea")
    is_centroid = isinstance(cap_face, (list, tuple)) and len(cap_face) == 3
    try:
        num_layers = int(cfg.get("numLayers", 1))
        area = float(area) if area is not None else None
        if is_centroid:
            cap_face = tuple(float(c) for c in cap_face)
    except (TypeError, ValueError, OverflowError):
        parser.error(f"{name}: 'numLayers', 'capFaceArea' and the coordinates "
                     f"of 'capFace' must be numbers")
    if num_layers < 1:
        parser.error(f"{name}: numLayers must be >= 1 (got {num_layers})")
    if is_centroid:
        return ExtrusionSpec(cap_face_at=cap_face, cap_face_area=area,
                             num_layers=num_layers)
    return ExtrusionSpec(cap_face=str(cap_face), num_layers=num_layers)


def _parse_part_configs(mesh_cfg, part_sizes, parser):
    """The ``{path: MeshConfig}`` of the ``mesh.parts`` entries.

    ``part_sizes`` is the result of ``_parse_part_sizes`` for the same config.
    """
    configs = {}
    for entry, size in zip(mesh_cfg.get("parts") or [], part_sizes):
        prefix = _format_part_prefix(size.part)
        for key in ("extrusion", "localRefinement"):
            if key in entry and not entry[key]:
                parser.error(f"{prefix}{key} is empty")

        element_type = entry.get("elementType",
                                 mesh_cfg.get("elementType", "tet4"))
        extrusion = None
        if "extrusion" in entry:
            if entry.get("elementType", "hex8") != "hex8":
                parser.error(f"{prefix}an extrusion produces hex8, not "
                             f"'{element_type}'")
            element_type = "hex8"
            extrusion = _parse_extrusion(
                entry["extrusion"], f"{prefix}extrusion", parser)
            _check_known_keys(entry["extrusion"], _EXTRUSION_KEYS,
                              f"{prefix}extrusion: ", parser)

        blocks = entry.get("localRefinement") or []
        for block in blocks if isinstance(blocks, list) else [blocks]:
            if isinstance(block, dict):
                _check_known_keys(block, _REFINEMENT_KEYS,
                                  f"{prefix}localRefinement: ", parser)
        # "contact" refines all the solids of the part: the part is alone.
        refinements = [
            replace(spec, scope="contact") for spec in _parse_refinements(
                {"localRefinement": blocks}, parser, prefix)]

        configs[size.part] = MeshConfig(
            mesh_type=MESH_TYPES[element_type],
            element_size=size.element_size,
            relative_sag_tolerance=size.relative_sag_tolerance,
            extrusion=extrusion, refinements=refinements)
    return configs


def _needs_part_meshing(part_configs, mesh_type: MeshType):
    """True when a part needs more than its own size and sag tolerance."""
    return any(config.extrusion or config.refinements
               or config.mesh_type != mesh_type
               for config in part_configs.values())


def _parse_owners(owners_cfg, parser):
    """Return ``(entity_owners, selections)`` from the config's ``owners``.

    ``owners`` may be the legacy mapping ``{PersistentID: label}`` (returned as
    entity_owners) or a geometric list of entries with ``owner``, ``kind``
    (vertex/edge/face/part) and geometry (``at: [x,y,z]`` for vertex/face/part,
    ``samples: [[x,y,z], ...]`` for edge; faces accept ``area``; vertices accept
    ``part`` for disambiguation) — returned as resolver selections — or an
    identity list of entries with ``owner``, ``part`` (the component index
    path, ``[]`` for the top-level part) and an optional ``id`` (a PersistentID
    of that part, such as ``F3``; no ``id`` owns the part's volumes) — returned
    as ``IdentityOwner`` selections. A list has one form only.
    """
    if not owners_cfg:
        return {}, None
    if isinstance(owners_cfg, dict):
        return owners_cfg, None
    if not isinstance(owners_cfg, list):
        parser.error("owners must be a mapping (legacy) or a list (geometric)")

    if any(isinstance(e, dict) and "kind" not in e for e in owners_cfg):
        return {}, _build_identity_owners(owners_cfg, parser)

    selections = []
    for e in owners_cfg:
        if not isinstance(e, dict):
            parser.error("each geometric owner must be a mapping")
        owner, kind = e.get("owner"), e.get("kind")
        if not owner or kind not in ("vertex", "edge", "face", "part"):
            parser.error("geometric owner needs 'owner' and 'kind' "
                         "(vertex|edge|face|part)")
        if kind == "edge":
            samples = e.get("samples")
            if not (isinstance(samples, list) and len(samples) >= 2):
                parser.error("edge owner needs 'samples': [[x,y,z], ...] (>=2)")
            anchor = {"kind": "edge",
                      "samples": [tuple(map(float, s)) for s in samples]}
        else:
            at = e.get("at")
            if not (isinstance(at, (list, tuple)) and len(at) == 3):
                parser.error(f"{kind} owner needs 'at': [x, y, z]")
            at = tuple(map(float, at))
            if kind == "vertex":
                anchor = {"kind": "vertex", "at": at}
                if e.get("part") is not None:
                    anchor["part"] = int(e["part"])
            elif kind == "part":
                anchor = {"kind": "part", "centroid": at}
            else:
                anchor = {"kind": "face", "centroid": at}
                if e.get("area") is not None:
                    anchor["area"] = float(e["area"])
        selections.append((anchor, str(owner), bool(e.get("required", True))))
    return {}, selections


def _build_identity_owners(owners_cfg, parser):
    from mesher.identity_owners import IdentityOwner
    selections = []
    for e in owners_cfg:
        if not isinstance(e, dict) or "kind" in e:
            parser.error("owners: identity and geometric entries cannot be "
                         "mixed")
        owner, part, pid = e.get("owner"), e.get("part", []), e.get("id")
        if not owner or not _is_part_path(part):
            parser.error("identity owner needs 'owner' and 'part': a list of "
                         "component indexes")
        if pid is not None and not isinstance(pid, str):
            parser.error("identity owner 'id' must be a PersistentID string")
        selections.append(IdentityOwner(str(owner), tuple(part), pid))
    return selections


_DIM_LABEL = {0: "vertex", 1: "edge", 2: "face", 3: "part"}
_DIM_MEASURE = {1: "length", 2: "area", 3: "volume"}


def _list_entities(step_path, name):
    """Print the model's entity manifest (geometry per entity) and return.

    The model is imported as a mesh run imports it, so the tags agree.
    """
    import gmsh
    from mesher.identity_owners import build_compound, import_into_gmsh, list_model_leaves
    from mesher.resolver import GeometricResolver
    model = step_importer.read(step_path)
    gmsh.initialize()
    gmsh.option.setNumber("General.Terminal", 0)
    gmsh.model.add(name)
    try:
        import_into_gmsh(build_compound(list_model_leaves(model)))
        entities = GeometricResolver().describe_entities()
    finally:
        gmsh.finalize()
    _print_manifest(entities)


def _print_manifest(entities):
    by_dim = {}
    for e in entities:
        by_dim.setdefault(e["dim"], []).append(e)
    for dim in range(4):
        ents = by_dim.get(dim, [])
        if not ents:
            continue
        print(f"\n# {len(ents)} {_DIM_LABEL[dim]}(s)")
        for e in sorted(ents, key=lambda x: x["tag"]):
            cx, cy, cz = e["com"]
            line = (f"  {_DIM_LABEL[dim]} {e['tag']}: "
                    f"at [{cx:.4g}, {cy:.4g}, {cz:.4g}]")
            if dim in _DIM_MEASURE:
                line += f"  {_DIM_MEASURE[dim]}={e['meas']:.4g}"
            print(line)


def main():
    logging.basicConfig(
        level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(
        description="Generate a volumetric mesh from a STEP file.",
    )
    parser.add_argument("input", help="Path to a .step or .stp file")
    parser.add_argument("config", nargs="?",
                        help="Path to a YAML mesh config file")
    parser.add_argument(
        "-o", "--output",
        help="Output path; its extension (.xml, .json, .msh) sets the format, "
             "overriding the config (defaults to <input>.<ext> based on "
             "config format)",
    )
    parser.add_argument(
        "--name",
        help="Model name for the Gmsh model (defaults to the input file stem)",
    )
    parser.add_argument(
        "--list-entities", action="store_true",
        help="Print the model's entity manifest (vertex/edge/face/part with "
             "centroid and measure) for authoring geometric references, and "
             "exit.",
    )
    args = parser.parse_args()

    # --- Validate input STEP file ---
    input_path = Path(args.input)
    if not input_path.exists():
        parser.error(f"input file not found: {input_path}")
    if input_path.suffix.lower() not in (".step", ".stp"):
        parser.error(
            f"unexpected input extension '{input_path.suffix}' "
            f"(expected .step or .stp)"
        )

    name = args.name or input_path.stem

    # --- Entity manifest (discovery), then exit ---
    if args.list_entities:
        _list_entities(str(input_path), name)
        return

    if not args.config:
        parser.error("a config file is required (unless --list-entities)")

    # --- Read config ---
    config_path = Path(args.config)
    if not config_path.exists():
        parser.error(f"config file not found: {config_path}")
    with open(config_path, encoding="utf-8") as f:
        config = yaml.safe_load(f)

    mesh_cfg = config.get("mesh", {})
    output_cfg = config.get("output", {})
    entity_owners, owner_selections = _parse_owners(config.get("owners"), parser)

    element_type_str, element_size, relative_sag_tolerance = parse_mesh_basics(
        mesh_cfg, parser.error)
    mesh_owner = mesh_cfg.get("owner")

    part_sizes = _parse_part_sizes(mesh_cfg, parser)
    part_configs = _parse_part_configs(mesh_cfg, part_sizes, parser)
    if _needs_part_meshing(part_configs, MESH_TYPES[element_type_str]):
        part_sizes = []
        for key in ("extrusion", "localRefinement", "contactRefinement"):
            if mesh_cfg.get(key):
                parser.error(
                    f"mesh.{key} cannot be combined with an elementType, "
                    f"extrusion or localRefinement in mesh.parts. Put it into "
                    f"the entries of mesh.parts")
    else:
        part_configs = {}   # sizes only: one session for the full model

    # The presence of an extrusion selects structured-hex meshing.
    extrusion = None
    if mesh_cfg.get("extrusion"):
        extrusion = _parse_extrusion(
            mesh_cfg["extrusion"], "mesh.extrusion", parser)
        if element_type_str != "hex8":
            parser.error(
                "mesh.extrusion produces hex8; set elementType: hex8 "
                f"(got '{element_type_str}')"
            )

    refinements = _parse_refinements(mesh_cfg, parser)

    output_format = output_cfg.get("format", "msh")
    if output_format not in _FORMAT_EXTENSIONS:
        parser.error(
            f"unknown output format '{output_format}' "
            f"(expected one of: {', '.join(_FORMAT_EXTENSIONS)})"
        )
    composite_explicit = "composite" in output_cfg
    composite = output_cfg.get("composite", True)
    if not isinstance(composite, bool):
        parser.error(f"output.composite must be true or false "
                     f"(got {composite!r})")

    # --- Resolve output path ---
    if args.output:
        output_path = Path(args.output)
        ext_format = _EXTENSION_FORMATS.get(output_path.suffix.lower())
        if ext_format is None:
            parser.error(
                f"--output '{output_path}' must end in one of: "
                f"{', '.join(_EXTENSION_FORMATS)}")
        if ext_format != output_format:
            print(f"Note: writing {ext_format} to match --output "
                  f"'{output_path}' (the config's output.format is "
                  f"'{output_format}')", file=sys.stderr)
            output_format = ext_format
    else:
        output_path = input_path.with_suffix(_FORMAT_EXTENSIONS[output_format])

    name = args.name or input_path.stem
    owner = mesh_owner or name

    if not HAS_GMSH:
        parser.error("Gmsh is not installed. Run: pip install gmsh")

    # --- Mesh ---
    from mesher.part_sizes import PartSizeError
    model = step_importer.read(str(input_path))

    try:
        mesher, stats = create_mesh(
            model, element_type_str, element_size, model_name=name,
            relative_sag_tolerance=relative_sag_tolerance,
            extrusion=extrusion, refinements=refinements,
            part_sizes=part_sizes, part_configs=part_configs,
        )
    except (MeshValidationError, PartSizeError) as e:
        # create_mesh's generate() finalizes the session on error.
        parser.error(str(e))

    if stats.get("warning"):
        print(f"Warning: {stats['warning']}")

    # MeshData formats: a model with two or more parts is written as a
    # composite (one child mesh per part) unless output.composite is false.
    # An explicit output.composite: true gives a composite for one part too.
    if composite and (stats["volume_count"] > 1 or composite_explicit):
        save_meshdata = {"xml": mesher.save_as_composite_meshdata_xml,
                         "json": mesher.save_as_composite_meshdata_json}
    else:
        save_meshdata = {"xml": mesher.save_as_meshdata_xml,
                         "json": mesher.save_as_meshdata_json}
    save = save_meshdata.get(output_format)
    if save is None:
        mesher.save(str(output_path))
    else:
        try:
            save(str(output_path), owner=owner, entity_owners=entity_owners,
                 selections=owner_selections)
        except ValueError as e:
            mesher.finalize()
            parser.error(str(e))

    print(
        f"Wrote {output_path} "
        f"(nodes={stats['node_count']}, "
        f"elements={stats['element_count']}, "
        f"types={stats['element_types']})"
    )

    mesher.finalize()


if __name__ == "__main__":
    main()
