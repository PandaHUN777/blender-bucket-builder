# SPDX-License-Identifier: GPL-3.0-or-later
"""Centering a packed layout in X and Y (pack.center, #60).

    python3 tests/test_pack_center.py       # a few seconds

A layout in a corner moves to the middle as a whole (gaps and heights unchanged, the room to the
walls equal on both sides); one wider than the volume or already centered stays; the worker centers
every bucket, and leaves a bucket with locked parts and a run with the setting off alone.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import json

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))

from pack import center, referee, synthetic as S, worker  # noqa: E402
from pack.problem import Part, Settings  # noqa: E402

FAILS = []


def check(ok, msg):
    print(('  ok   ' if ok else '  FAIL ') + msg, flush=True)
    if not ok:
        FAILS.append(msg)


def at(x, y, z=0.0):
    M = np.eye(4)
    M[:3, 3] = (x, y, z)
    return M


def test_shift():
    cube = S.box(20, 20, 20, 'cube')               # centered on its origin: -10 .. 10
    items = [(cube, at(15, 15, 10)), (cube, at(40, 15, 10)), (cube, at(15, 40, 30))]
    Ms, d = center.centered(items, (0, 0, 0), (200, 100, 100))
    # footprint 5 .. 50 in x and y: room 5 and 150 in x, 5 and 50 in y
    check(np.allclose(d, (72.5, 22.5)), 'a corner layout moves to the middle: %s' % d)
    lo, hi = center.footprint([(cube, M) for M in Ms])
    check(np.allclose(lo - 0, (200, 100) - hi), 'the same room on both sides of each axis')
    check(all(np.allclose(M[2, 3], M0[2, 3]) for M, (_, M0) in zip(Ms, items)), 'heights unchanged')
    check(np.allclose(Ms[1][:3, 3] - Ms[0][:3, 3], items[1][1][:3, 3] - items[0][1][:3, 3]),
          'the parts keep their places relative to each other')
    Ms2, d2 = center.centered([(cube, M) for M in Ms], (0, 0, 0), (200, 100, 100))
    check(not d2.any(), 'a centered layout stays')
    wide = [(S.box(250, 20, 20), at(100, 50, 10))]
    check(center.shift(wide, (0, 0, 0), (200, 100, 100))[0] == 0.0, 'wider than the volume: not moved in x')
    # turned parts: measured on their real shape, not their box before the turn
    R = np.eye(4)
    c, s_ = np.cos(np.pi / 4), np.sin(np.pi / 4)
    R[:2, :2] = [[c, -s_], [s_, c]]
    R[:3, 3] = (20, 20, 10)
    lo, hi = center.footprint([(cube, R)])
    check(np.allclose(hi - lo, 20 * np.sqrt(2), atol=1e-6), 'a turned cube: its diagonal footprint')


def run_worker(parts, s, locked=(), overflow=0):
    d = tempfile.mkdtemp(prefix='bb-center-')
    try:
        worker.write_job(d, parts, s, locked, overflow=overflow)
        addon = os.path.join(HERE, '..', 'bucket_builder')
        code = "import sys; sys.path.insert(0, %r); from pack.worker import main; sys.exit(main(%r))" % (addon, d)
        subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, timeout=300)
        with open(os.path.join(d, 'progress.json')) as f:
            return json.load(f)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def room(parts, rows, s, bucket=0):
    items = [(parts[r[0]].mesh, np.asarray(r[3], float).reshape(4, 4)) for r in rows if (r[4] if len(r) > 4 else 0) == bucket]
    lo, hi = center.footprint(items)
    return lo - s.vlo[:2], s.vhi[:2] - hi, items


def test_worker():
    cube = S.box(30, 30, 30, 'cube')
    parts = [Part('cube', cube, 3, 'fixed')]
    s = Settings(vlo=(0, 0, 0), vhi=(200, 150, 100), gap=2.0, wall_gap=2.0, max_density=None,
                 time_budget=2.0, spread_z=False, seed=0)
    st = run_worker(parts, s)
    left, right, items = room(parts, st['placements'], s)
    check(st['finished'] and not st['error'] and np.allclose(left, right, atol=0.02),
          'the worker centers a sparse build: room %s and %s' % (np.round(left, 2), np.round(right, 2)))
    check(referee.check([('p%d' % n, m, M) for n, (m, M) in enumerate(items)], s.vlo, s.vhi, s.gap, s.wall_gap).ok, 'and the centered build is clean')
    s.center_xy = False
    st = run_worker(parts, s)
    left, right, _ = room(parts, st['placements'], s)
    check(np.all(left < 10) and np.any(right > 50), 'Center in Bucket off: left in the corner %s' % np.round(left, 2))
    s.center_xy = True
    st = run_worker(parts, s, locked=[(cube, at(180, 130, 15.01))])
    left, right, _ = room(parts, st['placements'], s)
    check(np.all(left < 10), 'a bucket with locked parts stays where it is: room %s' % np.round(left, 2))
    # overflow: a second bucket is centered on its own
    big = [Part('cube', cube, 30, 'fixed')]
    s2 = Settings(vlo=(0, 0, 0), vhi=(100, 100, 40), gap=2.0, wall_gap=2.0, max_density=None,
                  time_budget=2.0, spread_z=False, seed=0)
    st = run_worker(big, s2, overflow=5)
    bs = sorted({r[4] for r in st['placements']})
    last = bs[-1]
    left, right, _ = room(big, st['placements'], s2, last)
    check(len(bs) > 1 and np.allclose(left, right, atol=0.02),
          'each overflow bucket is centered on its own (%d buckets, the last: %s / %s)'
          % (len(bs), np.round(left, 2), np.round(right, 2)))


if __name__ == '__main__':
    test_shift()
    test_worker()
    print('FAILED: %d' % len(FAILS) if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)
