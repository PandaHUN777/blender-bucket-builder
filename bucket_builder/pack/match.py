# SPDX-License-Identifier: GPL-3.0-or-later
"""Matching parts by shape, for Replace Part (bucket_builder/swap.py).

Two questions, both on plain NumPy arrays (vertices (n, 3), triangles (m, 3),
in world space):

* Is this the same part?  ``shape_key`` gives numbers that do not change when
  a part is moved or turned (vertex and triangle counts, volume, surface area,
  the principal moments), and ``same_shape`` compares two of them within a
  relative tolerance.  ``rigid_between`` then finds the move (rotation and
  translation, never a mirror) that puts one copy on the other.

* Where does a different mesh go to stand in for a part?  ``fit`` lines up two
  shapes that are alike but tessellated differently (a rebuild of a scanned or
  exported part) by their centers of mass and principal axes, tries the 24
  turns of those axes (and finer turns about the odd axis of a round part),
  refines the best few with a few steps of ICP on points spread over the
  surfaces, and scores the result.

Volumes and moments are those of the solid (by the divergence theorem), so
they do not depend on how finely the surface is cut into triangles; an open
mesh falls back to its surface.
"""

import numpy as np

from .problem import cube_group

SAME_RTOL = 1e-4            # relative tolerance of shape_key comparisons
SAMPLES_COARSE = 400        # surface points per shape when ranking candidate turns
SAMPLES_FINE = 1500         # surface points per shape when refining and scoring
ICP_STEPS = 12
ROUND_RTOL = 0.02           # two principal moments this close: the part is round about the third axis
ROUND_STEP_DEG = 15.0


# ---------------------------------------------------------------------------
# moments
# ---------------------------------------------------------------------------

def moments(co, tri):
    """(size, centroid (3,), central second moment (3, 3), solid) of a mesh.

    For a closed mesh, size is its volume and the moments are the solid's;
    when the mesh encloses (almost) nothing, they are its surface's and size is
    its area.  An inside-out mesh gives the same answer as the right way out."""
    co = np.asarray(co, np.float64)
    tri = np.asarray(tri, np.int64)
    o = co.mean(axis=0) if len(co) else np.zeros(3)
    a, b, c = co[tri[:, 0]] - o, co[tri[:, 1]] - o, co[tri[:, 2]] - o
    s = a + b + c
    cr = np.cross(b, c)
    v = np.einsum('ni,ni->n', a, cr) / 6.0           # signed volume of the tetrahedron (o, a, b, c)
    vol = float(v.sum())
    area_t = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    area = float(area_t.sum())
    span = float(np.ptp(co, axis=0).max()) if len(co) else 0.0
    solid = abs(vol) > 1e-9 * max(span, 1e-12) * max(area, 1e-24)
    if solid:
        w = v
        sgn = 1.0 if vol > 0 else -1.0
        m = (w[:, None] * s).sum(axis=0) / (4.0 * vol)
        # second moment of a tetrahedron (0, a, b, c) about 0: v / 20 (sum x x^T + s s^T)
        S = (np.einsum('n,ni,nj->ij', w, a, a) + np.einsum('n,ni,nj->ij', w, b, b)
             + np.einsum('n,ni,nj->ij', w, c, c) + np.einsum('n,ni,nj->ij', w, s, s)) / 20.0
        C = sgn * (S - vol * np.outer(m, m))
        return abs(vol), m + o, C, True
    w = area_t
    tot = max(area, 1e-300)
    m = (w[:, None] * s).sum(axis=0) / (3.0 * tot)
    # second moment of a triangle about 0: A / 12 (sum x x^T + s s^T)
    S = (np.einsum('n,ni,nj->ij', w, a, a) + np.einsum('n,ni,nj->ij', w, b, b)
         + np.einsum('n,ni,nj->ij', w, c, c) + np.einsum('n,ni,nj->ij', w, s, s)) / 12.0
    C = S - tot * np.outer(m, m)
    return area, m + o, C, False


def principal(C):
    """(moments, largest first (3,), axes as the rows of a rotation (3, 3))."""
    w, U = np.linalg.eigh(C)
    w, U = w[::-1], U[:, ::-1]
    R = U.T.copy()
    if np.linalg.det(R) < 0:
        R[2] *= -1.0
    return w, R


def shape_key(co, tri):
    """Numbers that a move or a turn leaves alone: (vertices, triangles, volume or area, surface
    area, principal moments (3,), solid)."""
    co = np.asarray(co, np.float64)
    tri = np.asarray(tri, np.int64)
    size, _, C, solid = moments(co, tri)
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    area = float(0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum())
    w, _ = principal(C)
    return (int(len(co)), int(len(tri)), float(size), area, w, bool(solid))


