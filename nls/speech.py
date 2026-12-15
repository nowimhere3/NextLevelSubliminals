"""Whole-phrase speech scheduling against a frozen, time-aligned background."""

from bisect import bisect_left
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from . import voices
from .audio import active_samples, amplitude, relative_db, rms
from .blocks import FRAME_BYTES, chunks, energy, read
from .job import PILOT, digest
from .media import raw_input
from .pitch import RATE, number
from .present import LABEL, LEVEL_DB, pan_gains, voiced_fraction, whisperize
from .progress import report

BANDS = [(250, 500), (500, 2000), (2000, 6000)]
ORDERS = ("sequential", "shuffled")
# Recipes written without these fields keep the original single pass.
TIMING = {"start_s": 5, "line_gap_s": PILOT.gap/RATE, "loop": False, "pass_gap_s": 2,
          "order": "sequential"}
MAX_OCCURRENCES = 100000


def check_timing(content, duration):
    timing = TIMING | {k: content[k] for k in TIMING if k in content}
    number(timing["start_s"], 0, duration, "Speech start")
    number(timing["line_gap_s"], 0, 60, "Gap between affirmations")
    number(timing["pass_gap_s"], 0, 600, "Gap between passes")
    if type(timing["loop"]) is not bool:
        raise ValueError("loop must be boolean")
    if timing["order"] not in ORDERS:
        raise ValueError("Use sequential or shuffled order")
    return timing


def plan_speech(lengths, duration, content, seed):
    """Place whole phrases only. Looping schedules complete passes and no partial one."""
    timing = check_timing(content, duration)
    start = round(timing["start_s"]*RATE)
    gap = round(timing["line_gap_s"]*RATE)
    rest = round(timing["pass_gap_s"]*RATE)
    opening = round(min(3.2, duration/3)*RATE)
    closing = duration*RATE-round(min(5.1, duration/3)*RATE)
    if start < opening:
        raise ValueError("Speech would enter the opening fade")
    span = sum(lengths)+gap*(len(lengths)-1)
    passes = 1
    if timing["loop"]:
        if start+span > closing:
            raise ValueError(f"One complete pass needs {span/RATE:.1f} s but {max(0, closing-start)/RATE:.1f} s "
                             "is available. Use a longer preview or recording, shorter gaps or an earlier start.")
        passes += (closing-start-span)//(span+rest)
    else:
        end = start-gap
        for i, length in enumerate(lengths, 1):
            end += gap+length
            if end > closing:
                raise ValueError(f"Line {i} would enter the closing fade or exceed the scene")
    if passes*len(lengths) > MAX_OCCURRENCES:
        raise ValueError(f"More than {MAX_OCCURRENCES} affirmations would be scheduled. Lengthen the gaps.")
    rows = []
    for turn in range(passes):
        order = range(len(lengths))
        if timing["order"] == "shuffled":
            # Hash ordering repeats exactly for a seed on any Python or NumPy version.
            order = sorted(order, key=lambda i: digest(f"{seed}:{turn}:{i}".encode()))
        for i in order:
            rows.append({"line_id": i+1, "pass": turn+1, "start": start,
                         "end_exclusive": start+lengths[i]})
            start += lengths[i]+gap
        start += rest-gap
    return rows, {**{k: v for k, v in timing.items() if k != "start_s"},
                  "passes": passes, "occurrences": len(rows), "order_seed": seed,
                  "interval_s": (span+rest)/RATE if passes > 1 else None}


