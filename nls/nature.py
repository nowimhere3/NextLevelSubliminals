"""Private field recordings, continuous filters, overlap loops and seeded events."""

import math
from bisect import bisect_right
from functools import lru_cache

import numpy as np

from .audio import amplitude, rms
from .blocks import BLOCK, FRAME_BYTES, channel_scale, chunks, energy, read, width
from .job import ROOT, local_path, read_json
from .media import file_hash
from .progress import report
from .pitch import RATE, TAU, ease, keys, number, pan

NOISE = ("white", "pink", "brown")


def validate_layers(layers):
    approved = {}
    ledger = None
    if not isinstance(layers, list) or len(layers) > 16:
        raise ValueError("Expected up to 16 environmental layers")
    for layer in layers:
        keys(layer, "asset offset_s length_s overlap_s hp lp pan gain_db swell_s phase", "asset")
        name = layer["asset"]
        if not isinstance(name, str):
            raise ValueError("Expected a local asset identifier")
        number(layer.get("gain_db", 0), -96, 12, "Nature gain")
        number(layer.get("pan", 0), -1, 1, "Nature pan")
        number(layer.get("swell_s", 20), 1, 3600, "Swell period")
        number(layer.get("phase", 0), 0, 1, "Swell phase")
        low = number(layer.get("hp", 40), 20, 15000, "High pass")
        number(layer.get("lp", 16000), low+1, 18000, "Low pass")
        number(layer.get("offset_s", 0), 0, 86400, "Region offset")
        number(layer.get("overlap_s", 4), .05, 15, "Overlap")
        if "length_s" in layer:
            number(layer["length_s"], .2, 86400, "Region length")
        if name in (*NOISE, "droplets") or name in approved:
            continue
        folder = local_path(ROOT, "private/nature")
        if ledger is None:
            ledger = read_json(local_path(folder, "assets.json"))
            if not isinstance(ledger, dict):
                raise ValueError("Invalid nature asset ledger")
        entry = ledger.get(name)
        if not isinstance(entry, dict) or entry.get("internal_use") is not True:
            raise ValueError(f"Unapproved nature recording: {name}")
        path = local_path(folder, entry.get("file"))
        if path.suffix.lower() not in (".mp3", ".flac", ".wav") or file_hash(path) != entry.get("sha256"):
            raise ValueError(f"Nature recording mismatch: {name}")
        approved[name] = entry
    return approved


def overlap(tail, head):
    """Constant sum for aligned material, power-compensated for diffuse regions."""
    power = rms(tail)*rms(head)
    correlation = float(np.mean(tail.astype(float)*head)/power) if power else 0.
    if correlation < -.6:
        raise ValueError("Opposite-phase loop. Choose different region markers")
    t = ease(np.linspace(0, 1, len(head)))[:, None]
    gain = np.sqrt((1-t)**2+t*t+2*max(0., correlation)*t*(1-t))
    return (((1-t)*tail+t*head)/gain).astype("f"), correlation


