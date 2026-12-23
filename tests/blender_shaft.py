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
from bench_spec import TIMES, rotor_phase  # noqa: E402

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
    b.start_phase[0] = rotor_phase([dict(view="shaft", frames=frames)], 0)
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

takes = [dict(view=v, frames=n) for v, n in zip(("turbine", "shaft", "compressor"), (165, 110, 127))]
last = None
for index, shot in enumerate(takes):
    b.start_phase[0] = rotor_phase(takes, index)
    b.seconds[0] = shot["frames"] / 24
    first = move(shot["view"], 0.)["shaft_rad"]
    if last is not None:
        assert abs(first - last - 3.05 / 24) < 1e-5, (first, last)
    last = move(shot["view"], 1.)["shaft_rad"]
print("PASS shared angle across both camera cuts")
b.start_phase[0] = 0.

# With the older loop the inlet and discharge both contained air on frame zero.
tracers = [o for o in scene.objects if o.type == "MESH" and o.active_material
           and o.active_material.name == "Charge"]
assert len(tracers) >= 35
for frames in (64, 121, 180, 240):
    b.seconds[0] = frames / 24
    front = []
    for moment in (0., .45, .95, 1.45):
        move("compressor", moment / b.seconds[0])
        air = [o.location.x for o in tracers if o.scale.x > .002]
        front.append(min(air) if air else 1.)
    assert front[0] > .9 and front[0] > front[1] > front[2] > front[3], front
    assert front[3] < .5
print("PASS compressor tracer enters from outside the impeller")

# The same equal-size tracer train has a visibly smaller pitch at the outlet.
b.seconds[0] = 127 / 24
section = scene.objects["Sectioned diffuser"]
for t in (.55, .60, .70, .75):
    move("compressor", t)
    assert not section.hide_render
    dots = sorted((o.location.z, o.scale.x) for o in tracers
                  if o.name.startswith("Discharge-1-") and o.scale.x > .011)
    gaps = [y[0] - x[0] for x, y in zip(dots, dots[1:])]
    assert len(gaps) >= 6 and gaps[0] > 2 * gaps[-1], gaps
    assert all(a > b for a, b in zip(gaps, gaps[1:]))
for shot in ("compressor", "shaft", "turbine", "lag"):
    move(shot, .90)
    assert section.hide_render
print("PASS visible cutaway, decreasing discharge spacing and normal casing outside the cut")
