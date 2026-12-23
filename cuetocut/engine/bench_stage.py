"""Blender-only solid modeling primitives and shared product stage."""

import bpy
from math import sin, cos, pi, radians as rad
from mathutils import Vector, Quaternion

PAINT = bpy.context.scene["paint"]
direction = [0, 0, 1]
S = bpy.context.scene
link = S.collection.objects.link
V = Vector
tw = 2 * pi


def mat(name, c, metal=0, rough=0.36, light=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bs = m.node_tree.nodes.get("Principled BSDF")
    col = tuple((int(c[i : i + 2], 16) / 255) ** 2.2 for i in (0, 2, 4)) + (1,)
    for k, v in [
        ("Base Color", col),
        ("Roughness", rough),
        ("Metallic", metal),
        ("Emission Color", col),
        ("Emission Strength", light),
    ]:
        bs.inputs[k].default_value = v
    if name == "rosso":
        bs.inputs["Coat Weight"].default_value = 0.55
    return m


rub = mat("Tire", "24272C", 0, 0.61)
black = mat("Ebony", "10141D", 0.25, 0.27)
graph = mat("graphite", "3A4153", 0.67, 0.33)
tin = mat("Ti", "B7C3CD", 0.85, 0.26)
steel = mat("steel", "626A77", 0.86, 0.28)
chrome = mat("polished", "CFDBEE", 0.94, 0.16)
alu = mat("silk", "CECFD0", 0.64, 0.32)
brass = mat("brass", "F9AC42", 0.82, 0.26)
copper = mat("copper", "E06836", 0.75, 0.29)
red = mat("rosso", PAINT, 0.38, 0.23)
hot = mat("heat", "FF4008", 0.28, 0.26, 1.7)
ember = mat("burn", "FF8C19", 0.14, 0.3, 4.2)
blue = mat("intake", "14CAFF", 0.19, 0.22, 3.5)
aqua = mat("Cerulean", "038FCC", 0.58, 0.25)
ice = mat("LED", "D6F5FF", 0.15, 0.12, 7)
tail = mat("tail", "FF0510", 0.2, 0.1, 6)
ground = mat("slate", "191E29", 0.28, 0.33)
wall = mat("backdrop", "141D2A", 0.02, 0.67)
ticks = mat("dots", "496E8C", 0.58, 0.3, 0.4)
wht = mat("ivory", "EBF4F5", 0.15, 0.32)
X = (0, 1, 0)
Y = (1, 0, 0)
Z = (0, 0, 0)
rx = (pi / 2, 0, 0)
ry = (0, pi / 2, 0)


def obj(name, m, p, parent=None, r=Z):
    o = bpy.data.objects.new(name, m)
    link(o)
    if parent:
        o.parent = parent
    o.location = p
    o.rotation_euler = r
    return o


def group(p=Z, par=None, r=Z):
    return obj("pivot", None, p, par, r)


def mesh(n, vs, faces, m, p=Z, par=None, r=Z, smooth=True):
    me = bpy.data.meshes.new(n)
    me.from_pydata(vs, [], faces)
    me.update()
    if smooth:
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.materials.append(m)
    return obj(n, me, p, par, r)


def bevel(o, b=0.003, segs=3):
    if b:
        mod = o.modifiers.new("Edge", "BEVEL")
        mod.width = b
        mod.segments = segs
        mod.harden_normals = True
    return o


def box(p, d, m, b=0.004, par=None, r=Z):
    a, c, e = [v * 0.5 for v in d]
    vs = [(i * a, j * c, k * e) for k in [-1, 1] for j in [-1, 1] for i in [-1, 1]]
    fs = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (1, 3, 7, 5), (3, 2, 6, 7), (2, 0, 4, 6)]
    return bevel(mesh("Block", vs, fs, m, p, par, r, False), b, 4)


def loft(name, rings, m, p=Z, par=None, r=Z, cyclic=False, caps=False):
    N = len(rings[0])
    L = len(rings)
    fs = []
    for j in range(L if cyclic else L - 1):
        for i in range(N):
            a, b = j * N, (j + 1) % L * N
            fs.append((a + i, a + (i + 1) % N, b + (i + 1) % N, b + i))
    if caps:
        fs += [tuple(reversed(range(N))), tuple(range((L - 1) * N, L * N))]
    return mesh(name, [v for row in rings for v in row], fs, m, p, par, r)


def lathe(p, prof, m, par=None, r=Z, n=64, closed=False):
    return loft(
        "Turned",
        [[(R * cos(t * tw / n), R * sin(t * tw / n), z) for t in range(n)] for R, z in prof],
        m,
        p,
        par,
        r,
        closed,
        not closed,
    )


def cyl(p, R, h, m, par=None, r=Z, b=0.001, n=48):
    o = lathe(p, [(R, -h / 2), (R, h / 2)], m, par, r, n)
    for f in o.data.polygons:
        f.use_smooth = False if f.index >= n or n < 16 else True
    return bevel(o, b, 2)


def ring(p, R, w, m, par=None, r=Z, n=64, s=12):
    return lathe(p, [(R + w * cos(t * tw / s), w * sin(t * tw / s)) for t in range(s)], m, par, r, n, True)


def sleeve(p, R, inner, h, m, par=None, r=Z, n=64):
    d = h / 2
    b = min((R - inner) / 4, h / 4, 0.003)
    return lathe(
        p,
        [
            (R - b, -d),
            (R, -d + b),
            (R, d - b),
            (R - b, d),
            (inner + b, d),
            (inner, d - b),
            (inner, -d + b),
            (inner + b, -d),
        ],
        m,
        par,
        r,
        n,
        True,
    )


