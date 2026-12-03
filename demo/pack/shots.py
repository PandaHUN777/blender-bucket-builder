# SPDX-License-Identifier: GPL-3.0-or-later
"""Bucket Builder reel 2: the packer, played live in Blender, then chips and wedges in the same scene.

    demo/pack/make.sh pack        # the layouts the reel shows beside the live pack (CLI, ~2 min)
    demo/pack/make.sh capture [segment ...]
"""
import importlib
import json
import math
import os
import re
import sys
import time

import bpy
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(ROOT, "lib"), os.path.join(ROOT, "chips")]
import capture as C  # noqa: E402
from capture import frames, smoother, orbit  # noqa: E402
import parts as P  # noqa: E402

CACHE = os.path.join(ROOT, "cache", "pack")
CHIPS = os.path.join(CACHE, "chips")
OUT = os.path.join(CACHE, "frames")
BB = "bl_ext.user_default.bucket_builder"
SCALE = 0.6                          # of parts.MIX: 147 parts (as cache/pack/unpacked.3mf)
VOL = (380.0, 284.0, 380.0)
BOX = Vector((-VOL[0] / 2, -VOL[1] / 2, 0))
GAP, WALL, LIMIT = 3.0, 5.0, 10.0    # the hard limits shown: clearance, wall gap, density (%)
HOME = Vector((-430.0, -40.0, 0.0))  # where the stack of chips stands
SIDE = Vector((560.0, 260.0, 0.0))   # empty floor behind and right of the volume, for close-ups
S = {}


def st():
    return bpy.context.scene.bucket_builder


def mon():
    return importlib.import_module(BB + ".monitor").get(bpy.context.scene)


def hold(n):
    for _ in range(n):
        yield


def camera(pose, n):
    p0 = C.Pose.current()
    for i in range(n):
        p0.lerp(pose, smoother((i + 1) / n)).apply()
        yield


def drift(pose, n):
    """From where the view is to `pose`, linearly (a slow move while a caption is read)."""
    p0 = C.Pose.current()
    for i in range(n):
        p0.lerp(pose, (i + 1) / n).apply()
        yield


def read_layout(path):
    """{kind: [4x4 world matrices]} of a packed 3MF from the CLI (volume corner at 0)."""
    from pack import meshio
    kinds = [k for k, _mk, _n, _c in P.MIX]
    shift = Matrix.Translation(BOX)
    out = {}
    for it in meshio.read(path).items:
        kind = kinds[int(it.name.split("#")[0].split("-")[1]) - 1]
        out.setdefault(kind, []).append(shift @ Matrix(np.asarray(it.matrix).tolist()))
    return out


def sidebar(keep):
    ui = importlib.import_module(BB + ".ui")
    for name in keep:
        getattr(ui, name).bl_category = "Bucket Monitor"      # (all in one tab, so it is the one shown)
    C.only_panels(ui, keep, "BUCKETBUILDER_PT")


def settled(limit=90.0, report=False):
    """Wait, without capturing, until the monitor has read everything and has no work left that could
    change the verdict (and, with `report`, until the Build Report is up to date)."""
    t0 = time.perf_counter()
    yield 0.6
    while time.perf_counter() - t0 < limit:
        m = mon()
        if m is not None and not m.status().get("busy") and not m.status().get("refining"):
            rep = m.report
            if not report or (rep.result is not None and not rep.pending and rep.result_sig == rep.guard_sig):
                yield 0.6
                return
        yield 0.25
    C.log("not settled after", limit)


def warm(seconds):
    """Keep drawing, uncaptured (lets the viewport and the overlay settle)."""
    t0 = time.perf_counter()
    while time.perf_counter() - t0 < seconds:
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)
        yield 0.1


def tween(moves, n, each=None, lift=0.0, colors=None):
    """Moves [(object, from, to)], one after another in the given order (all at once with each=None)."""
    each = each or n
    begin = {m[0]: int((n - each) * i / max(1, len(moves) - 1)) for i, m in enumerate(moves)}
    for i in range(n):
        for o, A, B in moves:
            t = smoother(min(1.0, max(0.0, (i - begin[o] + 1) / each)))
            loc = A.translation.lerp(B.translation, t)
            loc.z += lift * 4 * t * (1 - t)
            o.matrix_world = Matrix.Translation(loc) @ A.to_quaternion().slerp(B.to_quaternion(), t).to_matrix().to_4x4()
        yield
    for o, _A, B in moves:
        o.matrix_world = B


# ------------------------------------------------------------------ setup

def setup():
    bpy.ops.preferences.addon_enable(module=BB)
    try:
        bpy.ops.preferences.addon_enable(module="bl_ext.user_default.crosscut")
    except Exception as e:                       # noqa: BLE001
        C.log("no Crosscut:", e)
    C.single_viewport(ui_scale=1.1)
    return 0.5


