"""Compile a film into continuous local transforms. No user code is evaluated."""
import math
from . import blender_scene


AXES = ("x","y","z","rx","ry","rz","sx","sy","sz")
REST = (0.,)*6+(1.,)*3


def channel(row, parts, pose):
    words = row.split() if isinstance(row,str) and len(row)<300 else []
    if not 5<=len(words)<=19 or len(words)%2!=1:
        raise ValueError("channel needs node axis easing and time/value pairs")
    name,axis,ease = words[:3]
    if name not in parts or parts[name][1]=="rod" or axis not in AXES or ease not in ("linear","smooth","accelerate","brake"):
        raise ValueError("unknown node, axis or easing: "+row[:80])
    i = AXES.index(axis)
    points = [(0.,pose.get(name,REST)[i])]
    for j in range(3,len(words),2):
        t,value = blender_scene.numbers(words[j:j+2],2,7200)
        if not 0<=t<=1 or i<3 and abs(value)>60 or i>=6 and not .05<=value<=4:
            raise ValueError("time or transform outside limits: "+row[:80])
        if t==0 and j==3 and value==points[0][1]:
            continue
        if t<=points[-1][0]:
            raise ValueError(f"{name} {axis} starts at inherited {points[0][1]}. Supply increasing times after 0")
        points.append((t,value))
    if len(points)==1:
        raise ValueError("channel needs an end value")
    if points[-1][0]<1:
        points.append((1.,points[-1][1]))
    return name,i,(ease,points)


def sample(curve,t):
    ease,points = curve
    for (left,start),(right,end) in zip(points,points[1:]):
        if t<=right:
            if t==right:
                return end
            u = (t-left)/(right-left)
            if ease=="smooth":
                u = u*u*(3-2*u)
            elif ease=="accelerate":
                u = u*u
            elif ease=="brake":
                u = 1-(1-u)**2
            return start+(end-start)*u
    return points[-1][1]


def compile_take(row,parts,pose):
    channels = row["channels"]
    if not isinstance(channels,list) or not 1<=len(channels)<=100:
        raise ValueError("each shot needs 1 to 100 animation channels")
    curves = {}
    for instruction in channels:
        node,i,curve = channel(instruction,parts,pose)
        if i in curves.setdefault(node,{}):
            raise ValueError("duplicate axis for "+node)
        curves[node][i] = curve
    # A node not keyed in this shot stays where the previous shot left it.
    end_pose = {}
    tracks = []
    for node in sorted(set(pose)|set(curves)):
        axes = curves.get(node,{})
        initial = pose.get(node,REST)
        stretch = initial[6:]!=REST[6:] or any(i>=6 for i in axes)
        times = {0.,1.}
        for _,points in axes.values():
            times.update(t for t,_ in points)
        if len(times)>12:
            raise ValueError("align the keys on axes of "+node+" to at most 12 distinct times")
        if any(ease!="linear" for ease,_ in axes.values()):
            for t in (.5,.25,.75,.125,.875,.375,.625):
                if len(times)<12:
                    times.add(t)
        tokens = [node,"scale"] if stretch else [node]
        for t in sorted(times):
            values = tuple(sample(axes[i],t) if i in axes else v for i,v in enumerate(initial))
            channels_out = values if stretch else values[:6]
            tokens.extend(format(v,".7g") for v in (t,*channels_out))
        if values!=REST:
            end_pose[node] = values
        tracks.append(" ".join(tokens))
    take = dict(focus=row["focus"],reference=row["reference"],camera=row["camera"],tracks=tracks)
    for key in ("alignment","trace"):
        if row.get(key):
            take[key] = row[key]
    return take,end_pose


def compile_film(design, rows, count):
    parts = blender_scene.parse_parts(design["parts"])
    if not isinstance(rows,list) or not 1<=count<=8 or len(rows)!=count:
        raise ValueError("one take per spoken beat required")
    if len(design["parts"])>120:
        raise ValueError("maximum 120 parts")
    result = dict(parts=design["parts"],studio=design["studio"],takes=[])
    blender_scene.studio_design(result["studio"],parts)
    pose = {}
    for number,row in enumerate(rows,1):
        try:
            if type(row["scene"]) is not int or row["scene"]!=number:
                raise ValueError("wrong scene order")
            take,pose = compile_take(row,parts,pose)
            blender_scene.parse_graph(dict(result,takes=[take]))
        except (TypeError,ValueError,KeyError,OverflowError) as exc:
            raise ValueError(f"Shot {number}: {exc}") from exc
        result["takes"].append(take)
    return result


def check_cuts(graph):
    """Compare every terminal/initial transform, including omitted nodes, on cache hits too."""
    parts,shots = blender_scene.parse_graph(graph)
    previous = {}
    for _,_,tracks in shots:
        for name in parts:
            initial = tracks[name][0][1:] if name in tracks else REST
            start = initial+REST[len(initial):]
            if not all(math.isclose(a,b,abs_tol=1e-6) for a,b in zip(start,previous.get(name,REST),strict=True)):
                raise ValueError("discontinuity on "+name)
        previous = {name:keys[-1][1:]+REST[len(keys[-1])-1:] for name,keys in tracks.items()}
