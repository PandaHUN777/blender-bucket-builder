# SPDX-License-Identifier: GPL-3.0-or-later
"""Overflow Into New Buckets and Compare Layouts in Blender (packing.py, compare.py).

    BLENDER_USER_RESOURCES=... blender --background --python tests/blender_overflow_test.py

Pack From Scratch puts what doesn't fit into new buckets of the same printer, which share a color;
with the option off the parts wait beside the bucket as before. Compare Layouts packs the parts for
two goals in rows of buckets and Keep This Layout leaves only the parts themselves, where the kept
layout put them. Synthetic cubes only.
"""

import importlib
import sys

import bpy
import numpy as np

PKG = next(m for m in bpy.context.preferences.addons.keys() if m.endswith("bucket_builder"))
bc = importlib.import_module(PKG)
buckets, compare, monitor, packing, props = bc.buckets, bc.compare, bc.monitor, bc.packing, bc.props
FAILS = []


def check(cond, label, detail=''):
    print(('  ok   ' if cond else '  FAIL ') + label + (f'   [{detail}]' if detail else ''), flush=True)
    if not cond:
        FAILS.append(label)


def sc():
    return bpy.context.scene


def fresh(size, n):
    """An empty file with a custom printer of `size` and n cubes of 40 mm."""
    bpy.ops.wm.read_homefile(use_empty=True)
    st = sc().bucket_builder
    st.detect_collisions = False
    st.monitor_volume = False
    st.volume_size = size
    st.use_clearance = False
    st.use_wall_clearance = False
    st.pack_gap = 2.0
    st.pack_wall_gap = 2.0
    st.pack_max_density = 0.0
    st.pack_effort = 'STANDARD'
    st.pack_time = 3.0
    st.pack_mode = 'FIXED'
    st.pack_leave_room = True
    bpy.ops.mesh.primitive_cube_add(size=40.0)
    me = bpy.context.active_object.data
    bpy.data.objects.remove(bpy.context.active_object)
    for i in range(n):
        o = bpy.data.objects.new('part-%03d' % (i + 1), me)
        sc().collection.objects.link(o)
        o.location = (-100.0 - 50 * i, -100.0, 20.5)
    bpy.context.view_layer.update()
    return st


def inside(st, o):
    i = buckets.bucket_of(sc(), o) or 0
    lo, hi = buckets.box_mm(st, i)
    P = np.array([o.matrix_world @ v.co for v in o.data.vertices])
    return bool(np.all(P.min(0) >= lo - 1e-3) and np.all(P.max(0) <= hi + 1e-3)), i


def test_overflow():
    print('Pack From Scratch overflows into new buckets')
    st = fresh((100.0, 100.0, 50.0), 10)         # four cubes to a bucket
    check(st.pack_overflow, 'the option is on by default')
    r = bpy.ops.bucketbuilder.pack('EXEC_DEFAULT', selected_only=False)
    check(r == {'FINISHED'}, 'it runs')
    check(len(st.buckets) == 3, 'three buckets', len(st.buckets))
    groups = {b.group for b in st.buckets}
    check(len(groups) == 1 and 0 not in groups, 'one shared group (one color)', groups)
    where = [inside(st, o) for o in sc().objects if o.type == 'MESH']
    check(all(ok for ok, _ in where), 'every cube inside the bucket it belongs to')
    check(sorted({i for _, i in where}) == [0, 1, 2], 'in all three buckets')
    check('into 3 buckets' in st.pack_last, 'the result line says so', st.pack_last)
    check(packing.split_into(sc()) == 3, 'the badge says "Packed into 3 buckets"')
    status = dict(collisions=0, partly_out=0, outside=0, clearance=0, near_wall=0, pairs=True, volume=True,
                  preparing=None, refining=0, clearance_on=False, busy=0, pending=0, objects=4, split=3)
    _state, rows = bc.overlay.summary(status)
    check(rows[1][0] == "Packed into 3 buckets", 'the second line of the verdict', rows[:2])
    check(st.bucket_live == 0, 'the bucket packed stays the active one')

    print('with the option off, as before')
    st = fresh((100.0, 100.0, 50.0), 10)
    st.pack_overflow = False
    bpy.ops.bucketbuilder.pack('EXEC_DEFAULT', selected_only=False)
    check(len(st.buckets) == 0, 'no new bucket')
    check(packing.LEFT.get('n') == 6 and packing.split_into(sc()) == 0, "6 parts didn't fit", packing.LEFT.get('n'))

    print('a part too large for the printer makes no empty bucket')
    st = fresh((100.0, 100.0, 50.0), 2)
    big = bpy.data.objects['part-002']
    big.scale = (3.0, 1.0, 1.0)
    bpy.context.view_layer.update()
    bpy.ops.bucketbuilder.pack('EXEC_DEFAULT', selected_only=False)
    check(len(st.buckets) == 0, 'still one bucket')


