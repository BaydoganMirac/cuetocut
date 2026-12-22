"""Self-contained Blender entry point. Only numeric transforms and local geometry are animated."""
import json
from pathlib import Path
from math import atan2, cos, isfinite, pi, radians, sin, sqrt, tau
import re
import sys

PHASES = ("intake", "compression", "power", "exhaust")
FOCUS = ("assembly", "contact", "travel", "reveal")


def validate(plan):
    if isinstance(plan, dict) and plan.get("action") == "constructed":
        if (set(plan) != {"action","graph","index"} or type(plan["index"]) is not int or
                not 0 <= plan["index"] < len(parse_graph(plan["graph"])[1])):
            raise ValueError("3B çekim numarası geçersiz.")
        return
    if (set(plan) != {"action", "focus", "side"} or plan["focus"] not in FOCUS or
            plan["action"] not in (*PHASES, "mesh_gears", "slider_crank", "pendulum") or
            plan["side"] not in (-1, 1)):
        raise ValueError("Geçersiz 3B sahne.")


PAINTS = {
    "ink": ((.025,.036,.063),.47,0), "rubber": ((.018,.024,.032),.03,0),
    "steel": ((.54,.63,.76),.76,0), "gold": ((.96,.55,.11),.65,0),
    "ivory": ((.84,.88,.96),.17,0), "red": ((.88,.044,.017),.31,0),
    "blue": ((.022,.15,.62),.26,0), "jade": ((.01,.52,.44),.26,0),
    "glass": ((.015,.072,.105),.91,0), "ground": ((.052,.071,.094),.01,0),
    "cyan": ((.005,.72,1),.04,1.65), "amber": ((1,.25,.015),.02,1.75),
}
SHAPES = ("joint","box","ball","tube","ring","rod","cone")


def numbers(tokens, count, limit=100):
    if len(tokens) != count:
        raise ValueError("expected %d numbers in %s" % (count, " ".join(tokens)[:110]))
    values = tuple(map(float, tokens))
    if any(not isfinite(x) or abs(x)>limit for x in values):
        raise ValueError("out of range transform")
    return values


def parse_parts(rows):
    if not isinstance(rows, list) or not 3 <= len(rows) <= 160:
        raise ValueError("invalid parts count")
    parts = {}
    for row in rows:
        tokens = row.split() if isinstance(row, str) and len(row)<270 else []
        if len(tokens) != 13:
            raise ValueError("part needs 13 fields: " + str(row)[:100])
        name, parent, shape, paint = tokens[:4]
        if (not re.fullmatch("[a-zA-Z][a-zA-Z0-9_]{0,39}",name) or name in parts or name == "world" or
                (parent != "world" and parent not in parts) or shape not in SHAPES or paint not in PAINTS):
            raise ValueError("invalid node, parent, shape or material: " + row[:100])
        pos = numbers(tokens[4:7],3)
        angle = numbers(tokens[7:10],3,3600)
        size = numbers(tokens[10:],3)
        if shape != "joint" and (min(size)<.001 or max(size)>60):
            raise ValueError("invalid dimensions: " + name)
        if shape == "rod" and sum((a-b)**2 for a,b in zip(pos,angle)) < 1e-6:
            raise ValueError("zero length rod: " + name)
        if shape == "rod" and max(map(abs,angle))>100:
            raise ValueError("rod end out of bounds: " + name)
        parts[name] = (parent,shape,paint,pos,angle,size)
    return parts


def alignment(value,parts):
    fields = value.split() if isinstance(value,str) and len(value)<=180 else []
    if len(fields)!=6:
        raise ValueError("alignment needs origin movingNode axis referenceNode axis length")
    origin,owner,axis,ref,base,length = fields
    axes = ("X","Y","Z","-X","-Y","-Z")
    length, = numbers([length],1,20)
    if (origin not in parts or owner not in parts or ref not in (*parts,"world") or owner==ref
            or axis not in axes or base not in axes or length<.01):
        raise ValueError("invalid comparison axes or origin")
    return origin,owner,axis,ref,base,length


