# SPDX-License-Identifier: GPL-3.0-or-later
"""Copies lying side by side, packed by their cross-sections: the second half of the box pass
(the owner, 2026-11-30).

Five round parts a little over a third of the bucket across do not fit a 380 x 284 x 380 bucket as
boxes (a row of three is wider than the bucket), but they do by hand: lying with their long axes
parallel, two, one, two, each row sitting in the dips of the one below, because their section is
round, not square. So, for copies of one part: the part is turned to its smallest box, one of
the box's axes is laid along x or y (the copies' "length"), and their sections, the outline seen
along that axis, are packed in the plane across it. Every copy's section can be turned a quarter
turn or mirrored, which in 3D is a turn about the length or end over end.

The section is conservative: the convex outline of the part seen along its length, its edges set
at the furthest vertex of all the vertices, on a grid of `H` mm cells that marks every cell the
outline touches. Two sections whose grids keep the gap (`voxel.dilate_gap`, the rule of the voxel
grids) keep it in 3D, whatever the parts do along their length, so a layout needs no further check.
Copies are placed one at a time at the lowest free spot (left or right), several layouts at once
(a beam): the section grids' forbidden offsets ("no-fit" grids) come from one FFT per pair of turns.

NumPy only. A layout counts only if every copy is in; anything less goes to the search.
"""

import math

import numpy as np

from . import stop, voxel

H = 0.5          # mm: cell of the section grids
BEAM = 8         # layouts kept at each step
_EPS = 1e-9

# the eight turns of a section in its plane: (swap the two axes, sign of u, sign of z)
TURNS = [(sw, su, sz) for sw in (False, True) for su in (1, -1) for sz in (1, -1)]


