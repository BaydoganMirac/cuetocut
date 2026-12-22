"""Road bike, running gear and removable induction assembly."""

import math
from bench_stage import (
    S,
    V,
    Z,
    alu,
    ball,
    black,
    box,
    bpy,
    brass,
    chrome,
    copper,
    cos,
    cyl,
    ease,
    graph,
    group,
    ice,
    lathe,
    loft,
    mesh,
    mix,
    pan,
    pi,
    pipe,
    red,
    ring,
    rod,
    rub,
    rx,
    sin,
    sleeve,
    steel,
    studio,
    tail,
    tin,
    tw,
    view,
    wht,
)


def wheel(x, rear):
    w = group((x, 0, 0.339))
    y = 0.1 if rear else 0.073
    lathe(
        Z,
        [
            (0.238, -y * 0.81),
            (0.251, -y * 0.94),
            (0.28, -y),
            (0.317, -y * 0.78),
            (0.333, -y * 0.41),
            (0.335, 0),
            (0.333, y * 0.41),
            (0.317, y * 0.78),
            (0.28, y),
            (0.251, y * 0.94),
            (0.238, y * 0.81),
        ],
        rub,
        w,
        rx,
        96,
        True,
    )
    for k in range(36):
        a = k * tw / 36
        for j in (-1, 1):
            pipe(
                [
                    (R * sin(a + u), y * j * h, R * cos(a + u))
                    for R, h, u in [(0.335, 0.07, 0), (0.33, 0.51, 0.053), (0.316, 0.8, 0.076)]
                ],
                0.0014,
                black,
                w,
            )
    sleeve(Z, 0.25, 0.216, y * 1.7, graph, w, rx, 96)
    if rear:
        # One short cream rim-tape segment against the stationary swingarm.
        for r in (0.225,0.231,0.237):
            pipe([(r * sin(-2.20 + j * 0.025), -0.09, r * cos(-2.20 + j * 0.025)) for j in range(11)],0.0037,wht,w)
    for j in [-1, 1]:
        for R, h, m in [(0.248, 0.005, steel), (0.237, 0.003, red), (0.217, 0.004, black)]:
            ring((0, y * 0.85 * j, 0), R, h, m, w, rx, 96)
    for i in range(7):
        a = tw * i / 7
        for j in [-1, 1]:
            rod(
                (0.041 * sin(a), 0, 0.041 * cos(a)),
                (0.221 * sin(a + 0.25 * j), 0.015 * j, 0.221 * cos(a + 0.25 * j)),
                0.012,
                graph,
                w,
            )
    cyl(Z, 0.057, 0.165, steel, w, rx)
    for j in [-1, 1]:
        z = 0.091 * j
        R = 0.129 if rear else 0.161
        sleeve((0, z, 0), R, 0.73 * R, 0.006, alu, w, rx)
        ring((0, z + 0.003 * j, 0), R * 0.747, 0.0028, brass, w, rx)
        for k in range(30):
            a = k * tw / 30
            d = R * (0.89 + 0.032 * (-1) ** k)
            cyl((d * sin(a), z + 0.003 * j, d * cos(a)), 0.005, 0.0012, black, w, rx, 0, 10)
        for k in range(10):
            a = k * tw / 10
            rod(
                (0.048 * sin(a), z, 0.048 * cos(a)),
                (0.74 * R * sin(a + 0.29), z, 0.74 * R * cos(a + 0.29)),
                0.009,
                steel,
                w,
                12,
            )
            cyl((0.776 * R * sin(a), z + j * 0.004, 0.776 * R * cos(a)), 0.005, 0.006, brass, w, rx, 0, 8)
        cyl((0, j * 0.103, 0), 0.029, 0.055, black, w, rx)
        cyl((0, j * 0.133, 0), 0.016, 0.009, tin, w, rx, 0.001, 6)
    return w


def tank(rows, m):
    def p(x, y, z, h, w, N=32):
        return [
            (
                x,
                y - w * math.copysign(abs(sin(i * tw / N)) ** 0.84, sin(i * tw / N)),
                z + h * math.copysign(abs(cos(i * tw / N)) ** 0.84, cos(i * tw / N)),
            )
            for i in range(N)
        ]

    o = loft("Coachwork", [p(x, 0, z, h, w) for x, z, h, w in rows], m, caps=True)
    mod = o.modifiers.new("Coach", "SUBSURF")
    mod.levels = 2
    mod.render_levels = 2
    return o


