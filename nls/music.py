"""Frame-addressed voices and streaming stereo convolution."""

import math
import numpy as np

from .audio import amplitude
from .pitch import RATE, TAU, ease, hz, pan, number, keys, CHAKRAS

# (partial ratio, relative amplitude, decay time in seconds)
MODES = {
    "felt": [ (1, 1, 3.4), (2.002, .28, 2.1), (3.006, .105, 1.45),
              (4.009, .05, .85), (5.019, .018, .7) ],
    "bronze": [(1, 1, 6.6), (2.66, .137, 3.6), (4.94, .047, 2.6), (7.35, .012, 1.45)],
    "glass": [(1, 1, 5.5), (2.017, .18, 3.6), (3.75, .048, 2.75), (5.82, .015, 1.9)],
    "chime": [(1, 1, 3.8), (2.75, .13, 1.9), (5.34, .036, 1.2), (8.93, .01, .8)],
    "bell": [(1, 1, 5.7), (1.995, .26, 3), (2.4, .09, 2.1), (3.03, .07, 1.8)],
}
ATTACK = {"felt": .082, "bronze": .37, "glass": .54, "chime": .16, "bell": .23}
OVERTONES = [(2, .38), (3, .19), (4, .092), (5, .048), (6, .025), (8, .011)]
INSTRUMENTS = {"pad", "drone", "sine", *MODES}


class Voice:
    def __init__(self, kind, freq, start, length, level, position, warmth, options, rng):
        self.kind, self.freq = kind, freq
        self.first = round(start*RATE)
        self.length = length
        self.last = self.first + round(length*RATE)
        self.level = level*amplitude(options.get("gain_db", 0))
        self.position = options.get("pan", position)
        self.warmth = options.get("warmth", warmth)
        self.attack = options.get("attack_s", ATTACK.get(kind, 1))
        self.decay = options.get("decay_scale", 1)
        self.detune = options.get("detune_cents", 1200*math.log2(1.00125))
        if kind in MODES:
            self.modes = []
            for k, (ratio, weight, decay) in enumerate(MODES[kind]):
                phase = rng.uniform(0, TAU)
                split = rng.uniform(.17, .46)*(1+.4*k) if kind != "felt" and k < 2 else 0
                if freq*ratio < 16000:
                    self.modes.append((freq*ratio, weight, decay*self.decay, phase, split))
        elif kind != "sine":
            self.attack = min(length*.4, options.get("attack_s", rng.uniform(3.5, 6.8)))
            self.period = rng.uniform(12, 27)
            self.swell = rng.uniform(0, TAU)
            self.phase = rng.uniform(0, TAU)
            self.level *= np.interp(freq, [64, 100, 170, 260, 450], [.46, .60, .86, 1.18, 1.32])

    def sound(self, u):
        p = self.position
        if self.kind in MODES:
            env = self.level*ease(u/self.attack)*ease((self.length-u)/.85)
            result = np.zeros((len(u), 2))
            for freq, weight, decay, phase, split in self.modes:
                theta = TAU*freq*u + phase
                v = env*weight*np.exp(-u/decay)
                result += pan(v*np.sin(theta), p)
                if split:
                    result += .35*pan(v*np.sin(theta+TAU*split*u+.28), -p*.7)
            return result
        env = self.level*ease(u/self.attack)*ease((self.length-u)/min(self.length*.42, 7.8*self.decay))
        if self.kind == "sine":
            return pan(env*np.sin(TAU*self.freq*u)*(.63+.37*np.cos(TAU*u/24)), p+.14*np.sin(.12*u))
        env *= .86+.14*np.sin(TAU*u/self.period+self.swell)
        phi = TAU*self.freq*u + self.phase + .36*np.sin(.61*u) + .14*np.sin(.91*u)
        # Reduce before float32 partial evaluation to retain pitch over long holds.
        cycle = np.remainder(phi, TAU).astype("f")
        slow = (.47*u).astype("f")
        wave = np.sin(cycle)
        for n, g in OVERTONES:
            if n*self.freq < 16000:
                wave += g*self.warmth*(.86+.14*np.sin(slow+n))*np.sin(n*cycle+n*.79)
        motion = .10*np.sin(TAU*u/31+p*3)
        result = pan(wave*env, p+motion)
        if self.kind == "pad" and self.detune:
            offset = self.freq*(2**(self.detune/1200)-1)
            partner = np.sin(phi+TAU*offset*u+.9*np.sin(.41*u))
            result += .32*pan(partner*env, -p-motion)
        return result

    def add(self, out, first):
        start = max(self.first, first)
        end = min(self.last, first+len(out))
        if start < end:
            u = np.arange(start-self.first, end-self.first)/RATE
            out[start-first:end-first] += self.sound(u)


