# SPDX-License-Identifier: GPL-3.0-or-later
"""Undo and redo of Replace Part, in a real Blender window (background Blender has no undo).

An operator called from a timer leaves no undo step of its own (the same for every operator: a click
on the button would push it), so the test pushes the step the click would.

    tests/gui_on_xvfb.sh blender out blender_gui_swap.py
"""

import os
import sys
import traceback

import bpy
import numpy as np
from mathutils import Matrix

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meshes  # noqa: E402

FAILS = []


def check(cond, label, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + (f'   [{detail}]' if detail != '' else ''), flush=True)
    if not cond:
        FAILS.append(label)


def ctx():
    w = bpy.context.window_manager.windows[0]
    area = next(a for a in w.screen.areas if a.type == 'VIEW_3D')
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(window=w, area=area, region=region)


def mesh_object(name, v, f, M):
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(x) for x in v], [], [tuple(int(i) for i in t) for t in f])
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    o.matrix_world = Matrix(M)
    return o


STEP = {'n': 0}


def run():
    try:
        n = STEP['n']
        STEP['n'] += 1
        with ctx():
            if n == 0:
                bpy.ops.object.select_all(action='SELECT')
                bpy.ops.object.delete()
                v, f = meshes.blob(np.random.default_rng(1), noise=0.3)
                a = mesh_object("part-001", v * 10, f, Matrix.Translation((40, 40, 20)))
                b = bpy.data.objects.new("part-001.001", a.data)
                bpy.context.scene.collection.objects.link(b)
                b.matrix_world = Matrix.Translation((90, 40, 20))
                rv, rf = meshes.blob(np.random.default_rng(1), segs=40, rings=20, noise=0.3)
                mesh_object("rebuild-001", rv * 10, rf, Matrix.Translation((300, 0, 0)))
                a.select_set(True)
                bpy.context.view_layer.objects.active = a
                bpy.ops.ed.undo_push(message="scene made")
                return 0.5
            if n == 1:
                r = bpy.ops.bucketbuilder.replace_part(part="part-001", replacement="rebuild-001")
                check(r == {'FINISHED'}, 'Replace Part runs in a window')
                check(all(bpy.data.objects[k].data.name == "rebuild-001" for k in ("part-001", "part-001.001")),
                      'both copies have the rebuild')
                bpy.ops.ed.undo_push(message="Replace Part")
                return 0.5
            if n == 2:
                bpy.ops.ed.undo()
                return 0.5
            if n == 3:
                names = [bpy.data.objects[k].data.name for k in ("part-001", "part-001.001")]
                check(names == ["part-001", "part-001"], 'one undo brings both copies back', names)
                bpy.ops.ed.redo()
                return 0.5
            names = [bpy.data.objects[k].data.name for k in ("part-001", "part-001.001")]
            check(names == ["rebuild-001", "rebuild-001"], 'redo replaces them again', names)
    except Exception:                                    # noqa: BLE001
        traceback.print_exc()
        FAILS.append('exception')
    print(f'{len(FAILS)} failed' if FAILS else 'all passed', flush=True)
    os._exit(1 if FAILS else 0)


bpy.app.timers.register(run, first_interval=2.0)