def studio_design(studio,parts):
    """Validate every model-authored material and profile before allocating scene objects."""
    if not isinstance(studio,dict) or set(studio)-{"fixed"}!={"forms","materials","lighting"}:
        raise ValueError("invalid studio design")
    fixed = studio.get("fixed",[])
    if (not isinstance(fixed,list) or len(fixed)>20 or
            any(not isinstance(n,str) or n not in parts or parts[n][0]!="world" or
                parts[n][1] in ("joint","rod") for n in fixed) or len(set(fixed))!=len(fixed)):
        raise ValueError("use world-space solid meshes for setting")
    if studio["lighting"] not in ("softbox","sunrise","midnight","gallery"):
        raise ValueError("unknown lighting")
    forms,paints = {},{}
    for key,limit in (("forms",40),("materials",len(PAINTS))):
        rows = studio[key]
        if not isinstance(rows,list) or len(rows)>limit:
            raise ValueError("too many "+key)
        for row in rows:
            tokens = row.split() if isinstance(row,str) and len(row)<=640 else []
            if key=="forms" and len(tokens)==4 and tokens[1]=="span":
                name,kind,a,b = tokens
                if (name in forms or name not in parts or parts[name][:2]!=("world","rod") or a==b
                        or any(p not in parts or parts[p][1]=="rod" for p in (a,b))
                        or any(parent==name for parent,*_ in parts.values())):
                    raise ValueError("span needs a childless world rod and two distinct non-rod anchors: "+name)
                forms[name] = (kind,(a,b))
                continue
            if len(tokens)<5:
                raise ValueError("short row in "+key)
            name,kind,*values = tokens
            if key=="materials":
                if name not in PAINTS or name in paints or not re.fullmatch("[a-fA-F0-9]{6}",kind):
                    raise ValueError("invalid material "+name)
                metal,rough,light = numbers(values,3,4)
                if not (0<=metal<=1 and .04<=rough<=1 and light>=0):
                    raise ValueError("invalid finish "+name)
                rgb = tuple((int(kind[i:i+2],16)/255)**2.2 for i in (0,2,4))
                paints[name] = (rgb,metal,rough,light)
                continue
            if (name in forms or name not in parts or parts[name][1] in ("joint","rod") or
                    kind not in ("turn","extrude","side","loft","coil","impeller","sweep") or
                    not (3 if kind in ("coil","impeller") else 6)<=len(values)<=64):
                raise ValueError("invalid profile "+name)
            if kind in ("coil", "impeller"):
                count, thickness, twist = numbers(values, 3, 24)
                if (not count.is_integer() or not 2<=count<=20 or not .02<=thickness<=.18 or
                        (kind=="coil" and (abs(twist)!=1 or thickness*count>=.94)) or
                        (kind=="impeller" and (not .08<=abs(twist)<=.92 or thickness*count>2.6))):
                    raise ValueError("invalid coil or impeller "+name)
                forms[name]=(kind,(int(count),thickness,twist))
                continue
            coords = numbers(values,len(values),1)
            if kind=="sweep":
                radius=coords[0]
                path=list(zip(coords[1::3],coords[2::3],coords[3::3]))
                if (len(coords)%3!=1 or not .01<=radius<=.45 or len(path)<2 or
                        max(map(abs,coords[1:]))+radius>1.00001 or
                        any(sum((a-b)**2 for a,b in zip(u,v))<1e-6
                            for step in (1,2) for u,v in zip(path,path[step:]))):
                    raise ValueError("invalid sweep "+name)
                forms[name]=(kind,(radius,path))
                continue
            if kind=="loft":
                # Each slice is a full ellipse inside the local bounding box.
                slices = [coords[i:i+5] for i in range(0,len(coords),5)]
                if (len(coords)%5 or len(slices)<3 or
                        any(min(rx,ry)<.001 or abs(u)+rx>1 or abs(v)+ry>1 for _,u,v,rx,ry in slices) or
                        any(a[0]>=b[0] for a,b in zip(slices,slices[1:]))):
                    raise ValueError("use ascending Z and contained elliptical sections for "+name)
                forms[name] = (kind,slices)
                continue
            if len(coords)%2:
                raise ValueError("invalid profile "+name)
            pts = list(zip(coords[::2],coords[1::2]))
            if kind=="turn" and (any(r<0 for r,z in pts) or any(a[1]>=b[1] for a,b in zip(pts,pts[1:]))):
                raise ValueError("use nonnegative radius and ascending Z for "+name)
            area = sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(pts,pts[1:]+pts[:1]))
            if ((kind=="turn" and not any(r>.001 for r,z in pts)) or
                    (kind!="turn" and (abs(area)<.001 or len(set(pts))!=len(pts)))):
                raise ValueError("empty profile "+name)
            forms[name] = (kind,pts[::-1] if kind!="turn" and area<0 else pts)
    return forms,paints


def swept_mesh(points, radius, size):
    """Transport a circular section along the path without flipping the side vector."""
    def unit(v):
        d=sqrt(sum(n*n for n in v))
        if d<1e-8:
            raise ValueError("reverse or zero-length path")
        return tuple(n/d for n in v)
    def cross(a,b):
        return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
    side=None
    vertices,faces=[],[]
    for i,center in enumerate(points):
        tangent=unit(tuple(b-a for a,b in zip(points[max(0,i-1)],points[min(i+1,len(points)-1)])))
        if side is None or abs(sum(a*b for a,b in zip(side,tangent)))>.999:
            side=(1,0,0) if abs(tangent[0])<.85 else (0,1,0)
        up=unit(cross(tangent,side))
        side=cross(up,tangent)
        for j in range(12):
            t=tau*j/12
            vertices.append(tuple((p+radius*(cos(t)*s+sin(t)*u))*d/2
                                  for p,s,u,d in zip(center,side,up,size)))
            if i:
                n=(i-1)*12
                a=n+j
                b=n+(j+1)%12
                faces.append((a,b,b+12,a+12))
    faces.extend((tuple(reversed(range(12))),tuple(range(len(vertices)-12,len(vertices)))))
    return vertices,faces


