# SPDX-License-Identifier: GPL-3.0-or-later
"""Smallest-box methods compared: time (warm, and cold in a fresh process) and box volume against the
best found, on synthetic parts (or a mesh of your own, locally: --mesh part.stl).

    python3 tools/bench_minbox.py [--mesh part.stl] [--reps 5] [--no-cold]

Volumes are measured on all points; "best" is the smallest box any method or the long reference
search (every hull face direction on a finer hull, then a local search from the twelve best)
found. Methods (2026-12-01, issue #58):

  angle search (1.7.0)   hull face directions, each with a 91 + 81 angle grid search, NumPy batches
  PCA                    principal axes only (what other tools call an oriented box)
  PCA + local search     principal axes, then Nelder-Mead over small turns on the hull's points
  sampled + local        200 directions over a half sphere, calipers, local search from the best 3
  faces + calipers       hull face directions with the exact smallest rectangle (rotating calipers),
                         in NumPy or compiled; the shipped method adds the principal and own axes
"""

import argparse
import math
import os
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))

from pack import minbox, native  # noqa: E402


def rot(rng):
    return np.linalg.qr(rng.standard_normal((3, 3)))[0]


def _grid(nu, nv):
    u, v = np.meshgrid(np.linspace(0, 1, nu), np.linspace(0, 1, nv))
    return u.ravel(), v.ravel()


def shapes():
    rng = np.random.default_rng(3)
    out = {}
    g = np.linspace(-1, 1, 60)
    X, Y, Z = np.meshgrid(g, g, g)
    C = np.c_[X.ravel(), Y.ravel(), Z.ravel()]
    out['cube (box surface, 21 k points)'] = (C[np.abs(C).max(1) >= 1] * [30, 20, 10]) @ rot(rng).T
    u, v = _grid(400, 825)
    c, s = np.cos(2 * np.pi * u), np.sin(2 * np.pi * u)
    out['bar, rounded section, 330 k'] = np.c_[np.sign(c) * np.abs(c) ** 0.4 * 30,
                                               np.sign(s) * np.abs(s) ** 0.4 * 12, v * 240] @ rot(rng).T
    u, v = _grid(300, 330)
    t, ph = 2 * np.pi * u, np.pi * v - np.pi / 2
    out['capsule, 99 k'] = np.c_[15 * np.cos(ph) * np.cos(t), 15 * np.cos(ph) * np.sin(t),
                                 np.where(ph > 0, 40, 0) + 15 * np.sin(ph)] @ rot(rng).T
    u, v = _grid(400, 250)
    t, p = 2 * np.pi * u, 2 * np.pi * v
    out['torus, 100 k'] = np.c_[(40 + 12 * np.cos(p)) * np.cos(t), (40 + 12 * np.cos(p)) * np.sin(t),
                                12 * np.sin(p)] @ rot(rng).T
    u, v = _grid(500, 300)
    t, p = 2 * np.pi * u, np.pi * v
    d = np.c_[np.sin(p) * np.cos(t), np.sin(p) * np.sin(t), np.cos(p)]
    r = 1 + 0.25 * np.sin(3 * t) * np.sin(2 * p) + 0.15 * np.cos(5 * p) + 0.1 * np.sin(7 * t + 2 * p)
    out['organic blob, 150 k'] = (d * r[:, None] * [45, 25, 18]) @ rot(rng).T
    walls = []
    for a in range(5):
        uu, vv = _grid(120, 60)
        z = 0 * uu
        walls.append([np.c_[uu * 80, vv * 50, z], np.c_[uu * 80, z, vv * 25], np.c_[uu * 80, 50 + z, vv * 25],
                      np.c_[z, vv * 50, uu * 25], np.c_[80 + z, vv * 50, uu * 25]][a])
    T = np.vstack(walls)
    out['open tray, rough, 72 k'] = np.vstack([T, T + rng.normal(0, 0.8, T.shape)]) @ rot(rng).T
    return out