def mesh_object(name, V, F, color, smooth=False):
    me = bpy.data.meshes.get(name) or bpy.data.meshes.new(name)
    if not me.vertices:
        me.from_pydata(np.asarray(V).tolist(), [], [list(map(int, f)) for f in F])
        me.update()
        if smooth:
            for p in me.polygons:
                p.use_smooth = True
    o = bpy.data.objects.new(name, me)
    o.color = (*color[:3], 1.0)
    bpy.context.scene.collection.objects.link(o)
    return o


def setup_scene():
    C.configure_viewport()
    sidebar(["BUCKETBUILDER_PT_main", "BUCKETBUILDER_PT_pack"])
    C.sidebar_first("Bucket Monitor")
    sc = bpy.context.scene
    C.set_units_mm(sc)
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob)
    sp = C.space()
    sp.shading.color_type = 'OBJECT'
    sp.overlay.grid_scale = 10.0
    # every part, in rows in front of the volume (the -Y side), not packed
    S["kind"], S["mesh"] = {}, {}
    x, y, row = -420.0, -175.0, 0.0
    for kind, make, n, col in P.MIX:
        V, F = make()
        S["mesh"][kind] = (V, F)
        me = bpy.data.meshes.new(kind)
        me.from_pydata(V.tolist(), [], F.tolist())
        me.update()
        lo, hi = V.min(0), V.max(0)
        for c in range(int(round(n * SCALE))):
            if x + hi[0] - lo[0] > 420.0:
                x, y, row = -420.0, y - row - 12.0, 0.0
            o = bpy.data.objects.new(f"{kind}-{c + 1:02d}", me)
            o.location = (x - lo[0], y - hi[1], -lo[2])
            j = (hash(o.name) % 1000) / 1000.0 - 0.5
            o.color = (*[min(1.0, v * (1 + 0.16 * j)) for v in col], 1.0)
            sc.collection.objects.link(o)
            S["kind"].setdefault(kind, []).append(o)
            x += hi[0] - lo[0] + 12.0
            row = max(row, hi[1] - lo[1])
    s = st()
    s.volume_align = 'CENTER_XY'
    s.monitor_volume = True
    s.detect_collisions = False
    s.report_density = False
    s.pack_mode = 'FREE'
    # The packer packs to a hair over the limits (its own values while the checker's are off), since the
    # live check warns about a pair at exactly the clearance (the CLI layouts get the same: make.sh pack).
    s.use_clearance, s.clearance_mm = False, GAP
    s.use_wall_clearance, s.wall_clearance_mm = False, WALL
    s.pack_gap, s.pack_wall_gap = GAP + 0.01, WALL + 0.01
    s.show_pq = False
    s.pack_max_density = LIMIT
    s.pack_quality = 50
    s.pack_effort = 'QUICK'
    s.pack_preset = 'OVERNIGHT'
    s.pack_overflow = False
    sp.show_region_ui = True
    POSE_PILE.apply()
    bpy.context.view_layer.update()
    for objs in S["kind"].values():
        for o in objs:
            START[o] = o.matrix_world.copy()
    return 1.5


POSE_PILE = orbit((40, -180, 40), 1150, 58, 12)
POSE_SET = orbit((40, -150, 50), 1080, 60, 16)
POSE_PACK = orbit((40, -90, 60), 1000, 60, 18)
POSE_DONE = orbit((20, 0, 40), 720, 58, 28)
START = {}


# ------------------------------------------------------------------ the live pack

def seg_pile():
    POSE_PILE.apply()
    yield


def seg_settings():
    """Held while the captions say what is a limit and what is a goal."""
    yield from drift(POSE_SET, frames(4.6))
    yield from camera(POSE_PACK, frames(2.2))


def seg_packing():
    """The real packer runs, filmed throughout for its progress badge (the edit plays it sped up). The
    parts are held in the staging area on film while it works (seg_fill then shows the result arriving):
    each layout the add-on applies is kept, and the last one is the result."""
    with C.override():
        r = bpy.ops.bucketbuilder.pack('INVOKE_DEFAULT', selected_only=False)
    C.log("pack", r)
    job = importlib.import_module(BB + ".packing").JOB
    t0 = time.perf_counter()
    yield 0.3
    objs = list(START)
    last = {}

    def keep():                                     # (per part: the add-on may move only what changed)
        for o in objs:
            if (o.matrix_world.translation - START[o].translation).length > 1e-4 or \
                    o.matrix_world.to_quaternion().rotation_difference(START[o].to_quaternion()).angle > 1e-4:
                last[o] = o.matrix_world.copy()
                o.matrix_world = START[o]
    while job['running'] and time.perf_counter() - t0 < 600:
        keep()
        yield
        yield 0.1
    yield 1.0
    keep()
    C.log("parts with no place:", sum(1 for o in objs if o not in last))
    S["final"] = {o: last.get(o, START[o]) for o in objs}
    S["pack_msg"] = st().pack_last
    for o in objs:
        o.matrix_world = S["final"][o]
    _write_live()
    for o in objs:
        o.matrix_world = START[o]
    yield from hold(frames(0.8))
    C.log("packed:", S["pack_msg"])


