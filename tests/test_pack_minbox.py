# SPDX-License-Identifier: GPL-3.0-or-later
"""The smallest box (pack/minbox.py): the compiled extreme points and hull give exactly what NumPy
gives, the cell search finds the same extreme points as every point against every direction, the
bound that skips directions picks the box measuring them all would, and how long it takes.

    python3 tests/test_pack_minbox.py        (synthetic shapes only)
"""

import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))

from pack import minbox, native  # noqa: E402

FAILS = []


def check(ok, msg):
    print(('  ok   ' if ok else '  FAIL ') + msg)
    if not ok:
        FAILS.append(msg)


def shapes():
    rng = np.random.default_rng(7)
    out = {}
    t = np.linspace(0, 2 * np.pi, 400, endpoint=False)
    z = np.linspace(0, 230, 300)
    T, Z = np.meshgrid(t, z)
    bar = np.stack([65 * np.cos(T), 40 * np.sin(T) + 5 * np.sin(3 * T), Z], -1).reshape(-1, 3)
    out['round bar, 120 k points'] = bar @ np.linalg.qr(rng.standard_normal((3, 3)))[0].T
    g = np.linspace(-10, 10, 21)
    X, Y, W = np.meshgrid(g, g, g)
    C = np.c_[X.ravel(), Y.ravel(), W.ravel()]
    out['cube surface (coplanar points)'] = C[np.abs(C).max(1) >= 10] * [3, 2, 1]
    out['duplicated points'] = np.repeat(rng.standard_normal((3000, 3)) * [50, 20, 5], 2, axis=0)
    for i in range(4):
        n = int(rng.integers(500, 40000))
        out['random %d (%d points)' % (i, n)] = (rng.uniform(-1, 1, (n, 3)) * rng.uniform(5, 200, 3)) \
            @ np.linalg.qr(rng.standard_normal((3, 3)))[0].T
    return out


def directions(n=600):
    k = np.arange(n) + 0.5
    phi = np.arccos(1.0 - 2.0 * k / n)
    th = np.pi * (1.0 + 5.0 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], axis=1)


def exhaustive(P):
    """The box over every hull direction, no bound (what the bound must agree with)."""
    hv, nrm, area, tri = minbox._hull_faces(P)
    dirs, _ = minbox._directions(nrm, area, minbox.MAX_NORMALS)
    F = minbox._frames(dirs, hv, minbox._silhouettes(nrm, tri, len(hv), dirs))
    p = np.matmul(hv[None], F.transpose(0, 2, 1))
    v = (p.max(axis=1) - p.min(axis=1)).prod(axis=1)
    best = None
    for j in range(len(dirs)):
        if best is None or v[j] < best[0] - 1e-12 * v[j]:
            best = (v[j], j)
    return best[0]


def box_volume(P, F):
    p = P @ F.T
    return float(np.prod(p.max(axis=0) - p.min(axis=0)))


def main():
    have = native.lib is not None and getattr(native.lib, 'has_extremes', False)
    print('compiled library:', 'yes' if have else 'no (NumPy only)')
    d = directions()
    for name, P in shapes().items():
        P = np.ascontiguousarray(P, dtype=np.float64)
        # every point against every direction, the plain way
        pr = minbox._dots(d, P[:, 0], P[:, 1], P[:, 2], outer=True)
        ref = np.unique(np.concatenate([pr.argmax(axis=1), pr.argmin(axis=1)]))
        if len(P) >= 4000:
            check(np.array_equal(minbox._extreme_index_cells(P, d), ref), '%s: cell search, same extreme points' % name)
        if have:
            hi, lo = native.extremes(P, d)
            check(np.array_equal(np.unique(np.concatenate([hi, lo])), ref), '%s: compiled, same extreme points' % name)
        minbox._CACHE.clear()
        t = time.perf_counter()
        F = minbox.rotation_min_volume(P)
        dt = time.perf_counter() - t
        H = minbox._hull_faces(P)
        if have:
            keep = native.lib
            native.lib = None
            try:
                minbox._CACHE.clear()
                t = time.perf_counter()
                F2 = minbox.rotation_min_volume(P)
                dt2 = time.perf_counter() - t
                H2 = minbox._hull_faces(P)
            finally:
                native.lib = keep
            check(np.array_equal(F, F2) and all(np.array_equal(a, b) for a, b in zip(H, H2)),
                  '%s: compiled and NumPy give the same hull and box (%.3f s, %.3f s)' % (name, dt, dt2))
        minbox._CACHE.clear()
        ex = exhaustive(P)
        hv = minbox._hull_faces(P)[0]
        check(abs(box_volume(hv, F) - ex) <= 1e-9 * ex, '%s: the bound skips no better direction (%.3f s)' % (name, dt))
        check(abs(np.linalg.det(F) - 1.0) < 1e-9, '%s: a rotation' % name)
    print()
    if FAILS:
        print('FAILED: %d' % len(FAILS))
        sys.exit(1)
    print('ALL OK')


if __name__ == '__main__':
    main()