def _hull2(p):
    """Convex hull of 2-D points, counter-clockwise (monotone chain)."""
    p = np.unique(np.round(p, 9), axis=0)
    if len(p) < 3:
        return p

    def half(seq):
        out = []
        for x in seq:
            while len(out) >= 2 and ((out[-1][0] - out[-2][0]) * (x[1] - out[-2][1])
                                     - (out[-1][1] - out[-2][1]) * (x[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(x)
        return out
    pts = p.tolist()
    lo, up = half(pts), half(pts[::-1])
    return np.array(lo[:-1] + up[:-1])


def _half_planes(P2, hull_pts):
    """(normals (m, 2), offsets (m,)): the section as n . x <= c, from the hull of `hull_pts`
    (directions only) and all points `P2` (offsets: the furthest point along each normal)."""
    Hp = _hull2(hull_pts)
    N = [np.array([[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])]
    r = math.sqrt(0.5)
    N.append(np.array([[r, r], [-r, r], [r, -r], [-r, -r]]))
    if len(Hp) >= 3:
        E = np.roll(Hp, -1, axis=0) - Hp
        n = np.stack([E[:, 1], -E[:, 0]], axis=1)            # outward, counter-clockwise hull
        ln = np.linalg.norm(n, axis=1)
        N.append(n[ln > 0] / ln[ln > 0, None])
    N = np.concatenate(N)
    C = np.full(len(N), -np.inf)
    for s in range(0, len(P2), 1 << 16):
        C = np.maximum(C, (P2[s:s + (1 << 16)] @ N.T).max(axis=0))
    return N, C


def _raster(N, C, lo, hi, h, pad):
    """(grid, origin): the cells (closed squares of side h) that meet the polygon n . x <= c, with
    `pad` empty cells around; origin is the corner of cell (0, 0)."""
    o = lo - pad * h
    n = np.floor((hi - o) / h).astype(int) + 1 + pad
    x0 = o[0] + h * np.arange(n[0])
    y0 = o[1] + h * np.arange(n[1])
    g = np.ones((n[0], n[1]), bool)
    for (nx, ny), c in zip(N, C):
        # the corner of each cell furthest inside the half-plane
        g &= (nx * x0 + h * min(nx, 0.0))[:, None] + (ny * y0 + h * min(ny, 0.0))[None, :] <= c + 1e-9
    return g, o


def _dilate2(g, gap, h):
    return voxel.dilate_gap(g[:, :, None], gap, h)[:, :, 0]


def _turn(g, o, h, t):
    """A grid and origin under turn t (cells map onto cells; a mirrored cell holds the mirrored
    points in its closure, which is all the gap rule needs)."""
    sw, su, sz = t
    n = np.array(g.shape)
    if sw:
        g, o, n = g.T, o[::-1].copy(), n[::-1]
    else:
        o = o.copy()
    for k, sg in enumerate((su, sz)):
        if sg < 0:
            g = np.flip(g, axis=k)
            o[k] = -(o[k] + n[k] * h)
    return np.ascontiguousarray(g), o


def _matrix2(t):
    sw, su, sz = t
    return np.array([[0.0, su], [sz, 0.0]]) if sw else np.array([[su, 0.0], [0.0, sz]])


class _Family:
    """The sections of one part with box axis `a` along its length: one grid per turn, and the
    forbidden offsets between turns."""

    def __init__(self, W0, hv0, a, gap, h=H):
        self.a = a
        self.bc = [k for k in range(3) if k != a]
        self.h = h
        P2 = W0[:, self.bc]
        N, C = _half_planes(P2, hv0[:, self.bc])
        pad = voxel.gap_cells(gap, h) + 1
        S, o = _raster(N, C, P2.min(axis=0), P2.max(axis=0), h, pad)
        K = _dilate2(S, gap, h)
        self.amin, self.amax = float(W0[:, a].min()), float(W0[:, a].max())
        self.ext2 = np.ptp(P2, axis=0)
        self.lo2, self.hi2 = P2.min(axis=0), P2.max(axis=0)
        self.var = []
        for t in TURNS:
            s, oo = _turn(S, o, h, t)
            k, _ = _turn(K, o, h, t)
            idx = [np.nonzero(s.any(axis=1 - ax))[0] for ax in range(2)]
            self.var.append({'t': t, 'S': s, 'K': k, 'o': oo,
                             'lo': np.array([i[0] for i in idx]), 'hi': np.array([i[-1] + 1 for i in idx])})
        shape = max(v['S'].shape[0] for v in self.var), max(v['S'].shape[1] for v in self.var)
        self.fft_shape = (_fast(2 * shape[0]), _fast(2 * shape[1]))
        self._index = {_mkey(_matrix2(t)): i for i, t in enumerate(TURNS)}
        self._fS, self._fK, self._nfp = {}, {}, {}

    def nfp(self, ia, ib):
        """(mask, offset): copy ia at p_a and copy ib at p_b keep the gap unless p_a - p_b is
        offset + an index of a set cell of mask. Only the pairs (turn 0, any) are correlated (one
        FFT each); the rest are those turned, since turning both sections turns their no-fit grid."""
        key = (ia, ib)
        got = self._nfp.get(key)
        if got is not None:
            return got
        if ia == 0:
            if ib not in self._fS:
                self._fS[ib] = np.fft.rfft2(self.var[ib]['S'].astype(np.float64), self.fft_shape)
            if 0 not in self._fK:
                self._fK[0] = np.fft.rfft2(self.var[0]['K'][::-1, ::-1].astype(np.float64), self.fft_shape)
            c = np.fft.irfft2(self._fS[ib] * self._fK[0], self.fft_shape)
            Ka, Sb = self.var[0]['K'].shape, self.var[ib]['S'].shape
            mask = c[:Ka[0] + Sb[0] - 1, :Ka[1] + Sb[1] - 1] > 0.5
            got = (mask, -np.array([Ka[0] - 1, Ka[1] - 1]))
        else:
            Ta, Tb = _matrix2(TURNS[ia]), _matrix2(TURNS[ib])
            j = self._index[_mkey(Ta.T @ Tb)]
            mask, off = self.nfp(0, j)
            sw, su, sz = TURNS[ia]
            off = off.copy()
            if sw:
                mask, off = mask.T, off[::-1].copy()
            na, nb = self.var[ia]['K'].shape, self.var[ib]['S'].shape
            for k, sg in enumerate((su, sz)):
                if sg < 0:
                    mask = np.flip(mask, axis=k)
                    off[k] = -(off[k] + mask.shape[k] - 1) + (nb[k] - na[k])
            got = (np.ascontiguousarray(mask), off)
        self._nfp[key] = got
        return got


def _mkey(T):
    return tuple(int(round(x)) for x in np.asarray(T).ravel())


def _fast(n):
    """The smallest size >= n with no prime factor above 5 (quick for the FFT)."""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def _paint(F, mask, q0):
    """F |= mask placed with its cell 0 at q0 (clipped)."""
    a0, b0 = int(q0[0]), int(q0[1])
    a1, b1 = a0 + mask.shape[0], b0 + mask.shape[1]
    ca0, cb0 = max(a0, 0), max(b0, 0)
    ca1, cb1 = min(a1, F.shape[0]), min(b1, F.shape[1])
    if ca0 < ca1 and cb0 < cb1:
        F[ca0:ca1, cb0:cb1] |= mask[ca0 - a0:ca1 - a0, cb0 - b0:cb1 - b0]


def layout(fam, room, target, turns, beam=BEAM):
    """Up to `target` sections in a room of room[0] x room[1] cells: [(turn index, (pu, pw))], the
    copies placed one at a time at the lowest free spot (then leftmost or rightmost), `beam`
    layouts kept at each step, lowest first. Returns the best layout found (most copies, then the
    lowest top)."""
    var = fam.var
    fits = []
    for i in turns:
        v = var[i]
        r = np.array(room) - v['hi'] + v['lo'] + 1             # positions p in [-lo, room - hi]
        if np.all(r > 0):
            fits.append((i, r))
    if not fits:
        return []

    def top(state):
        return max(p[1] + var[i]['hi'][1] for i, p in state)

    def forbidden(state, i, r):
        F = np.zeros(tuple(r), bool)
        for j, p in state:
            mask, off = fam.nfp(i, j)
            _paint(F, mask, np.asarray(p) + off + var[i]['lo'])
        return F

    states = [()]
    best = ()
    while states:
        nxt = {}
        for st in states:
            stop.check()
            for i, r in fits:
                F = forbidden(st, i, r)
                free = ~F
                rows = free.any(axis=0)
                if not rows.any():
                    continue
                w = int(np.argmax(rows))
                col = np.nonzero(free[:, w])[0]
                for u in {int(col[0]), int(col[-1])}:
                    p = (u - int(var[i]['lo'][0]), w - int(var[i]['lo'][1]))
                    child = tuple(sorted(st + ((i, p),)))
                    nxt.setdefault(child, None)
        if not nxt:
            break
        ranked = sorted(nxt, key=lambda s: (top(s), sum(p[1] for _, p in s), s))
        states = ranked[:beam]
        cand = states[0]
        if len(cand) > len(best) or (len(cand) == len(best) and top(cand) < top(best)):
            best = cand
        if len(states[0]) >= target:
            break
    return list(best)


def _signed_perms():
    out = []
    import itertools
    for p in itertools.permutations(range(3)):
        for sg in itertools.product((1.0, -1.0), repeat=3):
            G = np.zeros((3, 3))
            for r, c in enumerate(p):
                G[r, c] = sg[r]
            if np.linalg.det(G) > 0:
                out.append(G)
    return out


def pack_rows(mesh_verts, base, R, hv_base, n, lo, hi, gap, allowed=None, h=H, beam=BEAM):
    """n copies of one part, by their sections. R: the turn into the part's smallest box (after
    `base`); hv_base: the part's hull points after `base`; lo, hi: the room (mm, wall gap taken
    off); allowed(L) -> bool for a full 3 x 3 turn, or None for any. Returns
    {'M': [4 x 4] * n, 'height': mm, 'boxes': [(corner, size)] * n, 'what': text,
     'partial': fewer than n copies} (the most copies found, the lowest of those), or None."""
    base = np.asarray(base, float)[:3, :3]
    L0 = R @ base
    W0 = np.asarray(mesh_verts, float) @ L0.T
    hv0 = np.asarray(hv_base, float) @ R.T
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    best = None
    for a in range(3):          # (the box's longest axis first)
        fam = None
        for e in (0, 1):
            u = 1 - e
            length = float(np.ptp(W0[:, a]))
            if length > hi[e] - lo[e] + _EPS:
                continue
            slabs = int(math.floor((hi[e] - lo[e] + gap + _EPS) / (length + gap)))
            need = -(-n // slabs)
            # the 3D turns of the eight section turns, with this axis along e
            turns, mats = [], {}
            for ti, t in enumerate(TURNS):
                stop.check()
                T = _matrix2(t)
                bc = [k for k in range(3) if k != a]
                G = np.zeros((3, 3))
                G[u, bc[0]], G[u, bc[1]] = T[0, 0], T[0, 1]
                G[2, bc[0]], G[2, bc[1]] = T[1, 0], T[1, 1]
                G[e, a] = 1.0
                if np.linalg.det(G) < 0:
                    G[e, a] = -1.0
                Lf = G @ L0
                if allowed is not None and not allowed(Lf):
                    continue
                turns.append(ti)
                mats[ti] = G
            if not turns:
                continue
            ext = np.ptp(W0[:, [k for k in range(3) if k != a]], axis=0)
            if min(ext) > min(hi[u] - lo[u], hi[2] - lo[2]) + _EPS:
                continue
            if fam is None:
                fam = _Family(W0, hv0, a, gap, h)
            room = (int(math.floor((hi[u] - lo[u]) / h + 1e-9)), int(math.floor((hi[2] - lo[2]) / h + 1e-9)))
            lay = layout(fam, room, need, turns, beam)
            m = min(n, len(lay) * slabs)
            if not m or (m < n and (best is not None and not best.get('partial') or
                                    best is not None and len(best['M']) >= m)):
                continue
            # the copies, lowest first, slab by slab
            lay.sort(key=lambda q: (q[1][1], q[1][0]))
            Ms, boxes, places = [], [], []
            for k in range(m):
                ti, p = lay[k % len(lay)]
                sl = k // len(lay)
                G = mats[ti]
                v = fam.var[ti]
                t = np.zeros(3)
                t[u] = lo[u] + p[0] * h - v['o'][0]
                t[2] = lo[2] + p[1] * h - v['o'][1]
                ga = G[e, a]
                t[e] = lo[e] + sl * (length + gap) - (fam.amin if ga > 0 else -fam.amax)
                M = np.eye(4)
                M[:3, :3] = G @ L0
                M[:3, 3] = t
                Ms.append(M)
                Wk = W0 @ G.T + t
                boxes.append((Wk.min(axis=0), np.ptp(Wk, axis=0)))
                places.append((ti, p, sl))
            height = max(b[0][2] + b[1][2] for b in boxes)
            if (best is None or (best.get('partial') and m > len(best['M']))
                    or (len(best['M']) == m and height < best['height'] - _EPS)):
                best = {'M': Ms, 'height': float(height), 'boxes': boxes, 'partial': m < n,
                        'what': 'rows of sections', 'fam': fam, 'places': places, 'e': e, 'lo': lo, 'h': h}
        if best is not None and not best['partial']:
            break                # (lengthwise first: the shorter axes are only tried if it fails)
    return best


def lift_ok(got, lifts):
    """Whether the copies of a `pack_rows` result still keep the gap when copy k is raised by
    lifts[k] mm (each rounded up to whole cells for the check, as the copies are moved)."""
    fam, h = got['fam'], got['h']
    places = got['places']
    cells = [int(math.ceil(d / h - 1e-9)) for d in lifts]
    for x in range(len(places)):
        for y in range(x + 1, len(places)):
            ta, pa, sa = places[x]
            tb, pb, sb = places[y]
            if sa != sb:
                continue
            mask, off = fam.nfp(ta, tb)
            d = np.array([pa[0] - pb[0], pa[1] + cells[x] - pb[1] - cells[y]]) - off
            if 0 <= d[0] < mask.shape[0] and 0 <= d[1] < mask.shape[1] and mask[d[0], d[1]]:
                return False
    return True
