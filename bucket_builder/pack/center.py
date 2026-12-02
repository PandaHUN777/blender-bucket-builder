# SPDX-License-Identifier: GPL-3.0-or-later
"""Centering a packed layout in X and Y (#60; the owner, 2026-12-01: a sparse build is centered in
the bucket rather than shoved against the walls or into a corner).

The packer fills from the lowest corner, so a build that doesn't cover the floor ends up in one
corner. `shift` gives the X / Y move that leaves the same free room on both sides of each axis; the
whole layout moves together, so the gaps between parts, the heights and the arrangement stay as they
are, and the room to the walls only grows on the side that had less. Measured on the parts' hull
points, exactly. NumPy only.
"""

import numpy as np

from . import minbox


def _points(mesh):
    """The points that bound a mesh under any linear map: its convex hull's vertices (cached by
    minbox), or the vertices themselves if the hull can't be made."""
    V = np.asarray(mesh.verts, float)
    if len(V) > 64:
        try:
            H = minbox.hull(V)[0]
            if H is not None and len(H) >= 4:
                return np.asarray(H, float)
        except Exception:               # noqa: BLE001  (flat or degenerate: all the vertices)
            pass
    return V


def footprint(items):
    """(lo, hi) in X and Y of [(mesh, 4 x 4)], or None for no items."""
    lo = np.full(2, np.inf)
    hi = np.full(2, -np.inf)
    pts = {}
    for mesh, M in items:
        P = pts.get(id(mesh))
        if P is None:
            P = pts[id(mesh)] = _points(mesh)
        M = np.asarray(M, float)
        W = P @ M[:2, :3].T + M[:2, 3]
        lo = np.minimum(lo, W.min(axis=0))
        hi = np.maximum(hi, W.max(axis=0))
    if not np.all(np.isfinite(lo)):
        return None
    return lo, hi


def shift(items, vlo, vhi, min_move=0.01):
    """The (dx, dy) in mm that centers the layout [(mesh, 4 x 4)] between the walls of the volume
    (vlo, vhi), or (0, 0) when it is centered already or wider than the volume on an axis."""
    fp = footprint(items)
    if fp is None:
        return np.zeros(2)
    lo, hi = fp
    vlo = np.asarray(vlo, float)[:2]
    vhi = np.asarray(vhi, float)[:2]
    left, right = lo - vlo, vhi - hi
    d = np.where((left >= 0) & (right >= 0), 0.5 * (right - left), 0.0)
    d[np.abs(d) < min_move] = 0.0
    return d


def centered(items, vlo, vhi):
    """The matrices of [(mesh, 4 x 4)] moved by `shift` (copies), and the move."""
    d = shift(items, vlo, vhi)
    out = []
    for _mesh, M in items:
        M = np.array(M, float)
        M[0, 3] += d[0]
        M[1, 3] += d[1]
        out.append(M)
    return out, d
