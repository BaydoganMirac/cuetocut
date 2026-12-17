"""Self-contained Blender entry point. Only numeric transforms and local geometry are animated."""
import json
from pathlib import Path
from math import atan2, cos, pi, radians, sin, sqrt, tau
import sys

PHASES = ("intake", "compression", "power", "exhaust")
FOCUS = ("assembly", "contact", "travel", "reveal")


def validate(plan):
    if (set(plan) != {"action", "focus", "side"} or plan["focus"] not in FOCUS or
            plan["action"] not in (*PHASES, "mesh_gears", "slider_crank", "pendulum") or
            plan["side"] not in (-1, 1)):
        raise ValueError("Geçersiz 3B sahne.")


def linkage(angle):
    x, z = .85*sin(angle), .85*cos(angle)
    return x, z, z + sqrt(2.75**2 - x*x)


def material(name, color, metal=0, rough=.3, glow=0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if glow:
        shader.inputs["Emission Color"].default_value = (*color, 1)
        shader.inputs["Emission Strength"].default_value = glow
    return m


def finish(obj, mat, parent=None, bevel=0):
    obj.data.materials.append(mat)
    obj.parent = parent
    if bevel:
        edge = obj.modifiers.new("Machined chamfer", "BEVEL")
        edge.width, edge.segments = bevel, 3
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    return obj


def group(location=(0, 0, 0)):
    obj = bpy.data.objects.new("Joint", None)
    bpy.context.collection.objects.link(obj)
    obj.location = location
    return obj


def disc(loc, radius, depth, mat, parent=None, face=False, bevel=.022, sides=64):
    bpy.ops.mesh.primitive_cylinder_add(vertices=sides, radius=radius, depth=depth,
        location=loc, rotation=(pi/2 if face else 0, 0, 0))
    obj = bpy.context.object
    for poly in obj.data.polygons:
        poly.use_smooth = len(poly.vertices) == 4
    return finish(obj, mat, parent, bevel)


def bar(loc, size, mat, parent=None, bevel=.025):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
    obj = bpy.context.object
    obj.dimensions = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(obj, mat, parent, bevel)


def shell(profile, depth, loc, mat, parent=None, bevel=.017):
    # Extrude a closed outline, including the open-faced sleeves and gear teeth.
    n = len(profile)
    points = [(x, y, z) for y in (-depth/2, depth/2) for x, z in profile]
    faces = [tuple(range(n)), tuple(reversed(range(n, 2*n)))]
    faces += [(i, n+i, n+(i+1)%n, (i+1)%n) for i in range(n)]
    mesh = bpy.data.meshes.new("Profile")
    mesh.from_pydata(points, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("Part", mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = loc
    return finish(obj, mat, parent, bevel)


def sleeve(z, r, outer, height, mat, x=0):
    profile = [(v*cos(pi*j/48), v*sin(pi*j/48)) for v, steps in
               ((outer, range(49)), (r, range(48, -1, -1))) for j in steps]
    obj = shell(profile, height, (x, 0, z), mat, bevel=.012)
    obj.rotation_euler.x = -pi/2


def light(location, color, power, width, target=(0, 0, 2)):
    bpy.ops.object.light_add(type="AREA", location=location)
    obj = bpy.context.object
    obj.data.shape, obj.data.size, obj.data.size_y = "RECTANGLE", width, 6
    obj.data.color, obj.data.energy = color, power
    obj.rotation_euler = (Vector(target)-obj.location).to_track_quat("-Z", "Y").to_euler()
    return obj


def gears():
    wheels = []
    for number, (count, radius, x, z, mat) in enumerate(((16, .64, -.48, 2.8314, brass),
                                                        (32, 1.28, .48, 1.1686, steel))):
        part = group((x, 0, z))
        wheels.append(part)
        contour = []
        for i in range(count):
            for u, dr in ((-.5, -.1), (-.32, -.1), (-.155, .078), (.155, .078), (.32, -.1)):
                a = tau*(i+u)/count
                contour.append(((radius+dr)*cos(a), (radius+dr)*sin(a)))
        shell(contour, .36, (0, 0, 0), mat, part, .012)
        disc((0,-.19,0), radius*.71, .05, ink, part, True)
        disc((0,-.22,0), radius*.64, .07, mat, part, True)
        for i in range(6):
            a = i*tau/6
            disc((radius*.47*cos(a),-.254,radius*.47*sin(a)), .1*radius, .02,
                 aqua if not i else ink, part, True, .006)
        disc((x,-.29,z), .22, .23, steel, face=True)
        disc((x,-.415,z), .135, .06, ink, face=True, sides=6)

    def move(t):
        wheels[0].rotation_euler.y = pi/3 + tau*t
        wheels[1].rotation_euler.y = pi/3 + pi/32 - pi*t
    return move, (2, 2.28, 4.6)


def pendulum():
    pivot = group((0, 0, 3.7))
    disc((0, 0, -1.43), .045, 2.86, steel, pivot)
    disc((0, 0, -2.86), .39, .38, brass, pivot, True, .12)
    disc((0, -.20, -2.86), .21, .035, ink, pivot, True)
    disc((0, -.23, -2.86), .09, .035, aqua, pivot, True)
    disc((0, -.12, 3.7), .21, .5, steel, face=True)
    disc((0, -.4, 3.7), .12, .07, brass, face=True, sides=6)
    for i in range(-16, 17):
        a = i*.03
        tick = bar((3.45*sin(a), .36, 3.7-3.45*cos(a)), (.025,.04,.19 if i%4==0 else .08),
                   steel if i else aqua, bevel=.006)
        tick.rotation_euler.y = -a

    def move(t):
        pivot.rotation_euler.y = .45*cos(tau*t)
    return move, (2, 2.15, 4.3)


def chamber(phase):
    sleeve(3.02, 1.01, 1.18, 2.84, ink)
    sleeve(3.02, .985, 1.02, 2.84, material("Bore",(.075,.107,.14),.55,.42))
    for i in range(10):
        sleeve(2.3+i*.213, 1.17, 1.36, .08, steel)
    valves = []
    for sign in (-1, 1):
        x = sign*.57
        for z, r, h in ((4.75, .335, .72), (5.12, .37, .09)):
            sleeve(z, r-.06, r, h, steel, x)
        for i in range(8):
            disc((x,0,5.25+i*.063), .135, .038, steel, bevel=.012)
        disc((x,0,5.78), .18, .095, brass)
        v = group((x,0,4.37))
        disc((0,0,.77), .056, 1.52, steel, v)
        disc((0,0,0), .32, .09, brass, v)
        disc((0,0,.09), .14, .13, steel, v)
        valves.append(v)
    for x, width in ((-1.04,.44), (0,.62), (1.04,.44)):
        bar((x,.12,4.53),(width,.65,.3),ink)
    for i in range(7):
        disc((0,0,4.49+i*.065), .159, .05, steel, bevel=.01)
    disc((0,0,4.95), .21, .16, brass, sides=6)
    disc((0,0,5.22), .13, .44, ceramic)
    disc((0,0,4.37), .044, .16, steel)
    # A charge is drawn as moving tracers inside the free volume, never through a closed port.
    hot = phase >= 2
    tint = (1,.11,.008) if hot else (.015,.57,1)
    particles = group()
    import random
    rand = random.Random(18)
    for i in range(160):
        angle, r = rand.random()*tau, .89*sqrt(rand.random())
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rand.uniform(.012,.034),
            location=(r*cos(angle), r*sin(angle), rand.uniform(.02,.98)))
        finish(bpy.context.object, fire if hot else aqua, particles)
    port = []
    if phase in (0,3):
        for i in range(30):
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rand.uniform(.02,.036))
            port.append(finish(bpy.context.object, fire if hot else aqua))
    bpy.ops.object.light_add(type="POINT", location=(0,0,4.24))
    glow = bpy.context.object.data
    glow.color, glow.shadow_soft_size = tint,.34
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=1, location=(0,0,4.25))
    flash = finish(bpy.context.object, white)

    def move(t, top):
        lift = .275*sin(pi*t)**1.5
        if port:
            valve = valves[phase//3]
            valve.location.z = 4.37-lift
            for i, p in enumerate(port):
                u = (i/len(port) + (1 if phase==0 else -1)*2*t)%1
                p.location = (valve.location.x + .13*sin(i*21) + .36*max(0, (u-.58)/.42)*(-1 if i%2 else 1),
                              -.14+.09*cos(i*14), 5.13-u*(.75+lift))
                p.hide_render = lift < .035
        spark = max(0, 1-abs(t-.085)/.085) if phase == 2 else 0
        flash.hide_render = not spark
        flash.scale = (.29*spark, .22*spark, .075*spark)
        glow.energy = 3 + (4.32-top)*17 + spark*310
        particles.location.z = top+.02
        particles.scale.z = max(.01,4.29-top-lift)
        particles.rotation_euler.z = t*pi*.65
        particles.hide_render = (phase==0 and t<.04) or (phase==3 and t>.95)
    return move


def drive(action):
    phase = PHASES.index(action) if action in PHASES else None
    gas = chamber(phase) if phase is not None else None
    if not gas:
        for side in (-1,1):
            bar((side*1.07,0,2.81),(.14,.82,3.1),steel)
    slider = group()
    disc((0,0,.06), .963, .88, steel, slider, bevel=.045)
    for i, mat in enumerate((ink,brass,ink,ink)):
        disc((0,0,.422-i*.082), .971, .042, mat, slider, bevel=.008)
    disc((0,0,.513),.964,.062,brass,slider,bevel=.016)
    disc((0,-.91,0), .212,.16,ink,slider,True)
    disc((0,-1,0), .157,.075,steel,slider,True)
    disc((0,-1.05,0),.089,.053,brass,slider,True,sides=6)
    disc((0,.54,0), 1.29,.36,ink,face=True,bevel=.065)
    disc((0,.33,0), 1.18,.08,steel,face=True)
    crank = group()
    disc((0,.15,0), 1.11,.26,ink,crank,True)
    disc((0,.0,-.61),.54,.32,steel,crank,True)
    disc((0,-.13,0),.34,.105,brass,crank,True)
    disc((0,-.19,0),.235,.05,ink,crank,True)
    disc((0,-.225,0),.139,.045,steel,crank,True,sides=6)
    bar((0,-.06,.42),(.49,.29,1.25),steel,crank,.13)
    rod = group()
    shell([(-.23,.12),(.23,.12),(.115,.64),(.1,2.42),(.17,2.68),(-.17,2.68),
           (-.1,2.42),(-.115,.64)],.24,(0,0,0),brass,rod)
    bar((0,-.125,1.32),(.1,.04,1.8),ink,rod)
    for r,y,mat in ((.36,0,steel),(.263,-.17,ink),(.20,-.22,brass),(.115,-.27,steel)):
        disc((0,y,0),r,.29 if y==0 else .09,mat,rod,True,sides=6 if r<.12 else 64)
    for sign in (-1,1):
        for i in range(3):
            disc((sign*1.15,0,1.85+i*1.15), .075,.09,brass,face=True,sides=6)

    def move(t):
        a = tau*t if phase is None else pi*(phase+t)
        x, z, height = linkage(a)
        crank.rotation_euler.y = a
        slider.location.z = height
        rod.location = (x,-.32,z)
        rod.rotation_euler.y = atan2(-x,height-z)
        if gas:
            gas(t,height+.544)
    return move, (2.54 if gas else 1.6, 3.68 if gas else 1.2, 4.9)


def render(plan, frames):
    global steel, ink, brass, ceramic, aqua, fire, white
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in ("OPTIX", "METAL", "CUDA", "HIP"):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        if any(d.type == backend for d in prefs.get_devices_for_type(backend)):
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            if backend == "OPTIX":
                scene.cycles.denoiser = "OPTIX"
            break
    scene.cycles.samples = 12
    scene.cycles.sample_clamp_indirect = 2
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 3
    scene.render.use_persistent_data = True
    scene.render.resolution_x, scene.render.resolution_y = 720, 1280
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 97
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.world = bpy.data.worlds.new("Studio")
    scene.world.color = (.13,.16,.21)
    steel = material("Brushed nickel", (.46,.55,.64), .84,.235)
    ink = material("Gunmetal", (.025,.045,.065), .68,.255)
    brass = material("Copper", (.83,.325,.075), .79,.225)
    ceramic = material("Ceramic", (.85,.86,.88), .04)
    aqua = material("Cool", (.014,.59,1),glow=3.6)
    fire = material("Hot", (1,.125,.007),glow=4)
    white = material("Flash", (1,.75,.32),glow=18)
    bar((0,6,2),(40,.2,40),material("Backdrop",(.006,.014,.029),.1,.85))
    light((-3,-4,6),(.71,.87,1),650,3)
    light((4,-2,3.3),(1,.69,.43),485,1)
    light((1,2,4),(.18,.6,1),1050,2.5)
    light((-.2,-5,.6),(.8,.88,1),175,.56)
    action = plan["action"]
    if action == "mesh_gears":
        move, target = gears()
    elif action == "pendulum":
        move, target = pendulum()
    else:
        move, target = drive(action)
    bpy.ops.object.camera_add()
    camera = scene.camera = bpy.context.object
    camera.data.sensor_fit, camera.data.sensor_height, camera.data.lens = "VERTICAL", 32, 57
    base, detail, span = target

    def animate(scene):
        t = (scene.frame_current-1)/(frames-1)
        move(t)
        ease = t*t*(3-2*t)
        # Camera moves always keep the moving joint and a fixed reference in view.
        height, width, angle = {
            "assembly": (base, span*(1-.15*ease), -20+29*ease),
            "travel": (base+.5*(detail-base), span*(.84-.16*ease), 5+11*ease),
            "contact": (detail+(base-detail)*ease, span*(.61+.36*ease), 12-25*ease),
            "reveal": (base, span*(.78+.24*ease), -7+30*ease),
        }[plan["focus"]]
        az = radians(plan["side"]*angle)
        distance = width*57/18
        aim = Vector((0,0,height-.035*width))
        camera.location = aim + Vector((distance*sin(az),-distance*cos(az),distance*(.07+.04*ease)))
        camera.rotation_euler = (aim-camera.location).to_track_quat("-Z","Y").to_euler()
    bpy.app.handlers.frame_change_pre.append(animate)
    scene.frame_start, scene.frame_end = 1, frames
    # Blender parses braces in absolute paths as template variables.
    scene.render.filepath = str(Path.cwd()/"####").replace("{", "{{").replace("}", "}}")
    bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    import bpy
    from mathutils import Vector
    plan, frames = json.loads(sys.argv[sys.argv.index("--")+1])
    validate(plan)
    if type(frames) is not int or not 2 <= frames <= 240:
        raise ValueError("Invalid frame count")
    render(plan, frames)
