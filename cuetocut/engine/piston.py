"""Draw a generic slider-crank in a section view using FFmpeg's existing ASS renderer."""

import math
import tempfile
from pathlib import Path

from .media import FPS, digest, extract_frame, ff

STROKE_ACTIONS = {
    "intake": "The piston descends. Fresh charge enters through the open intake valve.",
    "compression": "The piston rises, compressing the charge with both valves closed.",
    "power": "A spark flashes near the top. Expanding combustion gases push the piston down.",
    "exhaust": "The piston rises, expelling spent gas through the open exhaust valve.",
}
STROKES = tuple(STROKE_ACTIONS)
CAD_ACTIONS = {
    "v_exterior": "The camera arcs around the fully assembled, stationary engine.",
    "v_reveal": "The outer housings separate to expose the stationary pistons, rods and shaft.",
    "v_pistons": "The pistons reciprocate along the two cylinder axes while their rods drive the shaft.",
    "v_bearings": "A side camera shows the gold and teal rod ends on separate crankpins of the same rotating shaft.",
    "v_pin_pair": "An oblique cutaway shows both crankpin faces inside their rod ends. Main journals and webs are translucent. Gold and teal leaders follow pin 1 and pin 2 through the turn in the film's language.",
    "v_crank": "A gold point tracks one crankpin around a white cross at the shaft axis. The key is in the film's language.",
    "v_close": "The housings return around the stationary internals, ending on the fully assembled engine.",
}
CAD_TAKES = ("v_exterior", "v_reveal", "v_pistons", "v_bearings", "v_pin_pair", "v_crank")
CAD_VIEWS = tuple(CAD_ACTIONS)
VIEWS = ("v_layout", "v_drive", "v_model", *CAD_VIEWS, *STROKES)
CAD_CREDITS = (
    {
        "title": "V-twin piston engine", "artist": "Innerscene", "license": "CC0 1.0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "source": "https://www.innerscene.com/tools/library/3d-parts/v-twin-piston-engine-337331e2",
        "changes": "STEP parçaları hareketlendirildi, malzemeler ve kamera CueToCut’ta hazırlandı.",
    }, {
        "title": "Studio Small 09", "artist": "Sergej Majboroda / Poly Haven", "license": "CC0 1.0",
        "license_url": "https://creativecommons.org/publicdomain/zero/1.0/",
        "source": "https://polyhaven.com/a/studio_small_09", "changes": "Üç boyutlu çekim için stüdyo ışığı.",
    },
)
LABELS = {
    "tr": ("Emme", "Sıkıştırma", "Güç", "Egzoz"),
    "en": ("Intake", "Compression", "Power", "Exhaust"),
}
DARK = "14292F"
EDGE = "59747A"
STEEL = "AFBEBA"
LIGHT = "ECF3E8"
BRASS = "EDB56D"
COOL = "7CDFCC"
RADIUS = 48
ROD = 164
HEAD = 239
FRAMES = 4 * FPS
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
ScaledBorderAndShadow: yes
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Drawing,Arial,36,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def slider(angle, axis):
    """Return crankpin and wrist-pin height in cylinder-local coordinates."""
    relative = angle - axis
    x, y = RADIUS * math.sin(relative), RADIUS * math.cos(relative)
    return (x, y), y + math.sqrt(ROD**2 - x**2)


def ring(x, y, radius, n=32):
    return [
        (
            x + radius * math.cos(i * math.tau / n),
            y + radius * math.sin(i * math.tau / n),
        )
        for i in range(n)
    ]


def rect(left, low, right, high):
    return [(left, low), (right, low), (right, high), (left, high)]


def bar(a, b, width):
    dx, dy = b[0] - a[0], b[1] - a[1]
    factor = width / (2 * math.hypot(dx, dy))
    x, y = -dy * factor, dx * factor
    return [
        (a[0] + x, a[1] + y),
        (b[0] + x, b[1] + y),
        (b[0] - x, b[1] - y),
        (a[0] - x, a[1] - y),
    ]


