"""Sweep the actual Blender mesh geometry, including both forks at dead center."""

import sys
from pathlib import Path

import bpy
from mathutils.bvhtree import BVHTree

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene["paint"] = "B7C3CD"
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "cuetocut/engine"))
import bench_twin
import bench_motor


def geometry(name):
    # Cache local vertices of the rigid assembly, including evaluated bevels.
    graph = bpy.context.evaluated_depsgraph_get()
    root = scene.objects[name]
    local = root.matrix_world.inverted()
    vertices, faces = [], []
    for child in root.children:
        mesh = child.evaluated_get(graph).data
        transform = local @ child.matrix_world
        offset = len(vertices)
        faces.extend(tuple(offset + i for i in f.vertices) for f in mesh.polygons)
        vertices.extend(transform @ v.co for v in mesh.vertices)
    assert vertices

    def tree():
        matrix = root.matrix_world
        return BVHTree.FromPolygons([matrix @ v for v in vertices], faces)

    return tree


def sweep(move, pairs):
    bpy.context.view_layer.update()
    parts = {name: geometry(name) for pair in pairs for name in pair}
    for degree in range(0, 721, 3):
        move(degree)
        bpy.context.view_layer.update()
        meshes = {key: build() for key, build in parts.items()}
        for first, second in pairs:
            assert not meshes[first].overlap(meshes[second]), (degree, first, second)


twin = bench_twin.twin()
sweep(lambda deg: twin("twin_pair", deg/720, dict(start_deg=0, end_deg=720)),
      [("Crank", "Fork"), ("Crank", "Blade"), ("Fork", "Blade"),
       ("Piston L", "Fork"), ("Piston R", "Blade")])

for obj in list(scene.objects):
    if obj != scene.camera:
        bpy.data.objects.remove(obj, do_unlink=True)
motor = bench_motor.motor()
sweep(lambda deg: motor("compression" if deg % 360 >= 180 else "power", (deg % 180)/180),
      [("Crank", "Blade")])
print("Crank clearance OK")
