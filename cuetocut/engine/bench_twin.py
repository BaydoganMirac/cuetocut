"""Common-pin cutaway. All cameras and both banks use the same crank coordinate."""

from math import sin, cos, radians, pi
from bench_spec import TWIN_CAMERAS, bank_pose, valve_lift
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
    blue, ember, hot, ice, wht, copper, light, pipe, mix,
)


def head(bank, active):
    # Open the section through both ports. The seats remain stationary.
    box((0, .083, 1.01), (.409, .172, .118), red, .013, bank)
    box((0, .008, 1.083), (.404, .23, .029), graph, .006, bank)
    for x in (-.173, 0, .173):
        box((x, -.052, 1.009), (.063, .115, .116), steel, .005, bank)
    valves = []
    for side in (-1, 1):
        x = side * .085
        v = group((x, -.056, .951), bank)
        cyl((0, 0, .061), .009, .134, chrome, v)
        cyl((0, 0, 0), .051, .013, tin, v)
        cyl((0, 0, -.006), .044, .004, graph, v)
        sleeve((x, -.056, .963), .056, .047, .012, brass, bank)
        cyl((x, -.056, 1.051), .021, .04, steel, bank)
        valves.append(v)
        box((side*.19, -.079, 1.02), (.052, .112, .098), red, .008, bank)
        cyl((side*.19, -.14, 1.02), .017, .012, chrome, bank, rx, n=6)
    cyl((0, -.065, 1.111), .035, .061, tin, bank, n=6)
    cyl((0, -.065, 1.16), .023, .063, wht, bank)
    for i in range(4):
        ring((0, -.065, 1.143+.011*i), .024, .003, wht, bank, n=24)
    cyl((0, -.065, 1.202), .014, .03, chrome, bank)
    cyl((0, -.065, .95), .016, .035, wht, bank)
    cyl((0, -.065, .932), .005, .014, copper, bank)
    pipe([(.019, -.065, .951), (.019, -.065, .916), (.002, -.065, .916)], .003, tin, bank, False)
    if not active:
        return
    spark = pipe([(0, -.07, .927), (-.008, -.08, .921), (.002, -.07, .916)], .0035, ice, bank, False)
    flash = light((0, 0, 0), (0, 0, -1), .083, 0, (1, .27, .045))
    flash.parent = bank
    flash.location = (0, -.077, .934)
    # A fixed population of tracers moves through the inlet, follows the shrinking
    # clearance volume, then exits via the other port. No camera-space overlays.
    dots = []
    for i in range(100):
        radius = .142 * ((i+.5)/100)**.5
        x, y = radius*cos(i*2.4), radius*sin(i*2.4)
        mesh = cyl(Z, 1, 1.5, blue, bank, b=0, n=8)
        dots.append((mesh, x, y, ((i*37)%100 + .5)/100, ((i*67)%100 + .5)/100))

    def charge(deg, crown):
        inlet, exhaust = valve_lift(deg)
        for valve, lift in zip(valves, (inlet, exhaust)):
            valve.location.z = .951-lift
        age = deg - 360
        spark.hide_render = not 0 <= age < 10
        flash.data.energy = (7.2*(1-ease(age/56)) + .8*(1-ease(age/172))) if age >= 0 else 0
        for i, (dot, x, y, h, offset) in enumerate(dots):
            enter = (deg - 9 - 118*offset)/45
            leave = (deg - 550 - 116*offset)/46
            dot.hide_render = enter < 0 or leave >= 1
            if dot.hide_render:
                continue
            # Leave room for the electrodes at TDC and for the moving valves.
            upper = min(.944 - max(inlet, exhaust), .911 if abs(x)<.03 else .944)
            pos = (x+.005*sin(i+deg*.04), y-.006, mix(crown+.005, upper-.005, h))
            if enter < 1 or leave > 0:
                sign, f, lift = (-1, enter, inlet) if enter<1 else (1, 1-leave, exhaust)
                port = (sign*.115, -.065+y*.13, 1.044)
                seat = (sign*.117, -.065+y*.13, .953-.42*lift)
                edge = (sign*.144, -.065+y*.13, .944-lift)
                dot.location = (pan(port, seat, f*3) if f<1/3 else pan(seat, edge, f*3-1)
                                if f<2/3 else pan(edge, pos, ease(f*3-2)))
            else:
                dot.location = pos
            burned = age >= 3 + 18*(abs(x)/.15 + 1-h)
            dot.data.materials[0] = (copper if deg>540 else ember if i%3 else hot) if burned else blue
            s = (.0042+.0014*(i%3)) * (1 if not burned else 1.5)
            dot.scale = (s,s,s)
        return dict(inlet_lift=inlet, exhaust_lift=exhaust, flash=flash.data.energy,
                    charge_count=sum(not d[0].hide_render for d in dots))

    return charge