class Region:
    def __init__(self, media, path, layer, job, index):
        self.layer = layer
        name = layer["asset"]
        duration = job.config["duration_s"]
        length = min(duration, layer.get("length_s", duration))
        if name in NOISE:
            inputs = noise_input(name, job, index)
        else:
            source = local_path(ROOT, "private/nature") / job.assets[name]["file"]
            inputs = ["-protocol_whitelist", "file", "-ss", str(layer.get("offset_s", 0)),
                      "-i", str(source), "-t", str(length)]
        media.ff(*inputs, "-af", region_filter(layer), "-ac", "2", "-f", "f32le", path.name)
        self.frames = path.stat().st_size//FRAME_BYTES
        if self.frames < RATE//5:
            raise ValueError("Empty or too short a nature region")
        if "length_s" in layer and self.frames+1 < round(length*RATE):
            raise ValueError("Requested nature region extends past source")
        energy_sum = sum(energy(b).sum() for b in chunks(path))
        if not math.isfinite(energy_sum) or energy_sum <= 0:
            raise ValueError("Invalid natural audio")
        self.gain = amplitude(layer.get("gain_db", 0))*math.sqrt(2*self.frames/energy_sum)
        self.path = path
        self.join = None
        self.correlation = None
        self.advance = self.frames
        self.cycles = None
        if self.frames < duration*RATE:
            count = min(self.frames//3, round(layer.get("overlap_s", 4)*RATE))
            self.advance -= count
            with path.open("rb") as handle:
                head = read(handle, count)
                handle.seek(self.advance*FRAME_BYTES)
                self.join, self.correlation = overlap(read(handle, count), head)
            if job.config.get("nature_evolve") and name not in NOISE:
                self.cycles = plan_cycles(self.frames, count, duration*RATE, job.config["seed"], index)
                self.starts = [start for start, _, _ in self.cycles]
                self.joined = lru_cache(maxsize=4)(self._join)

    def _read(self, handle, frame, count):
        handle.seek(frame*FRAME_BYTES)
        return read(handle, count)

    def _join(self, cycle):
        """Crossfade from the end of the previous window into the start of this one."""
        size = len(self.join)
        _, offset, _ = self.cycles[cycle]
        _, before, length = self.cycles[cycle-1]
        with self.path.open("rb") as handle:
            tail = self._read(handle, before+length-size, size)
            head = self._read(handle, offset, size)
        try:
            return overlap(tail, head)[0]
        except ValueError:
            t = ease(np.linspace(0, 1, size))[:, None]
            return ((1-t)*tail+t*head).astype("f")/np.sqrt((1-t)**2+t*t).astype("f")

    def varied(self, out, first, count):
        """Each pass reads a different window, so a short recording has no fixed period."""
        size, pos = len(self.join), 0
        with self.path.open("rb") as handle:
            while pos < count:
                absolute = first+pos
                cycle = bisect_right(self.starts, absolute)-1
                start, offset, length = self.cycles[cycle]
                local = absolute-start
                if cycle and local < size:
                    n = min(count-pos, size-local)
                    out[pos:pos+n] = self.joined(cycle)[local:local+n]
                else:
                    end = length-size if cycle+1 < len(self.cycles) else length
                    n = min(count-pos, end-local)
                    out[pos:pos+n] = self._read(handle, offset+local, n)
                pos += n

    def samples(self, first, count):
        out = self.raw(first, count)
        if "pan" in self.layer:
            out = pan(out.mean(1), self.layer["pan"])
        if "swell_s" in self.layer:
            phase = np.arange(first, first+count)/(RATE*self.layer["swell_s"])
            out *= (.91+.09*np.sin(TAU*(phase+self.layer.get("phase", 0))))[:, None]
        return out*self.gain

    def raw(self, first, count):
        out = np.empty((count, 2), "f")
        pos = 0
        if self.cycles:
            self.varied(out, first, count)
            pos = count
        with self.path.open("rb") as handle:
            while pos < count:
                absolute = first+pos
                offset = absolute % self.advance
                if absolute >= self.advance and self.join is not None and offset < len(self.join):
                    n = min(count-pos, len(self.join)-offset)
                    out[pos:pos+n] = self.join[offset:offset+n]
                else:
                    n = min(count-pos, self.advance-offset)
                    handle.seek(offset*FRAME_BYTES)
                    out[pos:pos+n] = read(handle, n)
                pos += n
        return out


def noise_input(name, job, index):
    # Independent noise streams. Keep their PRNG state inside one FFmpeg call.
    seed = (job.config["seed"]+2*index) % (2**32 - 1)
    src = f"anoisesrc=c={name}:r={RATE}:d={job.config['duration_s']}:seed="
    return ["-f", "lavfi", "-i",
            f"{src}{seed}[l];{src}{seed+1}[r];[l][r]join=inputs=2:channel_layout=stereo"]


def region_filter(layer):
    return f"aresample={RATE},highpass=f={layer.get('hp',40)},lowpass=f={layer.get('lp',16000)}"


class NoisePipe(Region):
    """Seeded noise generated as it is read, so hours of it never touch the disk."""

    def __init__(self, media, path, layer, job, index):
        self.layer, self.media, self.path = layer, media, path
        self.join = self.correlation = self.cycles = None
        self.frames = self.advance = job.config["duration_s"]*RATE
        self.command = [*noise_input(layer["asset"], job, index), "-af", region_filter(layer),
                        "-ac", "2", "-f", "f32le", "-"]
        self.process, self.position = None, 0
        total = 0.
        try:
            for first in range(0, self.frames, BLOCK):
                report()
                total += energy(self.raw(first, min(BLOCK, self.frames-first))).sum()
        finally:
            self.close()
        if not math.isfinite(total) or total <= 0:
            raise ValueError("Invalid noise")
        self.gain = amplitude(layer.get("gain_db", 0))*math.sqrt(2*self.frames/total)

    def close(self):
        if self.process is not None:
            self.process.kill()
            self.process.wait()
            self.process.stdout.close()
            self.process = None

    def raw(self, first, count):
        if self.process is None or first < self.position:
            self.close()
            self.process = self.media.generate(self.command)
            self.position = 0
        while self.position < first:
            skipped = min(BLOCK, first-self.position)
            report()
            self._take(skipped)
        return self._take(count)

    def _take(self, count):
        data = self.process.stdout.read(count*FRAME_BYTES)
        if len(data) != count*FRAME_BYTES:
            raise ValueError("The noise generator stopped early")
        self.position += count
        return np.frombuffer(data, "<f4").reshape(count, 2).copy()


def plan_cycles(frames, join, total, seed, index):
    """(start, source offset, length) for every pass. The first is the recording from its start."""
    cycles = [(0, 0, frames)]
    end = frames
    number_ = 1
    shortest = max(3*join, frames//2)
    while end < total:
        rng = np.random.default_rng([seed, 9173, index, number_])
        length = int(rng.integers(shortest, frames+1))
        offset = int(rng.integers(0, frames-length+1))
        start = end-join
        cycles.append((start, offset, length))
        end = start+length
        number_ += 1
    return cycles


def droplets(first, count, seed, layer):
    """Generate each event from its absolute second, including preceding tails."""
    out = np.zeros((count, 2), "f")
    for second in range(max(0, first//RATE-1), (first+count-1)//RATE+1):
        rng = np.random.default_rng([seed, second])
        for _ in range(rng.poisson(3.5)):
            start = second*RATE+int(rng.integers(RATE))
            freq = math.exp(rng.uniform(math.log(390), math.log(1980)))
            life = rng.uniform(.012, .042)
            strength = .15+.85*rng.random()**2
            direction = rng.uniform(-.83, .83)
            lo, hi = max(first, start), min(first+count, start+round(.35*RATE))
            if hi <= lo:
                continue
            u = np.arange(lo-start, hi-start)/RATE
            phase = TAU*freq*(u+.028*(u-.015*(1-np.exp(-u/.015))))
            env = ease(u/.002)*np.exp(-u/life)*ease((.35-u)/.06)
            wave = env*(np.sin(phase)+.2*np.sin(1.87*phase))*strength
            out[lo-first:hi-first] += pan(wave, layer.get("pan", direction))
    return out*(12*amplitude(layer.get("gain_db", -30)))


class NatureSource:
    """The environmental bus before loudness balancing, readable from any frame."""

    def __init__(self, media, job, noise=None):
        layers = job.config["nature"]
        # Equalizing each channel would undo a solo pan or a group at one position.
        self.fixed_pan = "pan" in layers[0] and all(x.get("pan") == layers[0]["pan"] for x in layers)
        self.regions, self.events = [], []
        kind = noise or Region
        for i, layer in enumerate(layers):
            report("Preparing field recordings", i, len(layers))
            if layer["asset"] == "droplets":
                self.events.append((job.config["seed"]+i, layer))
            else:
                make = kind if layer["asset"] in NOISE else Region
                self.regions.append(make(media, media.folder/f"region{i}.f32", layer, job, i))

    def block(self, first, count):
        out = np.zeros((count, 2), "f")
        for region in self.regions:
            out += region.samples(first, count)
        for seed, layer in self.events:
            out += droplets(first, count, seed, layer)
        if not self.fixed_pan:
            out = width(out, 1.25)
        return out

    def close(self):
        for region in self.regions:
            if isinstance(region, NoisePipe):
                region.close()

    def joins(self):
        return [{"asset": r.layer["asset"], "advance_frames": r.advance,
                 "overlap_frames": len(r.join), "correlation": r.correlation,
                 **({"varied_cycles": len(r.cycles)} if r.cycles else {})}
                for r in self.regions if r.join is not None]


def nature_bus(media, job):
    frames = job.config["duration_s"]*RATE
    source = NatureSource(media, job)
    path = media.folder/"nature.f32"
    total = np.zeros(2)
    with path.open("xb") as stream:
        for first in range(0, frames, BLOCK):
            report("Mixing the soundscape", first, frames)
            count = min(BLOCK, frames-first)
            out = source.block(first, count)
            total += energy(out)
            out.tofile(stream)
    joins = source.joins()
    for r in source.regions:
        r.path.unlink(missing_ok=True)
    return (path, channel_scale(total, frames, preserve_pan=source.fixed_pan)), joins
