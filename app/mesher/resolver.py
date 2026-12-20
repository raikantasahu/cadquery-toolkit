"""Geometric entity resolver — source-agnostic identity for the mesher.

Resolves a geometric *anchor* (a coordinate, edge sample points, or a face
centroid+area) to the gmsh entity tag(s) it denotes, independent of any tool- or
app-specific numbering. This is the single mechanism every entity-identity
consumer (owner containers, cap face, refinement) routes through. See
docs/plans/Geometric-Entity-Identification/.

Operates on the *current* gmsh model: the caller must have imported geometry and
called gmsh.model.occ.synchronize() before constructing a resolver. gmsh entity
tags are per-dimension, so resolution is always within a dimension.
"""
import logging
import math

import gmsh

logger = logging.getLogger(__name__)

# Face/extent acceptance band: a matched entity's measure (area/length) must be
# within this ratio of the reference's (retaincad's ~10%).
_MEAS_LO, _MEAS_HI = 0.90, 1.10

# Anchor kind -> gmsh dimension.
_KIND_DIM = {"vertex": 0, "edge": 1, "face": 2, "part": 3}


class EntityResolutionError(RuntimeError):
    """An anchor could not be resolved to a matching gmsh entity, or the match
    failed the geometric self-check. Loud by design (Feature R6)."""


