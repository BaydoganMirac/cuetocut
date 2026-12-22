"""Run only inside Blender. Probe actual visibility at the three central preview poses."""

import bpy
import sys
from pathlib import Path
from bpy_extras.object_utils import world_to_camera_view

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene["paint"] = "E81825"
base = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(base / "cuetocut/engine"))
import bench_rotor as b  # noqa: E402
import bench_stage as stage  # noqa: E402
from bench_spec import TIMES  # noqa: E402

move = b.rotor()
(marker,) = [
    o
    for o in scene.objects
    if o.type == "MESH"
    and o.active_material
    and o.active_material.name == "Rotor index"
    and abs(o.location.y + 0.049) < 1e-5
]
scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
checks = 0
broadside = tuple(t for t in TIMES if .47 <= t <= .53)
assert broadside == (.47, .50, .53)
for frames in (64, 96, 128, 180, 240):
    b.seconds[0] = frames / 24
    for yaw, pitch, scale in ((-12, -6, 0.93), (0, 0, 1), (12, 8, 1.23), (0, 2, 1.04)):
        stage.direction[:] = yaw, pitch, scale
        angles = []
        for t in broadside:
            move("shaft", t)
            bpy.context.view_layer.update()
            lens = stage.cam.matrix_world.translation
            location = marker.matrix_world.translation
            point = world_to_camera_view(scene, stage.cam, location)
            assert 0 < point.x < 1 and 0 < point.y < 1 and point.z > 0
            dg = bpy.context.evaluated_depsgraph_get()
            hit = scene.ray_cast(dg, lens, (location - lens).normalized())
            assert hit[0] and hit[4].name == marker.name, (hit[4], frames, yaw, pitch, t)
            angles.append(marker.parent.rotation_euler.x)
            checks += 1
        for i in (0, 1):
            assert (
                abs((angles[i + 1] - angles[i]) / (b.seconds[0] * (broadside[i + 1] - broadside[i])) - 3.05) < 1e-4
            )
print("PASS", checks, "shaft marker visibility rays, speed verified")
