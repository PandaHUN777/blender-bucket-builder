# SPDX-License-Identifier: GPL-3.0-or-later
"""Several buckets in one file (buckets.py): make, switch, duplicate, export, delete, save and load.

    BLENDER_USER_RESOURCES=... blender --background --python tests/blender_buckets_test.py

A file with one bucket must behave as before (no list); the check, the packer's parts and export
must follow the active bucket; clicking a part of another bucket makes that bucket active.
"""

import importlib
import os
import sys
import tempfile

import bpy
import numpy as np

PKG = next(m for m in bpy.context.preferences.addons.keys() if m.endswith("bucket_builder"))
bc = importlib.import_module(PKG)
buckets, monitor, props = bc.buckets, bc.monitor, bc.props
FAILS = []


def check(cond, label, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + (f'   [{detail}]' if detail else ''))
    if not cond:
        FAILS.append(label)


def sc():
    return bpy.context.scene


def settle():
    vl = bpy.context.view_layer
    vl.update()
    mon = monitor.get(sc(), create=True)
    mon.settle(sc(), vl.depsgraph, vl)
    return mon


def cube(name, loc, size=20.0, coll=None):
    me = bpy.data.meshes.get('cube-mesh')
    if me is None:
        bpy.ops.mesh.primitive_cube_add(size=size)
        o = bpy.context.active_object
        o.data.name = 'cube-mesh'
        me = o.data
        bpy.data.objects.remove(o)
    o = bpy.data.objects.new(name, me)
    (coll or sc().collection).objects.link(o)
    o.location = loc
    return o


def names(mon):
    return sorted(os.name for os in mon.objs.values())