def test_compare():
    print('Compare Layouts: two rows, then keep one')
    st = fresh((200.0, 200.0, 100.0), 10)       # Print Quality First: 5 a bucket at 8 %; Fewest: all in one
    st.compare_quality = st.compare_fewest = True
    st.compare_current = False
    r = bpy.ops.bucketbuilder.compare_layouts('EXEC_DEFAULT')
    check(r == {'FINISHED'}, 'it runs')
    alts = list(st.alternatives)
    check([a.key for a in alts] == ['QUALITY', 'FEWEST'], 'two layouts', [a.key for a in alts])
    check(all(a.placed == 10 for a in alts), 'each places every part', [a.placed for a in alts])
    check(alts[0].buckets >= 2 and alts[1].buckets == 1, 'quality in 2 or more buckets, fewest in 1',
          [a.buckets for a in alts])
    check(alts[0].group != alts[1].group, 'different colors')
    q = [b for b in st.buckets if b.alt == 'QUALITY']
    f = [b for b in st.buckets if b.alt == 'FEWEST']
    check(len(q) == alts[0].buckets and len(f) == 1 and len({b.group for b in q}) == 1, "a layout's buckets share a color")
    ly = {round(float(buckets.box_mm(st, i)[0][1])) for i, b in enumerate(st.buckets) if b.alt == 'FEWEST'}
    qy = {round(float(buckets.box_mm(st, i)[0][1])) for i, b in enumerate(st.buckets) if b.alt == 'QUALITY'}
    check(len(ly) == 1 and len(qy) == 1 and ly != qy, 'each layout in a row of its own', (qy, ly))
    meshes = [o for o in sc().objects if o.type == 'MESH']
    check(len(meshes) == 20, 'the parts and one copy of each', len(meshes))
    check(all(inside(st, o)[0] for o in meshes), 'every part and copy inside its bucket')
    r = bpy.ops.bucketbuilder.keep_layout(index=1)
    check(r == {'FINISHED'}, 'Keep This Layout (Fewest Buckets) runs')
    meshes = [o for o in sc().objects if o.type == 'MESH']
    check(len(meshes) == 10 and all(o.name.startswith('part-') and '.' not in o.name for o in meshes),
          'only the parts themselves are left', len(meshes))
    check(len(st.alternatives) == 0 and not any(b.alt for b in st.buckets), 'no layouts on show')
    check(not buckets.several(st), 'one bucket: the list empties again', len(st.buckets))
    check(all(inside(st, o)[0] for o in meshes), 'every part inside the bucket')

    print('keeping a layout with more buckets')
    st = fresh((200.0, 200.0, 100.0), 10)
    st.compare_quality = st.compare_fewest = True
    st.compare_current = False
    bpy.ops.bucketbuilder.compare_layouts('EXEC_DEFAULT')
    n = st.alternatives[0].buckets
    # the first row (Print Quality First) is the parts themselves: keeping it deletes the copies
    bpy.ops.bucketbuilder.keep_layout(index=0)
    meshes = [o for o in sc().objects if o.type == 'MESH']
    check(len(meshes) == 10 and len(st.buckets) == n, 'quality kept: the parts in its %d buckets' % n,
          len(st.buckets))
    check(all(inside(st, o)[0] for o in meshes), 'every part inside its bucket')

    print('keeping a later row that needs more buckets than the first')
    st = fresh((200.0, 200.0, 100.0), 10)
    st.compare_quality = False
    st.compare_fewest = st.compare_current = True
    st.pack_max_density = 4.0            # Current Settings: 4 %, so it needs more buckets than Fewest
    bpy.ops.bucketbuilder.compare_layouts('EXEC_DEFAULT')
    alts = list(st.alternatives)
    check(alts[0].key == 'FEWEST' and alts[1].buckets > alts[0].buckets, 'current needs more buckets',
          [(a.key, a.buckets) for a in alts])
    n = alts[1].buckets
    bpy.ops.bucketbuilder.keep_layout(index=1)
    meshes = [o for o in sc().objects if o.type == 'MESH']
    check(len(meshes) == 10 and len(st.buckets) == n, 'the parts in %d buckets' % n, len(st.buckets))
    check(all(inside(st, o)[0] for o in meshes), 'every part inside its bucket')


def main():
    test_overflow()
    test_compare()
    print('FAILED: %d %s' % (len(FAILS), FAILS) if FAILS else 'all passed')
    sys.exit(1 if FAILS else 0)


try:
    main()
except SystemExit:
    raise
except Exception:
    import traceback
    traceback.print_exc()
    sys.exit(1)