def profile_mesh(form,size):
    """Local solids from outlines or a stack of elliptical cross-sections."""
    kind,points = form
    x,y,z = (d*.5 for d in size)
    if kind=="sweep":
        return swept_mesh(points[1],points[0],size)
    if kind=="coil":
        turns,radius,sign=points
        n=turns*28
        line=[((1-radius)*cos(tau*i/28),(1-radius)*sign*sin(tau*i/28),
               (1-radius)*(2*i/n-1)) for i in range(n+1)]
        return swept_mesh(line,radius,size)
    if kind=="impeller":
        count,thick,twist=points
        vertices,faces=[],[]
        for k in range(count):
            start=len(vertices)
            for j in range(17):
                u=j/16
                angle=tau*k/count+twist*u*u
                for delta,h in ((-thick/2,-1),(thick/2,-1),(thick/2,1),(-thick/2,1)):
                    a=angle+delta+.25*twist*h*u
                    r=.18+.82*u
                    vertices.append((x*r*cos(a),y*r*sin(a),z*(h if h<0 else 1-1.31*u)))
                if j:
                    for a in range(4):
                        p=start+(j-1)*4
                        b=p+(a+1)%4
                        faces.append((p+a,b,b+4,p+a+4))
            faces.extend((tuple(reversed(range(start,start+4))),tuple(range(start+64,start+68))))
        return vertices,faces
    if kind=="side":
        vertices,faces = profile_mesh(("extrude",points),(2*y,2*x,2*z))
        return [(-v,u,w) for u,v,w in vertices],faces
    if kind=="extrude":
        n = len(points)
        vertices = [(x*u,side*y,z*v) for side in (-1,1) for u,v in points]
        faces = [tuple(range(n)), tuple(reversed(range(n,n*2)))]
        faces.extend((i,i+n,(i+1)%n+n,(i+1)%n) for i in range(n))
        return vertices,faces
    vertices,faces,previous = [],[],[]
    if kind=="turn":
        points = [(height,0,0,radius,radius) for radius,height in points]
    for height,u,v,rx,ry in points:
        count = 80 if rx else 1
        ring = list(range(len(vertices),len(vertices)+count))
        vertices.extend((x*(u+rx*cos(tau*i/count)),y*(v+ry*sin(tau*i/count)),z*height) for i in range(count))
        if previous:
            for i in range(max(count,len(previous))):
                corners = (previous[i%len(previous)],previous[(i+1)%len(previous)],ring[(i+1)%count],ring[i%count])
                face = tuple(dict.fromkeys(corners))
                if len(face)>=3:
                    faces.append(face)
        elif count>1:
            faces.append(tuple(reversed(ring)))
        previous = ring
    if len(previous)>1:
        faces.append(tuple(previous))
    return vertices,faces


def parse_graph(raw):
    """Bound the scene before any allocation in Blender. No expressions, files or imports in the data."""
    if (not isinstance(raw, dict) or set(raw) not in ({"parts","takes"},{"parts","takes","studio"}) or
            not isinstance(raw["takes"], list) or not 1 <= len(raw["takes"]) <= 8):
        raise ValueError("invalid parts/takes count")
    parts = parse_parts(raw["parts"])
    forms = studio_design(raw["studio"],parts)[0] if "studio" in raw else {}
    takes = []
    for take in raw["takes"]:
        if (not isinstance(take,dict) or set(take) not in ({"camera","tracks"},{"camera","tracks","focus","reference"},
                                                          {"camera","tracks","focus","reference","trace"},
                                                          {"camera","tracks","focus","reference","alignment"}) or
                not isinstance(take["camera"],str) or len(take["camera"])>230 or
                not isinstance(take["tracks"],list) or not 1<=len(take["tracks"])<=50):
            raise ValueError("invalid camera or tracks")
        camera = take["camera"].split()
        if not camera or camera[0] not in (*parts,"world"):
            raise ValueError("unknown camera target")
        view = numbers(camera[1:], 8, 360)
        if max(abs(v) for v in view[:3])>30 or max(abs(view[i]) for i in (4,6))>90 or not .08<=view[7]<=40:
            raise ValueError("invalid framing")
        tracks = {}
        moving = False
        for row in take["tracks"]:
            words = row.split() if isinstance(row,str) and len(row)<1650 else []
            width = 7
            if len(words)>1 and words[1]=="scale" and "studio" in raw:
                words.pop(1)
                width = 10
            if (not words or words[0] not in parts or words[0] in tracks or parts[words[0]][1]=="rod"
                    or not 2*width<=len(words)-1<=12*width or (len(words)-1)%width):
                raise ValueError(f"track needs one node and groups of {width} numbers: " + str(row)[:130])
            keys = []
            for j in range(1,len(words),width):
                frame = numbers(words[j:j+width],width,7200)
                if any(not .05<=v<=4 for v in frame[7:]):
                    raise ValueError("invalid scale: "+words[0])
                if (not 0<=frame[0]<=1 or max(map(abs,frame[1:4]))>60 or (keys and keys[-1][0]>=frame[0])):
                    raise ValueError("invalid keyframe order or position: " + row[:110])
                if keys and frame[1:] != keys[-1][1:]:
                    moving = True
                keys.append(frame)
            if keys[0][0]!=0 or keys[-1][0]!=1:
                raise ValueError("track must start at 0 and end at 1: " + row[:110])
            tracks[words[0]] = keys
        if tracks.keys() & set(raw.get("studio",{}).get("fixed",[])):
            raise ValueError("the setting is fixed in world space")
        if not moving:
            raise ValueError("No object movement in take")
        # Limit inherited scale before Blender evaluates the transform hierarchy.
        bounds = {"world":1.}
        for name,(parent,*_) in parts.items():
            factor = max((max(k[7:],default=1.) for k in tracks.get(name,())),default=1.)
            bounds[name] = bounds[parent]*max(1.,factor)
            if bounds[name]>8:
                raise ValueError("excessive inherited scale: "+name)
        if "focus" in take:
            focus, ref = take["focus"], take["reference"]
            for name in (focus, ref) if ref != "" else (focus,):
                if not isinstance(name, str) or name not in parts or parts[name][1] == "joint":
                    raise ValueError("Choose a visible surface for focus and reference")
            if ref == focus:
                raise ValueError("Choose a distinct reference")
            trace = take.get("trace","")
            if not isinstance(trace,str) or trace and trace not in parts:
                raise ValueError("Unknown path anchor")
            moving_nodes = [focus]
            if trace:
                moving_nodes.append(trace)
            if "alignment" in take:
                moving_nodes.append(alignment(take["alignment"],parts)[1])
            def moves(node):
                while node != "world":
                    keys = tracks.get(node, [])
                    if any(key[1:] != keys[0][1:] for key in keys):
                        return True
                    node = parts[node][0]
                return False
            for node in moving_nodes:
                roots = forms[node][1] if node in forms and forms[node][0]=="span" else (node,)
                if not any(map(moves,roots)):
                    raise ValueError("The focus must move directly or via its parent, as must any path or direction anchor")
        takes.append((camera[0],view,tracks))
    return parts,takes