def masking(voice, bed, active, start, target):
    """Measure active windows, retaining partial windows and reporting the weakest ear.

    voice is mono (heard equally in both ears) or stereo.
    """
    if voice.ndim == 1:
        voice = np.column_stack((voice, voice))
    size = PILOT.window
    padded = np.pad(np.column_stack((voice, bed)), ((0, -len(voice) % size), (0, 0)))
    blocks = padded.reshape(-1, size, 4)[active[::size]].astype(float)
    positions = start + np.flatnonzero(active[::size])*size
    power = np.mean(blocks**2, axis=1)
    quiet = np.any(power[:, 2:] < power[:, 2:].mean(axis=0)*amplitude(-12)**2, axis=1)
    band_power = np.abs(np.fft.rfft(blocks*np.hanning(size)[None, :, None], axis=1))**2
    bands = {}
    for low, high in BANDS:
        within = band_power[:, low*size//RATE:high*size//RATE].sum(axis=1)
        ratios = 10*np.log10((within[:, :2]+1e-24)/(within[:, 2:]+1e-24))
        mean = within.mean(axis=0)
        pooled = 10*np.log10((mean[:2].mean()+1e-24)/(mean[2:].mean()+1e-24))
        worst = np.max(ratios, axis=1)
        bands[f"{low}-{high}"] = {
            "pooled_db": pooled, "weaker_ear_p95_db": np.percentile(worst, 95),
            "worst_frame": int(positions[np.argmax(worst)]),
            "review": bool(np.percentile(worst, 95) > target+12),
        }
    return {"bands_hz": bands, "quiet_bed_frames": positions[quiet].tolist()}


@dataclass(frozen=True)
class Layer:
    """One voice: its settings, each line with its voice source, and the exact source scripts."""
    spec: dict
    items: list    # (line, voice, recording bytes or None)
    sources: list  # (transcript bytes, line count)

    @property
    def mode(self):
        return self.spec.get("mode", "masked")

    @property
    def level_db(self):
        return LEVEL_DB[self.mode] + self.spec.get("trim_db", 0)


def layer_seed(seed, spec, index):
    """A voice keeps its shuffle order when voices ahead of it are muted."""
    slot = spec.get("slot", index)
    return seed if slot == 0 else f"{seed}/{slot}"


def prepare(media, layers):
    """Make each unique take once across all layers, spooled so memory holds one phrase.

    Returns, per layer, (dry path, filtered path, frames) for every line.
    """
    wanted = [(voice["voice"], line) for layer in layers for line, voice, _ in layer.items
              if voice["provider"] == "neural"]
    neural = voices.synthesize(wanted) if wanted else {}
    made, result, count = {}, [], 0
    for layer in layers:
        rows = []
        for line, voice, recording in layer.items:
            count += 1
            if voice["provider"] == "neural":
                recording = neural[voice["voice"], line]
            key = (line, voice["provider"], voice.get("voice"),
                   digest(recording) if recording else None)
            if key not in made:
                report("Preparing speech takes")
                dry, filtered = media.phrase(count, line, recording)
                paths = media.folder/f"dry-{count:03}.f32", media.folder/f"voice-{count:03}.f32"
                dry.tofile(paths[0])
                filtered.tofile(paths[1])
                made[key] = (*paths, len(filtered))
            rows.append(made[key])
        result.append(rows)
    return result


def treat(path):
    """Whisper-style version of a prepared take. Seeded by its own samples."""
    target = path.with_name("whispered-"+path.name)
    if not target.exists():
        samples = np.fromfile(path, "<f4")
        whisperize(samples, int(digest(samples.tobytes())[:16], 16)).tofile(target)
    return target


def program_level(blocks, duration):
    """Pooled RMS of the background across the span that may carry speech."""
    first = round(min(3.2, duration/3)*RATE)
    last = duration*RATE-round(min(5.1, duration/3)*RATE)
    total, position = np.zeros(2), 0
    for block in blocks:
        low, high = max(0, first-position), min(len(block), last-position)
        if high > low:
            total += energy(block[low:high])
        position += len(block)
    return float(np.sqrt(total.sum()/(2*(last-first))))


def reference_file(media, name, takes, gap):
    """Each line once, in script order, without level changes."""
    silence = np.zeros(gap, "<f4")
    raw = media.folder/(name+".f32")
    with raw.open("xb") as stream:
        for i, path in enumerate(takes):
            if i:
                silence.tofile(stream)
            np.fromfile(path, "<f4").tofile(stream)
    return raw


def plan_layers(media, job):
    """Prepare every take and place every occurrence. Returns plans and reference recipes."""
    layers = job.layers
    duration = job.config["duration_s"]
    prepared = prepare(media, layers)
    plans, references = [], []
    for k, (layer, takes) in enumerate(zip(layers, prepared)):
        suffix = "" if k == 0 else f" {k+1}"
        gap = round(layer.spec.get("line_gap_s", TIMING["line_gap_s"])*RATE)
        references.append(("Dry speech"+suffix,
                           reference_file(media, f"solo-{k}", [t[0] for t in takes], gap)))
        files = [t[1] for t in takes]
        if layer.mode == "whisper-style":
            files = [treat(f) for f in files]
            references.append(("Treated speech"+suffix,
                               reference_file(media, f"treated-{k}", files, gap)))
        rows, repetition = plan_speech([t[2] for t in takes], duration, layer.spec,
                                       layer_seed(job.config["seed"], layer.spec, k))
        plans.append((files, rows, repetition))
    if sum(len(rows) for _, rows, _ in plans) > MAX_OCCURRENCES:
        raise ValueError(f"More than {MAX_OCCURRENCES} affirmations would be scheduled. Lengthen the gaps.")
    return plans, references


@lru_cache(maxsize=64)
def load_take(path):
    return np.fromfile(path, "<f4")


class Speech:
    """Calibrated occurrences. section(spot) returns the stereo bed under one of them.

    The speech bus is composed from these on demand, so it never has to be stored.
    """

    def __init__(self, layers, plans, section, program):
        self.layers, self.section = layers, section
        load_take.cache_clear()
        total = sum(len(rows) for _, rows, _ in plans)
        spots = []
        for k, (layer, (files, rows, _)) in enumerate(zip(layers, plans)):
            for row in rows:
                report("Calibrating speech", len(spots), total)
                path = files[row["line_id"]-1]
                take = load_take(path)
                under = section(row)
                active = active_samples(take)
                against = under[active] if layer.mode == "masked" else None
                # Masked speech follows the local background. Other modes hold one level
                # per take against the whole programme, so the voice does not pump.
                level = rms(against) if layer.mode == "masked" else program
                trim = layer.level_db-relative_db(rms(take[active]), level)
                achieved = relative_db(rms(take[active]*amplitude(trim)), rms(under[active]))
                if layer.mode == "masked" and abs(achieved-layer.level_db) > .25:
                    raise ValueError(f"Line {row['line_id']} failed calibration")
                spots.append(dict(row, layer=k+1, take=path, trim_db=trim, solo_db=achieved,
                                  overlap_trim_db=0., pan=pan_gains(layer.spec.get("pan", 0))))
        spots.sort(key=lambda x: (x["start"], x["layer"]))
        self.index(spots)
        near = self.near

        # Overlapping voices may not add up to more than the loudest of them was set to.
        # Gains only ever fall, so one ordered pass is enough.
        for i, spot in enumerate(spots):
            if not near[i]:
                continue
            report("Balancing overlapping voices", i, len(spots))
            active = active_samples(load_take(spot["take"]))
            ratio = relative_db(rms(self.combined(i)[active]), rms(section(spot)[active]))
            top = max(spots[j]["solo_db"] for j in (i, *near[i]))
            if ratio-top > .1:
                for j in (i, *near[i]):
                    # A voice 20 dB under the loudest adds nothing measurable and keeps its level.
                    if spots[j]["solo_db"] > top-20:
                        spots[j]["trim_db"] -= ratio-top
                        spots[j]["overlap_trim_db"] -= ratio-top

    def index(self, spots):
        """Note which occurrences overlap, so the bus can be composed from any frame."""
        near = [[] for _ in spots]
        for i, a in enumerate(spots):
            for j in range(i+1, len(spots)):
                if spots[j]["start"] >= a["end_exclusive"]:
                    break
                near[i].append(j)
                near[j].append(i)
        self.spots, self.near = spots, near
        self.starts = [x["start"] for x in spots]
        self.longest = max(x["end_exclusive"]-x["start"] for x in spots)

    @classmethod
    def restore(cls, layers, spots, section):
        """Reuse a saved calibration without measuring it again."""
        self = cls.__new__(cls)
        self.layers, self.section = layers, section
        load_take.cache_clear()
        self.index(spots)
        return self

    def stereo(self, spot):
        voice = load_take(spot["take"])*amplitude(spot["trim_db"])
        return np.column_stack((voice*spot["pan"][0], voice*spot["pan"][1]))

    def combined(self, i):
        a = self.spots[i]
        bus = np.zeros((a["end_exclusive"]-a["start"], 2), "f")
        for j in (i, *self.near[i]):
            b = self.spots[j]
            low, high = max(a["start"], b["start"]), min(a["end_exclusive"], b["end_exclusive"])
            bus[low-a["start"]:high-a["start"]] += self.stereo(b)[low-b["start"]:high-b["start"]]
        return bus

    def block(self, layer, first, count):
        """One voice's samples for any stretch of the timeline."""
        out = np.zeros((count, 2), "<f4")
        low = bisect_left(self.starts, first-self.longest)
        for spot in self.spots[low:bisect_left(self.starts, first+count)]:
            a, b = max(first, spot["start"]), min(first+count, spot["end_exclusive"])
            if spot["layer"] == layer and a < b:
                out[a-first:b-first] = self.stereo(spot).astype("<f4")[a-spot["start"]:b-spot["start"]]
        return out

    def row(self, i):
        """Every measurement of one occurrence against the actual background."""
        spot = self.spots[i]
        layer = self.layers[spot["layer"]-1]
        under = self.section(spot)
        active = active_samples(load_take(spot["take"]))
        voice = self.stereo(spot)
        bus = self.combined(i) if self.near[i] else voice
        line = layer.items[spot["line_id"]-1][0]
        row = {k: v for k, v in spot.items() if k not in ("take", "pan", "solo_db")}
        row.update(line_sha256=digest(line.encode()), mode=layer.mode,
                   target_db=layer.level_db, active_frames=int(active.sum()),
                   pooled_db=relative_db(rms(voice[active]), rms(under[active])),
                   combined_db=relative_db(rms(bus[active]), rms(under[active])),
                   lr_db=[relative_db(rms(voice[active, c]), rms(under[active, c]))
                          if np.any(voice[active, c]) else None for c in (0, 1)])
        row.update(masking(bus, under, active, spot["start"], layer.level_db))
        if layer.mode != "masked":
            for band in row["bands_hz"].values():
                band["review"] = False
        return row


def summarize(job, plans, speech, overlap):
    """Per-voice facts for the report and disclosure. overlap holds each voice's largest reduction."""
    summaries = []
    for k, (layer, (files, _, repetition)) in enumerate(zip(job.layers, plans)):
        unique = list(dict.fromkeys(files))
        summaries.append(dict(
            repetition, layer=k+1, name=layer.spec.get("name", f"Voice {k+1}"), mode=layer.mode,
            voice=sorted({voices.describe(v.get("voice") if v["provider"] == "neural" else
                                          "recording" if v["provider"] == "recording" else "flite")
                          for _, v, _ in layer.items}),
            level_db=layer.level_db, pan=layer.spec.get("pan", 0), lines=len(layer.items),
            voiced_fraction=round(float(np.mean([voiced_fraction(load_take(f)) for f in unique[:12]])), 3),
            max_overlap_trim_db=overlap[k]))
    return summaries


def place_speech(media, job, bed, qa):
    layers = job.layers
    duration = job.config["duration_s"]
    frames = duration*RATE
    folder = media.folder
    plans, references = plan_layers(media, job)
    program = program_level(chunks(bed), duration) if any(x.mode != "masked" for x in layers) else None
    with bed.open("rb") as reference:
        def section(spot):
            reference.seek(spot["start"]*FRAME_BYTES)
            return read(reference, spot["end_exclusive"]-spot["start"])

        placed = Speech(layers, plans, section, program)
        spots = placed.spots
        multi = len(layers) > 1
        paths = [folder/(f"layer-{k+1}.f32" if multi else "speech.f32") for k in range(len(layers))]
        for path in paths:
            with path.open("xb") as stream:
                stream.truncate(frames*FRAME_BYTES)
        streams = [path.open("r+b") for path in paths]
        rows = []
        try:
            for i, spot in enumerate(spots):
                report("Writing and measuring speech", i, len(spots))
                rows.append(placed.row(i))
                stream = streams[spot["layer"]-1]
                stream.seek(spot["start"]*FRAME_BYTES)
                placed.stereo(spot).astype("<f4").tofile(stream)
        finally:
            for stream in streams:
                stream.close()

    speech = folder/"speech.f32"
    stems = {}
    if multi:
        with speech.open("xb") as output:
            for blocks in zip(*(chunks(path) for path in paths), strict=True):
                sum(blocks).astype("<f4").tofile(output)
        stems = {f"voice {k+1}": path for k, path in enumerate(paths)}
    for name, raw in references:
        media.ff(*raw_input(1, raw.name), "-c:a", "pcm_s24le", "-rf64", "auto", name+".wav")
    # Independent FFmpeg sum. Read the committed float bus back against the muted control.
    mix = folder/"mix.f32"
    media.ff(*raw_input(2, bed.name), *raw_input(2, speech.name),
             "-filter_complex", "amix=inputs=2:normalize=0:duration=first", "-f", "f32le", mix.name)
    error = 0.
    for output, muted, expected in zip(chunks(mix), chunks(bed), chunks(speech), strict=True):
        diff = output.astype(float)-muted-expected
        error = max(error, float(np.max(np.abs(diff))))
    if error > 1e-6:
        raise ValueError("Voice-muted control mismatch")

    overlap = [min(r["overlap_trim_db"] for r in rows if r["layer"] == k+1) for k in range(len(layers))]
    summaries = summarize(job, plans, placed, overlap)
    qa["speech"] = {"target_db": layers[0].level_db, "residual": error,
                    "repetition": plans[0][2], "layers": summaries,
                    "max_combined_db": max(r["combined_db"] for r in rows),
                    "schedule": rows, "review_required": True}
    write_transcripts(folder, job, summaries)
    return mix, speech, stems


def write_transcripts(folder, job, summaries):
    """Exact approved bytes for every source, and a disclosure naming each voice."""
    sources = [(k, n, data) for k, layer in enumerate(job.layers)
               for n, (data, _) in enumerate(layer.sources)]
    if len(sources) == 1:
        combined = sources[0][2]
    else:
        parts = []
        for k, n, data in sources:
            (folder/f"Transcript {k+1}.{n+1}.txt").write_bytes(data)
            parts.append(f"--- Voice {k+1}, script {n+1} ---\n".encode()+data.rstrip(b"\r\n")+b"\n")
        combined = b"\n".join(parts)
    (folder/"Transcript.txt").write_bytes(combined)
    described = []
    for item in summaries:
        often = "each line once"
        if item["passes"] > 1:
            often = f"each line repeating {item['passes']} times in {item['order']} order"
        described.append(f"Voice {item['layer']}: {LABEL[item['mode']]}. {', '.join(item['voice'])}. "
                         f"{often.capitalize()}, {item['level_db']:+g} dB against the background.")
    audible = any(layer.mode == "audible" for layer in job.layers)
    notice = (
        f"Internal audition of {job.config['name']}\n"
        "This track includes speech under the soundscape. "
        + ("Some of it is clearly audible. " if audible else "Words can be audible. ")
        + "Review the exact text below before listening. "
        "Use Dry speech.wav at low volume for the isolated reference.\n\n"
        + "\n".join(described) + "\n\n")
    (folder/"Listener disclosure.txt").write_bytes(notice.encode()+combined)
