"""Run only as a bundled Blender script. Scene bytes are data, never executable text."""

import json
from pathlib import Path
import sys


def main():
    import bpy

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from bench_spec import PAINTS, TIMES, VIEWS, rotor_phase, validate

    data = json.loads(Path("bench.json").read_text(encoding="utf-8"))
    plan = validate(data["plan"], len(data["plan"]["takes"]))
    preview = data["preview"]
    indices = data["indices"]
    if (
        type(preview) is not bool
        or not isinstance(indices, list)
        or not 1 <= len(indices) <= 8
        or any(type(i) is not int or not 0 <= i < len(plan["takes"]) for i in indices)
        or (not preview and len(indices) != 1)
    ):
        raise ValueError("Invalid take selection")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene["paint"] = PAINTS[plan["paint"]]
    from bench_stage import direction
    import bench_bike, bench_motor, bench_rotor, bench_twin

    mode = VIEWS[plan["takes"][indices[0]]["view"]][0]
    build = {
        "bike": lambda: bench_bike.bike(plan["turbo"]),
        "motor": bench_motor.motor,
        "rotor": bench_rotor.rotor,
        "twin": bench_twin.twin,
    }
    move = build[mode]()
    scene.render.engine = "CYCLES"
    pref = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "METAL", "HIP"):
        try:
            pref.compute_device_type = kind
            pref.get_devices()
        except (ValueError, TypeError, RuntimeError):
            continue
        if not any(d.type == kind for d in pref.devices):
            continue
        for d in pref.devices:
            d.use = d.type == kind
        scene.cycles.device = "GPU"
        if kind == "OPTIX":
            scene.cycles.denoiser = "OPTIX"
        break
    scene.cycles.samples = 4 if preview else 8
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 4
    scene.cycles.diffuse_bounces = 1
    scene.cycles.glossy_bounces = 3
    scene.cycles.sample_clamp_indirect = 4
    scene.render.use_persistent_data = True
    scene.render.resolution_x, scene.render.resolution_y = (216, 384) if preview else (1080, 1920)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 97
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = {"bike": 0.45, "rotor": -0.64, "motor": -0.42, "twin": -0.32}[mode]
    for i in indices:
        shot = plan["takes"][i]
        if VIEWS[shot["view"]][0] != mode:
            raise ValueError("Mismatched assembly")
        direction[:] = [shot["yaw"], shot["pitch"], shot["scale"] / 100]
        frames = shot["frames"]
        bench_rotor.seconds[0] = frames / 24
        bench_rotor.start_phase[0] = rotor_phase(plan["takes"], i)
        times = TIMES if preview else (j / (frames - 1) for j in range(frames))
        measurements = {}
        for j, u in enumerate(times):
            reading = move(shot["view"], u, shot) if mode == "twin" else move(shot["view"], u)
            if preview and reading:
                for k, value in reading.items():
                    measurements.setdefault(k, []).append(round(value, 4))
            index = i * len(TIMES) + j if preview else j
            scene.render.filepath = str(Path(f"{index + 1:04}.jpg").resolve())
            bpy.ops.render.render(write_still=True)
        if preview:
            Path(f"motion-{i}.json").write_text(json.dumps(measurements, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