def interpolate(keys,t):
    for left,right in zip(keys,keys[1:]):
        if t <= right[0]:
            w = (t-left[0])/(right[0]-left[0])
            return tuple(a+(b-a)*w for a,b in zip(left[1:],right[1:]))
    return keys[-1][1:]


def construct(graph):
    parts, takes = parse_graph(graph)
    forms,finishes = studio_design(graph["studio"],parts) if "studio" in graph else ({},{})
    studio = "studio" in graph
    paints = {}
    for name,(color,metal,glow) in PAINTS.items():
        defaults = color,metal,.52 if name in ("ground","rubber") else .27,glow
        paints[name] = material(name,*finishes.get(name,defaults),studio=studio)
    objects = {"world":None}
    spans = []
    for name,(parent,shape,paint,pos,angles,size) in parts.items():
        mat, root = paints[paint], objects[parent]
        if name in forms and forms[name][0]=="span":
            obj = disc((0,0,0),size[0]/2,1,mat,bevel=min(.008,size[0]*.1),sides=48)
            spans.append((obj,*forms[name][1]))
        elif name in forms:
            vertices,faces = profile_mesh(forms[name],size)
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(vertices,[],faces)
            mesh.validate()
            mesh.update()
            obj = bpy.data.objects.new(name,mesh)
            bpy.context.collection.objects.link(obj)
            turned = forms[name][0] in ("turn","loft","coil","sweep","impeller")
            if not turned:
                obj["profile_cap"] = True
            if turned:
                for poly in mesh.polygons:
                    poly.use_smooth = len(poly.vertices)<=4
            finish(obj,mat,root,0 if turned else min(.015,min(size)*.065))
        elif shape == "joint":
            obj = group(pos)
            obj.parent = root
        elif shape == "box":
            obj = bar(pos,size,mat,root,min(.045,min(size)*.14))
        elif shape == "rod":
            a,b = Vector(pos), Vector(angles)
            obj = disc((a+b)/2,size[0]/2,(b-a).length,mat,root,bevel=min(.008,size[0]*.1),sides=48 if studio else 24)
            obj.rotation_euler = (b-a).to_track_quat("Z","Y").to_euler()
        else:
            if shape == "ball":
                bpy.ops.mesh.primitive_uv_sphere_add(segments=64 if studio else 32,ring_count=36 if studio else 18,
                                                     radius=.5,location=pos)
            elif shape == "ring":
                minor=min(size[2]*.5,min(size[:2])*.235)
                bpy.ops.mesh.primitive_torus_add(major_segments=96 if studio else 64,minor_segments=32 if studio else 20,
                                                major_radius=size[0]/2-minor,
                                                minor_radius=minor,location=pos)
            elif shape == "cone":
                bpy.ops.mesh.primitive_cone_add(vertices=80 if studio else 40,radius1=.5,radius2=.0,depth=1,location=pos)
            else:
                bpy.ops.mesh.primitive_cylinder_add(vertices=80 if studio else 48,radius=.5,depth=1,location=pos)
            obj=bpy.context.object
            obj.dimensions=size
            bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
            for poly in obj.data.polygons:
                poly.use_smooth = len(poly.vertices)<=4
            finish(obj,mat,root, min(.012,min(size)*.1) if shape=="tube" else 0)
        obj.name = name
        if shape != "rod":
            obj.rotation_euler = tuple(map(radians,angles))
        objects[name] = obj
    bpy.ops.object.camera_add()
    camera = bpy.context.scene.camera = bpy.context.object
    camera.data.sensor_fit, camera.data.sensor_height, camera.data.lens = "VERTICAL", 32, 52
    camera.data.clip_start=.008
    def pose(index,t):
        target,view,tracks = takes[index]
        for name,(_,shape,_,pos,rot,_) in parts.items():
            if shape=="rod":
                continue
            delta = interpolate(tracks[name],t) if name in tracks else (0,)*6
            objects[name].location = tuple(a+b for a,b in zip(pos,delta[:3]))
            objects[name].rotation_euler = tuple(radians(a+b) for a,b in zip(rot,delta[3:]))
            objects[name].scale = delta[6:] or (1,1,1)
        bpy.context.view_layer.update()
        for obj,start,end in spans:
            a,b = objects[start].matrix_world.translation,objects[end].matrix_world.translation
            axis = b-a
            if not .001<=axis.length<=60:
                raise ValueError("invalid span length: "+obj.name)
            obj.location = (a+b)*.5
            obj.rotation_euler = axis.to_track_quat("Z","Y").to_euler()
            obj.scale.z = axis.length
        if spans:
            bpy.context.view_layer.update()
        frame(target,view,t)

    def frame(target,view,t):
        aim = Vector(view[:3])
        if target != "world":
            aim += objects[target].matrix_world.translation
        az0,el0,az1,el1,width = view[3:]
        ease=t*t*(3-2*t)
        az,el = radians(az0+(az1-az0)*ease),radians(el0+(el1-el0)*ease)
        camera.location = aim + Vector((cos(el)*sin(az),-cos(el)*cos(az),sin(el)))*(width*52/18)
        camera.rotation_euler = (aim-camera.location).to_track_quat("-Z","Y").to_euler()
    return pose, frame, objects, takes