def _dist(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


class GeometricResolver:
    def __init__(self, tol=None):
        bb = gmsh.model.getBoundingBox(-1, -1)
        self._diag = math.sqrt(sum((bb[i + 3] - bb[i]) ** 2 for i in range(3)))
        # Scale-relative base tolerance; grown adaptively up to _tol_max.
        self._tol = tol if tol is not None else max(1e-9, self._diag * 1e-6)
        self._tol_max = max(self._tol, self._diag * 1e-2)
        self._index = self._build_index()
        self._pt_to_vols = self._build_point_volume_map()
        self._volume_indexes = {}

    # ---------- index / manifest ----------
    def _build_index(self):
        """Per-dim list of {tag, com, meas, bbox, name}, computed once."""
        index = {d: [] for d in range(4)}
        for d in range(4):
            for _, t in gmsh.model.getEntities(d):
                com = (gmsh.model.getValue(0, t, []) if d == 0
                       else gmsh.model.occ.getCenterOfMass(d, t))
                meas = 0.0 if d == 0 else gmsh.model.occ.getMass(d, t)
                index[d].append({
                    "tag": t,
                    "com": tuple(float(c) for c in com),
                    "meas": float(meas),
                    "bbox": gmsh.model.getBoundingBox(d, t),
                })
        return index

    def _build_point_volume_map(self):
        """{point tag: set(volume tags)} so a vertex can be disambiguated by
        its owning part (Feature R5)."""
        out = {}
        for _, vol in gmsh.model.getEntities(3):
            for d, t in gmsh.model.getBoundary([(3, vol)], oriented=False,
                                               recursive=True):
                if d == 0:
                    out.setdefault(abs(t), set()).add(vol)
        return out

    def describe_entities(self):
        """Manifest: every entity's dim/tag/centroid/measure/bbox.

        No name field: gmsh's STEP importer does not surface per-entity STEP
        names (only an OCC shape-tree label such as "Shapes/SOLID"), so a "name"
        here would be misleading. Real STEP entity names would need an XDE/CAF
        import path.
        """
        return [dict(dim=d, tag=e["tag"], com=e["com"], meas=e["meas"],
                     bbox=e["bbox"]) for d in range(4) for e in self._index[d]]

    # ---------- resolution ----------
    def resolve_vertex(self, xyz, volume=None):
        matches = self._near_coms(0, xyz)
        if volume is not None:
            matches = [t for t in matches
                       if volume in self._pt_to_vols.get(t, set())]
        if not matches:
            raise EntityResolutionError(
                f"no vertex near {tuple(xyz)}"
                + (f" on volume {volume}" if volume is not None else ""))
        return sorted(matches)

    def resolve_edge(self, samples):
        # Grow the tolerance from the base value, as _near_coms does, and stop
        # at the first tolerance that gives a match. A fixed _tol_max (1 % of
        # the model diagonal) lets the samples of a short edge in a large model
        # project onto its neighbours too.
        tol = self._tol
        while tol <= self._tol_max:
            out = self._edges_within(samples, tol)
            if out:
                return sorted(out)
            tol *= 4.0
        raise EntityResolutionError(
            f"no edge through samples near {tuple(samples[0])}")

    def _edges_within(self, samples, tol):
        sbox = self._expanded_box(samples, tol)
        cand = [e for e in self._index[1]
                if self._box_overlaps(e["bbox"], sbox)]
        out = [e["tag"] for e in cand
               if self._projects_within(1, e["tag"], samples, tol)]
        if not out:
            # Degenerate/seam curves can't be projected onto (OCC "null curve
            # in projection"); fall back to centroid + length match.
            scen = tuple(sum(p[i] for p in samples) / len(samples)
                         for i in range(3))
            slen = sum(_dist(samples[i], samples[i + 1])
                       for i in range(len(samples) - 1))
            out = [e["tag"] for e in cand
                   if _dist(e["com"], scen) <= tol
                   and self._length_match(e["meas"], slen, tol)]
        elif len(out) > 1:
            out = self._shortest_edges(out, samples, tol)
        return out

    def _shortest_edges(self, tags, samples, tol):
        """Of the edges that all samples lie on, the shortest ones.

        A straight edge has only its two end points as samples, and an arc
        with the same end points (a half-cylinder, a D-flat shaft) holds
        them too. The samples are a polyline on the edge, so the edge is at
        least as long as the polyline; the shortest such edge is the one the
        samples describe: the chord, not the arc. An edge shorter than the
        polyline (less a tolerance) cannot hold the samples and is dropped."""
        slen = sum(_dist(samples[i], samples[i + 1])
                   for i in range(len(samples) - 1))
        meas = {t: self._measure(1, t) for t in tags}
        fit = {t: m for t, m in meas.items() if m >= slen - tol}
        if not fit:
            return tags
        best = min(fit.values())
        return [t for t, m in fit.items() if m <= best + tol]

    def resolve_face(self, centroid, area=None, edge_anchors=None,
                     facet_samples=None):
        # (a) the surface(s) common to the face's resolved boundary edges.
        if edge_anchors:
            common = self._faces_from_edges(edge_anchors)
            if common and self._meas_ok(2, common, area):
                return sorted(common)
        # (b) centroid (+ area, + facet samples).
        tol = self._tol_for(centroid)
        cands = [e["tag"] for e in self._index[2]
                 if _dist(e["com"], centroid) <= tol
                 and (area is None or self._meas_ok(2, [e["tag"]], area))]
        if facet_samples and cands:
            # Points on the face tell apart faces with one centroid and a
            # near-equal area (the inner and outer wall of a thin tube).
            cands = self._closest_by_samples(
                {t: [(2, t)] for t in cands}, facet_samples, trimmed=False)
        if not cands:
            raise EntityResolutionError(
                f"no face near centroid {tuple(centroid)} (area={area})")
        if area is not None and not self._meas_ok(2, cands, area):
            raise EntityResolutionError(
                f"matched face(s) {cands} extent disagrees with reference "
                f"area {area} — possible merge/over-selection")
        return sorted(cands)

    def resolve_part(self, centroid, volume_measure=None,
                     surface_samples=None):
        tol = self._tol_for(centroid)
        cands = [e["tag"] for e in self._index[3]
                 if _dist(e["com"], centroid) <= tol
                 and (volume_measure is None
                      or self._meas_ok(3, [e["tag"]], volume_measure))]
        if surface_samples and cands:
            # Points on the part's surface tell apart coaxial parts with one
            # centre of mass and a near-equal volume (two nested pipes).
            cands = self._closest_by_samples(
                {v: [(2, abs(f)) for _d, f in gmsh.model.getBoundary(
                    [(3, v)], oriented=False)] for v in cands},
                surface_samples, trimmed=True)
        if len(cands) > 1 and volume_measure:
            # A rod that fills a sleeve: every rod sample is on the shared
            # circles, so on the sleeve too. The volumes are exact, so keep
            # the volume nearest to the reference.
            err = {v: abs(self._measure(3, v) - volume_measure) for v in cands}
            best = min(err.values())
            cands = [v for v in cands
                     if err[v] <= best + 1e-6 * abs(volume_measure)]
        if not cands:
            raise EntityResolutionError(
                f"no part near centroid {tuple(centroid)}")
        return sorted(cands)

    def _closest_by_samples(self, surfaces_by_cand, samples, trimmed):
        """The candidates that every sample lies on, at the smallest tolerance
        that keeps one. A candidate is given by its surfaces; a sample lies on
        it when it is near one of them. The tolerance grows from the base value
        up to ``_tol_max``, as for edges.

        gmsh projects onto the untrimmed surface, so a point on one flat end
        is at distance 0 from every face in that plane. With ``trimmed`` (the
        faces of a volume) the projection counts only when it is inside the
        trimmed face. A face candidate is already near the face centroid, and
        its samples may come from a grid over the surface, so it is not
        trimmed."""
        def far(surfaces):
            worst = 0.0
            for p in samples:
                near = math.inf
                for dim, tag in surfaces:
                    try:
                        q, uv = gmsh.model.getClosestPoint(dim, tag, p)
                        if trimmed and not gmsh.model.isInside(
                                dim, tag, list(uv), parametric=True):
                            continue
                    except Exception:
                        continue
                    near = min(near, _dist(q, p))
                worst = max(worst, near)
            return worst
        gap = {c: far(s) for c, s in surfaces_by_cand.items()}
        tol = self._tol
        while tol <= self._tol_max:
            hits = [c for c, g in gap.items() if g <= tol]
            if hits:
                return hits
            tol *= 4.0
        return []

    def volumes_of_vertex(self, point_tag):
        """Volume tags whose boundary includes the given gmsh point tag.

        Precomputed once (unlike a per-call getBoundary scan); used to confine a
        local refinement to the part its anchor vertex belongs to.
        """
        return set(self._pt_to_vols.get(point_tag, set()))

    def build_owner_map(self, selections):
        """Resolve geometric selections to a ``{(dim, tag): owner}`` map.

        Each selection is ``(anchor, owner)`` or ``(anchor, owner, required)``;
        an anchor is ``{'kind': 'vertex'|'edge'|'face'|'part', ...}``. A required
        (default) selection that fails to resolve raises; an optional one logs
        loudly and is skipped (Feature R6). gmsh tags are per-dimension, so the
        key is ``(dim, tag)``. Two different owners that resolve to one entity
        raise: one of them would otherwise be lost with no message.

        A ``part`` entry must resolve to exactly one volume. A vertex, edge or
        face anchor with ``part_owner`` is looked for only on the boundary of
        the volume of that ``part`` entry, so coincident entities of two
        touching parts get the right owners. The ``part`` entries are resolved
        first for this reason.

        An edge anchor whose samples are all one point (the pole of a sphere,
        the tip of a cone) is skipped: a degenerate edge has no mesh, and its
        point lies on a real edge, whose owner it would otherwise take.
        """
        owner_by_tag = {}
        volume_by_part = {}
        ordered = sorted(selections, key=lambda s: s[0].get("kind") != "part")
        for sel in ordered:
            anchor, owner = sel[0], sel[1]
            required = sel[2] if len(sel) > 2 else True
            if anchor.get("kind") == "edge" and self._is_one_point(
                    anchor.get("samples") or []):
                logger.debug("skipping degenerate edge %r", owner)
                continue
            try:
                part_owner = anchor.get("part_owner")
                if part_owner is None:
                    tags = self._resolve_anchor(anchor)
                elif part_owner not in volume_by_part:
                    raise EntityResolutionError(
                        f"{owner!r}: no part entry for part_owner "
                        f"{part_owner!r}")
                else:
                    tags = self._resolve_on_volume(
                        anchor, volume_by_part[part_owner])
                if anchor.get("kind") == "part":
                    if len(tags) != 1:
                        raise EntityResolutionError(
                            f"part {owner!r} matches {len(tags)} volumes "
                            f"{tags}; give 'volume' to tell them apart")
                    volume_by_part[owner] = tags[0]
            except EntityResolutionError as exc:
                if required:
                    raise
                logger.warning("skipping optional selection %r: %s", owner, exc)
                continue
            dim = _KIND_DIM[anchor["kind"]]
            for t in tags:
                other = owner_by_tag.get((dim, t))
                if other is not None and other != owner:
                    raise EntityResolutionError(
                        f"{anchor['kind']} {t} matches two owners: {other!r} "
                        f"and {owner!r}")
                owner_by_tag[(dim, t)] = owner
        return owner_by_tag

    def _resolve_anchor(self, a):
        kind = a.get("kind")
        if kind == "vertex":
            volume = a.get("volume")
            if volume is None and a.get("part") is not None:
                vols = gmsh.model.getEntities(3)
                pi = a["part"]
                if not 0 <= pi < len(vols):
                    raise EntityResolutionError(
                        f"part index {pi} out of range (0..{len(vols) - 1})")
                volume = vols[pi][1]
            return self.resolve_vertex(a["at"], volume=volume)
        if kind == "edge":
            return self.resolve_edge(a["samples"])
        if kind == "face":
            return self.resolve_face(a["centroid"], area=a.get("area"),
                                     edge_anchors=a.get("edge_anchors"),
                                     facet_samples=a.get("facet_samples"))
        if kind == "part":
            return self.resolve_part(a["centroid"],
                                     volume_measure=a.get("volume_measure"),
                                     surface_samples=a.get("surface_samples"))
        raise EntityResolutionError(f"unknown anchor kind {kind!r}")

    def _resolve_on_volume(self, anchor, volume):
        """Resolve ``anchor`` with the index cut to the boundary of ``volume``."""
        full = self._index
        self._index = self._volume_index(volume)
        try:
            return self._resolve_anchor(anchor)
        finally:
            self._index = full

    def _volume_index(self, volume):
        """The index cut to the boundary of ``volume``, built once per volume:
        every entry of an assembly part uses it."""
        cut = self._volume_indexes.get(volume)
        if cut is None:
            bound = {abs(t) for _d, t in gmsh.model.getBoundary(
                [(3, volume)], oriented=False, recursive=False)}
            dims = {2: bound}
            edges = {abs(t) for _d, t in gmsh.model.getBoundary(
                [(2, f) for f in bound], combined=False, oriented=False)}
            dims[1] = edges
            dims[0] = {abs(t) for _d, t in gmsh.model.getBoundary(
                [(1, e) for e in edges], combined=False, oriented=False)}
            cut = {d: [e for e in self._index[d]
                       if d == 3 or e["tag"] in dims[d]]
                   for d in self._index}
            self._volume_indexes[volume] = cut
        return cut

    @staticmethod
    def _is_one_point(samples):
        """True when the samples are one point up to rounding. The threshold is
        tight on purpose: a real short edge (a sliver in a large model) is
        longer than this and keeps its owner."""
        if not samples:
            return False
        first = samples[0]
        eps = 1e-9 * (1.0 + max(abs(c) for c in first))
        return all(abs(p[k] - first[k]) <= eps for p in samples for k in range(3))

    # ---------- helpers ----------
    def _near_coms(self, dim, xyz):
        """Tags whose centroid is within an adaptively grown tolerance of xyz."""
        tol = self._tol
        while tol <= self._tol_max:
            hits = [e["tag"] for e in self._index[dim]
                    if _dist(e["com"], xyz) <= tol]
            if hits:
                return hits
            tol *= 4.0
        return []

    def _tol_for(self, xyz):
        tol = self._tol
        while tol <= self._tol_max:
            if any(_dist(e["com"], xyz) <= tol for e in self._index[2]
                   ) or any(_dist(e["com"], xyz) <= tol for e in self._index[3]):
                return tol
            tol *= 4.0
        return self._tol_max

    def _measure(self, dim, tag):
        for e in self._index[dim]:
            if e["tag"] == tag:
                return e["meas"]
        return 0.0

    def _meas_ok(self, dim, tags, ref):
        if ref is None:
            return True
        total = sum(self._measure(dim, t) for t in tags)
        if ref <= 0:
            return total <= 0
        return _MEAS_LO <= total / ref <= _MEAS_HI

    @staticmethod
    def _length_match(meas, slen, tol):
        if slen <= tol:
            return meas <= tol
        return _MEAS_LO <= meas / slen <= _MEAS_HI

    @staticmethod
    def _projects_within(dim, tag, pts, tol):
        try:
            return all(
                _dist(gmsh.model.getClosestPoint(dim, tag, p)[0], p) <= tol
                for p in pts)
        except Exception:
            return False

    def _faces_from_edges(self, edge_anchors):
        surf_sets = []
        for ea in edge_anchors:
            try:
                edges = self.resolve_edge(ea)
            except EntityResolutionError:
                return set()
            s = set()
            for e in edges:
                up, _ = gmsh.model.getAdjacencies(1, e)
                s.update(int(x) for x in up)
            surf_sets.append(s)
        return set.intersection(*surf_sets) if surf_sets else set()

    @staticmethod
    def _expanded_box(points, pad):
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        zs = [p[2] for p in points]
        return (min(xs) - pad, min(ys) - pad, min(zs) - pad,
                max(xs) + pad, max(ys) + pad, max(zs) + pad)

    @staticmethod
    def _box_overlaps(bb, box):
        return (bb[0] <= box[3] and bb[3] >= box[0] and
                bb[1] <= box[4] and bb[4] >= box[1] and
                bb[2] <= box[5] and bb[5] >= box[2])
