# SPDX-License-Identifier: GPL-3.0-or-later
"""The painted problem surface (core/paint.py, the owner's feedback of 2026-11-30):
red only where a part is inside the other, orange only within the clearance, nothing
elsewhere, and never boxes. Checked on spheres and boxes, where inside and distance
are known exactly.

    python3 tests/test_paint.py
"""

import os
import sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))
sys.path.insert(0, HERE)

from core import World, COLLIDE, CLEAR  # noqa: E402
from core import paint  # noqa: E402
import meshes  # noqa: E402

FAILS = []


def check(cond, label, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + (f'   [{detail}]' if detail else ''))
    if not cond:
        FAILS.append(label)


def world(clear, a, b, ta, tb, paint_on=True):
    w = World()
    w.set_scale(20.0, 0.05)
    w.set_thresholds(0.0, clear)
    w.paint = paint_on
    w.add_geom('a', *a)
    w.add_geom('b', *b)
    w.add_object('A', 'a', meshes.matrix(np.eye(3), ta))
    w.add_object('B', 'b', meshes.matrix(np.eye(3), tb))
    while w.step(budget=1.0):
        pass
    key = (w.slot('A'), w.slot('B'))
    return w, key, w.pairs[key]


def world_tris(w, uid, tris):
    return np.asarray(tris, float) + w.O_T[w.slot(uid)] if tris is not None else np.zeros((0, 3, 3))


def sphere_spheres():
    """Two spheres of radius 5 whose centers are 8 apart; clearance 1."""
    r, R = 5.0, 1.0
    s = meshes.subdivide(*meshes.uv_sphere(r, 48, 24), 1)
    w, key, pr = world(R, s, s, (0, 0, 0), (8, 0, 0))
    check(pr.state == COLLIDE and pr.painted, 'overlapping spheres: collide, painted')
    # sphere centers: A at 0, B at 8. Tessellation puts the surface up to `sag` inside the true sphere.
    sag = r * (1 - np.cos(np.pi / 48)) * 1.05
    for name, red, near, other in (('A', pr.tri_a, pr.near_a, (8, 0, 0)), ('B', pr.tri_b, pr.near_b, (0, 0, 0))):
        C = world_tris(w, name, red).mean(1)
        d = np.linalg.norm(C - np.array(other), axis=1)      # distance to the other center
        check(len(C) > 0 and (d < r + 1e-6).all(), f'{name}: every red triangle is inside the other',
              f'{len(C)} red, max {d.max() if len(C) else 0:.3f}')
        N = world_tris(w, name, near).mean(1)
        dn = np.linalg.norm(N - np.array(other), axis=1) - r
        check(len(N) > 0 and (dn >= -sag).all() and (dn <= R + sag).all(),
              f'{name}: every orange triangle is outside and within the clearance',
              f'{len(N)} orange, {dn.min():.3f} .. {dn.max():.3f}')
        # nothing was missed: the whole cap inside the other sphere is red
        T = w.part_corners(w.slot(name)).astype(float) + w.O_T[w.slot(name)]
        allc = T.mean(1)
        da = np.linalg.norm(allc - np.array(other), axis=1)
        deep = (da < r - 2 * sag).sum()
        check(len(C) >= deep, f'{name}: the inside cap is complete', f'{len(C)} red, {deep} clearly inside')
        nb = ((da > r + 2 * sag) & (da < r + R - 2 * sag)).sum()
        check(len(N) >= nb, f'{name}: the clearance band is complete', f'{len(N)} orange, {nb} clearly in it')


def coarse_boxes():
    """Two 12-triangle boxes overlapping by 2 on x: big triangles are split, so the
    painted area follows the overlap, not whole faces."""
    b = meshes.box((10.0, 10.0, 10.0))
    w, key, pr = world(1.0, b, b, (0, 0, 0), (8, 0.5, 0.5))
    red = world_tris(w, 'A', pr.tri_a)
    check(len(red) > 12, 'coarse box: its large faces were split', len(red))
    c = red.mean(1)
    check((c[:, 0] > 3.0 - 1e-6).all(), 'coarse box: red only where B overlaps (x > 3)', c[:, 0].min())
    near = world_tris(w, 'A', pr.near_a)
    cn = near.mean(1)
    check(len(cn) > 0 and (cn[:, 0] >= 3.0 - 1.0 - 1.0).all(), 'coarse box: orange only near B', cn[:, 0].min())


def clearance_only():
    """Two boxes 0.5 apart, clearance 2: orange on the facing sides only, no red."""
    b = meshes.grid_box((10.0, 10.0, 10.0), 10)
    w, key, pr = world(2.0, b, b, (0, 0, 0), (10.5, 0, 0))
    check(pr.state == CLEAR and pr.painted, 'boxes 0.5 apart: too close, painted')
    check(pr.tri_a is None and pr.tri_b is None, 'no red without an intersection')
    near = world_tris(w, 'A', pr.near_a)
    check(len(near) > 0 and (near.max(1)[:, 0] >= 5.0 - 2.0 - 1e-3).all(),
          'orange only within 2 of B', near.max(1)[:, 0].min() if len(near) else None)


def unpainted_is_old_region():
    b = meshes.grid_box((10.0, 10.0, 10.0), 10)
    w, key, pr = world(2.0, b, b, (0, 0, 0), (8, 0, 0), paint_on=False)
    check(not pr.painted and pr.near_a is None, 'with painting off the quick region stays')


def point_distance():
    """paint.points_near against brute force on a sphere."""
    rng = np.random.default_rng(3)
    s = meshes.uv_sphere(5.0, 32, 16)
    w, key, pr = world(1.0, s, s, (0, 0, 0), (10.5, 0, 0))
    pose = int(w.O_POSE[w.slot('A')])
    P = rng.uniform(-8, 8, (4000, 3))
    T = w.part_corners(w.slot('A')).astype(float)
    best = np.full(len(P), np.inf)
    for i in range(len(T)):
        a = np.repeat(T[i:i + 1, 0], len(P), 0)
        b = np.repeat(T[i:i + 1, 1], len(P), 0)
        c = np.repeat(T[i:i + 1, 2], len(P), 0)
        best = np.minimum(best, paint._point_tri_d2(P, a, b, c))
    got = paint.points_near(w, pose, P, 1.5)
    want = best <= 1.5 ** 2
    check((got == want).all(), 'points_near agrees with brute force', int((got != want).sum()))


if __name__ == '__main__':
    sphere_spheres()
    coarse_boxes()
    clearance_only()
    unpainted_is_old_region()
    point_distance()
    print('FAILED: ' + ', '.join(FAILS) if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)