PROOF_TIMES = (0, .25, .5, .75, 1)
PROOF_COLUMNS = 9


def proof_times(tracks):
    """Keep quarter marks. Include reversals, short contacts and intermediate peaks."""
    moments = set(PROOF_TIMES)
    # Find the transform with the largest missed excursion, normalized per channel.
    # A slow translation and a small linkage rotation are equally eligible.
    curves, reversals = [], set()
    for keys in tracks.values():
        for values in list(zip(*keys))[1:]:
            span = max(values)-min(values)
            if span>1e-6:
                curves.append(([(k[0],v) for k,v in zip(keys,values)],span))
                for i in range(1,len(values)-1):
                    if (values[i]-values[i-1])*(values[i+1]-values[i])<0:
                        reversals.add(keys[i][0])
    while len(moments)<PROOF_COLUMNS:
        ordered = sorted(moments)
        best = (.025,None)
        for curve,span in curves:
            samples = [interpolate(curve,t)[0] for t in ordered]
            for t,v in curve:
                if t in moments:
                    continue
                j = next(i for i,end in enumerate(ordered) if end>t)
                u = (t-ordered[j-1])/(ordered[j]-ordered[j-1])
                error = abs(v-(samples[j-1]*(1-u)+samples[j]*u))/span
                # A brief change of direction is more informative than another point
                # on a steep, monotone curve. Avoid near-duplicate proof frames.
                if t in reversals and min(t-ordered[j-1],ordered[j]-t)>.015:
                    error += 1
                if error>best[0]:
                    best = (error,t)
        if best[1] is None:
            left,right = max(zip(ordered,ordered[1:]),key=lambda span:span[1]-span[0])
            moments.add((left+right)/2)
        else:
            moments.add(best[1])
    return sorted(moments)


def direction_guides(graph, objects, takes):
    """Show two actual local directions at a shared world point. No model-drawn angles."""
    guides = []
    for i,take in enumerate(graph["takes"]):
        if not take.get("alignment"):
            continue
        start,owner,axis,ref,base,length = alignment(take["alignment"],objects)
        width = takes[i][1][-1]
        for node,direction,count in ((ref,base,8),(owner,axis,1)):
            tint = (1.,.17,.009) if count==1 else (.001,.62,.95)
            mat = material("Direction",tint,glow=1.35)
            root = group()
            span = length/count
            segments = [disc((0,0,(j+.5)*span),width*(.006 if count==1 else .004),
                             span*(1 if count==1 else .55),mat,root,bevel=0,sides=12)
                        for j in range(count)]
            vector = Vector((0.,0.,0.))
            vector["XYZ".index(direction[-1])] = -1 if direction.startswith("-") else 1
            guides.append((i,root,segments,objects[start],objects[node],vector))

    def update(row):
        for i,root,segments,start,node,vector in guides:
            for bar in segments:
                bar.hide_render = row!=i
            if row==i:
                root.location = start.matrix_world.translation
                direction = node.matrix_world.to_3x3() @ vector if node else vector
                root.rotation_euler = direction.to_track_quat("Z","Y").to_euler()
    return update