def _write_live():
    """The live layout as a 3MF (for the layer profile in the edit) and its numbers in facts.json."""
    from pack import meshio
    kinds = [k for k, _mk, _n, _c in P.MIX]
    items = []
    for ki, kind in enumerate(kinds):
        V, F = S["mesh"][kind]
        m = meshio.Mesh(np.asarray(V, float), np.asarray(F, np.int32), kind)
        for j, o in enumerate(S["kind"].get(kind, [])):
            M = Matrix.Translation(-BOX) @ o.matrix_world
            items.append((m, np.array(M), "part-%03d#%d" % (ki + 1, j + 1)))
    meshio.write_3mf(os.path.join(CACHE, "live.3mf"), items)
    m = re.search(r"Packed (\d+) of (\d+) parts in ([\d.]+) s: height ([\d.]+) mm, density ([\d.]+)", S.get("pack_msg", ""))
    facts = dict(zip(("placed", "total", "seconds", "height", "density"), m.groups())) if m else {}
    facts.update(gap=GAP, wall=WALL, limit=LIMIT, msg=S.get("pack_msg", ""))
    S["facts"] = facts
    _save_facts()


def _save_facts():
    with open(os.path.join(CACHE, "facts.json"), "w") as f:
        json.dump(S["facts"], f, indent=1, default=str)


def seg_fill():
    """The packer's result arriving from the staging area, bottom layer first."""
    objs = list(START)
    final = S["final"]
    order = sorted(objs, key=lambda o: final[o].translation.z)
    n, each = frames(6.0), frames(1.0)
    begin = {o: int((n - each) * k / len(order)) for k, o in enumerate(order)}
    p0 = C.Pose.current()
    for i in range(n):
        p0.lerp(POSE_DONE, smoother((i + 1) / n)).apply()
        for o in objs:
            t = smoother(min(1.0, max(0.0, (i - begin[o]) / each)))
            A, B = START[o], final[o]
            loc = A.translation.lerp(B.translation, t)
            loc.z += 140.0 * 4 * t * (1 - t)
            o.matrix_world = Matrix.Translation(loc) @ A.to_quaternion().slerp(B.to_quaternion(), t).to_matrix().to_4x4()
        yield
    for o in objs:
        o.matrix_world = final[o]
    yield


def seg_result():
    """Every check on; once the monitor has settled, what it found goes in facts.json for the checklist."""
    s = st()
    s.use_clearance = s.use_wall_clearance = True
    s.detect_collisions = True
    s.check_mesh = True
    s.report_density = True
    yield from settled(120.0, report=True)
    m = mon()
    stt = m.status()
    C.log("problems:", [(p.get('kind'), p.get('dist_mm')) for p in m.problems()][:20])
    ops = importlib.import_module(BB + ".ops")
    bands = ops.dense_bands(bpy.context.scene)
    S["facts"].update(status={k: stt.get(k) for k in ("collisions", "clearance", "outside", "partly_out", "touching",
                                                      "near_wall", "staged", "skipped", "objects")},
                      problems=len(m.problems()), mesh_issues=len(getattr(m, "mesh_issues", lambda: [])() or []),
                      dense_bands_live=len(bands))
    _save_facts()
    C.log("checks:", S["facts"])
    p0 = C.Pose.current()
    n = frames(8.5)
    for i in range(n):
        t = (i + 1) / n
        orbit(p0.target, p0.dist, 58, 28 + 40 * smoother(t)).apply()
        yield


# ------------------------------------------------------------------ how it searches

def _everything(hide):
    for o in START:
        o.hide_set(hide)