# --------------------------------------------------------------------------- helpers

def volume(P, F):
    p = P @ F.T
    return float(np.prod(p.max(0) - p.min(0)))


def expm(w):
    th = float(np.linalg.norm(w))
    if th < 1e-15:
        return np.eye(3)
    k = w / th
    K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
    return np.eye(3) + math.sin(th) * K + (1 - math.cos(th)) * K @ K


def local(hv, F, step=math.radians(2), iters=150, tol=1e-7):
    """Nelder-Mead over a small turn of the frame F on the points hv."""
    def f(w):
        return volume(hv, F @ expm(w).T)
    x = [np.zeros(3)] + [np.eye(3)[i] * step for i in range(3)]
    fx = [f(v) for v in x]
    for _ in range(iters):
        o = np.argsort(fx)
        x, fx = [x[i] for i in o], [fx[i] for i in o]
        if fx[-1] - fx[0] <= tol * fx[0]:
            break
        c = np.mean(x[:-1], 0)
        xr = c + (c - x[-1])
        fr = f(xr)
        if fr < fx[0]:
            xe = c + 2 * (c - x[-1])
            fe = f(xe)
            x[-1], fx[-1] = (xe, fe) if fe < fr else (xr, fr)
        elif fr < fx[-2]:
            x[-1], fx[-1] = xr, fr
        else:
            xc = c + 0.5 * (x[-1] - c)
            fc = f(xc)
            if fc < fx[-1]:
                x[-1], fx[-1] = xc, fc
            else:
                x = [x[0]] + [x[0] + 0.5 * (v - x[0]) for v in x[1:]]
                fx = [fx[0]] + [f(v) for v in x[1:]]
    return F @ expm(x[int(np.argmin(fx))]).T


def hull(P, ndir=600):
    return minbox._hull_core(minbox._extremes(P, ndir), with_faces=True)


def calipers(hv, nrm, tri, dirs, compiled=True):
    ev, ef = minbox._edges(tri)
    inf = np.zeros(len(dirs))
    got = native.box_dirs(hv, ev, ef, nrm, np.zeros(len(nrm)), dirs, minbox.SIDE_TOL) if compiled else None
    if got is None:
        got = minbox._box_dirs_numpy(hv, ev, ef, nrm, dirs, inf)
    return got[0], got[1]


def fib(n):
    k = np.arange(n) + 0.5
    phi = np.arccos(1.0 - k / n)
    th = math.pi * (1 + 5 ** 0.5) * k
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


# --------------------------------------------------------------------------- methods

def m_angle_search(P):
    """1.7.0's search, kept here for comparison (incremental hull, grid of angles)."""
    keep = native.lib.has_box if native.lib is not None else None
    if native.lib is not None:
        native.lib.has_box = False
    try:
        hv, nrm, area, tri = hull(P)
    finally:
        if native.lib is not None:
            native.lib.has_box = keep
    dirs, _ = minbox._directions(nrm, area, minbox.MAX_NORMALS)
    proj = hv @ dirs.T
    lower = (proj.max(0) - proj.min(0)) * (0.5 * np.abs(nrm @ dirs.T).T @ area)
    order = np.argsort(lower, kind='stable')
    best, done = None, 0
    while done < len(dirs):
        if best is not None and lower[order[done]] > best[0] * (1 + 1e-9):
            break
        js = order[done:done + minbox.BOUND_BATCH]
        done += len(js)
        F = minbox._frames(dirs[js], hv, minbox._silhouettes(nrm, tri, len(hv), dirs[js]))
        p = np.matmul(hv[None], F.transpose(0, 2, 1))
        v = (p.max(1) - p.min(1)).prod(1)
        j = int(np.argmin(v))
        if best is None or v[j] < best[0]:
            best = (v[j], F[j])
    return best[1]


def m_pca(P):
    return minbox._principal(P)


