# SPDX-License-Identifier: GPL-3.0-or-later
"""Packing into several buckets and the layouts to compare (pack.multi).

    python3 tests/test_pack_multi.py        # about a minute

Parts that do not fit one bucket go into the next, each copy exactly once and every bucket clean
by the referee; a part too large for the printer stops it without an empty bucket; the limit on
buckets holds; the presets differ as described; the summary counts; the worker writes the bucket of
every placement and the summary.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))

from pack import multi, referee, synthetic as S, worker  # noqa: E402
from pack.problem import Part, Settings  # noqa: E402

FAILS = []


def check(ok, msg):
    print(('  ok   ' if ok else '  FAIL ') + msg, flush=True)
    if not ok:
        FAILS.append(msg)


def small(time_budget=2.0):
    # one layer of four 40 mm cubes fits a 100 x 100 x 50 bucket
    return Settings(vlo=(0, 0, 0), vhi=(100, 100, 50), gap=2.0, wall_gap=2.0, max_density=None,
                    time_budget=time_budget, spread_z=False)


def test_leftovers():
    print('the copies left out, renumbered')
    parts = [Part('a', S.box(10, 10, 10), 3), Part('b', S.box(5, 5, 5), 2), Part('c', S.box(4, 4, 4), 1)]
    new, back = multi.leftovers(parts, {(0, 1), (1, 0), (1, 1)})
    check([p.name for p in new] == ['a', 'c'] and [p.quantity for p in new] == [2, 1], 'parts a (2) and c (1) left')
    check(back == {(0, 0): (0, 0), (0, 1): (0, 2), (1, 0): (2, 0)}, 'each new copy stands for its own %s' % back)
    check(parts[0].quantity == 3, 'the parts given are not changed')


def bucket_items(parts, res, b):
    return [(parts[p.part].name, parts[p.part].mesh, p.matrix) for p in res.placements if p.bucket == b]


def test_overflow():
    print('ten cubes, four to a bucket: three buckets')
    parts = [Part('cube', S.box(40, 40, 40), 10, 'fixed')]
    s = small()
    t = time.perf_counter()
    ov = multi.Overflow(parts, s, workers=1)
    res = ov.run()
    keys = [(p.part, p.copy) for p in res.placements]
    by = sorted({p.bucket for p in res.placements})
    check(len(keys) == 10 and len(set(keys)) == 10 and not res.unplaced,
          'every copy placed once (%d placed, %d left, %.1f s)' % (len(keys), len(res.unplaced), time.perf_counter() - t))
    check(by == [0, 1, 2] and ov.buckets() == 3, 'in buckets %s' % by)
    check(all(referee.check(bucket_items(parts, res, b), s.vlo, s.vhi, s.gap, s.wall_gap).ok for b in by),
          'each bucket passes the referee')
    n0 = sum(1 for p in res.placements if p.bucket == 0)
    check(n0 == 4, 'the first bucket is full (%d)' % n0)
    print('the limit on buckets')
    res = multi.Overflow(parts, small(), workers=1, max_buckets=2).run()
    check(len(res.placements) == 8 and len(res.unplaced) == 2 and max(p.bucket for p in res.placements) == 1,
          'two buckets at most: 8 in, 2 left')


def test_too_large():
    print('a part larger than the printer stops it, without an empty bucket')
    parts = [Part('cube', S.box(40, 40, 40), 2, 'fixed'), Part('beam', S.box(300, 20, 20), 1, 'fixed')]
    res = multi.Overflow(parts, small(), workers=1).run()
    check(len(res.placements) == 2 and {p.bucket for p in res.placements} == {0},
          'the cubes in the first bucket, no second one')
    check([(u[0], u[1]) for u in res.unplaced] == [(1, 0)], 'the beam is left out: %s' % res.unplaced)


def test_cancel():
    print('stopping ends it in the bucket it is in')
    parts = [Part('cube', S.box(40, 40, 40), 10, 'fixed')]
    ov = multi.Overflow(parts, small(30.0), workers=1)
    while ov.step(0.1) and not ov.done_rows:
        pass
    ov.cancel = True
    while ov.step(0.1):
        pass
    res = ov.result()
    check(ov.finished and max(p.bucket for p in res.placements) <= 1 and res.unplaced,
          'finished after %d bucket(s), %d left' % (1 + max(p.bucket for p in res.placements), len(res.unplaced)))


def test_alternatives():
    print('the presets')
    base = Settings(max_density=0.12, flat_rules=True, flat_wall_weight=0.0004)
    q = multi.alternative_settings('QUALITY', base)
    f = multi.alternative_settings('FEWEST', base)
    c = multi.alternative_settings('CURRENT', base)
    check(q.max_density == multi.QUALITY_MAX_DENSITY and q.flat_rules and q.flat_wall_weight > base.flat_wall_weight,
          'Print Quality First: lower density limit, flat faces weigh more')
    check(f.max_density == multi.FEWEST_MAX_DENSITY and not f.flat_rules and f.spread_aim is None,
          'Fewest Buckets: higher limit, no flat-face rules, no spreading')
    check(c.max_density == base.max_density and c.flat_wall_weight == base.flat_wall_weight, 'Current: as given')
    check(base.max_density == 0.12, 'the settings given are not changed')
    check(multi.alternative_settings('FEWEST', Settings(max_density=None)).max_density is None,
          'no limit stays no limit')
    check(all(multi.describe(k)[0] for k, *_ in multi.ALTERNATIVES), 'each has a name and a description')


def test_summary():
    print('the numbers a layout is weighed by')
    from pack.problem import Placement
    plate = S.plate(80, 60, 5)             # (faces of 4800 mm2: by a wall when standing at it)
    parts = [Part('plate', plate, 2)]
    lo, hi = np.zeros(3), np.array([100.0, 100.0, 100.0])
    M0 = np.eye(4)
    M0[:3, 3] = (50, 50, 2.6)               # lying flat in the middle: a face up
    R = np.eye(4)
    R[:3, :3] = [[0, 0, 1], [0, 1, 0], [-1, 0, 0]]   # standing, its large faces toward x
    R[:3, 3] = (4.0, 50, 50)               # 1.5 mm from the x wall
    rows = [Placement(0, 0, M0, 0, None, 0), Placement(0, 1, R, 0, None, 1)]
    sm = multi.summary(parts, rows, [], lo, hi)
    check(sm['buckets'] == 2 and sm['placed'] == 2 and sm['total'] == 2, 'two buckets, both placed')
    check(sm['walls'] == 1 and sm['up'] >= 1, 'one face by a wall, one face up (%s)' % sm)
    check(sm['height'] > 70 and 0 < sm['density'] < 1, 'height %.1f, density %.3f' % (sm['height'], sm['density']))


def test_worker():
    print('the worker packs into several buckets')
    parts = [Part('cube', S.box(40, 40, 40), 6, 'fixed')]
    s = small()
    d = tempfile.mkdtemp(prefix='bb_test_multi_')
    try:
        worker.write_job(d, parts, s, overflow=4, workers=1, summary=True)
        addon = os.path.join(HERE, '..', 'bucket_builder')
        code = "import sys; sys.path.insert(0, %r); from pack.worker import main; sys.exit(main(%r))" % (addon, d)
        p = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, timeout=300)
        r = worker.read_progress(d)
        check(p.returncode == 0 and r and r['finished'] and not r['error'], 'it finishes %s' % (r or {}).get('error'))
        rows = r['placements']
        check(len(rows) == 6 and sorted({row[4] for row in rows}) == [0, 1] and r['buckets'] == 2,
              'six placed, in buckets 0 and 1')
        sm = r.get('summary') or {}
        check(sm.get('buckets') == 2 and sm.get('placed') == 6, 'the summary: %s' % sm)
    finally:
        shutil.rmtree(d, ignore_errors=True)


if __name__ == '__main__':
    test_leftovers()
    test_overflow()
    test_too_large()
    test_cancel()
    test_alternatives()
    test_summary()
    test_worker()
    print('FAILED: %d' % len(FAILS) if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)