def _cells_mesh(name, grid, h, origin, color):
    """A voxel grid as a mesh: only the faces between a full cell and an empty one."""
    g = np.pad(grid.astype(bool), 1)
    V, F, index = [], [], {}

    def v(p):
        return index.setdefault(p, (V.append(p), len(V) - 1)[1])

    dirs = [((1, 0, 0), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))),
            ((-1, 0, 0), ((0, 0, 0), (0, 0, 1), (0, 1, 1), (0, 1, 0))),
            ((0, 1, 0), ((0, 1, 0), (0, 1, 1), (1, 1, 1), (1, 1, 0))),
            ((0, -1, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))),
            ((0, 0, 1), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))),
            ((0, 0, -1), ((0, 0, 0), (0, 1, 0), (1, 1, 0), (1, 0, 0)))]
    for i, j, k in np.argwhere(g):
        for d, q in dirs:
            if not g[i + d[0], j + d[1], k + d[2]]:
                F.append([v((i + a, j + b, k + c)) for a, b, c in q])
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple((np.array(p) - 1) * h + np.array(origin)) for p in V], [], F)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.color = (*color, 1.0)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def seg_voxels():
    """A part as voxels, with its bore left empty, then grown by the gap."""
    from pack import voxel
    st().show_dense = False
    sidebar(["BUCKETBUILDER_PT_main"])
    st().monitor_volume = False
    st().detect_collisions = False
    st().report_density = False
    sp = C.space()
    sp.show_region_ui = False
    _everything(True)
    V, F = P.bearing_housing()
    V = V - 0.5 * (V.min(0) + V.max(0))
    h = 2.0
    pg = voxel.voxelize(V, F.astype(np.int32), np.eye(3), h, GAP)
    solid_mesh = mesh_object("demo-housing", V, F, (0.88, 0.50, 0.30))
    org = np.asarray(pg.origin, float)
    solid = _cells_mesh("demo-solid", pg.solid, h, org, (0.88, 0.50, 0.30))
    halo = _cells_mesh("demo-halo", pg.kernel, h, org, (0.95, 0.72, 0.25))
    solid.hide_set(True)
    halo.hide_set(True)
    for o in (solid, halo):
        o.scale = (1.004,) * 3                     # (a hair larger: no z-fighting where faces meet the mesh)
    orbit((0, 0, 0), 210, 58, 28).apply()
    S["demo"] = (solid_mesh, solid, halo)
    yield from drift(orbit((0, 0, 0), 200, 56, 40), frames(2.4))
    nz = pg.solid.shape[2]
    layers = []
    for k in range(nz):
        g = pg.solid.copy()
        g[:, :, k + 1:] = False
        if not g[:, :, k].any():
            continue
        o = _cells_mesh("demo-layer-%03d" % k, g, h, org, (0.88, 0.50, 0.30))
        o.scale = (1.004,) * 3
        o.hide_set(True)
        layers.append(o)
    n = frames(4.2)
    p = C.Pose.current()
    q = orbit((0, 0, 0), 180, 50, 56)
    shown = None
    for i in range(n):
        u = (i + 1) / n
        p.lerp(q, smoother(u)).apply()
        o = layers[min(len(layers) - 1, int(u * len(layers)))]
        if o is not shown:
            o.hide_set(False)
            if shown is not None:
                shown.hide_set(True)
            shown = o
        yield
    shown.hide_set(True)
    solid.hide_set(False)
    solid_mesh.hide_set(True)
    for o in layers:
        me_ = o.data
        bpy.data.objects.remove(o)
        bpy.data.meshes.remove(me_)
    yield from camera(orbit((0, 0, 0), 165, 44, 74), frames(2.8))
    halo.hide_set(False)
    halo.display_type = 'WIRE'
    yield from camera(orbit((0, 0, 0), 180, 50, 76), frames(3.0))
    yield from hold(frames(0.6))


def seg_exact():
    """Back on the real meshes."""
    for o in S.pop("demo"):
        bpy.data.objects.remove(o)
    _everything(False)
    st().monitor_volume = True
    st().detect_collisions = True
    C.space().show_region_ui = True
    orbit((20, 0, 40), 720, 58, 28).apply()
    yield from settled(60.0)
    p0 = C.Pose.current()
    n = frames(4.0)
    for i in range(n):
        t = smoother((i + 1) / n)
        orbit(p0.target, p0.dist + (620 - p0.dist) * t, 58, 28 + 25 * t).apply()
        yield


# ------------------------------------------------------------------ density

def _tween_to(layout, n, lift=60.0):
    moves = []
    for kind, objs in S["kind"].items():
        for o, M in zip(objs, layout.get(kind, [])):
            moves.append((o, o.matrix_world.copy(), M))
    yield from tween(moves, n, lift=lift)


def seg_dense():
    """No limit: the same parts packed as tight as they go, then its dense layers marked and cut."""
    sidebar(["BUCKETBUILDER_PT_main", "BUCKETBUILDER_PT_report"])
    s = st()
    s.detect_collisions = False                     # (off while everything flies)
    s.pack_last = ""                                # (the live pack's numbers are not this layout's)
    yield from _tween_to(read_layout(os.path.join(CACHE, "d0.3mf")), frames(1.6))
    s.detect_collisions = True
    yield from settled(60.0, report=True)
    yield from drift(orbit((20, 0, 40), 700, 66, 32), frames(7.0))
    s.show_dense = True                             # the dense bands, and Crosscut's section through the densest
    ops = importlib.import_module(BB + ".ops")
    S["facts"]["dense_bands_d0"] = len(ops.dense_bands(bpy.context.scene))
    S["facts"]["crosscut"] = ops.crosscut() is not None
    _save_facts()
    C.log("dense bands", S["facts"]["dense_bands_d0"], "crosscut", S["facts"]["crosscut"])
    yield from warm(1.5)
    yield from camera(orbit((20, 0, 30), 560, 62, 30), frames(2.0))
    yield from drift(orbit((20, 0, 30), 520, 58, 44), frames(6.0))


def seg_clear():
    """The parts go, top layer first, leaving the empty volume."""
    s = st()
    s.show_dense = False
    s.report_density = False
    s.detect_collisions = False
    s.show_hud = False
    s.monitor_volume = False                        # (no warnings while chips fly about: a plain box instead)
    frame_box()
    sidebar(["BUCKETBUILDER_PT_main"])
    C.space().show_region_ui = False
    parts = sorted(START, key=lambda o: -o.matrix_world.translation.z)
    M0 = {o: o.matrix_world.copy() for o in parts}
    n, each = frames(1.6), frames(0.5)
    begin = {o: int((n - each) * i / len(parts)) for i, o in enumerate(parts)}
    p0 = C.Pose.current()
    for i in range(n):
        p0.lerp(POSE_CHIPS, smoother((i + 1) / n)).apply()
        for o in parts:
            t = smoother(min(1.0, max(0.0, (i - begin[o]) / each)))
            if t >= 1.0:
                o.hide_viewport = True
            else:
                o.matrix_world = M0[o] @ Matrix.Scale(max(1 - t, 0.001), 4)
        yield
    for o in parts:
        me = o.data
        bpy.data.objects.remove(o)
        if not me.users:
            bpy.data.meshes.remove(me)
    START.clear()
    S["kind"] = {}
    _make_chips()
    yield from hold(frames(0.3))