def bike(turbo):
    studio()
    rear = wheel(-0.73, True)
    front = wheel(0.73, False)
    rear.location.z = 0.392
    roller = cyl((-0.73, 0, -0.083), 0.14, 0.44, tin, None, rx)
    for k in range(22):
        a = tw * k / 22
        box((0.14 * sin(a), 0.14 * cos(a), 0), (0.006, 0.006, 0.44), brass if k % 4 == 0 else graph, 0, roller)
    for j in (-1, 1):
        box((-0.73, 0.232 * j, 0.01), (0.37, 0.05, 0.025), black)
        box((-0.73, 0.232 * j, 0.022), (0.27, 0.016, 0.006), brass)
        box((0.73, 0.103 * j, 0.047), (0.41, 0.031, 0.09), graph, 0.009)
    box((-0.73, 0, 0.002), (0.28, 0.438, 0.008), black)
    for j in [-1, 1]:
        y = j * 0.135
        pipe([(-0.73, y, 0.392), (-0.432, y, 0.392), (-0.205, y, 0.405)], 0.038, graph)
        rod((-0.67, y, 0.409), (-0.233, y, 0.533), 0.017, steel)
        rod((-0.344, y, 0.406), (-0.227, y, 0.668), 0.029, chrome)
        pipe(
            [
                (-0.225 + 0.065 * t + 0.042 * sin(15 * pi * t), y + 0.042 * cos(15 * pi * t), 0.655 + 0.155 * t)
                for t in [i / 150 for i in range(151)]
            ],
            0.007,
            brass,
            None,
            False,
        )
        for a, b in [
            ((-0.77, 0.836), (-0.166, 0.674)),
            ((-0.77, 0.836), (-0.205, 0.51)),
            ((-0.476, 0.64), (-0.45, 0.76)),
            ((-0.19, 0.48), (-0.11, 0.815)),
            ((-0.179, 0.456), (0.433, 0.89)),
            ((-0.102, 0.8), (0.444, 0.9)),
            ((0.128, 0.806), (0.032, 0.58)),
            ((0.126, 0.81), (0.219, 0.705)),
            ((-0.067, 0.781), (0.038, 0.58)),
        ]:
            rod((a[0], y, a[1]), (b[0], y, b[1]), 0.017, red if a[0] > -0.3 else graph)
        for x, z in [(-0.2, 0.4), (-0.184, 0.48), (0.35, 0.85), (-0.48, 0.64)]:
            cyl((x, y, z), 0.028, 0.055, black, None, rx)
            cyl((x, y + j * 0.032, z), 0.014, 0.015, tin, None, rx, 0.002, 6)

        def forkpos(u):
            return (0.73 - 0.297 * u, j * 0.111, 0.339 + 0.72 * u)

        for a, b, w, m in [
            (-0.022, 0.18, 0.034, graph),
            (0.15, 0.534, 0.022, chrome),
            (0.43, 1, 0.03, brass),
            (0.422, 0.46, 0.033, black),
            (0.69, 0.779, 0.037, graph),
            (0.937, 0.977, 0.038, graph),
            (0.996, 1.015, 0.027, chrome),
        ]:
            rod(forkpos(a), forkpos(b), w, m)
        box((0.58, j * 0.105, 0.405), (0.071, 0.055, 0.128), red, 0.018, r=(0, 0.29, 0))
        rod((0.443, 0, 1.03), (0.42, 0.226 * j, 1.066), 0.012, tin)
        rod((0.42, 0.226 * j, 1.066), (0.38, 0.368 * j, 1.037), 0.017, rub)
        rod((0.38, 0.368 * j, 1.037), (0.376, 0.386 * j, 1.034), 0.018, red)
        pipe([(0.44, 0.227 * j, 1.068), (0.486, 0.26 * j, 1.064), (0.483, 0.38 * j, 1.024)], 0.006, steel)
        pipe([(0.443, 0.17 * j, 1.04), (0.235, 0.15 * j, 0.874), (0.224, 0.15 * j, 0.65)], 0.007, black)
        rod((0.43, j * 0.23, 1.058), (0.448, j * 0.351, 1.174), 0.008, graph)
        ball((0.45, j * 0.37, 1.19), (0.022, 0.07, 0.035), black, r=(0, -0.1, j * 0.32))
        box((0.348, j * 0.03, 0.602), (0.07, 0.21, 0.277), black, 0.019, r=(0, -0.23, 0))
        for z in range(14):
            rod(
                (0.408 - 0.004 * z, -0.135, 0.49 + 0.017 * z),
                (0.408 - 0.004 * z, 0.135, 0.49 + 0.017 * z),
                0.005,
                steel,
            )
        pipe([(0.51, 0.09 * j, 0.544), (0.42, 0.14 * j, 0.39), (0.27, 0.134 * j, 0.351)], 0.008, black)
        rod((-0.245, y, 0.326), (-0.276, j * 0.232, 0.326), 0.012, steel)
        pipe([(-0.093, j * 0.09, 0.534), (-0.023, 0.102 * j, 0.345), (0.156, j * 0.118, 0.32)], 0.028, steel)
    # Side chain and drive sprocket
    sleeve((0, -0.158, 0), 0.111, 0.081, 0.013, brass, rear, rx)
    for i in range(10):
        a = i * tw / 10
        rod((0, -0.158, 0), (0.096 * sin(a), -0.158, 0.096 * cos(a)), 0.011, brass, rear)
        cyl((0.09 * sin(a), -0.168, 0.09 * cos(a)), 0.006, 0.006, black, rear, rx, 0, 6)
    for j in [-1, 1]:
        rod((-0.73, -0.159, 0.392 + j * 0.108), (-0.195, -0.159, 0.4 + j * 0.043), 0.009, steel)
        for i in range(24):
            t = i / 24
            cyl(
                (-0.73 + 0.535 * t, -0.166, 0.392 + j * 0.108 + (0.008 - j * 0.065) * t),
                0.006,
                0.01,
                tin,
                None,
                rx,
                0,
                8,
            )
    # crank case and finned vee
    cyl((-0.012, 0, 0.405), 0.165, 0.29, graph, None, rx)
    for i in [-1, 1]:
        for R, d, h, m in [
            (0.129, 0.149, 0.026, steel),
            (0.118, 0.165, 0.015, black),
            (0.096, 0.175, 0.013, graph),
            (0.071, 0.183, 0.006, black),
            (0.044, 0.189, 0.007, steel),
        ]:
            cyl((-0.018, i * d, 0.412), R, h, m, None, rx)
        ring((-0.018, i * 0.183, 0.412), 0.084, 0.003, copper, None, rx)
        for k in range(9):
            a = tw * k / 9
            cyl((-0.018 + 0.107 * sin(a), 0.178 * i, 0.412 + 0.107 * cos(a)), 0.008, 0.014, tin, None, rx, 0, 6)
        z = group((-0.017, 0, 0.426), r=(0, 0.524 * i, 0))
        box((0, 0, 0.238), (0.181, 0.254, 0.226), graph, 0.023, z)
        for k in range(10):
            box((0, 0, 0.162 + k * 0.016), (0.191, 0.279, 0.006), steel, 0.002, z)
        box((0, 0, 0.356), (0.2, 0.281, 0.077), black, 0.021, z)
        box((0, 0, 0.386), (0.196, 0.279, 0.018), alu, 0.005, z)
        for j in [-1, 1]:
            rod((j * 0.071, -0.137, 0.156), (j * 0.071, -0.137, 0.356), 0.007, tin, z)
    # body
    tank(
        [
            (-0.265, 0.803, 0.012, 0.071),
            (-0.22, 0.84, 0.062, 0.105),
            (-0.011, 0.935, 0.124, 0.214),
            (0.198, 0.963, 0.139, 0.205),
            (0.34, 0.947, 0.112, 0.164),
            (0.411, 0.912, 0.054, 0.109),
            (0.41, 0.905, 0.015, 0.053),
        ],
        red,
    )
    tank(
        [
            (-0.92, 0.92, 0.008, 0.021),
            (-0.875, 0.902, 0.034, 0.093),
            (-0.644, 0.847, 0.07, 0.152),
            (-0.49, 0.78, 0.06, 0.153),
            (-0.245, 0.769, 0.049, 0.12),
            (-0.133, 0.786, 0.025, 0.081),
        ],
        red,
    )
    tank(
        [
            (-0.849, 0.932, 0.012, 0.081),
            (-0.756, 0.936, 0.037, 0.139),
            (-0.583, 0.896, 0.043, 0.147),
            (-0.523, 0.811, 0.049, 0.149),
            (-0.348, 0.802, 0.036, 0.143),
            (-0.219, 0.823, 0.026, 0.113),
            (-0.191, 0.844, 0.012, 0.074),
        ],
        rub,
    )
    box((-0.89, 0, 0.904), (0.024, 0.176, 0.019), tail, 0.009, r=(0, -0.24, 0))
    for i in [-1, 1]:
        pipe(
            [
                (-0.138, 0.144 * i, 0.903),
                (0.031, 0.204 * i, 0.948),
                (0.18, 0.204 * i, 0.982),
                (0.318, 0.164 * i, 0.992),
            ],
            0.007,
            wht,
        )
        for n in range(3):
            rod((0.055 + n * 0.037, -0.206 * i, 0.93), (0.033 + n * 0.037, -0.199 * i, 0.893), 0.007, black)
    cyl((0.177, 0, 1.095), 0.049, 0.012, steel)
    cyl((0.177, 0, 1.102), 0.032, 0.005, black)
    box((0.474, 0, 0.889), (0.122, 0.189, 0.111), graph, 0.033, r=(0, -0.35, 0))
    cyl((0.55, 0, 0.918), 0.107, 0.095, black, None, (0, 1.39, 0))
    cyl((0.601, 0, 0.927), 0.092, 0.014, steel, None, (0, 1.39, 0))
    ring((0.613, 0, 0.931), 0.082, 0.008, ice, None, (0, 1.39, 0))
    cyl((0.617, 0, 0.932), 0.068, 0.011, black, None, (0, 1.39, 0))
    for i in [-1, 1]:
        box((0.625, 0, 0.932 + i * 0.017), (0.008, 0.11, 0.009), ice, 0.003)
    rr = [
        (
            0.73 + (0.359 + 0.023 * cos(t * pi / 16)) * sin(a),
            0.093 * sin(t * pi / 16),
            0.339 + (0.359 + 0.023 * cos(t * pi / 16)) * cos(a),
        )
        for a in [-1.16 + 1.9 * j / 48 for j in range(49)]
        for t in range(-8, 9)
    ]
    fg = mesh("Front fender", rr, [(i, i + 1, i + 18, i + 17) for i in range(48 * 17) if i % 17 != 16], red)
    fg.modifiers.new("Skin", "SOLIDIFY").thickness = 0.008
    for i in (-1, 1):
        rod((0.48, i * 0.064, 0.607), (0.579, i * 0.098, 0.485), 0.012, graph)
    # tubular headers, silencer, turbo
    pipe(
        [(0.249, -0.042, 0.663), (0.301, -0.087, 0.602), (0.326, -0.161, 0.478), (0.296, -0.189, 0.403)],
        0.03,
        copper,
    )
    pipe(
        [
            (-0.266, -0.06, 0.676),
            (-0.322, -0.109, 0.591),
            (-0.298, -0.15, 0.342),
            (-0.08, -0.127, 0.208),
            (0.145, -0.133, 0.223),
            (0.219, -0.16, 0.302),
        ],
        0.029,
        copper,
    )
    pipe(
        [
            (0.214, -0.11, 0.33),
            (0.254, -0.117, 0.215),
            (0.17, -0.164, 0.151),
            (-0.226, -0.161, 0.16),
            (-0.451, -0.211, 0.234),
        ],
        0.034,
        steel,
    )
    rod((-0.336, -0.21, 0.186), (-0.811, -0.21, 0.422), 0.062, graph)
    for t in (0, 0.103, 0.81, 0.926):
        v = V((-0.475, 0, 0.236))
        p = V((-0.336, -0.21, 0.186)) + v * t
        rod(p, p + 0.064 * v, 0.065, tin)
    rod((-0.801, -0.21, 0.42), (-0.869, -0.21, 0.452), 0.045, black)
    before = set(S.objects.keys())
    pipe(
        [
            (0.312, -0.19, 0.34),
            (0.421, -0.147, 0.394),
            (0.355, -0.132, 0.657),
            (0.264, -0.088, 0.756),
            (0.071, -0.038, 0.747),
        ],
        0.029,
        steel,
    )
    tr = group((0.232, -0.213, 0.341), r=rx)
    cyl((0, 0, -0.051), 0.105, 0.103, steel, tr)
    ring(Z, 0.09, 0.036, alu, tr)
    ring((0, 0, 0.031), 0.067, 0.009, chrome, tr)
    cyl((0, 0, 0.01), 0.061, 0.021, black, tr)
    fan = group((0, 0, 0.025), tr)
    for k in range(11):
        a = tw * k / 11
        rod(
            (0.014 * sin(a), 0.014 * cos(a), 0.016),
            (0.056 * sin(a + 0.516), 0.056 * cos(a + 0.516), 0),
            0.006,
            brass if k == 0 else tin,
            fan,
        )
    cyl((0, 0, 0.04), 0.016, 0.014, brass, tr, r=Z, n=8)
    if not turbo:
        for o in list(S.objects):
            if o.name not in before:
                bpy.data.objects.remove(o, do_unlink=True)
        pipe([(0.296, -0.189, 0.403), (0.263, -0.186, 0.325), (0.214, -0.11, 0.33)], 0.03, copper)

    def position(s, u):
        front.rotation_euler.y = 8 * u - 4 * u * u if s == "brakes" else 0
        if s in ("reveal", "wheel_reveal"):
            rear.rotation_euler.y = 5 * u + (1.22 if s == "wheel_reveal" else 0)
        elif s == "drive":
            rear.rotation_euler.y = 0.89 + 2.18 * u
        else:
            rear.rotation_euler.y = 1.6 * u + 15.4 * u * u
        roller.rotation_euler.x = pi / 2
        roller.rotation_euler.y = -rear.rotation_euler.y * (0.335 / 0.14)
        if turbo:
            fan.rotation_euler.z = -u * 20
        if s == "bike":
            view((0.035, 0, 0.567), 2.18, 42 - 57 * ease(u), 11 + 6 * sin(pi * u), 59, 7)
        elif s == "brakes":
            view((0.685, -0.098, 0.385), 0.811 - 0.273 * ease(u), -21 + 32 * u, 10 + 4 * u, 65, 6)
        elif s == "drive":
            view((-0.627, -0.116, 0.377), 0.818 - 0.179 * ease(u), -21 + 29 * u, 8 + 6 * u, 57, 7)
        elif s == "wheel_reveal" and u < .135:
            # Match cut from the rim to the turbo impeller inside the silent opening.
            local = u / .135
            view((-0.685, -0.116, 0.39), 0.84 - 0.09 * ease(local), -19 + 16 * local, 10, 57, 7)
        elif s == "wheel_reveal" and u < .52:
            pull = ease((u - .245) / .275)
            view(pan((0.232, -0.2, 0.35), (0.116, 0, 0.603), pull),
                 mix(.407, 2.013, pull), 6 + 15 * pull, 7 + 12 * pull, 56, 5.6, 1.5 * pull)
        elif s in ("reveal", "wheel_reveal"):
            v = ease((u - 0.56) / 0.44)
            view(
                pan((0.116, 0, 0.603), (0.232, -0.2, 0.35), v),
                mix(1.93 + 0.16 * u, 0.384, v),
                44 - 44 * u,
                12 + 7 * sin(pi * u),
                56,
                5.6,
                3 * (1 - u),
            )
        else:
            v = ease((u - 0.42) / 0.53)
            view(
                pan((-0.699, -0.103, 0.413), (-0.055, 0, 0.577), v),
                mix(0.766, 2.036, v),
                -18 - 15 * v,
                8 + 12 * v,
                58,
                6,
            )

        return dict(rear_rad=rear.rotation_euler.y, roller_rad=roller.rotation_euler.y,
                    front_rad=front.rotation_euler.y)

    return position