def cylinder(draw, angle, axis, phase, progress, rod_color=None, elapsed=0):
    pin, wrist = slider(angle, axis)
    crown = wrist + 17
    draw("1F3840", rect(-45, 89, 45, HEAD + 1))
    for side in (-1, 1):
        draw(
            "344C53",
            [(side * 47, 91), (side * 59, 91), (side * 54, 34), (side * 44, 42)],
        )
    for side in (-1, 1):
        left = -54 if side < 0 else 43
        draw(EDGE, rect(left, 87, left + 11, HEAD + 6))
        draw(STEEL, rect(left + 3, 90, left + 5, HEAD + 5))
        for h in range(112, 236, 14):
            draw("809796", rect(left - 4, h, left + 15, h + 3))
    if phase is not None:
        charge = ("285858", "346461", "98562E", "4E6063")[phase]
        if phase == 2 and elapsed < 0.21:
            charge = "346461"
        draw(charge, rect(-42, crown, 42, HEAD))
        if phase == 2 and 0.085 < elapsed < 0.21:
            # Show the flame front spreading from the plug through the compressed charge.
            radius = 42 * min(1, (elapsed - 0.085) / 0.125)
            for reach, color in ((radius, "ECB35C"), (radius * 0.76, "AB622F")):
                levels = [crown + (HEAD - crown) * row / 8 for row in range(9)]
                edge = [(math.sqrt(reach**2 - (y - HEAD + 4)**2), y)
                        for y in levels if abs(y - HEAD + 4) < reach]
                if len(edge) >= 2:
                    draw(color, [(-x, y) for x, y in edge] + list(reversed(edge)))
        # Both stems stay in their guides. Only the active valve lifts off its seat.
        for side, active in ((-1, phase == 0), (1, phase == 3)):
            x = side * 24
            port = (side * 72, HEAD + 33)
            draw(EDGE, bar(port, (x, HEAD + 2), 17))
            draw(DARK, bar(port, (x, HEAD + 2), 10))
            lift = 5.5 + 4 * math.sin(math.pi * progress) if active else 0
            draw(STEEL, rect(x - 2, HEAD - lift, x + 2, HEAD + 29 - lift))
            draw(COOL if active else LIGHT, rect(x - 9, HEAD - lift - 2, x + 9, HEAD - lift + 1))
            if active and 0.06 < progress < 0.94:
                for j in range(3):
                    t = ((progress * 2 + j / 3) % 1) * 0.83
                    if phase == 3:
                        t = 0.83 - t
                    draw(
                        COOL if phase == 0 else STEEL,
                        ring(
                            port[0] + (x - port[0]) * t,
                            port[1] + (HEAD + 2 - port[1]) * t,
                            1.9,
                            10,
                        ),
                    )
                # The chevron travels inside the open duct, indicating the direction of flow.
                t = (progress * 1.65) % 1 if phase == 0 else 1 - (progress * 1.65) % 1
                tx, ty = (
                    port[0] + (x - port[0]) * (0.12 + 0.64 * t),
                    port[1] - 31 * (0.12 + 0.64 * t),
                )
                direction = 1 if phase == 0 else -1
                dx, dy = -side * direction, -direction
                draw(
                    COOL if phase == 0 else LIGHT,
                    [
                        (tx + dx * 4, ty + dy * 4),
                        (tx - dx * 4 + 2 * dy, ty - dy * 4 - 2 * dx),
                        (tx - dx * 4 - 2 * dy, ty - dy * 4 + 2 * dx),
                    ],
                )
        for i in range(12):
            x = -34 + (i * 29 % 68)
            y = crown + (HEAD - crown) * (0.12 + 0.75 * ((i * 0.618 + progress * 0.2) % 1))
            color = COOL if phase == 2 and elapsed < 0.16 else (COOL, COOL, BRASS, STEEL)[phase]
            draw(color, ring(x, y, 1.5, 8))
    else:
        draw(EDGE, rect(-51, HEAD, 51, HEAD + 7))
        draw(STEEL, [(-54, HEAD + 7), (-50, HEAD + 15), (48, HEAD + 15), (54, HEAD + 7)])
        draw(EDGE, rect(-25, HEAD + 15, 25, HEAD + 20))
    for left, right in ((-53, -33), (-15, 15), (33, 53)):
        draw(STEEL, rect(left, HEAD, right, HEAD + 4))
    if phase is not None:
        # The spark plug is fixed in the head, with two separate electrodes over the crown.
        draw(STEEL, rect(-4.5, HEAD - 2, 4.5, HEAD + 10))
        draw("CFDCD8", rect(-3, HEAD + 10, 3, HEAD + 21))
        for height in (12, 16, 20):
            draw(LIGHT, rect(-4.3, HEAD + height, 4.3, HEAD + height + 2))
        draw(BRASS, rect(-1.8, HEAD + 22, 1.8, HEAD + 27))
        draw(STEEL, rect(-1, HEAD - 4, 1, HEAD))
        draw(STEEL, [(-4, HEAD), (-2.8, HEAD), (-2.8, HEAD - 5.5), (-0.5, HEAD - 5.5),
                     (-0.5, HEAD - 7), (-4, HEAD - 7)])
        if phase == 2 and 0.065 <= elapsed < 0.17:
            draw("FFD377", [(-3, HEAD - 4), (0, HEAD - 1.5), (1.5, HEAD - 3.7),
                            (3.6, HEAD - 1), (2.6, HEAD - 5.3), (0.9, HEAD - 4.4),
                            (-0.8, HEAD - 7), (-0.8, HEAD - 4.3)])
    # Crank web, rod, and piston use the same two actual pin centres in every frame.
    if not rod_color:
        draw("BD824F", bar((0, 0), pin, 17))
        draw(BRASS, bar((0, 0), pin, 6))
    draw(rod_color or EDGE, bar(pin, (0, wrist), 14))
    draw(LIGHT if rod_color else STEEL, bar(pin, (0, wrist), 4))
    draw(
        "7E9290",
        [
            (-40, crown),
            (40, crown),
            (40, wrist - 11),
            (30, wrist - 18),
            (15, wrist - 18),
            (9, wrist - 9),
            (-9, wrist - 9),
            (-15, wrist - 18),
            (-30, wrist - 18),
            (-40, wrist - 11),
        ],
    )
    for left, right, color in (
        (-39, -34, "617A7C"),
        (-34, -24, "99ACA9"),
        (-24, -13, "C2CDCA"),
        (-13, 5, "D6DDD5"),
        (5, 22, "B0BEBA"),
        (22, 33, "95A7A5"),
        (33, 40, "6E8688"),
    ):
        draw(color, rect(left, wrist - 7, right, crown - 1))
    draw("FFD56C" if phase is not None else LIGHT, rect(-40, crown - 4, 40, crown))
    for groove in (7, 11):
        draw(DARK, rect(-40, crown - groove, 40, crown - groove + 1.5))
    for x, y, r in ((*pin, 9), (0, wrist, 7)):
        draw(rod_color or BRASS, ring(x, y, r))
        draw(DARK, ring(x, y, r * 0.48))


