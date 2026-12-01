# SPDX-License-Identifier: GPL-3.0-or-later
"""The badge as the packer's status bar, in a real window (the owner, 2026-11-30): while packing it
shows a pie and the step the packer is on, and after a pack that left parts out it says how many
did not fit, until anything changes. Screenshots of each, for judging how it looks.

    tests/gui_on_xvfb.sh <blender> <out dir> blender_gui_badge.py

BB_BADGE_FIT_ONLY=1 runs only the second part (all parts fit, then Esc); BB_BADGE_DUMP=1 dumps the
Python stacks every 8 s after that Esc (how a freeze in reading the worker's stderr was found).
"""

import importlib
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
STATE = {'shots': {}, 'titles': []}


def log(*a):
    print(f'[{time.perf_counter() - T0:6.2f}s] ' + ' '.join(str(x) for x in a), flush=True)


def win():
    return bpy.context.window_manager.windows[0]


def area():
    return next(a for a in win().screen.areas if a.type == 'VIEW_3D')


def shot(name):
    gui_common.screenshot(win(), os.path.join(OUT, name + '.png'))
    log('screenshot', name)


def step_setup():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    sc = win().scene
    # nine round bars 230 mm long, 130 mm across: not all fit a 5600 (they lie in rows, each in the
    # dips of the one below)
    bpy.ops.mesh.primitive_cylinder_add(radius=65.0, depth=230, vertices=40)
    first = bpy.context.active_object
    first.rotation_euler = (0.0, 1.5708, 0.0)
    for i in range(1, 9):
        o = first.copy()
        sc.collection.objects.link(o)
        o.location = (-200 - 300 * (i // 5), 60 + 150 * (i % 5), 120)
    first.location = (-200, 60, 120)
    bpy.ops.object.select_all(action='SELECT')
    st = sc.bucket_builder
    st.detect_collisions = True
    st.monitor_volume = True
    st.pack_time = 20.0
    st.pack_max_density = 0.0      # (solid bars: any density limit would leave most out)
    sp = area().spaces.active
    sp.show_region_ui = True
    sp.overlay.show_floor = False
    r3 = sp.region_3d
    from mathutils import Euler, Vector
    r3.view_location = Vector((140, 300, 100))
    r3.view_rotation = Euler((1.15, 0, 0.75)).to_quaternion()
    r3.view_distance = 1400
    sp.clip_end = 10000
    return 3.0


def step_tab():
    for r in area().regions:
        if r.type == 'UI':
            try:
                r.active_panel_category = 'Bucket Packer'
            except AttributeError:             # (read-only in some versions: the tab stays as it is)
                pass
    return 1.0


def step_start():
    with bpy.context.temp_override(window=win(), area=area()):
        bpy.ops.ed.undo_push(message='parts made')
        r = bpy.ops.bucketbuilder.pack('INVOKE_DEFAULT', selected_only=True)
    assert r == {'RUNNING_MODAL'}, r
    STATE['t'] = time.perf_counter()
    return 0.1


def step_wait():
    st = win().scene.bucket_builder
    if bc.packing.JOB['running']:
        title, detail, frac = bc.packing.progress_view()
        key = title.split(' ')[0]
        if not STATE['titles'] or STATE['titles'][-1][0] != title:
            STATE['titles'].append((title, detail, frac, round(time.perf_counter() - STATE['t'], 1)))
        n = STATE['shots'].get(key, 0)
        if n < 1 or (key == 'Improving' and n < 2 and frac and frac > 0.5):
            STATE['shots'][key] = n + 1
            shot('badge_%d_%s' % (len(STATE['shots']) + sum(STATE['shots'].values()), key.lower()))
    if not st.pack_last:
        if time.perf_counter() - STATE['t'] > 300:
            raise AssertionError('packing did not finish')
        STEPS.insert(0, step_wait)
        return 0.15
    log('result:', st.pack_last)
    for t in STATE['titles']:
        log('  progress:', t)
    return 6.0


def step_after():
    mon = bc.monitor.get(win().scene)
    state, head, rest = bc.overlay.badge_text(bc.overlay._with_packer(mon.status()))
    log('after the pack:', state, head, rest)
    shot('badge_8_after_partial')
    assert "Didn't Fit" in head, head
    # moving a part: back to the plain wording
    o = next(o for o in win().scene.objects if o.type == 'MESH')
    o.location.x -= 400.0
    return 3.0


def step_moved():
    mon = bc.monitor.get(win().scene)
    time.sleep(0.3)
    state, head, rest = bc.overlay.badge_text(bc.overlay._with_packer(mon.status()))
    log('after moving a part:', state, head, rest)
    shot('badge_9_after_moving')
    assert "Didn't Fit" not in head, head
    return 0.2


def step_fit_setup():
    # four bars: all fit at once, and the packer goes on to make the build lower (the owner,
    # 2026-11-30: the ring turns green, and the badge says Esc now keeps a complete build)
    sc = win().scene
    bars = sorted((o for o in sc.objects if o.type == 'MESH'), key=lambda o: o.name)
    for o in bars[4:]:
        bpy.data.objects.remove(o)
    for i, o in enumerate(bars[:4]):
        o.location = (-200, 60 + 150 * i, 120)
        o.select_set(True)
    sc.bucket_builder.pack_time = 30.0
    STATE['shots'], STATE['titles'] = {}, []
    return 2.0


def step_fit_wait():
    if bc.packing.JOB['running']:
        title, detail, frac = bc.packing.progress_view()
        if not STATE['titles'] or STATE['titles'][-1][0] != title:
            STATE['titles'].append((title, detail, frac, round(time.perf_counter() - STATE['t'], 1)))
        if title == bc.packing.ALL_FIT:
            n = STATE['shots'].get('fit', 0)
            if n == 0 or (n == 1 and frac and frac > 0.4):
                STATE['shots']['fit'] = n + 1
                shot('badge_10_all_fit_%d' % (n + 1))
            if n >= 1 and frac and frac > 0.4 and not STATE.get('esc'):
                STATE['esc'] = True
                if os.environ.get('BB_BADGE_DUMP'):
                    import faulthandler
                    faulthandler.dump_traceback_later(8, repeat=True)
                assert bc.packing.all_fit()
                with bpy.context.temp_override(window=win(), area=area()):
                    bpy.ops.bucketbuilder.pack_stop()
                log('Esc pressed while all parts fit')
        if STATE.get('esc') and time.perf_counter() - STATE.get('lastlog', 0) > 2:
            STATE['lastlog'] = time.perf_counter()
            log('after Esc:', title, {k: bc.packing.JOB.get(k) for k in ('running', 'stopping', 'stop_request', 'phase')})
        if time.perf_counter() - STATE['t'] > 120:
            raise AssertionError('no All parts fit within 120 s: %r' % STATE['titles'])
        STEPS.insert(0, step_fit_wait)
        return 0.15
    for t in STATE['titles']:
        log('  progress:', t)
    assert any(t[0] == bc.packing.ALL_FIT for t in STATE['titles']), STATE['titles']
    return 4.0


def step_fit_after():
    st = win().scene.bucket_builder
    log('result after Esc:', st.pack_last)
    shot('badge_11_kept_after_esc')
    return 0.2


STEPS = ([step_setup, step_tab] if os.environ.get('BB_BADGE_FIT_ONLY') else
         [step_setup, step_tab, step_start, step_wait, step_after, step_moved]) + [
         step_fit_setup, step_start, step_fit_wait, step_fit_after]


def runner():
    if not STEPS:
        log('GUI BADGE TEST OK')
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
