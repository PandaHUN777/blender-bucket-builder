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


def cube(size):
    h = size / 2.0
    v = np.array([[x, y, z] for x in (-h, h) for y in (-h, h) for z in (-h, h)], float)
    t = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1],
                  [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]])
    return v, t


def wall_near_tests():
    """The owner's rule of 2026-11-30, on synthetic cubes: a smaller face right at a side wall is a
    flat face by a wall (under the other rules' 50 x 50 mm area), a large face parallel to a wall but
    far from it is not."""
    vlo, vhi = np.zeros(3), np.array([380.0, 284.0, 380.0])
    min_area = min(quality.MIN_AREA, quality.WALL_MIN_AREA)
    v, t = cube(36.0)
    f = quality.flat_faces(v, t, np.eye(3), min_area)
    got = quality.wall_faces(f, (150.0, 21.0, 60.0), vlo, vhi)      # its -y face at y = 3
    check(len(got) == 1 and got[0][1] == 1 and abs(got[0][2] - 3.0) < 1e-6,
          'a 36 mm cube 3 mm from the y wall: its face toward that wall', got)
    check(quality.classify(f) == [''] * len(f), '... and it is under the other rules\' area')
    v, t = cube(70.0)
    f = quality.flat_faces(v, t, np.eye(3), min_area)
    got = quality.wall_faces(f, (100.0, 60.0, 150.0), vlo, vhi)     # its -y face at y = 25
    check(got == [], 'a 70 mm cube 25 mm from the wall: no face by a wall', got)
    check('wall' in quality.classify(f), '... though its faces are parallel to the walls (the packer\'s goal)')
    got = quality.wall_faces(f, (100.0, 249.0, 150.0), vlo, vhi)    # +y face 0 mm from y = 284
    check(len(got) == 1 and got[0][1] == 3, 'the far wall counts too', got)
    R = np.array([[np.cos(0.5), -np.sin(0.5), 0], [np.sin(0.5), np.cos(0.5), 0], [0, 0, 1]])
    f = quality.flat_faces(*cube(36.0), R, min_area)
    check(quality.wall_faces(f, (150.0, 30.0, 60.0), vlo, vhi) == [], 'turned 29 degrees: none')


main()
print()
if FAILS:
    print('FAILED: %d' % len(FAILS))
    sys.exit(1)
print('ALL OK')