# ------------------------------------------------------------------ chips

POSE_CHIPS = orbit((-150, -40, 120), 1150, 66, 10)
POSE_HAND = orbit((-60, -20, 90), 880, 60, 18)
POSE_STAGE = orbit((-60, -560, 40), 2050, 52, 4)
POSE_BAD = orbit((-40, -300, 140), 1350, 62, 6)
POSE_GOOD = orbit((-20, -320, 60), 1500, 56, 8)
POSE_END = orbit((0, 0, 70), 760, 56, 28)


def _make_chips():
    import colorsys
    import chips as CH
    from pack import meshio
    d = S["data"] = np.load(os.path.join(CHIPS, "data.npz"))
    ms = CH.chip_meshes()
    obs = []
    for k, m in enumerate(ms):
        o = mesh_object("chip-%03d" % (k + 1), m.verts, m.tris, colorsys.hsv_to_rgb((k * 0.61803) % 1.0, 0.62, 0.92), smooth=True)
        o.hide_viewport = True
        obs.append(o)
    S["chips"] = obs
    S["low"] = -float(min(np.asarray(m.verts)[:, 2].min() for m in ms))
    S["can_z"] = d["can_z"]

    def lay(name):
        out = {}
        for it in meshio.read(os.path.join(CHIPS, name + ".3mf")).items:
            k = int(it.name.split("#")[0].split("-")[1]) - 1
            out[k] = Matrix.Translation(BOX) @ Matrix(np.asarray(it.matrix).tolist())
        return out
    S["good"], S["bad"] = lay("good"), lay("bad")
    tumbled = lay("chips_tumbled")
    # the staging area in front of the volume, every chip turned at random
    S["stage"] = {}
    for k in range(len(obs)):
        c, r = k % 12, k // 12
        S["stage"][k] = Matrix.Translation((-715 + 130 * c, -235 - 130 * r, 70.0)) @ tumbled[k].to_3x3().to_4x4()
    for k, o in enumerate(obs):
        o.matrix_world = in_stack(k)


def in_stack(k):
    return Matrix.Translation(HOME + Vector((0, 0, S["low"] + 1.0 + float(S["can_z"][k]))))


def hand_matrix(k):
    return Matrix.Translation(BOX) @ Matrix(S["data"]["hand"][k].tolist())


def _groups():
    d = S["data"]
    order = [int(i) for i in d["order"]]
    so = d["stack_of"]
    a = [k for k in order if so[k] == so[order[0]]]
    b = [k for k in order if so[k] != so[order[0]]]
    return a, b


def _group_motion(group, t, rise=40.0):
    """Matrices of a group (bottom chip first) at t: 0 in the stack, 1 laid down by hand. Up first,
    then over into the volume, turning onto its side and opening up to the print gap as it lands."""
    from mathutils import Quaternion
    z = S["can_z"]
    f0 = group[0]
    M0, H0 = in_stack(f0), hand_matrix(f0)
    Q = H0.to_quaternion()
    up = smoother(min(1.0, t / 0.3))
    fly = smoother(max(0.0, (t - 0.3) / 0.7))
    mid = (M0.translation + Vector((0, 0, rise * up))).lerp(H0.translation, fly)
    mid.z += 90 * 4 * fly * (1 - fly)
    Rm, Qm = Quaternion().slerp(Q, fly).to_matrix(), Q.to_matrix()
    open_ = smoother(max(0.0, (t - 0.72) / 0.28))
    out = {}
    for k in group:
        wc = float(z[k] - z[f0])
        Hl = Qm.inverted() @ (hand_matrix(k).translation - H0.translation)
        off = Vector((Hl.x * open_, Hl.y * open_, wc + (Hl.z - wc) * open_))
        M = Rm.to_4x4()
        M.translation = (Rm @ off) + mid
        out[k] = M
    return out


def seg_stack():
    """100 chips in a stack inside a plain tube, which slides down and away, as out of a can."""
    obs = S["chips"]
    top = max(o.matrix_world.translation.z for o in obs) + 14.0
    tube = _tube("tube", 70.0, 74.0, top + 6.0)
    tube.matrix_world = Matrix.Translation(HOME)
    for o in obs:
        o.hide_viewport = False
    yield from hold(frames(1.0))
    n = frames(2.2)
    for i in range(n):
        u = smoother((i + 1) / n)
        tube.matrix_world = Matrix.Translation(HOME + Vector((-260 * u * u, -120 * u * u, -(top + 10) * u)))
        yield
    tube.hide_viewport = True
    yield from drift(orbit((-260, -40, 140), 1050, 68, 6), frames(1.6))