def m_pca_local(P):
    return local(hull(P)[0], minbox._principal(P))


def m_sampled(P):
    hv, nrm, area, tri = hull(P)
    F, v = calipers(hv, nrm, tri, fib(200))
    return min((local(hv, F[j]) for j in np.argsort(v)[:3]), key=lambda R: volume(hv, R))


def m_faces(P, compiled=True, ndir=600):
    hv, nrm, area, tri = hull(P, ndir)
    dirs, _ = minbox._directions(nrm, area, minbox.MAX_NORMALS)
    F, v = calipers(hv, nrm, tri, dirs, compiled)
    return F[int(np.argmin(v))]


def m_shipped(P):
    minbox._CACHE.clear()
    return minbox.rotation_min_volume(P)


def m_reference(P):
    hv, nrm, area, tri = hull(P, 3000)
    dirs, _ = minbox._directions(nrm, area, 10 ** 6)
    F, v = calipers(hv, nrm, tri, dirs)
    starts = [F[j] for j in np.argsort(v)[:12]] + [minbox._principal(P)]
    return min((local(hv, R, iters=400, tol=1e-10) for R in starts), key=lambda R: volume(hv, R))


METHODS = [
    ('angle search (1.7.0)', m_angle_search),
    ('PCA', m_pca),
    ('PCA + local search', m_pca_local),
    ('sampled + local', m_sampled),
    ('faces + calipers, NumPy', lambda P: m_faces(P, compiled=False)),
    ('faces + calipers, compiled', m_faces),
    ('  same, hull of 300 directions', lambda P: m_faces(P, ndir=300)),
    ('shipped: faces + calipers + PCA', m_shipped),
]


def cold(path, name):
    """The shipped method's first call in a fresh process (imports, library load, first touch)."""
    code = ('import sys,time,numpy as np; t0=time.perf_counter(); sys.path.insert(0,%r); '
            'from pack import minbox; P=np.load(%r); t=time.perf_counter(); minbox.rotation_min_volume(P); '
            'print(time.perf_counter()-t, time.perf_counter()-t0)') % (os.path.join(HERE, '..', 'bucket_builder'), path)
    out = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, check=True).stdout.split()
    return float(out[0]), float(out[1])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mesh', help='an STL or 3MF of your own (local only)')
    ap.add_argument('--reps', type=int, default=5)
    ap.add_argument('--no-cold', action='store_true')
    a = ap.parse_args()
    print('compiled library:', 'yes' if getattr(native.lib, 'has_box', False) else 'no (NumPy only)')
    if a.mesh:
        from pack import meshio
        m = meshio.read_stl(a.mesh) if a.mesh.lower().endswith('.stl') else meshio.read_3mf(a.mesh)
        S = {os.path.basename(a.mesh): np.asarray(meshio.weld(m).verts, float)}
    else:
        S = shapes()
    import tempfile
    for nm, P in S.items():
        P = np.ascontiguousarray(P, dtype=np.float64)
        rows = []
        for name, f in METHODS:
            f(P)
            best = 1e9
            for _ in range(a.reps):
                t = time.perf_counter()
                R = f(P)
                best = min(best, time.perf_counter() - t)
            rows.append((name, best, volume(P, R)))
        lo = min([volume(P, m_reference(P))] + [r[2] for r in rows])
        print('== %s (%d points)' % (nm, len(P)))
        for name, t, v in rows:
            print('  %-34s %8.1f ms   %+6.2f %%' % (name, t * 1e3, 100 * (v / lo - 1)))
        if not a.no_cold:
            with tempfile.TemporaryDirectory() as d:
                np.save(os.path.join(d, 'p.npy'), P)
                c, tot = cold(os.path.join(d, 'p.npy'), nm)
            print('  %-34s %8.1f ms   (with imports %.0f ms)' % ('shipped, cold (fresh process)', c * 1e3, tot * 1e3))


if __name__ == '__main__':
    main()
