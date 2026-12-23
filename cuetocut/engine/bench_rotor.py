"""Exhaust and intake impellers on the same rotating shaft."""

from bench_stage import (
    S,
    V,
    Z,
    ball,
    bevel,
    black,
    blue,
    box,
    brass,
    chrome,
    copper,
    cos,
    cyl,
    ease,
    graph,
    group,
    hot,
    lathe,
    light,
    loft,
    mat,
    mesh,
    mix,
    pan,
    pi,
    pipe,
    ring,
    rod,
    ry,
    sin,
    steel,
    studio,
    ticks,
    tin,
    tw,
    view,
)

from bench_spec import SHAFT_SPEED

seconds = [5]
start_phase = [0.]


def rotor():
    studio()
    S.view_settings.exposure = -0.55
    gas = mat("Tangerine", "FF5508", 0.11, 0.26, 2.8)
    fresh = mat("Charge", "009BFF", 0.15, 0.2, 3.4)
    impeller = mat("Spun", "64768F", 0.78, 0.28)
    lava = mat("Spun hot", "A55334", 0.82, 0.27)
    witness = mat("Rotor index", "FFDB58", 0.36, 0.29, 1.15)
    a0 = group((0, 0, 1.06))
    hub = group(Z, a0)
    particles = []
    closed_outlet, section = [], []
    outlet_lanes = {}

    def diffuser(cc):
        # Section through the cold passage. Leave an actual open half-shell
        # and two cut edges so the flow can be inspected without occlusion.
        lining = mat("Diffuser lining", "08203A", 0.34, 0.4)
        def edge(v, a):
            radius = .075 + .026 * ease(v)
            return (cc + radius * cos(a), -.50 + radius * sin(a), .30 + .60 * v)

        vertices = [edge(j / 24, k * pi / 32) for j in range(25) for k in range(33)]
        faces = [(n, n + 1, n + 34, n + 33) for n in range(24 * 33) if n % 33 != 32]
        shell = mesh("Sectioned diffuser", vertices, faces, lining, Z, a0)
        shell.modifiers.new("Casing", "SOLIDIFY").thickness = .009
        section.append(shell)
        section.append(pipe([(cc, 0, .369), (cc, -.27, .369), (cc, -.418, .325)], .072, tin, a0))
        for a in (0, pi):
            section.append(pipe([edge(j / 24, a) for j in range(25)], .007, tin, a0, False))
        for z in (0, .045, .93, 1):
            section.append(pipe([edge(z, k * pi / 32) for k in range(33)], .007, steel, a0, False))
        for sign in (-1, 1):
            for k in range(13):
                x, y, z = edge(k / 12, 0 if sign == 1 else pi)
                section.append(rod((x, y, z), (x + sign * (.024 if k % 3 == 0 else .013), y, z),
                                   .0025, blue, a0, 8))

    def blades(side, parent):
        for k in range(11):
            ang = tw * k / 11
            vs = []
            faces = []
            # Independent cambered blades on a solid tapered hub
            for j in range(19):
                t = j / 18
                for b in (0, 0.25, 0.5, 0.75, 1):
                    x = side * (0.329 + 0.196 * t - 0.019 * sin(pi * b) * sin(t * pi))
                    r = 0.044 + 0.119 * (1 - t) ** 2 + b * (0.092 - 0.031 * t)
                    a = ang + side * (t * 0.73 + 0.225 * b + 0.175 * sin(pi * t) + 0.14 * b * sin(pi * t))
                    vs.append((x, r * cos(a), r * sin(a)))
            for j in range(18):
                for h in range(4):
                    n = j * 5 + h
                    faces.append((n, n + 1, n + 6, n + 5))
            # One contrasting blade per wheel makes rotation legible against the fixed housing.
            finish = witness if k == 0 else impeller if side == 1 else lava
            blade = mesh("Curved blade", vs, faces, finish, Z, parent)
            blade.modifiers.new("Sheet", "SOLIDIFY").thickness = 0.008
            bevel(blade, 0.002)

    def scroll(side):
        # cutaway annular volute with a tangential neck at the top
        col = hot if side == -1 else blue
        base = copper if side == -1 else tin
        cc = 0.37 * side

        def vol(t, q, d=0):
            r = 0.058 + 0.076 * t + d
            a = pi / 2 + tw * t
            R = 0.258 + r * (0.83 + cos(q))
            return (cc + r * sin(q), R * cos(a), R * sin(a))

        cells = [[vol(i / 120, k * tw / 28) for k in range(28)] for i in range(121)]
        rows = cells[42:]
        # closed ends, back and underside left in place; accent the cut edges
        loft("Scroll", rows, base, Z, a0, caps=True)
        for i in [42, 120]:
            p = cells[i]
            pipe(p + [p[0]], 0.007, graph, a0, False)
        for s in (1, -1):
            pipe([vol(i / 120, pi / 2 * s, 0.0025) for i in range(42, 121)], 0.004, steel, a0, False)
            for j in [1, 2]:
                pipe(
                    [vol(i / 120, s * (pi / 2 - j * 0.09), 0.001) for i in range(42, 121)],
                    0.002,
                    graph,
                    a0,
                    False,
                )
        pipe([vol(i / 120, pi, 0.001) for i in range(42, 121)], 0.007, col, a0, False)
        neck = pipe(
            [(cc, 0, 0.369), (cc, -0.26, 0.369), (cc, -0.43, 0.42), (cc, -0.5, 0.63), (cc, -0.5, 0.88)],
            0.105,
            base,
            a0,
        )
        if side == 1:
            closed_outlet.append(neck)
            diffuser(cc)
        for z, w, h, m in [
            (0.615, 0.109, 0.036, steel),
            (0.678, 0.121, 0.043, graph),
            (0.722, 0.11, 0.016, col),
            (0.744, 0.117, 0.021, tin),
            (0.816, 0.108, 0.024, steel),
            (0.872, 0.126, 0.036, graph),
        ]:
            band = cyl((cc, -0.5, z), w, h, m, a0)
            if side == 1:
                closed_outlet.append(band)
        # bearing wall, compressor backplate and open inducer
        cyl((side * 0.277, 0, 0), 0.281, 0.052, graph, a0, ry)
        cyl((side * 0.308, 0, 0), 0.255, 0.022, steel, a0, ry)
        for r, w, m in [(0.274, 0.008, tin), (0.247, 0.004, col), (0.175, 0.003, black)]:
            ring((side * 0.322, 0, 0), r, w, m, a0, ry)
        for k in range(12):
            a = k * tw / 12
            cyl((side * 0.313, 0.264 * cos(a), 0.264 * sin(a)), 0.013, 0.026, tin, a0, ry, 0.002, 6)
        cyl((side * 0.325, 0, 0), 0.252, 0.013, base, hub, ry)
        lathe(
            (side * 0.329, 0, 0),
            [(0.172, 0), (0.13, 0.03), (0.079, 0.107), (0.05, 0.168), (0.044, 0.202)],
            base,
            hub,
            (0, pi / 2 * side, 0),
        )
        blades(side, hub)
        cyl((side * 0.535, 0, 0), 0.038, 0.039, chrome, hub, ry, 0.004, 8)
        cyl((side * 0.562, 0, 0), 0.021, 0.018, graph, hub, ry, 0.002, 6)
        ring((side * 0.324, 0, 0), 0.256, 0.007, col, a0, ry)
        # fine guide marks on rotor
        for k in range(5):
            ring((side * 0.315, 0, 0), 0.234 - 0.006 * k, 0.0015, graph, a0, ry)
        for i in range(7):
            a = i * tw / 7

            def flow(f, a=a, side=side):
                # The cold impeller draws in air axially, the turbine discharges axially.
                if side == -1:
                    f = 1 - f
                t = f % 1
                if t < 0.48:
                    b = t / 0.48
                    x = 0.98 - 0.458 * b
                    r = 0.065 + 0.017 * b
                    th = a + 0.4 * b
                elif t < 0.73:
                    b = (t - 0.48) / 0.25
                    x = 0.522 - 0.151 * b
                    r = 0.082 + 0.2 * b
                    th = a + 0.4 + 1.2 * b
                else:
                    b = (t - 0.73) / 0.27
                    x = 0.371 + 0.012 * cos(a)
                    th = a + 1.6
                    return (
                        side * x,
                        mix(0.282 * cos(th), -0.44 + 0.024 * cos(a), b),
                        mix(0.282 * sin(th), 0.31 + 0.022 * sin(a), b),
                    )
                return (side * x, r * cos(th), r * sin(th))

            for k in range(5):
                ob = ball(Z, (0.009, 0.009, 0.02), fresh if side == 1 else gas, a0)
                particles.append((ob, flow, k / 5 + i * 0.024, side, False))
        # particles through the curved top neck
        for i in range(3):
            for j in range(10):
                o = ball(Z, (0.012, 0.012, 0.022), fresh if side == 1 else gas, a0)

                def path(f, side=side, i=i):
                    if side == 1:
                        f = 1 - f
                    t = f % 1
                    return (
                        side * 0.369 + (i - 1) * 0.033,
                        -0.5 - 0.116 * sin(t * pi / 2) + 0.023 * cos(i * 2),
                        0.89 - 0.585 * t,
                    )

                particles.append((o, path, j / 10 + i * 0.037, side, True))
                if side == 1:
                    o.name = f"Discharge-{i}-{j}"
                    outlet_lanes[o] = i - 1

    scroll(-1)
    scroll(1)
    cyl(Z, 0.049, 0.86, chrome, hub, ry)
    for j in [-1, 1]:
        for x, r, h, m in [
            (0.253, 0.156, 0.063, black),
            (0.207, 0.13, 0.028, brass),
            (0.194, 0.105, 0.019, tin),
            (0.165, 0.093, 0.036, graph),
            (0.118, 0.066, 0.019, brass),
            (0.08, 0.057, 0.009, steel),
        ]:
            cyl((x * j, 0, 0), r, h, m, a0, ry)
        for i in range(6):
            a = tw * i / 6
            rod(
                (j * 0.144, 0.067 * sin(a), 0.067 * cos(a)),
                (j * 0.224, 0.067 * sin(a), 0.067 * cos(a)),
                0.012,
                tin,
                a0,
            )
    rod((-0.108, -0.049, 0), (0.108, -0.049, 0), 0.015, witness, hub)
    # polished plinth behind the mechanism
    for j in [-1, 1]:
        box((0.228 * j, 0.077, -0.535), (0.077, 0.12, 0.98), graph, 0.012, a0)
        box((0.228 * j, 0.01, -0.634), (0.022, 0.006, 0.667), ticks, 0.002, a0)
    box((0, 0.069, -1.03), (0.92, 0.61, 0.058), black, 0.018, a0)
    light((-0.85, -0.44, 1.12), (-0.4, 0, 1.05), 0.36, 3, (1, 0.12, 0.011))
    light((0.96, -0.47, 1.15), (0.4, 0, 1.06), 0.32, 4, (0.06, 0.46, 1))

    def position(action, u):
        s = {"turbine": 1, "shaft": 2, "compressor": 3, "lag": 4}[action]
        t = u * seconds[0]
        v = ease(u)
        section_view = s == 3 and .285 <= u < .785
        for part in closed_outlet:
            part.hide_render = section_view
        for part in section:
            part.hide_render = not section_view
        if s == 1:
            view(
                pan((-0.406, -0.044, 1.195), (-0.342, -0.067, 1.062), v),
                mix(0.958, 0.716, v),
                -66 + 37 * u,
                18 - 12 * u,
                64,
                5.6,
                -5 + 6 * u,
            )
        if s == 2:
            view(
                pan((-0.294, -0.056, 1.06), (0.252, -0.071, 1.095), v),
                1.24 + 0.51 * sin(pi * u),
                -23 + 47 * u,
                7 + 9 * sin(pi * u),
                62,
                6,
                4 - 8 * u,
            )
        if s == 3:
            # Keep the entire intake path in profile until fresh air reaches the hub.
            if section_view:
                lift = ease((u - .285) / .5)
                view((.37, -.5, 1.62 + .075 * lift), .49 - .035 * lift,
                     -5 + 9 * lift, 1, 65, 0, 0)
            elif u < .285:
                view((.602 - .04 * v, 0, 1.075), 1.16 - .33 * v, 35 + 17 * v, 8, 61, 6, 0)
            else:
                widen = ease((u - .785) / .215)
                view((.034, -.075, 1.13), 1.76 + .13 * widen, 24 - 8 * widen, 18 + 4 * widen, 61, 6, -4)
        if s == 4:
            sweep = ease((u - 0.64) / 0.36)
            view(
                pan((0, -0.03, 1.119), (0.383, -0.021, 1.094), sweep),
                mix(1.54, 0.645, sweep),
                14 + 50 * sweep,
                12 - 7 * sweep,
                62,
                5.6,
                5 * sweep,
            )
        # cap apparent angular velocity below the strobing limit
        spin = t * SHAFT_SPEED
        if s == 1:
            spin = t * (1.3 + (SHAFT_SPEED - 1.3) * u)
        if s == 4:
            spin = seconds[0] * (0.28 * u + 2.65 * u * u) - 1.42
        hub.rotation_euler.x = spin + start_phase[0]
        # Integrate a ramp in gas velocity so the tracer never jumps when the load changes.
        # The exhaust pulse precedes spool-up. Compressor discharge builds afterwards.
        flow_clock = {-1: 0.32 * spin, 1: 0.32 * spin}
        pulse = {-1: 1, 1: 1}
        if s == 4:
            for side, start, span in ((-1, .02, .28), (1, .32, .44)):
                x = max(0., min(1., (u - start) / span))
                integral = span * (x**3 - .5*x**4) + max(0., u - start - span)
                flow_clock[side] = seconds[0] * (.27*u + 1.07*integral)
                pulse[side] = .48 + .62*ease(x)
        for o, fn, offset, side, neck in particles:
            rate = flow_clock[side]
            if section_view and side == 1 and neck:
                # Equal injection intervals with a continuously decreasing axial
                # velocity. The same tracers get closer together, never smaller.
                travel = (rate * .47 - .575) * 1.55
                f = (offset + travel) % 1
                h = f * (1.68 - .68 * f)
                lane = outlet_lanes[o]
                o.location = (.37 + lane * (.039 + .011 * h), -.517, .30 + .60 * h)
                size = .0118 * min(ease(f / .045), ease((1 - f) / .045), ease((travel + .03 - f) / .025))
                o.scale = (size,) * 3
                continue
            f = (offset + rate * 0.47) % 1
            o.location = fn(f)
            o.rotation_euler = (V(fn(f + 0.001)) - V(fn(f - 0.001))).to_track_quat("Z", "Y").to_euler()
            fac = min(ease(f / 0.07), ease((1 - f) / 0.09)) * (0.28 if s == 1 and side == 1 else 1)
            if s == 3 and side == 1:
                # Introduce a front of fresh tracers at the open inlet. Let it reach
                # the impeller before any tracer appears in the discharge passage.
                fac *= ease((rate * .47 + .04 - f - int(neck)) / .036)
            # A single larger point in each run makes its travel easier to follow.
            size = (1.65 if 0.4 <= offset < 0.412 else 1) * pulse[side]
            o.scale = (
                0.009 * fac * size,
                0.009 * fac * size,
                (0.018 + 0.009 * ease((u - 0.5) / 0.35) if s == 4 else 0.019) * fac * size,
            )

        return dict(shaft_rad=hub.rotation_euler.x, exhaust_cycles=.47 * flow_clock[-1],
                    fresh_cycles=.47 * flow_clock[1])

    return position