def _tube(name, r0, r1, height, segs=64):
    """A plain hollow cylinder, open at the top, its foot at the origin."""
    V, F = [], []
    for z in (0.0, height):
        for r in (r0, r1):
            V += [(r * math.cos(2 * math.pi * i / segs), r * math.sin(2 * math.pi * i / segs), z) for i in range(segs)]
    ring = lambda k, i: k * segs + i % segs          # noqa: E731 (rings: inner/outer at the foot, then at the top)
    for i in range(segs):
        F.append((ring(1, i), ring(1, i + 1), ring(3, i + 1), ring(3, i)))     # outside
        F.append((ring(0, i + 1), ring(0, i), ring(2, i), ring(2, i + 1)))     # inside
        F.append((ring(2, i), ring(3, i), ring(3, i + 1), ring(2, i + 1)))     # rim
        F.append((ring(0, i), ring(0, i + 1), ring(1, i + 1), ring(1, i)))     # foot ring
    F.append(tuple(ring(1, i) for i in range(segs - 1, -1, -1)))               # the bottom
    o = mesh_object(name, V, F, (0.72, 0.73, 0.75))
    o.bucket_builder_ignore = True
    return o


def seg_hand():
    low, high = _groups()
    for group, secs in ((high, 3.0), (low, 3.4)):
        n = frames(secs)
        p0, p1 = C.Pose.current(), POSE_HAND
        for i in range(n):
            if group is low:
                p0.lerp(p1, smoother((i + 1) / n)).apply()
            for k, M in _group_motion(group, (i + 1) / n).items():
                S["chips"][k].matrix_world = M
            yield
        yield from hold(frames(0.2))
    yield from drift(orbit((-40, -20, 90), 840, 58, 26), frames(2.4))


def seg_scatter():
    """Back out to the staging area, every chip turned any which way."""
    obs = S["chips"]
    S["hand"] = {k: o.matrix_world.copy() for k, o in enumerate(obs)}
    moves = [(obs[k], S["hand"][k], S["stage"][k]) for k in range(len(obs))]
    p0 = C.Pose.current()
    n = frames(2.6)
    for i, _ in enumerate(tween(moves, n, frames(1.2), lift=80.0)):
        p0.lerp(POSE_STAGE, smoother((i + 1) / n)).apply()
        yield
    yield from hold(frames(0.6))


def seg_bad():
    obs, bad = S["chips"], S["bad"]
    moves = sorted(((obs[k], S["stage"][k], bad[k]) for k in bad), key=lambda m: m[2].translation.z)
    p0 = C.Pose.current()
    n = frames(4.0)
    for i, _ in enumerate(tween(moves, n, frames(0.7), lift=120.0)):
        p0.lerp(POSE_BAD, smoother((i + 1) / n)).apply()
        yield
    yield from drift(orbit((-40, -470, 80), 1900, 55, 8), frames(3.6))      # (the bucket and every chip left over)


def seg_undo():
    obs = S["chips"]
    moves = [(obs[k], S["bad"][k], S["stage"][k]) for k in S["bad"]]
    p0 = C.Pose.current()
    n = frames(1.4)
    for i, _ in enumerate(tween(moves, n, lift=30.0)):
        p0.lerp(POSE_STAGE, smoother((i + 1) / n)).apply()
        yield


def _pair(G, pick_a, nearest_other):
    """(a, b, X): two neighbors of a layout and the shift that brings a to the close-up spot."""
    a = pick_a
    b = nearest_other(a)
    X = Matrix.Translation(Vector((SIDE.x, SIDE.y, 0)) + Vector((0, 0, G[a].translation.z)) - G[a].translation)
    return a, b, X


def _side_pose(axis, size, elev=72.0, k=3.4, z=None):
    """Looking across `axis` (horizontal), from the side away from the staging area (+Y)."""
    az = math.atan2(axis.y, axis.x)
    if -math.cos(az) < 0:
        az += math.pi
    return orbit(SIDE + Vector((0, 0, size * 0.5 if z is None else z)), size * k, elev, math.degrees(az))


def frame_box():
    """The build volume as thin bars in the volume's blue (while the monitor is off)."""
    x, y, z = VOL
    c = [(0, 0, 0), (x, 0, 0), (x, y, 0), (0, y, 0), (0, 0, z), (x, 0, z), (x, y, z), (0, y, z)]
    v, f = [], []
    t = 0.9
    for a, b in ((0, 1), (1, 2), (2, 3), (3, 0), (4, 5), (5, 6), (6, 7), (7, 4), (0, 4), (1, 5), (2, 6), (3, 7)):
        p, q = np.array(c[a], float), np.array(c[b], float)
        ax = int(np.argmax(np.abs(q - p)))
        d = [np.eye(3)[i] * t for i in range(3) if i != ax]
        n = len(v)
        for e in (p, q):
            for s1, s2 in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                v.append(tuple(e + s1 * d[0] + s2 * d[1]))
        for i in range(4):
            j = (i + 1) % 4
            f.append((n + i, n + j, n + 4 + j, n + 4 + i))
    o = mesh_object("volume-box", v, f, (0.30, 0.62, 1.0))
    o.location = BOX
    o.bucket_builder_ignore = True
    S["box"] = o
    return o