def main():
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    st = sc().bucket_builder
    st.detect_collisions = True
    st.monitor_volume = True
    st.check_mesh = False
    a = cube('part-001', (50, 50, 10.5))
    b = cube('part-002', (100, 50, 10.5))
    mon = settle()
    check(not buckets.several(st) and len(st.buckets) == 0 and buckets.scope(sc()) is None,
          'a file with one bucket has no list')
    check(names(mon) == ['part-001', 'part-002'], 'and every part is checked', names(mon))
    size0, off0 = tuple(st.volume_size), tuple(st.volume_offset)

    # New Bucket: an empty bucket to the right, with the same printer, made active
    check(bpy.ops.bucketbuilder.bucket_add() == {'FINISHED'}, 'New Bucket runs')
    check(len(st.buckets) == 2 and st.bucket_live == 1 and st.bucket_index == 1, 'two buckets, the new one active',
          (len(st.buckets), st.bucket_live, st.bucket_index))
    coll = st.buckets[1].collection
    check(coll is not None and coll.name == st.buckets[1].name and coll.name in sc().collection.children,
          'the new bucket is a collection in the scene', coll)
    lo0, hi0 = buckets.box_mm(st, 0)
    lo1, hi1 = buckets.box_mm(st, 1)
    check(lo1[0] > hi0[0] + 40 and abs(lo1[1] - lo0[1]) < 1e-6 and tuple(st.volume_size) == size0,
          'beside the first, not overlapping, same size', (lo0, hi0, lo1))
    mon = settle()
    check(names(mon) == [], 'the check sees only the new bucket (empty)', names(mon))
    c = cube('part-101', (lo1[0] + 30, lo1[1] + 30, 10.5), coll=coll)
    mon = settle()
    s = mon.status()
    check(names(mon) == ['part-101'] and not s['outside'] and not s['partly_out'],
          'a part in its collection is checked against its volume', (names(mon), s['outside'], s['partly_out']))

    # the packer's parts follow the active bucket
    ctx = bpy.context
    move, locked = bc.packing.candidates(ctx, selected_only=False)
    check(sorted(o.name for o in move) == ['part-101'], 'the packer takes the active bucket\'s parts only',
          [o.name for o in move])

    # switching back: the first bucket's printer and parts
    st.printer = st.printer                    # (nothing)
    buckets.activate(sc(), 0)
    mon = settle()
    check(st.bucket_live == 0 and st.bucket_index == 0 and tuple(st.volume_offset) == off0
          and names(mon) == ['part-001', 'part-002'], 'the first bucket again: its volume and parts',
          (st.bucket_live, tuple(st.volume_offset), names(mon)))
    # a different printer per bucket survives a switch
    st.volume_size = (300.0, 200.0, 250.0)
    buckets.activate(sc(), 1)
    check(tuple(st.volume_size) == size0, 'the second bucket keeps its own size', tuple(st.volume_size))
    buckets.activate(sc(), 0)
    check(tuple(round(v, 3) for v in st.volume_size) == (300.0, 200.0, 250.0) and st.printer == 'Custom',
          'and the first its edited one', (tuple(st.volume_size), st.printer))
    st.volume_size = size0

    # clicking a part of another bucket makes that bucket active
    vl = bpy.context.view_layer
    vl.objects.active = c
    buckets.follow_active(sc(), vl)
    check(st.bucket_live == 1, 'the active object\'s bucket becomes the active bucket', st.bucket_live)
    vl.objects.active = a
    buckets._on_active_changed()
    check(st.bucket_live == 0, 'also through the message-bus callback', st.bucket_live)
    vl.objects.active = None

    # Duplicate Bucket: the first bucket's parts copied, at the same places in the new volume
    check(bpy.ops.bucketbuilder.bucket_duplicate() == {'FINISHED'}, 'Duplicate Bucket runs')
    check(len(st.buckets) == 3 and st.bucket_live == 2, 'a third bucket, active', (len(st.buckets), st.bucket_live))
    lo2, _hi2 = buckets.box_mm(st, 2)
    mon = settle()
    copies = sorted(st.buckets[2].collection.objects, key=lambda o: o.location.x)
    d = lo2 - buckets.box_mm(st, 0)[0]
    check(len(copies) == 2 and all(np.allclose(np.array(o.location) - np.array(src.location), d, atol=1e-4)
                                   for o, src in zip(copies, (a, b))),
          'two copies, each where its original is in the first bucket', [tuple(o.location) for o in copies])
    s = mon.status()
    check(len(mon.objs) == 2 and not s['outside'] and not s['partly_out'] and not s['collisions'],
          'the copies are checked in their own bucket, all inside', (len(mon.objs), s['outside'], s['collisions']))

    # the eye: hiding the other buckets hides their parts (not drawn) and leaves the check alone
    vl = bpy.context.view_layer
    st.buckets[0].hide = True
    st.buckets[1].hide = True
    check(st.buckets[0].hide and st.buckets[1].hide and not a.visible_get() and not b.visible_get()
          and not c.visible_get(), 'hiding buckets 1 and 2 hides their parts', (a.visible_get(), c.visible_get()))
    lc = buckets._layer_collection(st.buckets[1].collection)
    check(lc is not None and lc.hide_viewport and not lc.exclude, 'as the Outliner\'s eye, not excluded')
    st.buckets[2].hide = True
    check(not st.buckets[2].hide and all(o.visible_get() for o in copies), 'the active bucket cannot be hidden')
    mon = settle()
    s = mon.status()
    check(len(mon.objs) == 2 and not s.get('hidden_skipped') and not s.get('hidden_inside'),
          'the active bucket is checked as before, the hidden ones are not counted as hidden parts',
          (len(mon.objs), s.get('hidden_skipped'), s.get('hidden_inside')))
    move, _locked = bc.packing.candidates(bpy.context, selected_only=False)
    check(sorted(o.name for o in move) == sorted(o.name for o in copies), 'the packer is not affected')
    st.bucket_index = 1                        # (a pick in the list: shows it and makes it active)
    check(st.bucket_live == 1 and not st.buckets[1].hide and c.visible_get() and not a.visible_get(),
          'choosing a hidden bucket shows it; the others stay hidden', (st.bucket_live, c.visible_get()))
    mon = settle()
    check(names(mon) == ['part-101'], 'and checks it', names(mon))
    st.buckets[0].hide = False
    check(a.visible_get() and b.visible_get(), 'the first bucket\'s parts come back')
    st.bucket_index = 2
    check(st.bucket_live == 2, 'back to the third bucket')

    # export writes the active bucket, as if it sat in the first bucket's place
    path = os.path.join(tempfile.mkdtemp(prefix='bbbuckets_'), 'bucket-03.3mf')
    if bc.export.threemf_api() is not None:
        r = bpy.ops.bucketbuilder.export_3mf(filepath=path, thumbnail_mode='NONE')
        sys.path.insert(0, os.path.dirname(bc.__file__))
        from pack import meshio
        back = meshio.read(path)
        got = sorted(it.name for it in back.items)
        check(r == {'FINISHED'} and got == sorted(o.name for o in copies), 'only the active bucket is written', got)
        for o, src in zip(copies, (a, b)):
            it = next(it for it in back.items if it.name == o.name)
            V = np.asarray(it.mesh.verts, float) @ it.matrix[:3, :3].T + it.matrix[:3, 3]
            W = np.array([src.matrix_world @ v.co for v in src.data.vertices])
            check(np.allclose(np.sort(V, axis=0), np.sort(W, axis=0), atol=1e-3),
                  '%s is written at its place in the first bucket' % o.name)
        check(all(np.allclose(np.array(o.location) - np.array(src.location), d, atol=1e-6) for o, src in zip(copies, (a, b))),
              'and the parts are back where they were after the export')
    else:
        print('  (no 3MF add-on: export not tried)')

    # save and load: the list, the active bucket and the switching come back
    blend = os.path.join(tempfile.mkdtemp(prefix='bbbuckets_'), 'buckets.blend')
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    st = sc().bucket_builder
    check(len(st.buckets) == 3 and st.bucket_live == 2 and st.buckets[2].collection is not None,
          'the buckets are saved with the file', (len(st.buckets), st.bucket_live))
    mon = settle()
    check(len(mon.objs) == 2, 'and the active one is checked after loading', len(mon.objs))

    # deleting: a bucket goes with its collection and parts; down to one, the list is gone
    st.bucket_index = 1
    check(st.bucket_live == 1, 'choosing a bucket in the list makes it active', st.bucket_live)
    name1 = st.buckets[1].name
    check(bpy.ops.bucketbuilder.bucket_remove('EXEC_DEFAULT') == {'FINISHED'}, 'Delete Bucket runs')
    check(name1 not in bpy.data.collections and 'part-101' not in bpy.data.objects and len(st.buckets) == 2,
          'its collection and part are gone', [b.name for b in st.buckets])
    st.bucket_index = 0
    check(not bpy.ops.bucketbuilder.bucket_remove.poll(), 'the first bucket cannot be deleted')
    st.bucket_index = 1
    bpy.ops.bucketbuilder.bucket_remove('EXEC_DEFAULT')
    mon = settle()
    check(len(st.buckets) == 0 and buckets.scope(sc()) is None and names(mon) == ['part-001', 'part-002'],
          'down to one bucket the file is as before', (len(st.buckets), names(mon)))

    # a bucket whose collection the user deletes leaves the list by itself
    bpy.ops.bucketbuilder.bucket_add()
    bpy.data.collections.remove(st.buckets[1].collection)
    check(buckets.tidy(sc()) and len(st.buckets) == 0 and st.bucket_live == 0,
          'a bucket whose collection was deleted is dropped', len(st.buckets))


main()
print()
if FAILS:
    print('FAILED: %d' % len(FAILS))
    sys.exit(1)
print('ALL OK')
