# SPDX-License-Identifier: GPL-3.0-or-later
"""The print-quality thresholds live in one place (pack/pq_rules.py), and docs/PRINT_QUALITY.md
carries the table made from it. NumPy only.

    python3 tests/test_pq_rules.py
"""

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))

import numpy as np                                      # noqa: E402

from pack import pq_rules, quality                      # noqa: E402

FAILS = []


def check(cond, label, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + (f'   [{detail}]' if detail else ''))
    if not cond:
        FAILS.append(label)


def main():
    doc = open(os.path.join(HERE, '..', 'docs', 'PRINT_QUALITY.md'), encoding='utf-8').read()
    a, b = doc.find('<!-- pq-table -->'), doc.find('<!-- /pq-table -->')
    table = doc[a + len('<!-- pq-table -->'):b].strip() if a >= 0 and b > a else ''
    check(table == pq_rules.markdown_table(), 'the doc carries the table the code makes')
    check(quality.MIN_AREA == pq_rules.MIN_AREA_MM2 and quality.NEAR == pq_rules.FACE_NEAR_MM
          and quality.WALL_MIN_AREA == quality.MIN_AREA
          and quality.TOP_COS == pq_rules.CAPILLARY_COS and quality.WALL_COS == pq_rules.WALL_COS,
          'the packer and the report read the same numbers')
    # the owner's tilt rule (2026-11-19): flat up is capillary, under 10 degrees stair-steps, 10 and more is fine
    f = quality.Faces()
    tilts = [0.0, 0.5, 3.0, 9.0, 12.0, 45.0, 90.0, 180.0, 175.0]
    f.n = np.array([[math.sin(math.radians(t)), 0.0, math.cos(math.radians(t))] for t in tilts])
    f.area = np.full(len(tilts), 5000.0)
    got = quality.classify(f)
    want = ['up', 'up', 'shallow', 'shallow', '', '', 'wall', '', 'shallow']
    check(got == want, 'faces by tilt: flat up, shallow, fine, wall, flat down, shallow down', got)
    wall_near_tests()
    density_tests()


def density_tests():
    """Dense layers over the target (#64) and sharp density changes (#63, PQ-15) on made-up profiles."""
    import types
    from pack import plot
    r = types.SimpleNamespace(band=1.0, height=40.0, bottom=0.0, target=0.10,
                              layer_density=np.r_[np.full(20, 0.08), np.full(5, 0.14), np.full(15, 0.08), np.zeros(10)])
    st = plot.layer_stats(r)
    check(st['rule'] == 'target' and st['n_dense'] == 5, 'layers over the 10 % target are the dense ones', st['n_dense'])
    check(plot.dense_bands(r) == [(20.0, 25.0)], 'and the band to show', plot.dense_bands(r))
    r.target = 0.20
    st = plot.layer_stats(r)
    check(st['rule'] == 'spread' and st['n_dense'] == 5, 'none over the target: the softer mean + 1.5 sigma note', st)
    r.target = None
    check(plot.layer_stats(r)['rule'] == 'spread', 'no target: the softer note')
    r.target = 0.10
    r.layer_density = np.r_[np.full(40, 0.2), np.zeros(10)]
    got = plot.density_steps(r)
    check(len(got) == 1 and got[0][2] == 0.2 and got[0][3] == 0.0 and got[0][0] > 34,
          '20 % stopping at one height: a sharp change at the top of the build', got)
    r.height = 37.0
    r.layer_density = np.r_[np.full(30, 0.2), np.linspace(0.2, 0.0, 8)[1:], np.zeros(13)]
    check(plot.density_steps(r) == [], 'tapered 20 % to 0 over 7 mm: no step', plot.density_steps(r))
    r.height = 40.0
    r.layer_density = np.r_[np.full(15, 0.02), np.full(10, 0.22), np.full(15, 0.04), np.zeros(10)]
    check(len(plot.density_steps(r)) == 2, 'a dense band inside the build: its rise and its fall', plot.density_steps(r))


def cube(size):
    h = size / 2.0
    v = np.array([[x, y, z] for x in (-h, h) for y in (-h, h) for z in (-h, h)], float)
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                  [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return v, t


def rz(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1.0]])


def wall_near_tests():
    """Calvin's rule of 2026-12-02 on synthetic cubes: one size of large face (2500 mm2) and one sliding
    distance for faces by a wall and faces facing each other: 10 mm within 1 degree of parallel, 5 mm at
    5 degrees, linear between, never beyond."""
    vlo, vhi = np.zeros(3), np.array([380.0, 284.0, 380.0])
    check([pq_rules.near_limit(a) for a in (0.0, 1.0, 3.0, 5.0, 6.0)] == [10.0, 10.0, 7.5, 5.0, 0.0],
          'the sliding limit: 10 mm to 1 degree, 7.5 at 3, 5 at 5, none beyond')
    f = quality.flat_faces(*cube(36.0), np.eye(3), quality.MIN_AREA)
    check(len(f) == 0, 'a 36 mm cube\'s faces (1296 mm2) are under the one large-face size')
    f = quality.flat_faces(*cube(60.0), np.eye(3), quality.MIN_AREA)
    for gap, want in ((3.0, 1), (9.0, 1), (11.0, 0)):
        got = quality.wall_faces(f, (150.0, 30.0 + gap, 60.0), vlo, vhi)
        check(len(got) == want and (not got or got[0][1] == 1),
              'a 60 mm cube %g mm from the y wall, parallel: %s' % (gap, 'counts' if want else 'does not'), got)
    got = quality.wall_faces(f, (150.0, 249.0, 150.0), vlo, vhi)     # +y face 5 mm from y = 284
    check(len(got) == 1 and got[0][1] == 3, 'the far wall counts too', got)
    for deg, gap, want in ((3.0, 6.0, 1), (3.0, 8.0, 0), (6.0, 1.0, 0)):
        g = quality.flat_faces(*cube(60.0), rz(deg), quality.MIN_AREA)
        y = 30.0 * math.cos(math.radians(deg)) + gap                 # the -y face's center `gap` from the wall
        got = [r for r in quality.wall_faces(g, (150.0, y, 60.0), vlo, vhi) if r[1] == 1]
        check(len(got) == want, 'turned %g degrees, %g mm from the wall: %s' % (deg, gap, 'counts' if want else 'does not'), got)
    # faces facing each other (PQ-05): two 60 mm cubes side by side along x
    for deg, gap, want in ((0.0, 9.0, 1), (0.0, 11.0, 0), (3.0, 7.0, 1), (3.0, 8.5, 0), (6.0, 1.0, 0)):
        g = quality.flat_faces(*cube(60.0), rz(deg), quality.MIN_AREA)
        placed = [(0, f, np.array([100.0, 100.0, 100.0])), (1, g, np.array([160.0 + gap, 100.0, 100.0]))]
        got = quality.assess(placed)[0]
        check(got == want, 'facing cubes %g degrees apart, %g mm: %s' % (deg, gap, 'a pair' if want else 'no pair'), got)

main()
print()
if FAILS:
    print('FAILED: %d' % len(FAILS))
    sys.exit(1)
print('ALL OK')