def _floor_shift(objs_mats, spot):
    """The translation that puts the lowest point of these (mesh, matrix) pairs on the floor at `spot`."""
    lo = min(min((M @ Vector(v.co)).z for v in o.data.vertices) for o, M in objs_mats)
    c = sum((M.translation for _o, M in objs_mats), Vector()) / len(objs_mats)
    return Matrix.Translation(Vector((spot.x - c.x, spot.y - c.y, -lo)))


def seg_pair():
    """Two chips up close: different meshes, and how one nests on the other."""
    obs, G = S["chips"], S["good"]
    cen = sum((G[k].translation for k in G), Vector()) / len(G)
    a0 = min(G, key=lambda k: (G[k].translation - cen).length)
    a, b, X = _pair(G, a0, lambda a: min((k for k in G if k != a), key=lambda k: (G[k].translation - G[a].translation).length))
    axis = (G[b].translation - G[a].translation).normalized()
    A_t, B_t = X @ G[a], X @ G[b]
    B_off = Matrix.Translation(B_t.translation + axis * 130.0 + Vector((0, 0, 20))) @ S["stage"][b].to_3x3().to_4x4()
    S["pair"] = (a, b)
    pose = _side_pose(Vector((axis.x, axis.y, 0)).normalized() if abs(axis.z) < 0.9 else Vector((1, 0, 0)), 130.0, 50.0, 2.6,
                      z=A_t.translation.z)
    pose.target = (A_t.translation + B_t.translation) * 0.5
    p0 = C.Pose.current()
    moves = [(obs[a], obs[a].matrix_world.copy(), A_t), (obs[b], obs[b].matrix_world.copy(), B_off)]
    n = frames(2.2)
    for i, _ in enumerate(tween(moves, n, lift=120.0)):
        p0.lerp(pose, smoother((i + 1) / n)).apply()
        yield
    yield from hold(frames(1.4))
    yield from tween([(obs[b], B_off, B_t)], frames(1.8))
    yield from drift(C.Pose(pose.target, pose.dist * 0.9, pose.quat), frames(2.4))


def seg_good():
    obs, G = S["chips"], S["good"]
    M = np.array([np.array(G[k].translation) for k in range(len(obs))])
    ax = int(np.argmax(np.ptp(M, axis=0)))
    other = [i for i in (0, 1) if i != ax][0]
    side = M[:, other] > np.median(M[:, other])
    keys = sorted(G, key=lambda k: (bool(side[k]), M[k, ax]))
    moves = [(obs[k], obs[k].matrix_world.copy(), G[k]) for k in keys]
    p0 = C.Pose.current()
    n = frames(5.5)
    for i, _ in enumerate(tween(moves, n, frames(0.6), lift=150.0)):
        p0.lerp(POSE_GOOD, smoother((i + 1) / n)).apply()
        yield
    s = st()
    S["box"].hide_viewport = True
    s.use_clearance = s.use_wall_clearance = True
    s.monitor_volume = True
    s.detect_collisions = True
    s.show_hud = True
    yield from settled(60.0)
    yield from camera(POSE_END, frames(1.8))
    yield from hold(frames(2.6))


def seg_hero():
    """A still for the title card: not in the timeline."""
    s = st()
    s.show_hud = False
    back = C.Pose.current()
    orbit(Vector((-70, -60, 62)), 330, 72, 40).apply()
    yield from warm(2.0)
    yield
    back.apply()
    s.show_hud = True
    yield from warm(1.0)


# ------------------------------------------------------------------ wedges