def direct(action, u, angle):
    f = ease(u)
    if action == "twin_joint":
        p = (.18*sin(angle), -.064, .41+.18*cos(angle))
        view(pan((0, -.04, .5), p, .48+.32*f), .85-.24*f, 19-35*f, 7, 62, 10)
    elif action == "twin_bore":
        view(pan((.54, .02, .95), (.607, .02, 1.017), f), .81-.095*f, -6+13*f, 4-8*f, 72, 10)
    elif action == "twin_link":
        view(pan((.46, 0, .89), (.32, 0, .72), f), 1.09+.24*f, 10-16*f, 4, 64, 11)
    elif action == "twin_reveal":
        view(pan((.55, .015, .96), (0, 0, .78), f), .92+1.37*f, -6+12*f, 5, 62, 10)
    else:
        view((0, 0, .78), 2.32-.15*f, -9+17*f, 7-5*f, 65, 12)


def twin():
    studio()
    hub = group((0, 0, 0.41))
    wheel = group(Z, hub)
    cyl((0, 0.23, 0), 0.334, 0.082, graph, hub, rx)
    ring((0, 0.18, 0), 0.305, 0.016, steel, hub, rx)
    cyl((0, 0.145, 0), 0.26, 0.054, steel, wheel, rx)
    cyl((0, 0, 0), 0.05, 0.42, tin, wheel, rx)
    cyl((0, -0.225, 0), 0.035, 0.03, brass, wheel, rx, n=6)
    rod((0, 0.115, 0), (0, 0.115, 0.18), 0.019, graph, wheel)
    cyl((0, 0, 0.18), 0.043, 0.284, brass, wheel, rx)
    cyl((0, -.15, .18), .03, .023, brass, wheel, rx)
    cyl((0, -.163, .18), .011, .005, graph, wheel, rx, n=6)
    box((0, 0.219, -0.197), (0.52, 0.164, 0.354), graph, 0.027, hub)
    box((0, 0.183, -0.36), (0.84, 0.61, 0.09), black, 0.023, hub)
    banks = []
    for sign in (-1, 1):
        a = sign * pi / 4
        bank = group(Z, hub, r=(0, a, 0))
        for side in (-1, 1):
            box((side * 0.177, 0, 0.708), (0.026, 0.24, 0.521), steel, 0.007, bank)
            for i in range(11):
                box((side * 0.19, 0, 0.495 + 0.043 * i), (0.063, 0.289, 0.01), alu, 0.002, bank)
            rod((side * 0.197, 0.048, 0.461), (side * 0.197, 0.048, 0.973), 0.012, brass, bank)
        box((0, 0.181, 0.706), (0.339, 0.036, 0.501), graph, 0.01, bank)
        actuator = head(bank, sign > 0)
        if actuator:
            animate_charge = actuator
        piston = group(Z, bank)
        cyl(Z, 0.16, 0.173, alu, piston)
        for z in (0.036, 0.063):
            ring((0, 0, z), 0.157, 0.006, black, piston)
        cyl((0, -0.151, 0), 0.044, 0.023, steel, piston, rx)
        arm = group(Z, bank)
        for y in ((-.071, .071) if sign < 0 else (0.,)):
            # Forked left big end straddles the right blade on a single journal.
            alloy = tin if sign < 0 else copper
            sleeve((0, y, 0), .076, .044, .046, alloy, arm, rx)
            sleeve((0, y-.024, 0), .064, .046, .006, steel, arm, rx)
            box((0, y, .195), (.068, .041, .27), alloy, .008, arm)
            rod((0, y, .31), (0, 0, .50), .021, alloy, arm)
            box((0, y-.021, .185), (.027, .005, .16), graph, .002, arm)
        box((0, 0, .552), (.058, .056, .169), alloy, .009, arm)
        banks.append((sign>0, piston, arm))

    def position(action, u, shot):
        timed = action in TWIN_CAMERAS
        deg = mix(shot["start_deg"], shot["end_deg"], u) if timed else -405+360*u
        angle = radians(deg+45)
        wheel.rotation_euler.y = angle
        readings = dict(crank_deg=deg)
        for right, piston, arm in banks:
            x, z, rotation, height = bank_pose(deg, right)
            piston.location.z = height
            arm.location = (x, 0, z)
            arm.rotation_euler.y = rotation
            readings["right_gap" if right else "left_gap"] = .951-height-.0865
            if right:
                readings.update(animate_charge(deg, height+.0865))
        if timed:
            direct(action, u, angle)
            return readings
        close = action == "crank"
        view(
            pan((0, 0, 0.758), (0, -0.03, 0.456), ease(u) if close else 0),
            2.128 - 1.173 * ease(u) if close else 2.14,
            -14 + 24 * u,
            11 - 5 * u,
            60,
            7,
        )
        return readings

    return position
