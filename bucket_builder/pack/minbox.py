# SPDX-License-Identifier: GPL-3.0-or-later
"""Smallest boxes: the turn that gives a part its smallest bounding box, or its lowest height,
from its own convex hull. NumPy only, so the packer can use it as well as the Arrange tools
(moved here from arrange.py, 2026-11-24, for the packer's box pass).

Bullet's hull (`bmesh.ops.convex_hull`) is missing from some builds, so the hull is our own:
incremental, on about 1200 extreme points along a Fibonacci sphere of directions.
"""

import math

import numpy as np

MAX_NORMALS = 400        # hull face directions tried for the smallest box
EXTREME_BLOCK = 16384    # points per block in _extremes


def _extremes(points, n=600):
    """The points that are furthest out along ``n`` directions spread over
    the sphere: a few hundred points whose hull is close to the hull of all
    of them."""
    k = np.arange(n) + 0.5
    phi = np.arccos(1.0 - 2.0 * k / n)
    th = math.pi * (1.0 + 5.0 ** 0.5) * k
    d = np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)
    pts = points
    if len(pts) > 200000:
        pts = pts[np.random.default_rng(0).choice(len(pts), 200000, replace=False)]
    # by blocks, directions in rows: a reduction along contiguous rows, and no (points x directions)
    # matrix of a gigabyte (2026-11-30: 2.3 s -> 0.2 s on a part of 1 M vertices)
    best_hi = np.full(n, -np.inf)
    best_lo = np.full(n, np.inf)
    arg_hi = np.zeros(n, np.int64)
    arg_lo = np.zeros(n, np.int64)
    rows = np.arange(n)
    for s in range(0, len(pts), EXTREME_BLOCK):
        pr = d @ pts[s:s + EXTREME_BLOCK].T
        a, b = pr.argmax(axis=1), pr.argmin(axis=1)
        va, vb = pr[rows, a], pr[rows, b]
        up, dn = va > best_hi, vb < best_lo          # (strictly: ties keep the first point, as argmax)
        best_hi[up], arg_hi[up] = va[up], a[up] + s
        best_lo[dn], arg_lo[dn] = vb[dn], b[dn] + s
    idx = np.unique(np.concatenate([arg_hi, arg_lo]))
    return pts[idx]


def _hull(points, faces=False):
    return _hull_core(_extremes(np.asarray(points, dtype=np.float64)), with_faces=faces)