def motion_trails(graph, pose, objects, takes):
    """Sample the evaluated hierarchy. Reveal only the past, in world space, in both proof and film."""
    trails = {}
    steps = 48
    for i,take in enumerate(graph["takes"]):
        if not take.get("trace"):
            continue
        anchor = objects[take["trace"]]
        path = []
        for step in range(steps+1):
            pose(i,step/steps)
            path.append(anchor.matrix_world.translation.copy())
        width = takes[i][1][-1]
        if max((p-path[0]).length for p in path) < width*.003:
            continue
        curve = bpy.data.curves.new("Motion history","CURVE")
        curve.dimensions = "3D"
        curve.bevel_depth = width*.006
        curve.bevel_resolution = 2
        curve.use_fill_caps = True
        line = curve.splines.new("POLY")
        line.points.add(steps)
        for point,p in zip(line.points,path):
            point.co = (*p,1.)
        trail = bpy.data.objects.new("Past positions",curve)
        bpy.context.scene.collection.objects.link(trail)
        curve.materials.append(material("Trace",(.005,.62,1.),glow=1.35))
        trails[i] = trail

    def reveal(row,t):
        for i,trail in trails.items():
            trail.hide_render = row!=i or t<=0
            if row==i:
                # POLY + RESOLUTION maps equal time steps to segments, independent of distance.
                trail.data.bevel_factor_mapping_end = "RESOLUTION"
                trail.data.bevel_factor_end = t
    return reveal


def long_axis(obj):
    """World endpoints of the major axis of a slender mesh, including rotated rails."""
    lo, hi = Vector(obj.bound_box[0]), Vector(obj.bound_box[6])
    size = hi-lo
    axis = max(range(3),key=lambda j:size[j])
    if size[axis] <= 4*sorted(size)[1]:
        return None
    start = (lo+hi)*.5
    end = start.copy()
    start[axis],end[axis] = lo[axis],hi[axis]
    return obj.matrix_world @ start, obj.matrix_world @ end


def visible_segment(camera, segment, count=24):
    """Clip a world segment to the same inset frame as the face samples, before perspective division."""
    inv = camera.matrix_world.inverted()
    def distances(point):
        x,y,z = inv @ point
        depth = -z
        # Constructed cameras have vertical sensor fit and a 9:16 canvas.
        height = depth*camera.data.sensor_height/camera.data.lens
        half = .465*height*9/16
        return (depth-camera.data.clip_start,camera.data.clip_end-depth,
                x+half,half-x,y+.36*height,.47*height-y)
    a,b = segment
    begin,end = 0.,1.
    for u,v in zip(distances(a),distances(b)):
        if max(u,v)<0:
            return []
        if u<0:
            begin = max(begin,u/(u-v))
        elif v<0:
            end = min(end,u/(u-v))
    if end<=begin:
        return []
    return [a.lerp(b,begin+(end-begin)*(i+.5)/count) for i in range(count)]


def cap_samples(camera,obj):
    """Clip medians inside the original solid. A bent ribbon can miss its entire bounding axis."""
    points = []
    mesh = obj.data
    for triangle in mesh.loop_triangles:
        if triangle.polygon_index>=2:
            continue
        a,b,c = (obj.matrix_world @ mesh.vertices[i].co for i in triangle.vertices)
        start,end = max(((a,b.lerp(c,.5)),(b,c.lerp(a,.5)),(c,a.lerp(b,.5))),
                        key=lambda pair:(pair[0]-pair[1]).length_squared)
        points.extend(visible_segment(camera,(start,end),4))
    return [points[i] for i in face_samples(len(points))]


def face_samples(total):
    """Stratify across the mesh without repeatedly hitting one column of a lathed surface."""
    count = min(32,total)
    indices = []
    for i in range(count):
        start,end = i*total//count,(i+1)*total//count
        indices.append(start+int((i*.61803398875%1)*(end-start)))
    return indices


def visibility(scene, obj):
    """Sample real mesh faces, including hollow objects whose center is empty."""
    from bpy_extras.object_utils import world_to_camera_view
    camera = scene.camera
    deps = bpy.context.evaluated_depsgraph_get()
    mesh = obj.evaluated_get(deps)
    faces = mesh.data.polygons
    # A long object can cross the whole image while every face center is off screen.
    if obj.get("profile_cap"):
        points = cap_samples(camera,obj)
    else:
        axis = long_axis(mesh)
        points = visible_segment(camera,axis) if axis else []
    if not points:
        points = [mesh.matrix_world @ faces[i].center for i in face_samples(len(faces))]
    hits = []
    for point in points:
        x,y,z = world_to_camera_view(scene,camera,point)
        if not (camera.data.clip_start < z < camera.data.clip_end and .035 < x < .965 and .14 < y < .97):
            continue
        ray = point - camera.location
        hit = scene.ray_cast(deps, camera.location, ray, distance=ray.length+.001)
        if hit[0] and hit[4] == obj:
            hits.append((x,y))
    if len(hits) < 2:
        return 0.
    xs,ys = zip(*hits)
    span = max(max(xs)-min(xs), (max(ys)-min(ys))*16/9)
    # A geometric readability heuristic, never a substitute for inspecting the pictures.
    return min(1., len(hits)/len(points)/.35, span/.085)


def preserves_direction(original, candidate):
    """An automatic reframe must not reverse a readable screen-space movement."""
    for a,b in zip(original,candidate):
        for delta, revised in zip(a,b):
            if abs(delta) >= .05 and (delta*revised <= 0 or abs(revised)<.02):
                return False
    return True