def ass_color(rgb):
    return rgb[4:6] + rgb[2:4] + rgb[:2]


def timestamp(frame):
    return f"0:00:{frame * 100 // FPS // 100:02d}.{frame * 100 // FPS % 100:02d}"


def draw_frame(view, progress, language):
    paths = []
    twin = view in ("v_layout", "v_drive")
    elapsed = progress
    if not twin:
        # Hold at dead centre so the viewer can see the valve state before the piston moves.
        progress = min(1.0, max(0.0, (progress - 0.16) / 0.77))
    scale = (1.64 if view == "v_drive" else 1.48) if twin else 0.96
    cx, cy = (343, 831) if twin else (159, 625)

    def painter(axis, depth=0, origin=(cx, cy), zoom=scale, clip=""):
        cos, sin = math.cos(axis), math.sin(axis)
        ox, oy = origin[0] + zoom * depth, origin[1] + zoom * depth * 0.34

        def polygon(color, points):
            coords = [
                f"{round(ox + zoom * (x * cos + y * sin))} {round(oy + zoom * (x * sin - y * cos))}"
                for x, y in points
            ]
            path = "m " + coords[0] + " l " + " ".join(coords[1:])
            paths.append(r"{\an7\pos(0,0)\p1\bord0\shad0" + clip + r"\1c&H" + ass_color(color) + "&}" + path)

        return polygon

    def label(x, y, size, color, text):
        paths.append(
            r"{\an5\pos(" + f"{x},{y}" + r")\fs" + str(size) + r"\b1\1c&H" + ass_color(color) + "&}" + text
        )

    phase = None if twin else STROKES.index(view)
    angle = 0.32 + math.tau * progress if twin else math.pi * (phase + progress)
    outer = painter(0)
    # Sectioned crankcase with bolted feet gives both cylinder banks one fixed housing.
    case = [
        (-84, -55),
        (-71, -22),
        (-72, 28),
        (-56, 59),
        (-34, 72),
        (34, 72),
        (56, 59),
        (72, 28),
        (71, -22),
        (84, -55),
        (65, -64),
        (-65, -64),
    ]
    outer("77908F", case)
    outer("374E53", [(x * 0.97, y * 0.96) for x, y in case])
    for side in (-1, 1):
        for x, y in ((71, -53), (57, 34), (33, 59)):
            outer(STEEL, ring(x * side, y, 4, 6))
            outer("4A6366", ring(x * side, y, 1.8, 6))
    for radius, color in ((64, EDGE), (61, "243C43"), (54, "304950"), (49, "22383F")):
        outer(color, ring(0, 0, radius, 80))
    for i in range(12):
        tick = i * math.tau / 12
        outer(STEEL, ring(57 * math.cos(tick), 57 * math.sin(tick), 1.2, 8))
    depth = 23 if view == "v_layout" else 0
    if twin:
        px, py = RADIUS * math.sin(angle), RADIUS * math.cos(angle)
        # Keep one rear crank cheek in section. A second web would hide the shared pin.
        rear_cheek = painter(0, -depth)
        rear_cheek("9C7F61", bar((0, 0), (px, py), 20))
        rear_cheek("B79B76", bar((0, 0), (px, py), 6))
        if view == "v_drive":
            orbit = painter(0, depth)
            for step in range(20):
                a = math.tau * step / 20
                b = a + 0.15
                orbit(
                    "6B8885",
                    bar(
                        (RADIUS * math.sin(a), RADIUS * math.cos(a)),
                        (RADIUS * math.sin(b), RADIUS * math.cos(b)),
                        1.5,
                    ),
                )
        cylinder(painter(-math.pi / 6, -depth), angle, -math.pi / 6, None, progress, COOL)
        # The two bearing eyes occupy different axial planes at the same angle and crank throw.
        if depth:
            for x, y, width in ((0, 0, 19), (RADIUS * math.sin(angle), RADIUS * math.cos(angle), 12)):
                rear = (x - depth, y + depth * 0.34)
                front = (x + depth, y - depth * 0.34)
                outer("8A6543", bar(rear, front, width))
                outer(BRASS, bar(rear, front, width * 0.38))
        cylinder(painter(math.pi / 6, depth), angle, math.pi / 6, None, progress, "F08E71")
        if depth:
            # Cut through the middle of both bearing eyes so the same metal continues
            # through both coloured halves. Only the end nearest the viewer has an end face.
            span = depth + 11
            rear, nose = (px - span, py + span * 0.34), (px + span, py - span * 0.34)
            outer("B3874E", bar(rear, nose, 12))
            outer("FFDA85", bar(rear, nose, 7))
            outer("FFE6A8", [(nose[0] + x * 0.45, nose[1] + y) for x, y in ring(0, 0, 6)])
        else:
            # Looking down the shaft axis, the two big-end bores project onto a single centre.
            outer(DARK, ring(px, py, 10))
            outer("FFDA85", ring(px, py, 6.5))
    else:
        cylinder(outer, angle, 0, phase, progress, elapsed=elapsed)
    front = painter(0, depth)
    front(BRASS, ring(0, 0, 13))
    front(DARK, ring(0, 0, 7))
    end = (0, 0)
    if depth:
        # The main journal projects beyond the front web; its visible stripe rotates around
        # the fixed shaft axis, unlike the crankpin oscillating on the connecting rods.
        root = (depth, -depth * 0.34)
        end = (depth + 39, -(depth + 39) * 0.34)
        outer("9C713D", bar(root, end, 18))
        outer(BRASS, bar(root, end, 7))
        outer(BRASS, ring(*end, 9))
        outer("795B47", ring(*end, 6))
        outer(LIGHT, ring(end[0] + 4 * math.sin(angle), end[1] + 4 * math.cos(angle), 1.7))
    if twin:
        tr = language == "tr"
        gold = "FFDA85"
        outer(LIGHT, bar((end[0] - 5, end[1]), (end[0] + 5, end[1]), 1.3))
        outer(LIGHT, bar((end[0], end[1] - 5), (end[0], end[1] + 5), 1.3))
        inset = painter(0, origin=(340, 320), zoom=1)
        inset("1C363D", rect(-252, -92, 252, 88))
        if view == "v_layout":
            # An axial section shows the unbroken pin inside the two adjacent rod bearings.
            for x, color, name in (
                (-69, COOL, "Sol biyel" if tr else "Left rod"),
                (69, "F08E71", "Sağ biyel" if tr else "Right rod"),
            ):
                inset(color, rect(x - 10, 5, x + 10, 34))
                inset(color, rect(x - 33, -27, x + 33, 17))
                inset(DARK, rect(x - 27, -16, x + 27, 6))
                label(340 + x, 263, 29, color, name)
            inset("956C39", rect(-150, -13, 150, 5))
            inset(gold, rect(-150, -8, 150, 2))
            inset(gold, bar((0, -16), (0, -36), 2))
            label(340, 383, 30, gold, "Ortak krank pimi" if tr else "Shared crankpin")
            outer(BRASS, bar((end[0] + 9, end[1]), (99, -34), 1.5))
            label(524, 916, 30, BRASS, "Mil ekseni" if tr else "Shaft axis")
        else:
            # Front projection preserves the orbit, with one stationary axis marker.
            center = (-105, 0)
            for n in range(30):
                a, b = math.tau * n / 30, math.tau * (n + 0.55) / 30
                inset(
                    "9BADAA",
                    bar(
                        (center[0] + 54 * math.sin(a), 54 * math.cos(a)),
                        (center[0] + 54 * math.sin(b), 54 * math.cos(b)),
                        2.3,
                    ),
                )
            marker = (center[0] + 54 * math.sin(angle), 54 * math.cos(angle))
            inset("9A784A", bar(center, marker, 5))
            inset(gold, ring(*marker, 8))
            inset(LIGHT, bar((center[0] - 10, 0), (center[0] + 10, 0), 3))
            inset(LIGHT, bar((center[0], -10), (center[0], 10), 3))
            inset(gold, ring(-7, 23, 6))
            inset(LIGHT, bar((-13, -28), (-1, -28), 2.5))
            inset(LIGHT, bar((-7, -34), (-7, -22), 2.5))
            label(438, 296, 30, gold, "Dönen pim" if tr else "Orbiting pin")
            label(448, 348, 30, LIGHT, "Sabit eksen" if tr else "Fixed axis")
    if not twin:
        label(326, 141, 52, LIGHT, LABELS[language][phase])
        # Side by side, both views stay between the upper and lower social caption bands.
        # The detail includes the full travel of the crown, not just the cylinder head.
        panel = painter(0, origin=(435, 520), zoom=1)
        panel("476068", rect(-155, -170, 155, 170))
        panel("1B333A", rect(-153, -168, 153, 168))
        zoom = 2.04
        magnified = painter(0, origin=(435, 419 + zoom * HEAD), zoom=zoom,
                            clip=r"\clip(282,352,588,688)")
        cylinder(magnified, angle, 0, phase, progress, elapsed=elapsed)
        # Keep the pointer attached to the physical slider, even during the initial hold.
        _, wrist = slider(angle, 0)
        y = 419 + zoom * (HEAD - wrist - 15)
        marker = painter(0, origin=(267, y), zoom=1)
        marker("FFD56C", [(-10, 11), (8, 0), (-10, -11)])
    return paths