def validate_score(score, tuning, duration):
    keys(score, "chakra octave start_s end_s fade_s gain_db pads strikes instruments",
         "chakra octave pads strikes")
    if not isinstance(score["chakra"], str) or score["chakra"] not in CHAKRAS or type(score["octave"]) is not int:
        raise ValueError("Invalid chakra or octave")
    number(score["octave"], 0, 8, "Octave")
    start = number(score.get("start_s", 0), 0, duration, "Score start")
    number(score.get("end_s", duration), start+.25, duration, "Score end")
    number(score.get("fade_s", 5), .1, 60, "Transition")
    number(score.get("gain_db", 0), -90, 12, "Score gain")
    options = score.get("instruments", {})
    if not isinstance(options, dict) or options.keys() - INSTRUMENTS:
        raise ValueError("Invalid instrument")
    bounds = {"gain_db": (-90, 12), "pan": (-.85, .85), "attack_s": (.01, 15),
              "decay_scale": (.1, 3), "warmth": (0, 2), "detune_cents": (-12, 12)}
    for params in options.values():
        keys(params, " ".join(bounds))
        for key, value in params.items():
            number(value, *bounds[key], key)
    if not isinstance(score["pads"], list) or not isinstance(score["strikes"], list):
        raise ValueError("Expected score arrays")
    rows = score["pads"] + score["strikes"]
    if not 1 <= len(rows) <= 128:
        raise ValueError("Expected 1–128 voices per score")
    for idx, row in enumerate(rows):
        held = idx < len(score["pads"])
        if not isinstance(row, list) or len(row) != (7 if held else 5):
            raise ValueError("Invalid score row")
        kind, degree, at, level, place = row[:5]
        if not isinstance(kind, str) or kind not in ({"pad", "drone", "sine"} if held else MODES):
            raise ValueError("Invalid instrument for this row")
        if type(degree) is not int:
            raise ValueError("Invalid voice or interval")
        number(degree, -60, 60, "Interval")
        hz(score["chakra"], score["octave"], degree, tuning)
        number(at, -10 if held else 0, 60, "Entry")
        number(level, 0, 2, "Amplitude")
        number(place, -.85, .85, "Pan")
        if held:
            number(row[5], at+.25, 75, "Release")
            number(row[6], 0, 2, "Warmth")


def voices(score, tuning, duration, seed):
    """Keep the opening score intact. Later phrases change spacing and orchestration."""
    rng = np.random.default_rng(seed)
    vary = np.random.default_rng([seed, 417])
    origin = 0
    while origin < duration:
        first = origin == 0
        scale = 1 if first else vary.uniform(.88, 1.27)
        for row in score["pads"] + score["strikes"]:
            kind, degree, at, level, place = row[:5]
            held = kind not in MODES
            settings = score.get("instruments", {}).get(kind, {})
            if not first:
                if not held and vary.random() < .23:
                    continue
                if not held and vary.random() < .30:
                    shift = -12 if degree >= 24 else 12
                    moved = hz(score["chakra"], score["octave"], degree, tuning)*2**(shift/12)
                    if 65 <= moved <= 1200:
                        degree += shift
                level *= vary.uniform(.72, 1.08)
                place *= vary.uniform(-1, 1)
                at += vary.uniform(-1.5, 1.5) if at > 3 else 0
            start = origin+at*scale
            if held:
                length = max(.5, (row[5]-at)*scale)
                warmth = row[6]
            else:
                length = MODES[kind][0][2]*5.7*settings.get("decay_scale", 1)
                warmth = 1
            freq = hz(score["chakra"], score["octave"], degree, tuning)
            yield Voice(kind, freq, start, length, level, place, warmth, settings, rng)
        origin += 60*scale


def play(score, tuning, duration, seed, block, resume=0):
    """Keep one phrase of lookahead and only voices with tails still sounding.

    Blocks before resume are not yielded, but their events are still drawn, so a
    player started late produces exactly the samples an uninterrupted one would.
    """
    start = round(score.get("start_s", 0)*RATE)
    end = round(score.get("end_s", duration)*RATE)
    fade = min((end-start)/2, score.get("fade_s", 5)*RATE)
    events = voices(score, tuning, (end-start)/RATE, seed)
    active = []
    event = next(events, None)
    for first in range(0, duration*RATE, block):
        count = min(block, duration*RATE-first)
        out = np.zeros((count, 2), dtype="f")
        if first < end and first+count > start:
            # Rows are in instrument order. A future phrase can lead its downbeat by 13 s.
            while event and event.first < first+count-start+100*RATE:
                active.append(event)
                event = next(events, None)
            active = [v for v in active if v.last > first-start]
            if first < resume:
                continue
            for v in active:
                v.add(out, first-start)
            times = np.arange(first, first+count)
            if start:
                out *= ease((times-start)/fade)[:, None]
            if end < duration*RATE:
                out *= ease((end-times)/fade)[:, None]
        if first >= resume:
            yield out*amplitude(score.get("gain_db", 0))


class Room:
    """Stereo FIR overlap-add. The tail is retained even when longer than a block."""

    def __init__(self, seconds, seed, block):
        rng = np.random.default_rng([seed, 71])
        n = round(seconds*RATE)
        t = np.arange(n)/RATE
        self.size = 1 << (block+n-2).bit_length()
        self.spectra = []
        self.tail = np.zeros((n-1, 2))
        for _ in range(2):
            ir = np.zeros(n)
            for width, decay, gain in [(10, 6.91, 1), (4, 12, .55), (2, 22, .25)]:
                cloud = np.convolve(rng.normal(size=n), np.ones(width)/width, "same")
                ir += cloud*np.exp(-t*decay/seconds)*gain
            ir *= ease((t-.034)/.074)
            ir /= np.sqrt(np.sum(ir**2))
            for ms, gain in [(41, .25), (69, .18), (98, .15), (138, -.11)]:
                ir[round((ms+rng.uniform(-6, 6))*.001*RATE)] += gain
            self.spectra.append(np.fft.rfft(ir, n=self.size))

    def process(self, dry):
        spectrum = np.fft.rfft(dry.mean(axis=1, dtype=float), n=self.size)
        wet = np.empty_like(dry)
        for c, response in enumerate(self.spectra):
            y = np.fft.irfft(spectrum*response, n=self.size)
            y[:len(self.tail)] += self.tail[:, c]
            wet[:, c] = y[:len(dry)]
            self.tail[:, c] = y[len(dry):len(dry)+len(self.tail)]
        return wet
