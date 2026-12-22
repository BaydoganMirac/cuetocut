"""Blender-only cutaway of a common-pin V twin, no inferred firing sequence."""

from math import sin, cos, sqrt, atan2, pi
from bench_stage import (
    Z,
    rx,
    group,
    studio,
    rod,
    box,
    cyl,
    sleeve,
    ring,
    red,
    steel,
    graph,
    tin,
    brass,
    black,
    alu,
    chrome,
    view,
    ease,
    pan,
)


def twin():
    studio()
    hub = group((0, 0, 0.41))
    wheel = group(Z, hub)
    cyl((0, 0.23, 0), 0.334, 0.082, graph, hub, rx)
    ring((0, 0.18, 0), 0.305, 0.016, steel, hub, rx)
    cyl((0, 0.145, 0), 0.26, 0.054, steel, wheel, rx)
    cyl((0, 0, 0), 0.05, 0.42, tin, wheel, rx)
    cyl((0, -0.225, 0), 0.035, 0.03, brass, wheel, rx, n=6)
    rod((0, 0.093, 0), (0, 0.093, 0.18), 0.048, graph, wheel)
    cyl((0, 0, 0.18), 0.043, 0.38, chrome, wheel, rx)
    box((0, 0.219, -0.197), (0.52, 0.164, 0.354), graph, 0.027, hub)
    box((0, 0.183, -0.36), (0.84, 0.61, 0.09), black, 0.023, hub)
    banks = []
    for sign in (-1, 1):
        a = sign * pi / 4
        bank = group((0, 0.077 * sign, 0), hub, r=(0, a, 0))
        sleeve((0, 0, 0.956), 0.207, 0.188, 0.064, red, bank)
        for side in (-1, 1):
            box((side * 0.177, 0, 0.708), (0.026, 0.24, 0.521), steel, 0.007, bank)
            for i in range(11):
                box((side * 0.19, 0, 0.495 + 0.043 * i), (0.063, 0.289, 0.01), alu, 0.002, bank)
            rod((side * 0.197, 0.048, 0.461), (side * 0.197, 0.048, 0.973), 0.012, brass, bank)
        box((0, 0.091, 0.706), (0.339, 0.06, 0.501), graph, 0.01, bank)
        box((0, 0, 0.99), (0.41, 0.34, 0.072), red, 0.025, bank)
        piston = group(Z, bank)
        cyl(Z, 0.16, 0.173, alu, piston)
        for z in (0.036, 0.063):
            ring((0, 0, z), 0.157, 0.006, black, piston)
        cyl((0, -0.151, 0), 0.044, 0.023, steel, piston, rx)
        arm = group(Z, bank)
        box((0, 0, 0.3175), (0.069, 0.067, 0.635), tin, 0.011, arm)
        box((0, -0.032, 0.31), (0.032, 0.015, 0.422), graph, 0.004, arm)
        cyl(Z, 0.077, 0.079, steel, arm, rx)
        sleeve((0, -0.042, 0), 0.064, 0.046, 0.016, brass, arm, rx)
        banks.append((a, piston, arm))

    def position(action, u):
        angle = 2 * pi * u
        wheel.rotation_euler.y = angle
        for a, piston, arm in banks:
            x = 0.18 * sin(angle - a)
            y = 0.18 * cos(angle - a)
            dz = sqrt(0.635**2 - x * x)
            piston.location.z = y + dz
            arm.location = (x, 0, y)
            arm.rotation_euler.y = -atan2(x, dz)
        close = action == "crank"
        view(
            pan((0, 0, 0.758), (0, -0.03, 0.456), ease(u) if close else 0),
            2.128 - 1.173 * ease(u) if close else 2.14,
            -14 + 24 * u,
            11 - 5 * u,
            60,
            7,
        )

    return position
