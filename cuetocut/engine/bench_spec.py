"""Bounded, non-executable camera and assembly instructions shared with Blender."""

from math import atan2, cos, pi, radians, sin, sqrt

VIEWS = {
    "bike": (
        "bike",
        "Red or requested-color road motorcycle on a roller. Rear wheel turns. Tracking hero shot.",
    ),
    "reveal": ("bike", "Move from the whole bike into the spinning turbo. Only for a turbocharged example."),
    "wheel_reveal": (
        "bike",
        "Open tight on a turning rear tire with a cream rim stripe. Match cut to the spinning turbo "
        "within the first two seconds. Pull back to the motorcycle and push into the impeller for the next cut.",
    ),
    "drive": (
        "bike",
        "Tight crop on rotating rear wheel and roller; no wheel slip or visible chain articulation.",
    ),
    "brakes": (
        "bike",
        "Front wheel braking to rest with a fixed caliper and rotating disc. No ABS demonstration.",
    ),
    "return": ("bike", "Track back from rear wheel to full bike on dyno as wheel accelerates."),
    "turbine": ("rotor", "Spinning turbine, orange exhaust outwards, cutaway hot side."),
    "shaft": ("rotor", "Move across shared marked shaft linking both wheels, no mixing of gases."),
    "compressor": ("rotor", "Fresh blue air enters from the right. Cut to the open diffuser: equal-size dots move closer together as air density rises. Widen to separate streams."),
    "lag": ("rotor", "Both rotors slow at first then spool up together. Throttle itself is off screen."),
    "intake": ("motor", "Intake valve opens as piston descends. Blue air fills a cylinder."),
    "compression": ("motor", "Closed valves, piston rises and traps the charge. No ignition yet."),
    "combustion": ("motor", "Compression, spark, expansion, piston drives a crank on the power stroke."),
    "power": ("motor", "Spark near top dead center, expansion drives piston down."),
    "twin": (
        "twin",
        "Two angled cylinders at 90 degrees with moving pistons and shared crankpin. No combustion.",
    ),
    "crank": ("twin", "Move into a shared crankpin on a 90 degree V twin, both rods in motion."),
}
PAINTS = {
    "red": "E81825",
    "orange": "F45815",
    "blue": "1B59DB",
    "green": "72BA22",
    "silver": "BDC4CD",
    "black": "222837",
}
TWIN_CAMERAS = {
    "twin_pair": "Show both pistons, heads, rods and pin, with a gentle orbit.",
    "twin_joint": "Macro tracking the common pin and the two independently pivoting rod ends.",
    "twin_bore": "Macro on the right bore, its charge, both valves, crown and plug.",
    "twin_link": "Right cylinder and connecting rod down to the rotating shaft.",
    "twin_reveal": "Pull out from the right chamber to the two moving pistons and common shaft.",
}
VIEWS.update({key: ("twin", info) for key, info in TWIN_CAMERAS.items()})


def bank_pose(degrees, right):
    """Angle from right TDC. A single crank throw drives two constrained sliders."""
    phase = radians(degrees + (0 if right else 90))
    x, z = .18 * sin(phase), .18 * cos(phase)
    rise = sqrt(.635**2 - x*x)
    return x, z, -atan2(x, rise), z + rise


def valve_lift(degrees):
    """Ideal four-stroke demonstration. Negative angles turn the uncharged assembly."""
    def lift(start):
        return .051 * sin(pi * (degrees - start) / 180)**2 if start < degrees < start + 180 else 0.
    return lift(0), lift(540)

TIMES = (0.0, 0.10, 0.20, 0.30, 0.40, 0.47, 0.50, 0.53, 0.60, 0.80, 1.0)
SHAFT_SPEED = 3.05


def rotor_phase(takes, index):
    """Keep one absolute angle through a cut from turbine to shaft to compressor."""
    # Pose samples include both endpoints. Advance one more frame across a cut.
    # Use an assembly-space index so a camera adjustment cannot rotate adjacent takes.
    def shaft_start(i):
        return -SHAFT_SPEED * takes[i]["frames"] / 48 - radians(16)

    def advance(i):
        return SHAFT_SPEED * (takes[i]["frames"] + 1) / 24

    view = takes[index]["view"]
    if view == "shaft":
        return shaft_start(index)
    if view == "turbine" and index + 1 < len(takes) and takes[index + 1]["view"] == "shaft":
        return shaft_start(index + 1) - advance(index)
    if view == "compressor" and index:
        previous = takes[index - 1]["view"]
        if previous in ("shaft", "turbine"):
            return (shaft_start(index - 1) if previous == "shaft" else 0) + advance(index - 1)
    return 0.0  # Separate demonstrations, including the lag replay, get their own clock.


def validate(plan, count):
    if not isinstance(plan, dict) or set(plan) != {"paint", "turbo", "takes"}:
        raise ValueError("Invalid assembly plan")
    if (
        type(plan["turbo"]) is not bool
        or type(plan["paint"]) is not str
        or plan["paint"] not in PAINTS
        or not isinstance(plan["takes"], list)
        or not 1 <= count <= 8
        or len(plan["takes"]) != count
    ):
        raise ValueError("Invalid assembly, paint or take count")
    for i, take in enumerate(plan["takes"], 1):
        if not isinstance(take, dict) or not isinstance(take.get("view"), str):
            raise ValueError("Invalid assembly shot")
        fields = {"scene", "view", "yaw", "pitch", "scale", "frames"}
        if take["view"] in TWIN_CAMERAS:
            fields.update(("start_deg", "end_deg"))
            a, b = take.get("start_deg"), take.get("end_deg")
            if type(a) is not int or type(b) is not int or not -720 <= a < b <= 720 or b - a > 360:
                raise ValueError("Expected an increasing crank interval of at most 360 degrees in -720..720")
        if set(take) != fields:
            raise ValueError("Unknown shot fields")
        if not isinstance(take["view"], str) or take["view"] not in VIEWS:
            raise ValueError("Unknown assembly")
        for k, lo, hi in (
            ("scene", i, i),
            ("yaw", -12, 12),
            ("pitch", -6, 8),
            ("scale", 93, 123),
            ("frames", 2, 240),
        ):
            if type(take[k]) is not int or not lo <= take[k] <= hi:
                raise ValueError("Out of bounds " + k)
        if (take["view"] in ("reveal", "wheel_reveal") or VIEWS[take["view"]][0] == "rotor") and not plan["turbo"]:
            raise ValueError("Turbo hardware missing")
    return plan
