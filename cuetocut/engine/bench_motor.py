"""Sectioned cylinder with kinematically constrained crank, rod and piston."""

from random import Random
from math import sqrt, atan2
from bench_stage import (
    Z,
    alu,
    aqua,
    ball,
    bevel,
    black,
    blue,
    box,
    bpy,
    brass,
    chrome,
    cos,
    cyl,
    ease,
    ember,
    graph,
    group,
    ice,
    lathe,
    light,
    loft,
    mat,
    mix,
    obj,
    pan,
    pi,
    pipe,
    red,
    ring,
    rod,
    rx,
    ry,
    sin,
    sleeve,
    steel,
    studio,
    tin,
    tw,
    view,
    wht,
)


def motor():
    random = Random(7)
    studio()
    port = mat("Flow", "099BFA", 0.23, 0.21, 1.75)
    darkblue = mat("Air wall", "183346", 0.52, 0.42)
    flame = mat("Fire", "FF5603", 0.1, 0.31, 1.2)
    coal = mat("Glow", "E82904", 0.12, 0.36, 1.4)

    # exposed cylinder with visible section faces and a water jacket
    def shell(r, R, base, top, m):
        rows = []
        for k in range(61):
            a = -0.22 + (pi + 0.44) * k / 60
            rows.append([(d * cos(a), d * sin(a), h) for d, h in [(r, base), (r, top), (R, top), (R, base)]])
        o = loft("Cylinder", rows, m, caps=True)
        for f in o.data.polygons:
            f.use_smooth = False
        bevel(o, 0.002)

    shell(0.257, 0.281, 0.703, 1.536, graph)
    shell(0.281, 0.329, 0.73, 1.522, graph)
    for i in range(14):
        shell(0.317, 0.371, 0.765 + 0.055 * i, 0.782 + 0.055 * i, steel)
    for side in [-1, 1]:
        x = side * 0.299
        box((x, -0.07, 1.122), (0.064, 0.023, 0.81), alu, 0.004)
        box((side * 0.32, -0.086, 1.122), (0.009, 0.005, 0.753), aqua, 0.002)
        rod((side * 0.333, 0.095, 0.645), (side * 0.333, 0.095, 1.783), 0.017, chrome)
        cyl((side * 0.333, 0.095, 1.775), 0.028, 0.056, steel, n=6)
        box((side * 0.365, 0.178, 0.458), (0.055, 0.18, 0.616), graph, 0.01)
        pipe(
            [
                (side * 0.128, 0.024, 1.587),
                (side * 0.179, 0.024, 1.68),
                (side * 0.434, 0.024, 1.763),
                (side * 0.724, 0.024, 1.804),
            ],
            0.088,
            steel,
        )
        pipe(
            [
                (side * 0.128, -0.065, 1.565),
                (side * 0.181, -0.065, 1.666),
                (side * 0.434, -0.065, 1.746),
                (side * 0.724, -0.065, 1.786),
            ],
            0.054,
            darkblue if side == -1 else black,
        )
        cyl((side * 0.525, 0.028, 1.775), 0.11, 0.026, chrome, None, ry)
        cyl((side * 0.559, 0.028, 1.78), 0.105, 0.029, graph, None, ry)
    box((0, 0.134, 1.629), (0.714, 0.255, 0.183), graph, 0.021)
    for x, w in [(-0.262, 0.174), (0, 0.128), (0.262, 0.174)]:
        box((x, -0.044, 1.558), (w, 0.109, 0.044), alu, 0.005)
    box((0, 0.051, 1.814), (0.684, 0.335, 0.074), red, 0.02)
    for i in [-1, 1]:
        v = group((0.123 * i, -0.052, 1.541))
        cyl((0, 0, 0.157), 0.014, 0.341, chrome, v)
        lathe(Z, [(0.057, -0.009), (0.061, -0.004), (0.057, 0.01), (0.021, 0.026), (0.014, 0.061)], tin, v)
        cyl((0, 0, 0.324), 0.045, 0.018, steel, v)
        if i == -1:
            valve = v
        pipe(
            [
                (0.123 * i + 0.038 * cos(q * tw * 6), -0.052 + 0.038 * sin(q * tw * 6), 1.747 + 0.106 * q)
                for q in [j / 96 for j in range(97)]
            ],
            0.006,
            brass,
            None,
            False,
        )
    cyl((0, -0.04, 1.64), 0.031, 0.215, wht)
    cyl((0, -0.04, 1.588), 0.043, 0.076, graph, n=6)
    cyl((0, -0.04, 1.536), 0.009, 0.04, tin)
    for k in range(7):
        ring((0, -0.04, 1.638 + 0.014 * k), 0.032, 0.005, alu)
    piston = group()
    lathe(Z, [(0.238, -0.131), (0.249, -0.118), (0.249, 0.089), (0.241, 0.095)], tin, piston)
    for z in [0.013, 0.039, 0.065]:
        cyl((0, 0, z), 0.252, 0.013, black, piston)
        cyl((0, 0, z + 0.002), 0.254, 0.005, chrome, piston)
    cyl((0, 0, 0.096), 0.238, 0.008, graph, piston)
    cyl((0, 0, 0.102), 0.222, 0.009, alu, piston)
    cyl((0, -0.246, -0.047), 0.052, 0.013, black, piston, rx)
    cyl((0, -0.255, -0.047), 0.039, 0.011, chrome, piston, rx)
    cyl((0, -0.263, -0.047), 0.024, 0.005, steel, piston, rx)
    crank = group((0, 0, 0.426))
    crank.name = "Crank"
    sleeve((0, 0.115, 0.426), 0.4, 0.338, 0.157, graph, None, rx, 96)
    sleeve((0, 0.038, 0.426), 0.388, 0.369, 0.027, tin, None, rx, 96)
    for k in range(12):
        a = k * tw / 12
        cyl((0.36 * cos(a), 0.018, 0.426 + 0.36 * sin(a)), 0.016, 0.036, chrome, None, rx, 0.002, 6)
    box((0, 0.148, 0.043), (0.94, 0.42, 0.08), black, 0.014)
    cyl((0, 0.042, 0), 0.289, 0.087, steel, crank, rx)
    cyl((0, -0.01, -0.088), 0.194, 0.05, graph, crank, rx)
    # The cutaway removes the near cheek and main bearing. Keep all
    # center hardware behind the rod's rear face at y=-.081.
    cyl((0, 0.005, 0), 0.065, 0.14, tin, crank, rx)
    cyl((0, -0.069, 0), 0.034, 0.012, steel, crank, rx, 0.002, 6)
    box((0, -0.04, 0.104), (0.115, 0.041, 0.261), steel, 0.02, crank)
    cyl((0, -0.112, 0.24), 0.053, 0.184, chrome, crank, rx)
    cyl((0, -0.207, 0.24), 0.033, 0.014, brass, crank, rx, 0.003, 8)
    arm = group()
    arm.name = "Blade"
    box((0, 0.004, 0.353), (0.088, 0.062, 0.582), tin, 0.009, arm)
    box((0, -0.028, 0.316), (0.055, 0.013, 0.451), graph, 0.006, arm)
    box((0, -0.034, 0.316), (0.033, 0.013, 0.422), steel, 0.004, arm)
    sleeve(Z, 0.085, 0.055, 0.09, tin, arm, rx)
    sleeve((0, -0.049, 0), 0.069, 0.055, 0.021, steel, arm, rx)
    rod((0, 0, 0.657), (0, 0.13, 0.657), 0.041, steel, arm)
    # tracer cloud remains inside the chamber through compression
    dots = []
    for i in range(100):
        ob = ball(Z, (0.01,) * 3, port if i % 4 else blue)
        dots.append(
            (
                ob,
                random.uniform(-0.222, 0.222),
                random.uniform(-0.104, 0.055),
                random.uniform(0.025, 0.975),
                random.random(),
            )
        )
    sparks = []
    for i in range(85):
        ob = ball(Z, (0.01,) * 3, [flame, coal, flame, ember, coal][i % 5])
        sparks.append(
            (ob, random.uniform(-0.211, 0.211), random.uniform(-0.108, 0.06), random.uniform(0.10, 0.91))
        )
    star = group((0, -0.067, 1.51))
    for i in range(13):
        q = tw * i / 13
        rod(Z, (0.078 * cos(q), -0.033, 0.036 * sin(q)), 0.002, ice, star, 8)
    li = bpy.data.lights.new("Combustion", "POINT")
    li.color = (1, 0.21, 0.02)
    li.shadow_soft_size = 0.14
    flash = obj("Combustion", li, (0, -0.096, 1.479))
    light((-0.32, -0.6, 1.39), (0, 0.043, 1.15), 0.38, 10, (0.1, 0.46, 1))

    def pos(action, u):
        s = 5 if action == "intake" else 6
        if s == 5:
            v = ease(u)
            view(
                pan((-0.154, -0.036, 1.558), (0, -0.035, 1.166), v),
                mix(0.765, 1.334, v),
                -18 + 28 * v,
                11 - 6 * v,
                63,
                6.5,
                -4 + 4 * v,
            )
            t = u * pi
        else:
            v = ease((u - 0.49) / 0.5)
            view(
                pan((0, -0.047, 1.28), (0, 0, 1.011), v),
                mix(1.144, 1.69, v) - 0.208 * sin(pi * min(1, u * 2)),
                10 - 22 * ease(u),
                6 + 8 * v,
                61,
                7,
                0,
            )
            t = pi + 2 * pi * (0.5 * ease(u / 0.54) + 0.5 * ease((u - 0.54) / 0.46))
        if action == "compression":
            t = pi * (1 + ease(u))
        if action == "power":
            t = tw + pi * ease((u - 0.15) / 0.85)
        if action == "compression":
            u = 0.48 * u
        if action == "power":
            u = 0.49 + 0.51 * u
        crank.rotation_euler.y = t
        x = 0.24 * sin(t)
        z = 0.426 + 0.24 * cos(t)
        dz = sqrt(0.657**2 - x * x)
        wrist = z + dz
        arm.location = (x, -0.126, z)
        arm.rotation_euler.y = -atan2(x, dz)
        piston.location.z = wrist + 0.047
        crown = wrist + 0.154
        valve.location.z = 1.541 - 0.092 * (sin(t) ** 1.25 if s == 5 else 0)
        burn = ease((u - 0.514) / 0.15) if s == 6 else 0
        for i, (o, x, y, h, ofs) in enumerate(dots):
            f = u * 1.39 - ofs * 0.95 if s == 5 else 0.44 + u
            dest = (x + 0.014 * sin(i + t * 4), y, crown + 0.005 + h * (1.519 - crown))
            if f < 0.18:
                a = ease(f / 0.18)
                o.location = (-0.648 + 0.533 * a, -0.122, 1.783 - 0.187 * a * a)
            elif f < 0.25:
                o.location = pan((-0.115, -0.122, 1.596), (-0.121, -0.109, 1.501), ease((f - 0.18) / 0.07))
            else:
                o.location = pan((-0.121, -0.109, 1.501), dest, ease((f - 0.25) / 0.178))
            size = 0.011 * (1 - 0.59 * ease((t - 1.5 * pi) / 1.55)) * (1 - burn) * ease(f / 0.035)
            o.scale = (size,) * 3
        flash.data.energy = (
            0
            if s == 5
            else 2.2 * ease((u - 0.496) / 0.036) * (1 - ease((u - 0.69) / 0.27)) * (1 + 0.15 * sin(u * 70))
        )
        star.scale = (0 if s == 5 else ease((u - 0.491) / 0.012) * (1 - ease((u - 0.524) / 0.038)),) * 3
        for i, (o, x, y, h) in enumerate(sparks):
            o.location = (x * burn, y - 0.023, 1.504 - (1.507 - crown) * h * burn)
            size = 0.015 * ease((u - 0.494) / 0.07) * (1 - ease((u - 0.725) / 0.215)) if s == 6 else 0
            o.scale = (size * (0.65 + burn), size, size * (0.51 + 1.9 * burn) * (0.71 + 0.37 * sin(i + u * 48)))

        return dict(piston_z=piston.location.z, inlet_z=valve.location.z, flash=flash.data.energy)

    return pos