def _hull_core(pts, with_faces=False):
    """Convex hull of a part: (vertices (k, 3), outward face normals (f, 3),
    face areas (f,)).  Made from the part's extreme points (see
    ``_extremes``), incrementally: what it is for is choosing an
    orientation, and the final box is measured on all points."""
    span = float(np.ptp(pts, axis=0).max()) if len(pts) else 0.0
    eps = 1e-9 * max(span, 1e-30)
    if len(pts) < 4 or span <= 0.0:
        raise ValueError("the part is flat or empty")
    # a first tetrahedron of points far apart
    i0 = int(np.argmin(pts[:, 0]))
    i1 = int(np.argmax(np.linalg.norm(pts - pts[i0], axis=1)))
    line = pts[i1] - pts[i0]
    i2 = int(np.argmax(np.linalg.norm(np.cross(pts - pts[i0], line), axis=1)))
    nrm0 = np.cross(line, pts[i2] - pts[i0])
    i3 = int(np.argmax(np.abs((pts - pts[i0]) @ nrm0)))
    if abs(float((pts[i3] - pts[i0]) @ nrm0)) <= eps * float(np.linalg.norm(nrm0)):
        raise ValueError("the part is flat")
    inside = pts[[i0, i1, i2, i3]].mean(axis=0)
    # faces as rows of arrays (a removed face is marked dead), so that which faces a point sees is
    # one product, not a Python loop over every face (2026-11-30: 1.2 s -> 0.2 s); the faces kept,
    # and their order, are those of the list this replaced
    cap = 256
    F = np.zeros((cap, 3), np.int64)
    N = np.zeros((cap, 3))
    C = np.zeros(cap)
    alive = np.zeros(cap, bool)
    count = [0]

    P = pts.tolist()
    ins = inside.tolist()

    def add(a, b, c):
        # (plain floats: numpy's per-call overhead was most of the hull's time)
        nonlocal F, N, C, alive, cap
        pa, pb, pc = P[a], P[b], P[c]
        u0, u1, u2 = pb[0] - pa[0], pb[1] - pa[1], pb[2] - pa[2]
        v0, v1, v2 = pc[0] - pa[0], pc[1] - pa[1], pc[2] - pa[2]
        n0, n1, n2 = u1 * v2 - u2 * v1, u2 * v0 - u0 * v2, u0 * v1 - u1 * v0
        if n0 * (pa[0] - ins[0]) + n1 * (pa[1] - ins[1]) + n2 * (pa[2] - ins[2]) < 0.0:
            b, c = c, b
            n0, n1, n2 = -n0, -n1, -n2
        ln = math.sqrt(n0 * n0 + n1 * n1 + n2 * n2)
        if ln > 0:
            n0, n1, n2 = n0 / ln, n1 / ln, n2 / ln
        if count[0] == cap:
            cap *= 2
            F = np.resize(F, (cap, 3))
            N = np.resize(N, (cap, 3))
            C = np.resize(C, cap)
            alive = np.concatenate([alive, np.zeros(cap - len(alive), bool)])
        j = count[0]
        F[j] = (a, b, c)
        N[j] = (n0, n1, n2)
        C[j] = n0 * pa[0] + n1 * pa[1] + n2 * pa[2]
        alive[j] = True
        count[0] += 1

    for f in ((i0, i1, i2), (i0, i1, i3), (i0, i2, i3), (i1, i2, i3)):
        add(*f)
    for p in range(len(pts)):
        if p in (i0, i1, i2, i3):
            continue
        q = pts[p]
        m = count[0]
        seen = np.nonzero(alive[:m] & (N[:m] @ q - C[:m] > eps))[0]
        if not len(seen):
            continue
        edges = {}
        for a, b, c in F[seen].tolist():
            for e in ((a, b), (b, c), (c, a)):
                if (e[1], e[0]) in edges:
                    del edges[(e[1], e[0])]
                else:
                    edges[e] = True
        alive[seen] = False
        for a, b in edges:
            add(a, b, p)
    keep = np.nonzero(alive[:count[0]])[0]
    nrm = N[keep].copy()
    tri = F[keep].copy()
    area = 0.5 * np.linalg.norm(np.cross(pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]]), axis=1)
    used = np.unique(tri)
    if with_faces:
        return pts[used], nrm, area, np.searchsorted(used, tri)
    return pts[used], nrm, area


def _silhouettes(nrm, tri, k, dirs, tol=1e-9):
    """(k, directions) bool: the hull vertices on the outline seen along each direction (a face
    on each side of it). A rectangle around the shadow only ever touches those, so the angle
    search can skip the rest (the same areas, from a tenth of the points)."""
    s = nrm @ np.asarray(dirs).T
    v = tri.ravel()
    order = np.argsort(v, kind='stable')
    vs = v[order]
    starts = np.r_[0, np.nonzero(np.diff(vs))[0] + 1]
    vals = s[order // 3]
    mn = np.minimum.reduceat(vals, starts, axis=0)
    mx = np.maximum.reduceat(vals, starts, axis=0)
    out = np.zeros((k, len(dirs)), bool)
    out[vs[starts]] = (mn <= tol) & (mx >= -tol)
    return out


def _directions(nrm, area, limit):
    """Distinct directions among face normals (to about a degree), the ones
    with the most area first."""
    key = np.round(nrm * 60.0).astype(np.int64)
    _, inv = np.unique(key, axis=0, return_inverse=True)
    inv = inv.ravel()
    tot = np.bincount(inv, weights=area)
    vec = np.stack([np.bincount(inv, weights=area * nrm[:, c]) for c in range(3)], axis=1)
    vec /= np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-30)
    order = np.argsort(-tot)[:limit]
    return vec[order], tot[order]