def same_shape(k1, k2, rtol=SAME_RTOL):
    """Whether two shape keys describe the same part (moved or turned, not mirrored: a mirror image
    has the same key, so ``rigid_between`` settles that)."""
    if k1[0] != k2[0] or k1[1] != k2[1] or k1[5] != k2[5]:
        return False

    def close(x, y, ref):
        return abs(x - y) <= rtol * max(abs(ref), 1e-300)

    if not (close(k1[2], k2[2], k1[2]) and close(k1[3], k2[3], k1[3])):
        return False
    w1, w2 = np.asarray(k1[4]), np.asarray(k2[4])
    big = max(float(np.abs(w1).max()), 1e-300)
    return bool(np.all(np.abs(w1 - w2) <= rtol * big))


# ---------------------------------------------------------------------------
# points, nearest neighbours, rigid fits
# ---------------------------------------------------------------------------

def surface_points(co, tri, n, seed=0, normals=False):
    """n points spread evenly (by area) over the surface, the same for the same mesh; with
    ``normals``, (points, unit normals of the triangles they lie on)."""
    co = np.asarray(co, np.float64)
    tri = np.asarray(tri, np.int64)
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    tot = area.sum()
    if tot <= 0 or not len(tri):
        p = co[:n].copy()
        return (p, np.zeros_like(p)) if normals else p
    rng = np.random.default_rng(seed)
    k = rng.choice(len(tri), size=n, p=area / tot)
    r1, r2 = rng.random(n), rng.random(n)
    flip = r1 + r2 > 1.0
    r1[flip], r2[flip] = 1.0 - r1[flip], 1.0 - r2[flip]
    p = a[k] + r1[:, None] * (b[k] - a[k]) + r2[:, None] * (c[k] - a[k])
    if not normals:
        return p
    nrm = np.cross(b[k] - a[k], c[k] - a[k])
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-300)
    return p, nrm


