# SPDX-License-Identifier: GPL-3.0-or-later
"""Repairs for the mesh warnings (#29; the owner, 2026-11-30: every warning comes with a fix
the user can apply).

Each problem the mesh check names maps to Blender's own tools, run on the part's mesh, in
this order:

    scale    a part turned inside out by a negative scale: Apply Scale
    union    shells that touch: Intersect (Boolean) > Union with Self Intersection (then clean:
             shells that touch along an edge stay non-manifold there after the union).
             Overlapping shells are not warned about: they print as one solid, and the union
             is unreliable on real parts
    clean    open or non-manifold edges: Delete Loose, delete interior faces, Merge by Distance,
             Fill Holes until nothing changes (the steps of the 3D Print Toolbox's Make Manifold)
    outside  inside out or flipped faces: Recalculate Outside

The repair changes the mesh (one undo step); every object that shares the mesh sees it.
"""

import bpy
import numpy as np

# step -> (the button's words, what it does in one line)
STEPS = {
    'scale': ("Apply Scale", "apply the negative scale that turns the part inside out"),
    'clean': ("Make Manifold", "delete loose geometry and interior faces, merge by distance, "
                               "fill holes"),
    'union': ("Union Shells", "join the shells that touch into one solid "
                              "(Intersect Boolean, Union)"),
    'outside': ("Recalculate Outside", "point every face outward"),
}
ORDER = ('scale', 'union', 'clean', 'outside')
UNION_SOLVER = 'EXACT'


def steps_for(h, det):
    """The repair steps for a mesh health record (monitor.mesh_health) and the sign of the
    object's matrix, in the order they run."""
    if h is None:
        return []
    want = set()
    if h['volume'] * det < 0:
        want.add('scale' if det < 0 else 'outside')
    if h['open'] or h['nonmanifold']:
        want.update(('clean', 'outside'))
    if h['flipped']:
        want.add('outside')
    if h.get('touching'):
        # (shells that touch along an edge or at a corner stay non-manifold there after the
        # union: Make Manifold after it takes the contact apart)
        want.update(('union', 'clean', 'outside'))
    return [s for s in ORDER if s in want]


def fix_text(steps):
    """One line naming the fix, for the Problems list's tooltip and the status bar."""
    return "Fix: " + ", then ".join(STEPS[s][0] for s in steps) if steps else ""


def repair(context, obj, steps, merge_mm=0.0001, mm_per_unit=1.0):
    """Run the steps on the object's mesh. Returns the number of faces before and after."""
    me = obj.data
    before = len(me.polygons)
    if 'scale' in steps:
        with context.temp_override(active_object=obj, object=obj, selected_objects=[obj],
                                   selected_editable_objects=[obj]):
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    edit = [s for s in steps if s != 'scale']
    if not edit:
        return before, len(me.polygons)
    t = merge_mm / mm_per_unit
    view_layer = context.view_layer
    prev_active = view_layer.objects.active
    view_layer.objects.active = obj
    with context.temp_override(active_object=obj, object=obj, edit_object=obj,
                               selected_objects=[obj], selected_editable_objects=[obj]):
        bpy.ops.object.mode_set(mode='EDIT')
        try:
            bpy.ops.mesh.select_mode(type='FACE')
            bpy.ops.mesh.reveal()
            if 'union' in edit:
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.intersect_boolean(operation='UNION', use_self=True, solver=UNION_SOLVER)
            if 'clean' in edit:
                # the order of the 3D Print Toolbox's Make Manifold
                bpy.ops.mesh.select_mode(type='VERT')
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.delete_loose(use_verts=True, use_edges=True, use_faces=True)
                bpy.ops.mesh.select_all(action='DESELECT')
                bpy.ops.mesh.select_interior_faces()
                bpy.ops.mesh.delete(type='FACE')
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.remove_doubles(threshold=t)
                seen = set()
                for _ in range(20):
                    # fill what is open, drop the vertices the filling left non-manifold, until
                    # nothing changes
                    bpy.ops.mesh.select_all(action='SELECT')
                    bpy.ops.mesh.fill_holes(sides=0)
                    bpy.ops.mesh.select_non_manifold(extend=False, use_wire=True, use_boundary=False,
                                                     use_multi_face=False, use_non_contiguous=False,
                                                     use_verts=True)
                    bpy.ops.mesh.delete(type='VERT')
                    obj.update_from_editmode()
                    key = (len(me.vertices), len(me.edges), len(me.polygons))
                    if key in seen:
                        break
                    seen.add(key)
                bpy.ops.mesh.select_mode(type='FACE')
            if 'outside' in edit:
                bpy.ops.mesh.select_all(action='SELECT')
                bpy.ops.mesh.normals_make_consistent(inside=False)
            bpy.ops.mesh.select_all(action='DESELECT')
        finally:
            bpy.ops.object.mode_set(mode='OBJECT')
    view_layer.objects.active = prev_active
    return before, len(me.polygons)


def health_of(obj, depsgraph):
    """The mesh check's record for an object as it is now (the evaluated mesh, as checked)."""
    from . import monitor
    e = obj.evaluated_get(depsgraph)
    me = e.to_mesh()
    try:
        me.calc_loop_triangles()
        n = len(me.loop_triangles)
        tri = np.empty(n * 3, np.int64)
        me.loop_triangles.foreach_get('vertices', tri)
        co = np.empty(len(me.vertices) * 3, np.float64)
        me.vertices.foreach_get('co', co)
        return monitor.mesh_health(co.reshape(-1, 3), tri.reshape(-1, 3))
    finally:
        e.to_mesh_clear()