def render(cache, view, language, animated=True):
    if view not in VIEWS or language not in LABELS:
        raise ValueError("Bilinmeyen motor kesiti veya dil.")
    folder = cache / "clips"
    folder.mkdir(exist_ok=True, parents=True)
    if view == "v_model" or view in CAD_VIEWS:
        name = view.replace("_", "-") + (f"-{language}" if view in ("v_crank", "v_pin_pair") else "")
        master = Path(__file__).parent / "assets" / "v-twin" / (name + ".mp4")
        if view == "v_close":
            opening = master.with_name("v-reveal.mp4")
            master = folder / f"v-close-{digest(opening)[:16]}.mp4"
            if not master.is_file():
                with tempfile.TemporaryDirectory(dir=folder) as tmp:
                    clip = Path(tmp) / "close.mp4"
                    ff("-i", opening, "-vf", "reverse", "-an", "-c:v", "libx264", "-crf", "16",
                       "-pix_fmt", "yuv420p", "-movflags", "+faststart", clip)
                    clip.replace(master)
        if animated:
            return master
        still = folder / ("piston-v1-model.png" if view == "v_model" else f"piston-{name}-{digest(master)[:16]}.png")
        if not still.is_file():
            with tempfile.TemporaryDirectory(dir=folder) as temporary:
                image = Path(temporary) / "model.png"
                extract_frame(master, image, width=720)
                image.replace(still)
        return still
    suffix = ".mp4" if animated else ".png"
    version = 8
    target = folder / f"piston-v{version}-{view}-{language}{suffix}"
    if target.is_file():
        return target
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        work = Path(temporary)
        with (work / "section.ass").open("w", encoding="utf-8") as file:
            file.write(HEADER)
            count = FRAMES if animated else 1
            for frame in range(count):
                start, end = timestamp(frame), timestamp(frame + 1)
                progress = frame / (FRAMES - 1) if animated else (0.91 if view == "v_layout" else 0.5)
                for path in draw_frame(view, progress, language):
                    file.write(f"Dialogue: 0,{start},{end},Drawing,,0,0,0,,{path}\n")
        encoding = (
            ["-c:v", "libx264", "-preset", "veryfast", "-crf", "17", "-pix_fmt", "yuv420p"]
            if animated
            else []
        )
        name = "section" + suffix
        ff(
            "-f",
            "lavfi",
            "-i",
            f"color=c=0x{DARK}:s=720x1280:r={FPS}",
            "-vf",
            "ass=section.ass",
            "-frames:v",
            str(count),
            "-an",
            *encoding,
            name,
            cwd=work,
        )
        (work / name).replace(target)
    return target


