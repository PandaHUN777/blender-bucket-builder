# SPDX-License-Identifier: GPL-3.0-or-later
"""The compiled voxel steps (bbcore.c), when a library for this platform is
present: bbcore.so (Linux), bbcore.dll (Windows), bbcore.dylib (macOS).
Each function gives exactly what its NumPy original in pack/voxel.py gives;
`lib` is None without a library (or with BB_NATIVE=0), and voxel.py then
uses NumPy."""

import ctypes
import os
import sys

import numpy as np

lib = None
# why the compiled library is or isn't in use, for the preferences (a silent NumPy fallback is slow)
status = "not loaded"

_NAME = {'win32': 'bbcore.dll', 'darwin': 'bbcore.dylib'}.get(sys.platform, 'bbcore.so')


def _load():
    global lib
    global status
    if os.environ.get('BB_NATIVE', '1') == '0':
        status = "off (BB_NATIVE=0)"
        return
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), _NAME)
    if not os.path.exists(path):
        status = "no %s for this platform" % _NAME
        print("Bucket Builder: %s; using the slower NumPy code" % status)
        return
    try:
        L = ctypes.CDLL(path)
    except OSError as e:
        status = "%s failed to load (%s)" % (_NAME, e)
        print("Bucket Builder: %s; using the slower NumPy code" % status)
        return
    P = ctypes.c_void_p
    L.bb_version.restype = ctypes.c_int
    L.bb_subdivide.argtypes = [P, ctypes.c_int64, ctypes.c_double, ctypes.c_int64, ctypes.POINTER(ctypes.c_void_p)]
    L.bb_subdivide.restype = ctypes.c_int64
    L.bb_free.argtypes = [P]
    L.bb_mark_boxes.argtypes = [P, P, P, P, P, ctypes.c_int64, P, ctypes.c_double]
    L.bb_mark_tris.argtypes = [P, P, P, ctypes.c_int64, P, ctypes.c_double]
    L.bb_mark_boxes_turned.argtypes = [P, P, P, P, P, ctypes.c_int64, P, P, P, ctypes.c_double]
    L.bb_outside.argtypes = [P, P, P]
    L.bb_outside.restype = ctypes.c_int
    v = L.bb_version()
    if v >= 3:
        L.bb_extremes.argtypes = [P, ctypes.c_int64, P, ctypes.c_int64, P, P]
        L.bb_hull.argtypes = [P, ctypes.c_int64, P, P, ctypes.c_double, P, P, ctypes.c_int64]
        L.bb_hull.restype = ctypes.c_int64
    if v >= 4:
        L.bb_quickhull.argtypes = [P, ctypes.c_int64, P, P, ctypes.c_double, P, P, ctypes.c_int64]
        L.bb_quickhull.restype = ctypes.c_int64
        L.bb_box_dirs.argtypes = [P, ctypes.c_int64, P, P, ctypes.c_int64, P, P, ctypes.c_int64, P,
                                  ctypes.c_int64, ctypes.c_double, P, P]
        L.bb_box_dirs.restype = ctypes.c_int64
        L.bb_box_extents.argtypes = [P, ctypes.c_int64, P, ctypes.c_int64, P]
    if v < 2:
        status = "%s too old (version %d)" % (_NAME, v)
    if v >= 2:
        status = "loaded (%s, version %d)" % (_NAME, v)
        lib = L
        lib.has_extremes = v >= 3
        lib.has_box = v >= 4


_load()


def _p(a):
    return a.ctypes.data_as(ctypes.c_void_p)


def _dims(grid):
    return np.array(grid.shape, dtype=np.int64)


def _f64(a):
    return np.ascontiguousarray(a, dtype=np.float64)


def subdivide(P, h, max_pieces=0):
    """Triangles (n, 3, 3) cut until no edge is longer than h, as one array;
    None if there would be more than max_pieces (0: no limit)."""
    P = _f64(P)
    out = ctypes.c_void_p()
    n = lib.bb_subdivide(_p(P), P.shape[0], float(h), int(max_pieces), ctypes.byref(out))
    if n < 0:
        return None
    if n == 0:
        lib.bb_free(out)
        return np.zeros((0, 3, 3))
    buf = (ctypes.c_double * (n * 9)).from_address(out.value)
    res = np.frombuffer(buf, dtype=np.float64).reshape(n, 3, 3).copy()
    lib.bb_free(out)
    return res


def mark_boxes(grid, pmin, pmax, origin, h, normals=None):
    """voxel._mark_boxes on a bool grid, in place."""
    g = grid.view(np.uint8)
    pmin, pmax = _f64(pmin), _f64(pmax)
    nr = _f64(normals) if normals is not None else None
    lib.bb_mark_boxes(_p(g), _p(_dims(grid)), _p(pmin), _p(pmax), _p(nr) if nr is not None else None,
                      pmin.shape[0], _p(_f64(origin)), float(h))