def nearest(p, q):
    """(distance, index) from each point of p to the nearest point of q."""
    try:
        from scipy.spatial import cKDTree
    except Exception:                                    # noqa: BLE001  (SciPy is optional)
        cKDTree = None
    if cKDTree is not None:
        d, i = cKDTree(q).query(p)
        return np.asarray(d), np.asarray(i)
    d = np.empty(len(p))
    idx = np.empty(len(p), np.int64)
    qq = (q * q).sum(axis=1)
    step = max(1, 4_000_000 // max(len(q), 1))
    for s in range(0, len(p), step):
        pp = p[s:s + step]
        d2 = (pp * pp).sum(axis=1)[:, None] - 2.0 * pp @ q.T + qq[None, :]
        j = np.argmin(d2, axis=1)
        idx[s:s + step] = j
        d[s:s + step] = np.sqrt(np.maximum(d2[np.arange(len(pp)), j], 0.0))
    return d, idx


def kabsch(p, q):
    """The rotation R and translation t (proper: never a mirror) that best put the points p onto
    the matching points q, as a 4 x 4 matrix."""
    mp, mq = p.mean(axis=0), q.mean(axis=0)
    H = (p - mp).T @ (q - mq)
    U, _, Vt = np.linalg.svd(H)
    d = np.sign(np.linalg.det(Vt.T @ U.T)) or 1.0
    R = Vt.T @ np.diag([1.0, 1.0, d]) @ U.T
    M = np.eye(4)
    M[:3, :3] = R
    M[:3, 3] = mq - R @ mp
    return M


def apply(M, p):
    return p @ M[:3, :3].T + M[:3, 3]


def _score(p, q, np_=None, nq=None):
    """How far apart two surfaces are, from points p and q spread over them: the mean two-way
    distance from a point to the nearest point of the other set, measured along that point's
    normal (np_, nq) when given, so that the spacing of the points does not count."""
    d1, j = nearest(p, q)
    d2, i = nearest(q, p)
    if nq is not None:
        d1 = np.abs(np.einsum('ni,ni->n', p - q[j], nq[j]))
    if np_ is not None:
        d2 = np.abs(np.einsum('ni,ni->n', q - p[i], np_[i]))
    return 0.5 * (float(d1.mean()) + float(d2.mean()))


def _icp(M, p, q, steps=ICP_STEPS):
    for _ in range(steps):
        _, j = nearest(apply(M, p), q)
        M2 = kabsch(p, q[j])
        if np.allclose(M2, M, atol=1e-10):
            break
        M = M2
    return M


def _icp_plane(M, p, q, nq, steps=ICP_STEPS):
    """ICP that minimizes distances along q's normals (point to plane): it slides along flat
    and gently curved faces instead of pulling sample points onto each other, so it settles on
    the true place where point-to-point ICP stops at the spacing of the samples."""
    for _ in range(steps):
        x = apply(M, p)
        _, j = nearest(x, q)
        n = nq[j]
        r = np.einsum('ni,ni->n', q[j] - x, n)
        A = np.hstack([np.cross(x, n), n])           # small rotation w and translation t
        sol, *_ = np.linalg.lstsq(A, r, rcond=None)
        w, t = sol[:3], sol[3:]
        th = float(np.linalg.norm(w))
        if th > 1e-12:
            k = w / th
            K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
            R = np.eye(3) + np.sin(th) * K + (1 - np.cos(th)) * K @ K
        else:
            R = np.eye(3)
        D = np.eye(4)
        D[:3, :3] = R
        D[:3, 3] = t
        M = D @ M
        if th < 1e-9 and float(np.linalg.norm(t)) < 1e-9:
            break
    return M


def diagonal(co):
    co = np.asarray(co, np.float64)
    return float(np.linalg.norm(np.ptp(co, axis=0))) if len(co) else 0.0


# ---------------------------------------------------------------------------
# the two questions
# ---------------------------------------------------------------------------

def _candidates(src, dst):
    """Rigid moves that put src's center of mass and principal axes on dst's, in each of the
    turns the axes allow."""
    _, cs, Cs, _ = src
    _, cd, Cd, _ = dst
    ws, Rs = principal(Cs)
    wd, Rd = principal(Cd)
    turns = list(cube_group())
    big = max(float(abs(wd).max()), 1e-300)
    round01 = abs(wd[0] - wd[1]) <= ROUND_RTOL * big
    round12 = abs(wd[1] - wd[2]) <= ROUND_RTOL * big
    if round01 != round12:                       # round about one axis: try turns about it too
        axis = 2 if round01 else 0
        extra = []
        for k in range(1, int(round(360.0 / ROUND_STEP_DEG))):
            t = np.radians(k * ROUND_STEP_DEG)
            c, s = np.cos(t), np.sin(t)
            i, j = [x for x in range(3) if x != axis]
            T = np.eye(3)
            T[i, i], T[i, j], T[j, i], T[j, j] = c, -s, s, c
            extra += [T @ g for g in turns]
        turns += extra
    out = []
    for g in turns:
        R = Rd.T @ g @ Rs
        M = np.eye(4)
        M[:3, :3] = R
        M[:3, 3] = cd - R @ cs
        out.append(M)
    return out


def fit(src_co, src_tri, dst_co, dst_tri, seed=0):
    """Line src up with dst, two shapes that are alike but need not share vertices.

    Returns (M, score): M a rigid 4 x 4 matrix that moves src onto dst, score the mean distance
    between their surfaces afterwards (two-way, between points spread over both), in the units of
    the coordinates."""
    src = moments(src_co, src_tri)
    dst = moments(dst_co, dst_tri)
    ps, ns = surface_points(src_co, src_tri, SAMPLES_FINE, seed, normals=True)
    pd, nd = surface_points(dst_co, dst_tri, SAMPLES_FINE, seed + 1, normals=True)
    cs, cd = ps[:SAMPLES_COARSE], pd[:SAMPLES_COARSE]
    ranked = sorted(_candidates(src, dst), key=lambda M: _score(apply(M, cs), cd))
    best, best_s = None, np.inf
    for M in ranked[:3]:
        M = _icp_plane(_icp(M, ps, pd), ps, pd, nd)
        s = _score(apply(M, ps), pd, ns @ M[:3, :3].T, nd)
        if s < best_s:
            best, best_s = M, s
    return best, best_s


def score(M, src_co, src_tri, dst_co, dst_tri, seed=0):
    """The score ``fit`` would give src moved by M against dst."""
    ps, ns = surface_points(src_co, src_tri, SAMPLES_FINE, seed, normals=True)
    pd, nd = surface_points(dst_co, dst_tri, SAMPLES_FINE, seed + 1, normals=True)
    return _score(apply(M, ps), pd, ns @ M[:3, :3].T, nd)


def rigid_between(src_co, src_tri, dst_co, dst_tri, rtol=1e-4):
    """The rigid move (4 x 4, never a mirror) that puts one copy of a part exactly on another, or
    None when there is none within ``rtol`` of the part's size (a mirror image, another part).

    Copies with the same vertex order (an object duplicated and its transform applied, a file
    imported twice) are matched vertex for vertex; others by their principal axes, then ICP on the
    vertices themselves."""
    p = np.asarray(src_co, np.float64)
    q = np.asarray(dst_co, np.float64)
    tol = rtol * max(diagonal(q), 1e-12)
    if len(p) == len(q) and len(p) >= 3:
        M = kabsch(p, q)
        if float(np.abs(apply(M, p) - q).max()) <= tol:
            return M
    M, _ = fit(p, src_tri, q, dst_tri)
    if M is None:
        return None
    ps = p[np.linspace(0, len(p) - 1, min(len(p), 4000)).astype(np.int64)]
    M = _icp(M, ps, q, steps=30)
    d, _ = nearest(apply(M, p), q)
    return M if float(d.max()) <= tol else None