def linkage_preview(cache, language):
    """Show the director both actual projections when repairing a mechanical diagram."""
    overview, drive = (render(cache, view, language, animated=False) for view in ("v_layout", "v_drive"))
    sheet = overview.with_name(f"{overview.stem}_{drive.stem}.jpg")
    if not sheet.exists():
        with tempfile.TemporaryDirectory(dir=sheet.parent) as folder:
            output = Path(folder) / "preview.jpg"
            ff(
                "-i",
                overview,
                "-i",
                drive,
                "-filter_complex",
                "[0:v]crop=720:780:0:210,scale=360:390[a];"
                "[1:v]crop=720:780:0:210,scale=360:390[b];[a][b]hstack",
                "-frames:v",
                "1",
                output,
            )
            output.replace(sheet)
    return sheet


def stroke_preview(cache, language):
    """Give the director actual start, ignition and end states of the four available strokes."""
    clips = [render(cache, view, language) for view in STROKES]
    sheet = clips[0].with_name(clips[0].stem + "-cycle.jpg")
    return sequence_preview(clips, sheet, "eq(n,0)+eq(n,16)+eq(n,84)", "crop=560:364:48:338,scale=336:218")


def cad_preview(cache, language):
    """Show the actual assembly closed, separating and running, including the labeled crankpin."""
    clips = [render(cache, view, language) for view in CAD_TAKES]
    signature = "-".join(digest(clip)[:12] for clip in clips)
    sheet = cache / "clips" / f"cad-v1-{language}-{signature}.jpg"
    return sequence_preview(clips, sheet, "eq(n,0)+eq(n,38)+eq(n,78)", "crop=720:950:0:210,scale=220:-2")


def sequence_preview(clips, sheet, samples, framing):
    if not sheet.is_file():
        with tempfile.TemporaryDirectory(dir=sheet.parent) as folder:
            output = Path(folder) / "cycle.jpg"
            inputs = [arg for clip in clips for arg in ("-i", clip)]
            rows = [f"[{i}:v]select='{samples}',{framing},tile=3x1[row{i}]" for i in range(len(clips))]
            stack = "".join(f"[row{i}]" for i in range(len(clips))) + f"vstack=inputs={len(clips)}"
            ff(*inputs, "-filter_complex", ";".join([*rows, stack]), "-frames:v", 1, output)
            output.replace(sheet)
    return sheet
