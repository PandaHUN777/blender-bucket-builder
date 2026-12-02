# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare Layouts and Overflow Into New Buckets in a real window: two layouts packing side by side,
live, then Keep This Layout.

    tests/gui_on_xvfb.sh <gui blender> <out dir> blender_gui_compare.py

Synthetic parts: 40 plates (120 x 80 x 12 mm) and 8 blocks, about 6 L, which fit one 5600 bucket at
up to 20 % density (Fewest Buckets) and need two at 8 % (Print Quality First). Screenshots go to the
output directory (gui_compare_*.png): a sequence while packing, the table, and after keeping.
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
STATE = {'shots': 0, 't': 0.0}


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


def mesh(name, size):
    bpy.ops.mesh.primitive_cube_add(size=1.0)
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(scale=True)
    me = o.data
    me.name = name
    bpy.data.objects.remove(o)
    return me


def step_setup():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    st = scene().bucket_builder
    st.monitor_volume = True
    st.detect_collisions = True
    st.check_mesh = False
    st.pack_effort = 'QUICK'
    st.pack_leave_room = True
    st.compare_quality = st.compare_fewest = True
    st.compare_current = False
    plate = mesh('plate', (120.0, 80.0, 12.0))
    block = mesh('block', (60.0, 60.0, 60.0))
    n = 0
    for me, count in ((plate, 40), (block, 8)):
        for i in range(count):
            n += 1
            o = bpy.data.objects.new('part-%03d' % n, me)
            scene().collection.objects.link(o)
            o.location = (-150.0 - 130 * (i % 8), -150.0 - 100 * (i // 8), 40.0 if me is plate else 31.0)
    sp = area().spaces.active
    sp.show_region_ui = True
    sp.overlay.show_floor = False
    r3 = sp.region_3d
    r3.view_location = (440, 300, 0)
    r3.view_distance = 1900
    r3.view_rotation = __import__('mathutils').Euler((math.radians(38), 0, math.radians(8))).to_quaternion()
    sp.clip_end = 100000
    return 2.0


def step_tab():
    for r in area().regions:
        if r.type == 'UI':
            r.active_panel_category = 'Bucket Packer'
    return 1.0


def step_go():
    ui = next(r for r in area().regions if r.type == 'UI')
    with bpy.context.temp_override(window=win(), area=area(), region=ui):
        r = bpy.ops.bucketbuilder.compare_layouts('INVOKE_DEFAULT')
    log('compare:', r)
    assert r == {'RUNNING_MODAL'}
    STATE['t'] = time.perf_counter()
    return 2.0


def step_live():
    if bc.compare.running():
        if time.perf_counter() - STATE['t'] > 3.0 and STATE['shots'] < 10:
            STATE['shots'] += 1
            shot('gui_compare_live_%02d' % STATE['shots'])
            STATE['t'] = time.perf_counter()
        STEPS.insert(0, step_live)
        return 0.5
    return 2.0


def step_table():
    st = scene().bucket_builder
    rows = [(a.name, a.buckets, a.placed, round(a.height), round(100 * a.density, 1), a.walls, a.pairs)
            for a in st.alternatives]
    log('layouts:', rows)
    assert len(rows) == 2 and all(a.placed == a.total for a in st.alternatives)
    shot('gui_compare_table')
    return 0.2


def step_keep():
    ui = next(r for r in area().regions if r.type == 'UI')
    with bpy.context.temp_override(window=win(), area=area(), region=ui):
        bpy.ops.bucketbuilder.keep_layout(index=0)
    return 3.0


def step_kept():
    st = scene().bucket_builder
    meshes = [o for o in scene().objects if o.type == 'MESH']
    log('kept: buckets', len(st.buckets), 'parts', len(meshes))
    assert len(meshes) == 48 and len(st.alternatives) == 0
    shot('gui_compare_kept')
    return 0.2


STEPS = [step_setup, step_tab, step_go, step_live, step_table, step_keep, step_kept]


def runner():
    if not STEPS:
        log('GUI COMPARE TEST OK')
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