def seg_wedge_pair():
    """The chips go; two wedges, the same way up, then one turned over to nest against the other."""
    from pack import meshio
    s = st()
    s.show_hud = False
    s.detect_collisions = False
    s.monitor_volume = False
    S["box"].hide_viewport = False
    obs = S["chips"]
    items = meshio.read(os.path.join(CACHE, "wedges.3mf")).items
    m = items[0].mesh
    palette = [(0.92, 0.55, 0.16), (0.20, 0.58, 0.86)]
    keys, W, wd = {}, [], []
    for k, it in enumerate(items):
        B = Matrix.Translation(BOX) @ Matrix(np.asarray(it.matrix).tolist())
        key = tuple(int(round(v)) for row in B.to_3x3() for v in row)
        c = keys.setdefault(key, len(keys)) % 2
        o = mesh_object("wedge-%03d" % (k + 1), m.verts, m.tris, palette[c])
        o.hide_viewport = True
        W.append(B)
        wd.append((o, c))
    S["wedges"], S["W"] = wd, W
    size = float(np.max(np.ptp(np.asarray(m.verts), axis=0)))
    mid = Vector(np.asarray(m.verts, float).mean(0).tolist())
    P_ = [B @ mid for B in W]
    cen = sum(P_, Vector()) / len(P_)
    a = min(range(len(W)), key=lambda k: (P_[k] - cen).length + 1e3 * wd[k][1])
    b = min((k for k in range(len(W)) if wd[k][1] != wd[a][1]), key=lambda k: (P_[k] - P_[a]).length)
    X = _floor_shift([(wd[a][0], W[a]), (wd[b][0], W[b])], SIDE)
    A_t, B_t = X @ W[a], X @ W[b]
    d = (B_t @ mid) - (A_t @ mid)
    d.z = 0
    d = d.normalized() if d.length > 1e-6 else Vector((1, 0, 0))
    B_same = Matrix.Translation(A_t.translation + d * size * 1.3) @ A_t.to_3x3().to_4x4()
    S["wpair"] = (a, b)
    (oa, _), (ob, _) = wd[a], wd[b]
    oa.matrix_world, ob.matrix_world = A_t, B_same
    ob.color = (*palette[wd[b][1]], 1.0)
    # the chips lift away while the view goes to the two wedges
    A_ch = {k: o.matrix_world.copy() for k, o in enumerate(obs)}
    p0 = C.Pose.current()
    pose = _side_pose(d, size, 66.0, 4.0, z=size * 0.4)
    pose.target = ((A_t @ mid) + (B_t @ mid)) * 0.5
    n = frames(2.2)
    for i in range(n):
        u = smoother((i + 1) / n)
        p0.lerp(pose, u).apply()
        for k, o in enumerate(obs):
            o.matrix_world = Matrix.Translation(A_ch[k].translation + Vector((0, 600, 1400)) * u) @ A_ch[k].to_3x3().to_4x4()
        if i == n // 2:
            oa.hide_viewport = ob.hide_viewport = False
        yield
    for o in obs:
        o.hide_viewport = True
    yield from hold(frames(1.2))
    # turned over (180 degrees), lifted while it turns, then slid in against the first
    up = Matrix.Translation(B_same.translation + Vector((0, 0, size * 0.9)))
    Mid = up @ B_t.to_3x3().to_4x4()
    n = frames(1.8)
    for i, _ in enumerate(tween([(ob, B_same, Mid)], n)):
        yield
    yield from tween([(ob, Mid, B_t)], frames(1.4))
    yield from drift(C.Pose(pose.target, pose.dist * 0.92, pose.quat), frames(2.2))


def seg_wedge_fill():
    wd, W = S["wedges"], S["W"]
    a, b = S["wpair"]
    moves = []
    for k, (o, _c) in enumerate(wd):
        if k in (a, b):
            A = o.matrix_world.copy()
        else:
            A = Matrix.Translation((-760 + 80 * (k % 20), 500 + 80 * (k // 20), 1500.0))
            o.matrix_world = A
        moves.append((o, A, W[k]))
    moves.sort(key=lambda mv: mv[2].translation.z)
    n, each = frames(4.6), frames(0.9)
    begin = {mv[0]: int((n - each) * j / len(moves)) for j, mv in enumerate(moves)}
    p0 = C.Pose.current()
    p1 = orbit((0, 0, 110), 860, 64, 28)
    for i in range(n):
        p0.lerp(p1, smoother((i + 1) / n)).apply()
        for o, A, B in moves:
            if i >= begin[o]:
                o.hide_viewport = False
            t = smoother(min(1.0, max(0.0, (i - begin[o]) / each)))
            o.matrix_world = Matrix.Translation(A.translation.lerp(B.translation, t)) @ A.to_quaternion().slerp(B.to_quaternion(), t).to_matrix().to_4x4()
        yield
    for o, _A, B in moves:
        o.hide_viewport = False
        o.matrix_world = B
    s = st()
    S["box"].hide_viewport = True
    s.monitor_volume = True
    s.detect_collisions = True
    s.show_hud = True
    yield from settled(60.0)
    p0 = C.Pose.current()
    yield from camera(orbit(p0.target, p0.dist * 0.85, 70, 58), frames(2.8))
    yield from hold(frames(0.6))


SEGMENTS = [
    ("a_pile", seg_pile),
    ("b_settings", seg_settings),
    ("c_packing", seg_packing),
    ("c2_fill", seg_fill),
    ("d_result", seg_result),
    ("f2_dense", seg_dense),
    ("d2_voxels", seg_voxels),
    ("d3_exact", seg_exact),
    ("g_clear", seg_clear),
    ("k_stack", seg_stack),
    ("k_hand", seg_hand),
    ("k_scatter", seg_scatter),
    ("k_bad", seg_bad),
    ("k_undo", seg_undo),
    ("k_pair", seg_pair),
    ("k_good", seg_good),
    ("z_hero", seg_hero),
    ("w_pair", seg_wedge_pair),
    ("w_fill", seg_wedge_fill),
]

if __name__ == "__main__":
    sys.path.insert(0, os.path.join(ROOT, "..", "bucket_builder"))
    C.Reel(OUT, SEGMENTS, setup=[setup, setup_scene]).start(set(C.args()) or None)