def ball(p, d, m, par=None, r=Z):
    o = lathe(p, [(cos(i * pi / 18), sin(i * pi / 18)) for i in range(-9, 10)], m, par, r, 32)
    o.scale = d
    return o


def rod(a, b, w, m, par=None, n=32):
    v = V(b) - V(a)
    o = cyl((V(b) + V(a)) * 0.5, w, v.length, m, par, b=min(w / 4, 0.0015), n=n)
    o.rotation_euler = v.to_track_quat("Z", "Y").to_euler()
    return o


def pipe(points, w, m, par=None, soft=True):
    cu = bpy.data.curves.new("Tube", "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 10
    cu.bevel_depth = w
    cu.bevel_resolution = 3
    cu.use_fill_caps = True
    sp = cu.splines.new("BEZIER" if soft else "POLY")
    if soft:
        sp.bezier_points.add(len(points) - 1)
        for a, b in zip(sp.bezier_points, points):
            a.co = b
            a.handle_left_type = a.handle_right_type = "AUTO"
    else:
        sp.points.add(len(points) - 1)
        for a, b in zip(sp.points, points):
            a.co = (*b, 1)
    cu.materials.append(m)
    return obj("Tube", cu, Z, par)


def light(p, t, size, power, c=(1, 1, 1), d=None):
    l = bpy.data.lights.new("Softbox", "AREA")
    l.energy = power
    l.color = c
    l.shape = "RECTANGLE"
    l.size = size
    l.size_y = d or size
    o = obj("Lamp", l, p)
    o.rotation_euler = (V(t) - V(p)).to_track_quat("-Z", "Y").to_euler()
    return o


def studio(*, cutaway=False):
    box((0, 0, -0.056), (42, 42, 0.11), ground, 0)
    cyl((0, 0, -0.017), 1.54, 0.04, graph, None, b=0.012, n=160)
    for r, w, m in [(1.26, 0.003, steel), (1.43, 0.002, ice), (1.448, 0.004, black), (1.521, 0.006, graph)]:
        ring((0, 0, 0.003), r, w, m, n=160)
    for i in range(48):
        a = tw * i / 48
        box(
            (1.235 * sin(a), 1.235 * cos(a), 0.004),
            (0.004, 0.041 if i % 4 == 0 else 0.021, 0.002),
            ticks,
            0,
            r=(0, 0, -a),
        )
    for k in range(24):
        a = k * tw / 24
        par = group((5 * sin(a), 5 * cos(a), 0), r=(0, 0, -a))
        box((0, 0.06, 3), (1.33, 0.11, 6), wall, 0.02, par)
        if not cutaway and k % 4 in (0, 1):
            box((-0.57, -0.05, 1.8), (0.025, 0.025, 3.6), ticks, 0, par)
        box((0, -0.01, 0.235), (1.3, 0.023, 0.018), ticks, 0, par)
    light((-2.3, -2.6, 4.8), (0, 0, 0.5), 3.2, 480, (1, 0.9, 0.83), 1.24)
    light((0.9, 2.1, 3), (0, 0, 0.6), 3.1, 650, (0.55, 0.79, 1), 0.46)
    light((2.5, -1.6, 1.8), (0, 0, 0.5), 0.42, 175, (0.67, 0.83, 1), 2.3)
    light((-2.4, 1, 1.4), (0, 0, 0.63), 0.37, 220, (1, 0.15, 0.045), 2.1)
    light((0, -4, 1.2), (0, 0, 0.6), 2.8, 90, (0.83, 0.93, 1), 1)
    light((0, 2, 2), (0, 5, 1.45), 4, 75 if cutaway else 260, (0.15, 0.47, 1), 1)
    if cutaway:
        light((-1.5, -.8, 1.3), (0, 0, .55), .5, 56, (.16, .71, 1), 1.6)


S.world = bpy.data.worlds.new("Midnight")
S.world.use_nodes = True
S.world.node_tree.nodes["Background"].inputs[0].default_value = (0.12, 0.16, 0.23, 1)
S.world.node_tree.nodes["Background"].inputs[1].default_value = 0.38
cam = obj("Camera", bpy.data.cameras.new("Lens"), (0, -4, 1))
S.camera = cam
cam.data.sensor_fit = "HORIZONTAL"
cam.data.sensor_width = 36
cam.data.clip_start = 0.007


def view(t, width, az, el, mm=56, blur=0, roll=0):
    az += direction[0]
    el += direction[1]
    width *= direction[2]
    a = rad(az)
    e = rad(el)
    dist = width * mm / 36
    v = V((sin(a) * cos(e), -cos(a) * cos(e), sin(e)))
    cam.location = V(t) + v * dist
    cam.rotation_euler = ((-v).to_track_quat("-Z", "Y") @ Quaternion((0, 0, 1), rad(roll))).to_euler()
    cam.data.lens = mm
    cam.data.dof.use_dof = blur > 0
    cam.data.dof.focus_distance = dist
    cam.data.dof.aperture_fstop = blur if blur else 8


def ease(x):
    x = max(0, min(1, x))
    return x * x * (3 - 2 * x)


def mix(a, b, u):
    return a + (b - a) * u


def pan(a, b, u):
    return V(a).lerp(V(b), u)
