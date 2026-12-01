# SPDX-License-Identifier: GPL-3.0-or-later
"""The painted problem surface of a pair of parts (the owner, 2026-11-30; #44).

What the overlay hatches for a pair that collides or is too close is worked
out here, triangle by triangle, once the pair's verdict is known and nothing
moves:

* red: the surface of one part that lies inside the other one (the
  intersection itself, on both parts);
* orange: the surface of one part that is outside the other but closer to
  it than the clearance;
* nothing anywhere else.

The quick region that ``narrow.solve`` hands over first is the surface near
the other part, found with node boxes: it over-reports, and when it holds
too many triangles it is drawn as boxes. This replaces it, a slice at a time
(``Painter.step``), without ever drawing boxes: large triangles are split
until they are small next to the clearance, so a coarse CAD mesh is painted
as precisely as a fine one.

Inside: majority of three axis-aligned rays (``narrow.points_inside``), at
each triangle's center. Near: the exact distance from that center to the
other part's surface, with whole tree nodes accepted when they lie entirely
within the clearance and dropped when they lie entirely beyond it.
"""

import numpy as np

from . import narrow

CHUNK = 4096              # triangle centers classified per piece of work
MAX_TRIS = 1500000        # triangles (after splitting) painted per side at most
SPLITS = 5                # rounds of splitting large triangles (each halves the edges)


def leaves_in_box(w, pose, lo, hi):
    """Indices of the triangles of a pose whose boxes overlap the box (lo, hi),
    in the pose's frame."""
    lo = np.asarray(lo, np.float32)
    hi = np.asarray(hi, np.float32)
    box = w.BOX.data
    h = int(w.PH[pose])
    idx = np.zeros(1, dtype=np.int64)
    while True:
        b = np.take(box, int(w.LVL[pose, h]) + idx, axis=0)
        ok = ((b[:, 0] <= hi[0]) & (b[:, 3] >= lo[0]) & (b[:, 1] <= hi[1]) & (b[:, 4] >= lo[1])
              & (b[:, 2] <= hi[2]) & (b[:, 5] >= lo[2]))
        idx = idx[ok]
        if h == 0 or idx.shape[0] == 0:
            break
        idx = np.concatenate([idx << 1, (idx << 1) + 1])
        h -= 1
    idx = idx[idx < int(w.PNT[pose])]
    return np.sort(idx)


def split(tris, edge, cap=MAX_TRIS, rounds=SPLITS):
    """Triangles (n, 3, 3) with those longer than ``edge`` split into four,
    repeatedly, so that whole triangles can be classified at their centers.
    Stops early rather than go over ``cap`` triangles."""
    if edge <= 0.0 or tris.shape[0] == 0:
        return tris
    e2 = np.float32(edge * edge)
    for _ in range(rounds):
        d = np.stack([((tris[:, 1] - tris[:, 0]) ** 2).sum(1), ((tris[:, 2] - tris[:, 1]) ** 2).sum(1),
                      ((tris[:, 0] - tris[:, 2]) ** 2).sum(1)], 1).max(1)
        big = d > e2
        nb = int(big.sum())
        if nb == 0 or tris.shape[0] + 3 * nb > cap:
            break
        t = tris[big]
        a, b, c = t[:, 0], t[:, 1], t[:, 2]
        ab, bc, ca = 0.5 * (a + b), 0.5 * (b + c), 0.5 * (c + a)
        four = np.stack([np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1),
                         np.stack([ca, bc, c], 1), np.stack([ab, bc, ca], 1)], 1).reshape(-1, 3, 3)
        tris = np.concatenate([tris[~big], four])
    return tris