def _basis(n):
    """Two unit vectors that make (u, v, n) a right-handed frame."""
    a = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(a, n)
    u /= np.linalg.norm(u)
    return u, np.cross(n, u)


def _min_rect(p2):
    """The angle at which a 2-D point set has the smallest bounding rectangle,
    and that area.  (The best angle is that of an edge of the convex hull;
    a fine search over a quarter turn finds it closely enough.)"""
    def areas(angles):
        c, s = np.cos(angles), np.sin(angles)
        x = p2[:, :1] * c + p2[:, 1:] * s
        y = -p2[:, :1] * s + p2[:, 1:] * c
        return (x.max(axis=0) - x.min(axis=0)) * (y.max(axis=0) - y.min(axis=0))
    a = np.linspace(0.0, 0.5 * math.pi, 91)
    best = a[np.argmin(areas(a))]
    a = best + np.linspace(-math.radians(1.0), math.radians(1.0), 81)
    ar = areas(a)
    k = int(np.argmin(ar))
    return float(a[k]), float(ar[k])


def _frame(n, hv):
    """Rows (u, v, n): n, and in its plane the directions of the smallest
    rectangle around the points ``hv``."""
    u, v = _basis(n)
    ang, _ = _min_rect(np.stack([hv @ u, hv @ v], axis=1))
    c, s = math.cos(ang), math.sin(ang)
    return np.array([c * u + s * v, -s * u + c * v, n])


def rotation_min_height(points):
    """A rotation (3, 3) that makes the part as low as possible: a face of its
    hull on the floor, and its footprint turned to the smallest rectangle."""
    hv, nrm, area = _hull(points)
    dirs, _ = _directions(nrm, area, 100000)
    proj = hv @ dirs.T
    width = proj.max(axis=0) - proj.min(axis=0)
    n = dirs[int(np.argmin(width))]
    F = _frame(n, hv)
    F[2] = -n                     # (that face down: its outward normal points to the floor)
    F[1] = np.cross(F[2], F[0])   # keep it a rotation
    return F


_CACHE = {}
_CACHE_SIZE = 16


def _key(points, tag):
    import hashlib
    a = np.ascontiguousarray(points, dtype=np.float64)
    return (tag, a.shape, hashlib.sha1(a.data).hexdigest())


def rotation_min_volume(points):
    """A rotation that makes the part's bounding box smallest; of its three
    sides the shortest is put upright (lowest too).  Remembered for the last
    few point sets (the box pass and the search's frames ask for the same part)."""
    key = _key(points, 'vol')
    got = _CACHE.get(key)
    if got is None:
        got = _rotation_min_volume(points)
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = got
    return got.copy()


def hull(points):
    """``_hull`` remembered for the last few point sets: (vertices, normals, areas)."""
    return _hull_faces(points)[:3]


def _hull_faces(points):
    key = _key(points, 'hull')
    got = _CACHE.get(key)
    if got is None:
        got = _hull(points, faces=True)
        if len(_CACHE) >= _CACHE_SIZE:
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = got
    return got


def _rotation_min_volume(points):
    hv, nrm, area, tri = _hull_faces(points)
    dirs, _ = _directions(nrm, area, MAX_NORMALS)
    sil = _silhouettes(nrm, tri, len(hv), dirs)
    best = None
    for j, n in enumerate(dirs):
        F = _frame(n, hv[sil[:, j]])
        p = hv @ F.T
        ext = p.max(axis=0) - p.min(axis=0)
        vol = float(ext.prod())
        if best is None or vol < best[0] - 1e-12 * vol:
            best = (vol, F, ext)
    _, F, ext = best
    order = np.argsort(-ext)      # longest along X, shortest along Z
    F = F[order]
    if np.linalg.det(F) < 0.0:
        F[1] = -F[1]
    return F
