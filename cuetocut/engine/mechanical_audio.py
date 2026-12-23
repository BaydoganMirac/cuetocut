"""Short Foley cues locked to local rig time, independent of the length of the film."""
import math
from array import array

from .render import FPS


def effect(view, cue, seconds, rate, *, comeback=False):
    """Return a mono voice-safe stem, or leave unrelated or silent cues to the existing mixer."""
    import numpy as np

    if cue not in ("workshop", "impact", "metal", "sweep", "wind"):
        return None
    from .bench_spec import TWIN_CAMERAS
    if view in TWIN_CAMERAS:
        view = {"impact": "power", "wind": "intake"}.get(cue, "twin")
    if view not in {"wheel_reveal", "reveal", "bike", "drive", "return", "turbine", "shaft", "lag",
                    "compressor", "intake", "compression", "combustion", "power", "twin", "crank"}:
        return None
    size = round(seconds * rate)
    t = np.arange(size) / rate
    u = t / seconds
    rng = np.random.default_rng(701)
    tau = math.tau

    def ramp(x):
        x = np.clip(x, 0., 1.)
        return x*x*(3-2*x)

    def phase(f):
        return np.cumsum(f) * (tau/rate)

    def engine(rpm):
        p = phase(rpm / 120 * (1 + .014*np.sin(21*t)))
        value = 0.
        for lag in (0, tau*285/720):
            q = (p + lag) % tau
            value += np.exp(-q*2)*np.sin(3*q) + .29*np.sin(3*q)+.16*np.sin(5*q)+.11*np.sin(8*q)
        return np.tanh(1.4*value + .033*rng.standard_normal(size))

    def wind():
        raw = rng.standard_normal(size)
        return np.convolve(raw, [.28, .35, .12, -.12, -.35, -.28], mode="same")

    if view in ("combustion", "power"):
        # First bright spark in bench_motor; power begins just before top dead centre.
        frame = math.ceil((round(seconds*FPS)-1)*(.494 if view == "combustion" else .004/.51))
        age = t - frame/FPS
        a = np.maximum(age, 0)
        burst = .18*np.sin(tau*(53*a+5*(1-np.exp(-a*31))))*np.exp(-a*6.5)
        burst += .075*wind()*np.exp(-a*49)
        tone = engine(2550+3100*ramp(a*1.8))
        value = (age>=0)*(burst + .055*tone*ramp(a*18)*np.exp(-a))
    elif view in ("turbine", "shaft", "lag", "compressor"):
        accel = ramp((u-.18)/.81) if view=="lag" else ramp(u)
        lo, hi = {"turbine": (430,1180), "shaft": (1160,1230),
                  "lag": (315,1850), "compressor": (1230,1030)}[view]
        p = phase((lo + (hi-lo)*accel)*(1+.009*np.sin(24*t)))
        value = (.024*np.sin(p)+.006*np.sin(2.03*p)+.032*wind())*(.38+.62*accel)
    elif view in ("intake", "compression"):
        value = .048*wind()*np.sin(math.pi*u)**2
    elif view == "return" and comeback:
        # A two-note rubber squeak in the gap between the apology and the payoff.
        at = float(comeback)
        value = .072*engine(2700 + 2600*ramp((u-.78)*6))*ramp((u-.74)*8)
        for off, start, end, level in ((0,720,1310,.045),(.17,1070,650,.034)):
            a = (t-at-off)/.15
            value += level*np.sin(phase(start+(end-start)*ramp(a)))*ramp(a*5)*ramp((1-a)*4)
    else:
        load = ramp((u-.65)*3.3) if view in ("wheel_reveal","reveal","return") else ramp(u)
        value = (.035 + .054*load)*engine(2060+4050*load)
    value *= ramp(t/.055)*ramp((seconds-t)/.16)
    return array("h", np.rint(np.clip(value,-.65,.65)*32767).astype(np.int16).tobytes())


def groove(samples, rate):
    """A light, syncopated 96 BPM accompaniment for the procedural pulse cue."""
    import numpy as np

    rng = np.random.default_rng(392)
    out = np.zeros(samples)
    beat = .625
    for bar in range(math.ceil(samples/(4*beat*rate))):
        root = (38,38,36,33,38,41,36,33)[bar%8]
        for offset, note, gain in ((0,0,.43),(1.54,12,.24),(1.85,10,.19),(2.5,0,.38),(3.57,7,.22),
                                   (.53,15,.12),(1.56,22,.12),(3.54,27,.1)):
            start = round((bar*4 + offset)*beat*rate)
            part = out[start:start+round(.44*rate)]
            t = np.arange(len(part))/rate
            p = math.tau*440*2**((root+note-69)/12)*t
            part += gain*np.tanh(np.sin(p)+.5*np.sin(2*p))*np.minimum(t*180,1)*np.exp(-t*(12 if note else 8))
        for count in range(8):
            start = round((bar*4+count/2)*beat*rate)
            part = out[start:start+round(.23*rate)]
            t = np.arange(len(part))/rate
            noise = rng.standard_normal(len(t))
            part += .045*noise*np.exp(-70*t)
            if count in (0,4,5):
                part += .49*np.sin(math.tau*(58*t+3*(1-np.exp(-42*t))))*np.exp(-18*t)
            if count in (2,6):
                part += (.24*np.sin(375*math.tau*t)+.14*noise)*np.exp(-36*t)
    return array("h", np.rint(np.tanh(out)*32767).astype(np.int16).tobytes())