def _point_tri_d2(p, a, b, c):
    """Squared distance from points p to triangles (a, b, c), all (n, 3) float64
    (closest point by Voronoi regions, as in Ericson's Real-Time Collision Detection)."""
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = (ab * ap).sum(1)
    d2 = (ac * ap).sum(1)
    bp = p - b
    d3 = (ab * bp).sum(1)
    d4 = (ac * bp).sum(1)
    cp = p - c
    d5 = (ab * cp).sum(1)
    d6 = (ac * cp).sum(1)
    va = d3 * d6 - d5 * d4
    vb = d5 * d2 - d1 * d6
    vc = d1 * d4 - d3 * d2
    den = va + vb + vc
    with np.errstate(divide='ignore', invalid='ignore'):
        v = np.where(den != 0.0, vb / den, 0.0)
        wgt = np.where(den != 0.0, vc / den, 0.0)
    q = a + ab * v[:, None] + ac * wgt[:, None]                         # inside the face
    with np.errstate(divide='ignore', invalid='ignore'):
        # edges
        t_ab = np.clip(np.where(d1 - d3 != 0.0, d1 / (d1 - d3), 0.0), 0.0, 1.0)
        t_ac = np.clip(np.where(d2 - d6 != 0.0, d2 / (d2 - d6), 0.0), 0.0, 1.0)
        den_bc = (d4 - d3) + (d5 - d6)
        t_bc = np.clip(np.where(den_bc != 0.0, (d4 - d3) / den_bc, 0.0), 0.0, 1.0)
    e_ab = (vc <= 0.0) & (d1 >= 0.0) & (d3 <= 0.0)
    e_ac = (vb <= 0.0) & (d2 >= 0.0) & (d6 <= 0.0)
    e_bc = (va <= 0.0) & ((d4 - d3) >= 0.0) & ((d5 - d6) >= 0.0)
    q = np.where(e_bc[:, None], b + (c - b) * t_bc[:, None], q)
    q = np.where(e_ac[:, None], a + ac * t_ac[:, None], q)
    q = np.where(e_ab[:, None], a + ab * t_ab[:, None], q)
    # vertices
    q = np.where(((d6 >= 0.0) & (d5 <= d6))[:, None], c, q)
    q = np.where(((d3 >= 0.0) & (d4 <= d3))[:, None], b, q)
    q = np.where(((d1 <= 0.0) & (d2 <= 0.0))[:, None], a, q)
    return ((p - q) ** 2).sum(1)


def points_near(w, pose, pts, r):
    """True where a point (in the pose's frame) is within ``r`` of the pose's surface."""
    n = pts.shape[0]
    found = np.zeros(n, dtype=bool)
    if n == 0 or r <= 0.0:
        return found
    r2 = float(r) * float(r)
    P = np.asarray(pts, np.float64)
    P32 = P.astype(np.float32)
    r2 = np.float32(r2 * (1.0 + 1e-5))      # (boxes in single precision: never too strict)
    box = w.BOX.data
    h = int(w.PH[pose])
    rid = np.arange(n)
    idx = np.zeros(n, dtype=np.int64)
    while rid.shape[0]:
        b = np.take(box, int(w.LVL[pose, h]) + idx, axis=0)
        p = np.take(P32, rid, axis=0)
        lo, hi = b[:, :3], b[:, 3:]
        dmin2 = (np.maximum(np.maximum(lo - p, p - hi), 0.0) ** 2).sum(1)
        keep = dmin2 <= r2
        if h > 0:
            dmax2 = (np.maximum(np.abs(p - lo), np.abs(p - hi)) ** 2).sum(1)
            acc = keep & (dmax2 <= r2)          # every triangle of the node is within r
            if acc.any():
                found[rid[acc]] = True
        else:
            m = np.flatnonzero(keep)
            if m.shape[0]:
                T = narrow.corners(w, np.full(m.shape[0], pose, dtype=np.int64), idx[m]).astype(np.float64)
                d2 = _point_tri_d2(np.take(P, rid[m], axis=0), T[:, 0], T[:, 1], T[:, 2])
                found[rid[m[d2 <= float(r) * float(r)]]] = True
            break
        keep &= ~found[rid]
        rid = rid[keep]
        idx = idx[keep]
        # (children; padding boxes are empty, never kept)
        rid = np.concatenate([rid, rid])
        idx = np.concatenate([idx << 1, (idx << 1) + 1])
        h -= 1
    return found


GROUP = 5                 # triangles are first taken in nodes of 2**GROUP (see Painter)
STOP = 2                  # boxes_far looks no deeper than this level of the other part


def boxes_far(w, pose, lo, hi, r):
    """True for each box (lo, hi: (n, 3), in the pose's frame) proven to be farther
    than ``r`` from every triangle of the pose (box against box)."""
    n = lo.shape[0]
    near = np.zeros(n, dtype=bool)
    if n == 0:
        return ~near
    lo = np.asarray(lo, np.float32)
    hi = np.asarray(hi, np.float32)
    r2 = np.float32(r * r)
    box = w.BOX.data
    h = int(w.PH[pose])
    rid = np.arange(n)
    idx = np.zeros(n, dtype=np.int64)
    while rid.shape[0]:
        b = np.take(box, int(w.LVL[pose, h]) + idx, axis=0)
        gap = np.maximum(np.maximum(b[:, :3] - np.take(hi, rid, axis=0),
                                    np.take(lo, rid, axis=0) - b[:, 3:]), 0.0)
        keep = (gap * gap).sum(1) <= r2
        rid = rid[keep]
        idx = idx[keep]
        if h <= STOP:
            near[rid] = True
            break
        rid = np.concatenate([rid, rid])
        idx = np.concatenate([idx << 1, (idx << 1) + 1])
        h -= 1
    return ~near


