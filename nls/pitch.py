"""Resolve musical intervals and integrate independent frequency curves."""

import math
import numpy as np

from .audio import amplitude
from .job import PILOT

RATE = PILOT.rate
TAU = math.tau
NOTES = "C C# D D# E F F# G G# A A# B".split()
CHAKRAS = dict(zip(("Root", "Sacral", "Solar Plexus", "Heart", "Throat", "Third Eye", "Crown"),
                  "CDEFGAB"))
SOLFEGGIO = (174, 285, 396, 417, 528, 639, 741, 852, 963)
JUST = (1, 16/15, 9/8, 6/5, 5/4, 4/3, 45/32, 3/2, 8/5, 5/3, 9/5, 15/8)


def number(value, low, high, what):
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"{what} must be in [{low}, {high}]")
    return value


def keys(obj, allowed, required=""):
    if not isinstance(obj, dict) or obj.keys() - set(allowed.split()) or set(required.split()) - obj.keys():
        raise ValueError(f"Expected {required or 'optional fields'} from {allowed}")


def hz(chakra, octave, semitones, tuning):
    mapping = tuning.get("mapping", {})
    note = mapping.get(chakra, CHAKRAS[chakra])
    midi = 12 * (octave + 1) + NOTES.index(note)
    root = tuning.get("root_hz", {}).get(chakra)
    base = (root * 2**(octave - 4) if root is not None else
            tuning.get("a4_hz", 432) * 2**((midi - 69)/12))
    octaves, degree = divmod(semitones, 12)
    ratio = JUST[degree] if tuning.get("temperament") == "just" else 2**(degree/12)
    return number(base * 2**octaves * ratio, 30, 8000, "Musical frequency")


def ease(x):
    return np.sin(np.clip(x, 0, 1) * math.pi/2)**2


def pan(mono, position):
    return np.column_stack((mono*np.sqrt(1-position), mono*np.sqrt(1+position)))


def validate_tuning(tuning):
    keys(tuning, "a4_hz mapping root_hz temperament")
    number(tuning.get("a4_hz", 432), 300, 600, "A4")
    if tuning.get("temperament", "equal") not in ("equal", "just"):
        raise ValueError("Choose equal or just temperament")
    for name in ("mapping", "root_hz"):
        values = tuning.get(name, {})
        if not isinstance(values, dict) or values.keys() - CHAKRAS.keys():
            raise ValueError("Unknown chakra in tuning")
    for note in tuning.get("mapping", {}).values():
        if note not in NOTES:
            raise ValueError("Unknown note name")
    for value in tuning.get("root_hz", {}).values():
        number(value, 30, 8000, "Octave 4 override")


def curve(value, duration, limits):
    points = value if isinstance(value, list) else [[0, value]]
    if not points or len(points) > 1000:
        raise ValueError("Invalid curve length")
    previous = -1
    for pair in points:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Use [seconds, Hz] points")
        at = number(pair[0], 0, duration, "Curve position")
        if at <= previous or (previous < 0 and at != 0):
            raise ValueError("Start curves at zero and increase times strictly")
        number(pair[1], *limits, "Frequency")
        previous = at
    return np.array(points, dtype=float).T


class Phase:
    """Integral in cycles of a piecewise-linear Hz curve, including the final hold."""

    def __init__(self, points):
        self.times, self.freq = points
        lengths = np.diff(self.times)
        self.slope = np.append(np.diff(self.freq)/lengths, 0)
        areas = (self.freq[1:] + self.freq[:-1])*lengths/2
        self.cycles = np.append(0, np.cumsum(areas))

    def __call__(self, t):
        k = np.searchsorted(self.times, t, side="right") - 1
        dt = t-self.times[k]
        return TAU*(self.cycles[k] + dt*(self.freq[k] + .5*dt*self.slope[k]))


class Frequency:
    def __init__(self, spec, duration):
        keys(spec, "type carrier_hz solfeggio_hz difference_hz gain_db start_s end_s fade_s", "type")
        self.mode = spec["type"]
        if self.mode not in ("sine", "binaural", "monaural", "isochronic"):
            raise ValueError("Unsupported frequency mode")
        self.start = number(spec.get("start_s", 0), 0, duration, "Start")
        end = number(spec.get("end_s", duration), self.start+.1, duration, "End")
        self.length = end-self.start
        self.fade = min(self.length/2, number(spec.get("fade_s", 4), .01, duration+4, "Fade"))
        self.level = amplitude(number(spec.get("gain_db", -30), -96, -12, "Frequency trim"))
        if "solfeggio_hz" in spec:
            if "carrier_hz" in spec or spec["solfeggio_hz"] not in SOLFEGGIO:
                raise ValueError("Choose a single supported Solfeggio frequency")
        base = curve(spec.get("carrier_hz", spec.get("solfeggio_hz")), self.length, (30, 8000))
        self.carrier = Phase(base)
        if self.mode == "sine":
            if "difference_hz" in spec:
                raise ValueError("A single sine has no difference frequency")
        else:
            delta = curve(spec.get("difference_hz"), self.length, (.05, 40))
            self.difference = Phase(delta)
            if self.mode != "isochronic":
                knots = np.union1d(base[0], delta[0])
                f = np.interp(knots, *base)
                half = np.interp(knots, *delta)/2
                if np.min(f-half) < 30 or np.max(f+half) > 8000:
                    raise ValueError("Carrier pair outside supported range")

    def samples(self, seconds):
        u = np.clip(seconds-self.start, 0, self.length)
        env = self.level*ease(u/self.fade)*ease((self.length-u)/self.fade)
        phi = self.carrier(u)
        if self.mode == "sine":
            return pan(env*np.sin(phi), 0)
        delta = self.difference(u)
        if self.mode == "isochronic":
            return pan(env*np.sin(phi)*(.5-.5*np.cos(delta)), 0)
        pair = np.column_stack((np.sin(phi-delta/2), np.sin(phi+delta/2)))
        if self.mode == "monaural":
            return pan(env*pair.mean(axis=1), 0)
        return pair*env[:, None]