def survey(scene, graph, indices, pose, frame, objects, takes, samples=None):
    reports = []
    for i in indices:
        shot = graph["takes"][i]
        target, view, tracks = takes[i]
        subjects = [objects[shot["focus"]]]
        if shot["reference"]:
            subjects.append(objects[shot["reference"]])
        pose(i,.5)
        aim = subjects[0].matrix_world.translation.copy()
        if len(subjects)>1:
            ref = subjects[1].matrix_world.translation
            if axis := long_axis(subjects[1]):
                a,b = axis
                direction = b-a
                u = (aim-a).dot(direction)/direction.length_squared
                ref = a.lerp(b,min(1.,max(0.,u)))
            aim = aim.lerp(ref,.5)
        if target != "world":
            aim -= objects[target].matrix_world.translation
        a,e,b,f,width = view[3:]
        options = [view]
        # Keep the same side of the action. A single camera path must work for the entire take.
        for yaw,lift,zoom in ((0,0,1), (0,0,1.5), (0,30,1.15), (0,-24,1), (28,0,1), (-28,0,1),
                              (48,20,1.25), (-48,20,1.25), (65,0,1.3), (-65,0,1.3), (0,55,1.35)):
            v = (*aim,a+yaw,e+lift,b+yaw,f+lift,width*zoom)
            if (max(abs(v[3]),abs(v[5]))<=360 and max(abs(v[4]),abs(v[6]))<=85
                    and max(map(abs,aim))<=30 and v[7]<=40 and v not in options):
                options.append(v)
        scores = [[] for _ in options]
        readings = [[] for _ in options]
        paths = [[] for _ in options]
        extra = sorted({k[0] for keys in tracks.values() for k in keys} - set(PROOF_TIMES))
        times = samples[i] if samples else sorted((*PROOF_TIMES, *extra[::max(1,(len(extra)+3)//4)]))
        for t in times:
            pose(i,t)
            position = subjects[0].matrix_world.translation.copy()
            if len(subjects)>1:
                position -= subjects[1].matrix_world.translation
            if t == 0:
                start = position
            for j, candidate in enumerate(options):
                frame(target,candidate,t)
                bpy.context.view_layer.update()
                # Project relative displacement without counting camera travel as object motion.
                delta = scene.camera.matrix_world.to_3x3().transposed() @ (position-start)
                paths[j].append((delta.x/candidate[7],delta.y/candidate[7]))
                reading = [visibility(scene,obj) for obj in subjects]
                readings[j].append(reading)
                scores[j].append(min(reading))
        def rank(j):
            # A clear line seen from the side can erase the very angle being compared.
            offset = abs(options[j][3]-a) + abs(options[j][4]-e)
            return .7*min(scores[j]) + .3*sum(scores[j])/len(times) - offset*.003
        best = max((j for j in range(len(options)) if preserves_direction(paths[0],paths[j])),key=rank)
        if min(scores[0]) >= .35 or rank(best) < rank(0)+.1 or min(scores[best]) < min(scores[0]):
            best = 0
        if best:
            takes[i] = target,options[best],tracks
            shot["camera"] = target+" "+" ".join(map(str,options[best]))
        hidden = [obj.name for k,obj in enumerate(subjects) if all(r[k]==0 for r in readings[best])]
        visible = []
        if hidden and "studio" in graph:
            # Suggest only real surfaces visible at the beginning, middle and end of this shot.
            candidates = {name:1. for name,obj in objects.items() if obj and obj.type=="MESH" and obj not in subjects}
            for t in (0,.5,1):
                pose(i,t)
                bpy.context.view_layer.update()
                candidates = {name:min(score,v) for name,score in candidates.items()
                              if (v:=visibility(scene,objects[name]))>=.35}
            visible = sorted(candidates,key=candidates.get,reverse=True)[:16]
        reports.append(dict(scene=i+1, camera=shot["camera"], changed=bool(best),hidden=hidden,visible=visible,
                            before=round(min(scores[0]),3), after=round(min(scores[best]),3),
                            blind=[t for t,s in zip(times,scores[best]) if s==0]))
    return reports


def linkage(angle):
    x, z = .85*sin(angle), .85*cos(angle)
    return x, z, z + sqrt(2.75**2 - x*x)


def material(name, color, metal=0, rough=.3, glow=0, *, studio=False):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    shader = m.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metal
    if studio and not glow:
        if name in ("rubber","ground") and rough>=.4:
            # Object space follows the animated part and preserves grain scale across meshes.
            nodes,links = m.node_tree.nodes,m.node_tree.links
            coords = nodes.new("ShaderNodeTexCoord")
            grain = nodes.new("ShaderNodeTexNoise")
            grain.inputs["Scale"].default_value = 125 if name=="rubber" else 36
            grain.inputs["Detail"].default_value = 2
            relief = nodes.new("ShaderNodeBump")
            relief.inputs["Strength"].default_value = .32
            relief.inputs["Distance"].default_value = .0006 if name=="rubber" else .003
            links.new(coords.outputs["Object"],grain.inputs["Vector"])
            links.new(grain.outputs["Fac"],relief.inputs["Height"])
            links.new(relief.outputs["Normal"],shader.inputs["Normal"])
        elif metal<.6 and rough<.4:
            shader.inputs["Coat Weight"].default_value = .24
            shader.inputs["Coat Roughness"].default_value = rough*.65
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


def location_light(scene,look,key):
    """One distant key and horizon for all views, independent of the tracking lights."""
    horizon,sky,power = {
        "softbox": ((.55,.68,.80),(.12,.24,.43),1.6),
        "sunrise": ((.95,.48,.26),(.12,.18,.35),2.0),
        "midnight": ((.065,.11,.19),(.006,.01,.03),.35),
        "gallery": ((.75,.77,.79),(.32,.35,.41),1.2),
    }[look]
    world = scene.world
    world.use_nodes = True
    nodes,links = world.node_tree.nodes,world.node_tree.links
    coords = nodes.new("ShaderNodeTexCoord")
    axis = nodes.new("ShaderNodeSeparateXYZ")
    height = nodes.new("ShaderNodeMath")
    height.operation = "ABSOLUTE"
    tint = nodes.new("ShaderNodeValToRGB")
    tint.color_ramp.elements[0].color = (*horizon,1)
    tint.color_ramp.elements[1].color = (*sky,1)
    tint.color_ramp.elements[1].position = .46
    links.new(coords.outputs["Generated"],axis.inputs[0])
    links.new(axis.outputs["Z"],height.inputs[0])
    links.new(height.outputs[0],tint.inputs[0])
    links.new(tint.outputs["Color"],nodes.get("Background").inputs["Color"])
    bpy.ops.object.light_add(type="SUN",rotation=(radians(48),radians(-31),radians(-25)))
    sun = bpy.context.object.data
    sun.energy,sun.color,sun.angle = power,key,radians(12)


def render(plan, frames, preview=False, inspect=()):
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
    if plan["action"]!="constructed":
        bar((0,6,2),(40,.2,40),material("Backdrop",(.006,.014,.029),.1,.85))
    lights = [light((-3,-4,6),(.71,.87,1),650,3),
              light((4,-2,3.3),(1,.69,.43),485,1),
              light((1,2,4),(.18,.6,1),1050,2.5),
              light((-.2,-5,.6),(.8,.88,1),175,.56)]
    action = plan["action"]
    if action == "constructed":
        pose, frame, objects, takes=construct(plan["graph"])
        if preview:
            samples = ([proof_times(tracks) for _,_,tracks in takes] if frames==PROOF_COLUMNS
                       else [PROOF_TIMES]*len(takes))
            if inspect:
                reports = survey(scene,plan["graph"],inspect,pose,frame,objects,takes,samples if frames==PROOF_COLUMNS else None)
                Path("survey.json").write_text(json.dumps(reports),encoding="utf8")
            scene.render.resolution_percentage = 35
            scene.cycles.samples = 4
            frames = len(samples[0]) * len(takes)
        reveal = motion_trails(plan["graph"],pose,objects,takes)
        guides = direction_guides(plan["graph"],objects,takes)
        # Preserve the studio key, fill and rim when the subject travels beyond the set.
        rig = group()
        look = plan["graph"].get("studio",{}).get("lighting","softbox")
        world,key,rim,powers = {
            "softbox": ((.036,.052,.086),(.71,.87,1),(.18,.6,1),(470,245,560,78)),
            "sunrise": ((.085,.043,.035),(1,.68,.43),(1,.29,.09),(570,165,660,125)),
            "midnight": ((.009,.015,.038),(.63,.78,1),(.19,.57,1),(350,140,830,90)),
            "gallery": ((.28,.29,.30),(1,.98,.95),(.84,.94,1),(480,190,390,130)),
        }[look]
        lights[0].data.color,lights[2].data.color = key,rim
        if plan["graph"].get("studio",{}).get("fixed"):
            location_light(scene,look,key)
            powers = [p*.45 for p in powers]
        for lamp,power in zip(lights,powers):
            lamp.parent = rig
            lamp.data.energy = power
        scene.world.color = world
        def follow(row):
            focus = plan["graph"]["takes"][row].get("focus")
            if focus:
                position = objects[focus].matrix_world.translation
                rig.location = (position.x,position.y,position.z-1)
        def apply_pose(scene):
            if preview:
                step = scene.frame_current-1
                row,column = divmod(step,len(samples[0]))
                t = samples[row][column]
            else:
                row,t = plan["index"], (scene.frame_current-1)/(frames-1)
            pose(row,t)
            reveal(row,t)
            guides(row)
            follow(row)
        bpy.app.handlers.frame_change_pre.append(apply_pose)
        scene.frame_start,scene.frame_end=1,frames
        scene.render.filepath=str(Path.cwd()/"####").replace("{","{{").replace("}","}}")
        bpy.ops.render.render(animation=True)
        return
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
    payload = sys.argv[sys.argv.index("--")+1]
    if payload == "--studio-data":
        payload = Path("scene.json").read_text(encoding="utf-8")
    plan, frames = json.loads(payload)
    validate(plan)
    if type(frames) is not int or not 2 <= frames <= 240:
        raise ValueError("Invalid frame count")
    inspect = [int(i) for i in sys.argv[sys.argv.index("--survey")+1:]] if "--survey" in sys.argv else []
    render(plan, frames, "--preview" in sys.argv, inspect)