def mark_boxes_turned(grid, pmin, pmax, normals, axes, signs, origin, h):
    """_mark_boxes of boxes in a frame turned by a quarter turn (axes, signs)."""
    g = grid.view(np.uint8)
    lib.bb_mark_boxes_turned(_p(g), _p(_dims(grid)), _p(_f64(pmin)), _p(_f64(pmax)), _p(_f64(normals)),
                             pmin.shape[0], _p(np.asarray(axes, np.int64)), _p(_f64(signs)),
                             _p(_f64(origin)), float(h))


def mark_tris(grid, P, origin, h):
    """voxel._mark for triangles (n, 3, 3) on a bool grid, in place."""
    g = grid.view(np.uint8)
    P = _f64(P)
    lib.bb_mark_tris(_p(g), _p(_dims(grid)), _p(P), P.shape[0], _p(_f64(origin)), float(h))


def outside(blocked):
    """voxel.outside: empty cells connected to the border."""
    b = np.ascontiguousarray(blocked, dtype=bool)
    out = np.empty(b.shape, dtype=bool)
    if lib.bb_outside(_p(b.view(np.uint8)), _p(out.view(np.uint8)), _p(_dims(b))) != 0:
        raise MemoryError('flood fill')
    return out


def extremes(points, dirs):
    """(furthest along, furthest against) each direction: point indices, as minbox._extremes finds
    them (the first point on a tie). None without a library that has it."""
    if lib is None or not getattr(lib, 'has_extremes', False):
        return None
    p, d = _f64(points), _f64(dirs)
    hi = np.zeros(len(d), np.int64)
    lo = np.zeros(len(d), np.int64)
    lib.bb_extremes(_p(p), len(p), _p(d), len(d), _p(hi), _p(lo))
    return hi, lo


def hull(points, init, inside, eps):
    """minbox._hull_core's faces and normals (the same, in the same order), or None without a
    library that has it."""
    if lib is None or not getattr(lib, 'has_extremes', False):
        return None
    p = _f64(points)
    ini = np.ascontiguousarray(init, dtype=np.int64)
    ins = _f64(inside)
    cap = 2 * len(p) + 8
    F = np.zeros((cap, 3), np.int64)
    N = np.zeros((cap, 3))
    n = lib.bb_hull(_p(p), len(p), _p(ini), _p(ins), float(eps), _p(F), _p(N), cap)
    if n < 0:
        return None
    return F[:n], N[:n]


def quickhull(points, init, inside, eps):
    """The convex hull's faces (counter-clockwise from outside) and unit outward normals, by
    quickhull; None without a library that has it, or if the hull came out broken."""
    if lib is None or not getattr(lib, 'has_box', False):
        return None
    p = _f64(points)
    ini = np.ascontiguousarray(init, dtype=np.int64)
    ins = _f64(inside)
    cap = 2 * len(p) + 8
    F = np.zeros((cap, 3), np.int64)
    N = np.zeros((cap, 3))
    n = lib.bb_quickhull(_p(p), len(p), _p(ini), _p(ins), float(eps), _p(F), _p(N), cap)
    if n < 0:
        return None
    return F[:n], N[:n]


def box_dirs(hv, ev, ef, nrm, area, dirs, tol):
    """minbox._box_dirs: (frames (n, 3, 3), volumes (n,), how many were measured), or None without
    a library that has it."""
    if lib is None or not getattr(lib, 'has_box', False):
        return None
    hv, nrm, area, dirs = _f64(hv), _f64(nrm), _f64(area), _f64(dirs)
    ev = np.ascontiguousarray(ev, dtype=np.int64)
    ef = np.ascontiguousarray(ef, dtype=np.int64)
    F = np.zeros((len(dirs), 3, 3))
    v = np.full(len(dirs), np.inf)
    n = lib.bb_box_dirs(_p(hv), len(hv), _p(ev), _p(ef), len(ev), _p(nrm), _p(area), len(nrm), _p(dirs),
                        len(dirs), float(tol), _p(F), _p(v))
    if n < 0:
        return None
    return F, v, n


def box_extents(points, frames):
    """The points' extents in each frame (at most 16): (n, 3), or None without a library that has it."""
    if lib is None or not getattr(lib, 'has_box', False) or len(frames) > 16:
        return None
    p, F = _f64(points), _f64(frames)
    out = np.zeros((len(F), 3))
    lib.bb_box_extents(_p(p), len(p), _p(F), len(F), _p(out))
    return out
