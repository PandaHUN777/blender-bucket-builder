# SPDX-License-Identifier: GPL-3.0-or-later
"""Matching parts by shape (pack/match.py, used by Replace Part): solid moments, the shape key
that finds copies of a part however they are placed, the rigid move between two copies (never a
mirror), and fitting a differently tessellated rebuild onto a part.

    python3 tests/test_match.py        (synthetic shapes only)
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'bucket_builder'))
sys.path.insert(0, HERE)

from pack import match  # noqa: E402
import meshes  # noqa: E402

FAILS = []


def check(ok, msg, detail=''):
    print(('  ok   ' if ok else '  FAIL ') + msg + (f'   [{detail}]' if not (isinstance(detail, str) and detail == '') else ''))
    if not ok:
        FAILS.append(msg)


def moved(v, M):
    return v @ M[:3, :3].T + M[:3, 3]


def part(seed=3, segs=20, rings=10):
    """An asymmetric bumpy part, about 60 x 50 x 40 mm."""
    v, f = meshes.blob(np.random.default_rng(seed), radius=1.0, segs=segs, rings=rings, noise=0.3)
    return v * (30.0, 25.0, 20.0), f


def test_moments():
    v, f = meshes.box((40.0, 20.0, 10.0))
    vol, c, C, solid = match.moments(v + (5, 6, 7), f)
    check(solid and abs(vol - 8000.0) < 1e-6, 'a box: its volume', vol)
    check(np.allclose(c, (5, 6, 7)), 'its center of mass', c)
    # second moment of a box: V a^2 / 12 along each side a
    check(np.allclose(np.diag(C), 8000.0 * np.array([1600.0, 400.0, 100.0]) / 12.0), 'its second moments',
          np.diag(C))
    vol2, _, C2, _ = match.moments(v, f[:, ::-1])
    check(abs(vol2 - vol) < 1e-6 and np.allclose(C2, C), 'inside out: the same answer')
    g, gf = meshes.grid_box((40.0, 20.0, 10.0), n=6)
    vol3, _, C3, _ = match.moments(g, gf)
    check(abs(vol3 - vol) < 1e-6 and np.allclose(C3, C), 'finer triangles on the same box: the same answer')


def test_shape_key():
    rng = np.random.default_rng(1)
    v, f = part()
    k = match.shape_key(v, f)
    for i in range(5):
        M = meshes.matrix(meshes.rot(rng), rng.uniform(-300, 300, 3))
        check(match.same_shape(k, match.shape_key(moved(v, M), f)), f'a copy moved and turned ({i}) is the same part')
    check(match.same_shape(k, match.shape_key(v * (1, 1, -1), f[:, ::-1])),
          'a mirror image has the same key (rigid_between tells it apart)')
    check(not match.same_shape(k, match.shape_key(v * 1.01, f)), '1 % larger: another part')
    w, wf = part(seed=4)
    check(not match.same_shape(k, match.shape_key(w, wf)), 'another blob: another part')
    sv, sf = meshes.subdivide(v, f)
    check(not match.same_shape(k, match.shape_key(sv, sf)), 'other triangle counts: another part')


def test_rigid_between():
    rng = np.random.default_rng(2)
    v, f = part()
    M = meshes.matrix(meshes.rot(rng), (120.0, -40.0, 15.0))
    w = moved(v, M)
    R = match.rigid_between(v, f, w, f)
    check(R is not None and np.allclose(R, M, atol=1e-6), 'same vertex order: the exact move')
    perm = rng.permutation(len(v))
    inv = np.empty_like(perm)
    inv[perm] = np.arange(len(v))
    R = match.rigid_between(v, f, w[perm], inv[f])
    check(R is not None and np.allclose(R, M, atol=1e-5), 'vertices in another order: found all the same',
          None if R is None else float(np.abs(R - M).max()))
    m = v * (1, 1, -1)
    check(match.rigid_between(v, f, moved(m, M), f[:, ::-1]) is None, 'a mirror image: no move (another part)')


def test_fit():
    rng = np.random.default_rng(5)
    v, f = part()
    fine, ff = part(segs=48, rings=24)               # the same shape, tessellated anew ("rebuild")
    M = meshes.matrix(meshes.rot(rng), (200.0, 80.0, 40.0))
    target = moved(v, M)
    F, s = match.fit(fine, ff, target, f)
    diag = match.diagonal(target)
    check(F is not None and s < 0.01 * diag, 'a rebuild with other triangles lines up with the part',
          (round(s, 3), round(diag, 1)))
    err = np.abs(moved(fine, F) - moved(fine, M)).max()
    check(err < 0.01 * diag, 'at the place and turn of the part', round(float(err), 3))
    s0 = match.score(np.eye(4), fine, ff, v, f)
    check(s0 < 0.01 * diag, 'modelled in the same frame: lined up as it is', round(s0, 3))
    s1 = match.score(np.eye(4), fine, ff, target, f)
    check(s1 > 10 * s0, 'and not when the part was moved', (round(s0, 3), round(s1, 3)))
    # a box against a box tessellated finely: any of its symmetric turns is right
    b, bf = meshes.box((40.0, 20.0, 10.0))
    g, gf = meshes.grid_box((40.0, 20.0, 10.0), n=5)
    Mb = meshes.matrix(meshes.rot(rng), (10.0, 20.0, 30.0))
    F, s = match.fit(g, gf, moved(b, Mb), bf)
    check(s < 0.5, 'a box fits a box turned anyhow', round(s, 3))


def main():
    for t in (test_moments, test_shape_key, test_rigid_between, test_fit):
        print(t.__name__)
        t()
    print(f'{len(FAILS)} failed' if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)


if __name__ == '__main__':
    main()
