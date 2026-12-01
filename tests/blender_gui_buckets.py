# SPDX-License-Identifier: GPL-3.0-or-later
"""Several buckets in a real window: the list, the outlines and names, switching by a part.

    tests/gui_on_xvfb.sh <gui blender> <out dir> blender_gui_buckets.py

Screenshots go to the output directory (gui_buckets_*.png).
"""

import importlib
import math
import os
import sys
import time
import traceback

import bpy

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gui_common  # noqa: E402

PKG = next(m for m in bpy.context.preferences.addons.keys() if m.endswith("bucket_builder"))
bc = importlib.import_module(PKG)
OUT = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else '/tmp'
T0 = time.perf_counter()


def log(*a):
    print(f'[{time.perf_counter() - T0:6.2f}s] ' + ' '.join(str(x) for x in a), flush=True)


def win():
    return bpy.context.window_manager.windows[0]


def area():
    return next(a for a in win().screen.areas if a.type == 'VIEW_3D')


def shot(name):
    gui_common.screenshot(win(), os.path.join(OUT, name + '.png'))
    log('screenshot', name)


def scene():
    return win().scene


def add(kind, loc, coll, **kw):
    getattr(bpy.ops.mesh, 'primitive_%s_add' % kind)(location=loc, **kw)
    o = bpy.context.active_object
    for c in o.users_collection:
        c.objects.unlink(o)
    coll.objects.link(o)
    return o


def step_setup():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    st = scene().bucket_builder
    st.monitor_volume = True
    st.detect_collisions = True
    st.check_mesh = False
    root = scene().collection
    for i, loc in enumerate([(60, 60, 30), (150, 60, 30), (240, 70, 40), (80, 170, 25), (200, 180, 30)]):
        kind = ('uv_sphere', 'cube', 'cylinder', 'torus', 'monkey')[i]
        kw = {'cube': {'size': 50}, 'uv_sphere': {'radius': 28}, 'cylinder': {'radius': 25, 'depth': 80},
              'torus': {'major_radius': 30, 'minor_radius': 10}, 'monkey': {'size': 60}}[kind]
        add(kind, loc, root, **kw).name = 'part-%03d' % (i + 1)
    bpy.ops.bucketbuilder.bucket_duplicate()               # bucket 2: a copy of the first
    bpy.ops.bucketbuilder.bucket_add()                     # bucket 3: a few parts of its own
    lo, _hi = bc.buckets.box_mm(st, 2)
    coll = st.buckets[2].collection
    for i in range(6):
        o = add('cube', (lo[0] + 50 + 55 * (i % 3), lo[1] + 60 + 90 * (i // 3), 20), coll, size=40)
        o.name = 'part-1%02d' % (i + 1)
    sp = area().spaces.active
    sp.show_region_ui = True
    sp.overlay.show_floor = False
    r3 = sp.region_3d
    r3.view_location = (690, 140, 60)
    r3.view_distance = 1500
    r3.view_rotation = __import__('mathutils').Euler((math.radians(62), 0, math.radians(18))).to_quaternion()
    sp.clip_end = 100000
    for r in area().regions:
        if r.type == 'UI':
            try:
                r.active_panel_category = 'Bucket Monitor'
            except AttributeError:                 # (read-only until the region has been drawn)
                pass
    return 3.0


def step_tab():
    for r in area().regions:
        if r.type == 'UI':
            r.active_panel_category = 'Bucket Monitor'
    return 1.0


def step_shot1():
    st = scene().bucket_builder
    log('buckets:', [b.name for b in st.buckets], 'active', st.bucket_live)
    assert len(st.buckets) == 3 and st.bucket_live == 2
    shot('gui_buckets_1_third_active')
    return 0.2


def step_click():
    # what a click on a part of the first bucket does: it becomes the active object, and its bucket
    # the active bucket (through the message bus in a window)
    vl = win().view_layer
    o = bpy.data.objects['part-002']
    for x in vl.objects:
        x.select_set(False)
    o.select_set(True)
    with bpy.context.temp_override(window=win(), area=area()):
        vl.objects.active = o
    bc.buckets.follow_active(scene(), vl)
    return 3.0


def step_shot2():
    st = scene().bucket_builder
    log('after the click: active', st.bucket_live)
    assert st.bucket_live == 0
    shot('gui_buckets_2_first_active')
    return 0.2


def step_pick():
    # choosing bucket 2 in the list (as its row's click sets the index, with the sidebar as context):
    # the view frames it, the selection stays (Calvin, 2026-11-30)
    st = scene().bucket_builder
    r3 = area().spaces.active.region_3d
    STATE_PICK['before'] = (tuple(r3.view_location), sorted(o.name for o in bpy.context.view_layer.objects if o.select_get()))
    ui = next(r for r in area().regions if r.type == 'UI')
    with bpy.context.temp_override(window=win(), area=area(), region=ui):
        st.bucket_index = 1
    return 2.0


STATE_PICK = {}


def step_shot3():
    st = scene().bucket_builder
    r3 = area().spaces.active.region_3d
    loc, sel = STATE_PICK['before']
    now_sel = sorted(o.name for o in bpy.context.view_layer.objects if o.select_get())
    lo, hi = bc.buckets.box_mm(st, 1)
    log('picked bucket 2: active', st.bucket_live, 'view at', tuple(round(v) for v in r3.view_location))
    assert st.bucket_live == 1 and now_sel == sel, (st.bucket_live, now_sel, sel)
    assert abs(r3.view_location[0] - 0.5 * (lo[0] + hi[0])) < 1.0, tuple(r3.view_location)
    shot('gui_buckets_3_picked_and_framed')
    # the eyes: hide the first and third buckets
    st.buckets[0].hide = True
    st.buckets[2].hide = True
    r3.view_location = (690, 140, 60)
    r3.view_distance = 1500
    return 2.0


def step_shot4():
    st = scene().bucket_builder
    assert st.buckets[0].hide and st.buckets[2].hide and not st.buckets[1].hide
    assert not bpy.data.objects['part-001'].visible_get() and not bpy.data.objects['part-101'].visible_get()
    shot('gui_buckets_4_two_hidden')
    return 0.2


STEPS = [step_setup, step_tab, step_shot1, step_click, step_shot2, step_pick, step_shot3, step_shot4]


def runner():
    if not STEPS:
        log('GUI BUCKETS TEST OK')
        os._exit(0)
    step = STEPS.pop(0)
    try:
        return step() or 0.2
    except Exception:
        traceback.print_exc()
        print('GUI TEST FAILED', flush=True)
        try:
            shot('gui_failure')
        except Exception:
            pass
        os._exit(1)


bpy.app.timers.register(runner, first_interval=1.0)