class Painter:
    """The painting of one pair, done a slice at a time. ``result`` is set when
    it is finished: (red a, orange a, red b, orange b), each (n, 3, 3) float32
    in the frame of its own part, or None when empty."""

    def __init__(self, w, key, collide):
        self.key = key
        self.collide = bool(collide)
        self.r = float(w.clear_thr) if w.clear_thr > 0.0 else 0.0
        self.side = 0
        self.tris = None
        self.at = 0
        self.red = []
        self.near = []
        self.out = []
        self.result = None

    def _start_side(self, w):
        a, b = self.key
        x, y = (a, b) if self.side == 0 else (b, a)
        px, py = int(w.O_POSE[x]), int(w.O_POSE[y])
        shift = (w.O_T[y] - w.O_T[x]).astype(np.float64)
        grow = self.r + 2.0 * w.eps_touch
        lo = w.O_LO[y] + shift - grow
        hi = w.O_HI[y] + shift + grow
        leaf = leaves_in_box(w, px, lo, hi)
        self.red = []
        self.near = []
        # Nodes of 2**GROUP triangles that are proven farther than the clearance from
        # the other part's surface are wholly inside it or wholly outside: one ray test
        # each. Only the rest are classified triangle by triangle.
        k = min(GROUP, int(w.PH[px]))
        nodes = np.unique(leaf >> k)
        if nodes.shape[0]:
            b = np.take(w.BOX.data, int(w.LVL[px, k]) + nodes, axis=0)
            far = boxes_far(w, py, b[:, :3] - shift, b[:, 3:] - shift, max(self.r, 4.0 * w.eps_touch))
            fn = nodes[far]
            if fn.shape[0] and self.collide:
                rep = np.minimum(fn << k, int(w.PNT[px]) - 1)
                c = narrow.corners(w, np.full(fn.shape[0], px, dtype=np.int64), rep).astype(np.float64)
                ins = narrow.points_inside(w, np.full(fn.shape[0], py, dtype=np.int64), c.mean(1) - shift)
                if ins.any():
                    self.red.append(narrow._node_tris(w, px, k, fn[ins]))
            leaf = leaf[np.isin(leaf >> k, nodes[~far])]
        tris = narrow.corners(w, np.full(leaf.shape[0], px, dtype=np.int64), leaf) if leaf.shape[0] \
            else np.zeros((0, 3, 3), np.float32)
        # small next to the clearance, or to the display scale when there is no clearance
        edge = 0.5 * self.r if self.r > 0.0 else 4.0 * w.viz_pad
        self.tris = split(np.ascontiguousarray(tris, dtype=np.float32), edge)
        self.at = 0
        self.px, self.py = px, py
        self.to_y = -shift                    # a point of x's frame in y's frame: p - shift

    def step(self, w, deadline, clock):
        """Classify until ``deadline`` (by ``clock()``); True when finished."""
        while self.result is None:
            if self.tris is None:
                self._start_side(w)
            n = self.tris.shape[0]
            while self.at < n:
                t = self.tris[self.at:self.at + CHUNK]
                self.at += t.shape[0]
                c = t.astype(np.float64).mean(axis=1) + self.to_y
                inside = np.zeros(c.shape[0], dtype=bool)
                if self.collide:
                    inside = narrow.points_inside(w, np.full(c.shape[0], self.py, dtype=np.int64), c)
                    if inside.any():
                        self.red.append(t[inside])
                if self.r > 0.0:
                    rest = ~inside
                    near = np.zeros(c.shape[0], dtype=bool)
                    near[rest] = points_near(w, self.py, c[rest], self.r)
                    if near.any():
                        self.near.append(t[near])
                if clock() > deadline:
                    return False
            if not self.red and not self.near and self.r > 0.0 and n:
                # A gap just under the clearance can leave no triangle center within it:
                # then the triangles with a corner within it (a sliver, but never nothing)
                v = self.tris.reshape(-1, 3).astype(np.float64) + self.to_y
                hit = points_near(w, self.py, v, self.r).reshape(-1, 3).any(axis=1)
                if hit.any():
                    self.near.append(self.tris[hit])
            self.out.append(np.concatenate(self.red) if self.red else None)
            self.out.append(np.concatenate(self.near) if self.near else None)
            self.tris = None
            self.side += 1
            if self.side == 2:
                self.result = tuple(self.out)
        return True
