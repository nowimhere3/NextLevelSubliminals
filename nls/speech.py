"""Whole-phrase speech scheduling against a frozen, time-aligned background."""

import numpy as np

from .audio import active_samples, amplitude, relative_db, rms
from .blocks import FRAME_BYTES, chunks, read
from .job import PILOT, digest
from .media import raw_input
from .pitch import RATE, number
from .progress import report

BANDS = [(250, 500), (500, 2000), (2000, 6000)]
ORDERS = ("sequential", "shuffled")
# Recipes written without these fields keep the original single pass.
TIMING = {"start_s": 5, "line_gap_s": PILOT.gap/RATE, "loop": False, "pass_gap_s": 2,
          "order": "sequential"}
MAX_OCCURRENCES = 20000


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


def takes(media, lines, recordings):
    """Generate or decode each unique take once. Spool it so memory holds one phrase."""
    made = {}
    for i, line in enumerate(lines, 1):
        recording = recordings[i-1] if recordings else None
        key = (line, digest(recording) if recording else None)
        if key not in made:
            dry, filtered = media.phrase(i, line, recording)
            paths = media.folder/f"dry-{i:03}.f32", media.folder/f"voice-{i:03}.f32"
            dry.tofile(paths[0])
            filtered.tofile(paths[1])
            made[key] = (*paths, len(filtered))
        yield made[key]


def masking(voice, bed, active, start, target):
    """Measure active windows, retaining partial windows and reporting the weakest ear."""
    size = PILOT.window
    padded = np.pad(np.column_stack((voice, bed)), ((0, -len(voice) % size), (0, 0)))
    blocks = padded.reshape(-1, size, 3)[active[::size]].astype(float)
    positions = start + np.flatnonzero(active[::size])*size
    power = np.mean(blocks**2, axis=1)
    quiet = np.any(power[:, 1:] < power[:, 1:].mean(axis=0)*amplitude(-12)**2, axis=1)
    band_power = np.abs(np.fft.rfft(blocks*np.hanning(size)[None, :, None], axis=1))**2
    bands = {}
    for low, high in BANDS:
        energy = band_power[:, low*size//RATE:high*size//RATE].sum(axis=1)
        ratios = 10*np.log10((energy[:, :1]+1e-24)/(energy[:, 1:]+1e-24))
        mean = energy.mean(axis=0)
        pooled = 10*np.log10((mean[0]+1e-24)/(mean[1:].mean()+1e-24))
        worst = np.max(ratios, axis=1)
        bands[f"{low}-{high}"] = {
            "pooled_db": pooled, "weaker_ear_p95_db": np.percentile(worst, 95),
            "worst_frame": int(positions[np.argmax(worst)]),
            "review": bool(np.percentile(worst, 95) > target+12),
        }
    return {"bands_hz": bands, "quiet_bed_frames": positions[quiet].tolist()}


def place_speech(media, job, bed, qa):
    content = job.config["content"]
    target = PILOT.ratio_db + content.get("trim_db", 0)
    frames = job.config["duration_s"]*RATE
    folder = media.folder
    speech = folder/"speech.f32"
    phrases = []
    # The dry reference holds each affirmation once, in script order.
    silence = np.zeros(round(content.get("line_gap_s", TIMING["line_gap_s"])*RATE), "<f4")
    with (folder/"solo.f32").open("xb") as solo:
        for dry, voice, length in takes(media, job.lines, job.recordings):
            if phrases:
                silence.tofile(solo)
            np.fromfile(dry, "<f4").tofile(solo)
            phrases.append((voice, length))
    schedule, repetition = plan_speech([length for _, length in phrases],
                                       job.config["duration_s"], content, job.config["seed"])
    rows = []
    with bed.open("rb") as reference, speech.open("xb") as stem:
        stem.truncate(frames*FRAME_BYTES)
        for count, spot in enumerate(schedule):
            report("Calibrating speech", count, len(schedule))
            i, start = spot["line_id"], spot["start"]
            filtered = np.fromfile(phrases[i-1][0], "<f4")
            reference.seek(start*FRAME_BYTES)
            section = read(reference, len(filtered))
            active = active_samples(filtered)
            ratio = relative_db(rms(filtered[active]), rms(section[active]))
            trim = target-ratio
            voice = filtered*amplitude(trim)
            achieved = relative_db(rms(voice[active]), rms(section[active]))
            if abs(achieved-target) > .25:
                raise ValueError(f"Line {i} failed calibration")
            row = {**spot, "line_sha256": digest(job.lines[i-1].encode()),
                   "active_frames": int(active.sum()), "trim_db": trim, "pooled_db": achieved,
                   "lr_db": [relative_db(rms(voice[active]), rms(c[active])) for c in section.T]}
            row.update(masking(voice, section, active, start, target))
            rows.append(row)
            stem.seek(start*FRAME_BYTES)
            np.column_stack((voice, voice)).astype("<f4").tofile(stem)

    media.ff(*raw_input(1, "solo.f32"), "-c:a", "pcm_s24le", "-rf64", "auto", "Dry speech.wav")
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
    qa["speech"] = {"target_db": target, "residual": error, "repetition": repetition,
                    "schedule": rows, "review_required": True}
    (folder/"Transcript.txt").write_bytes(job.transcript)
    often = "once per line"
    if repetition["passes"] > 1:
        often = (f"each line repeating {repetition['passes']} times in "
                 f"{repetition['order']} order")
    notice = (
        f"Internal audition of {job.config['name']}\n"
        f"This track includes quiet speech, {often}, under the soundscape. "
        "Words can be audible. Review the exact text below before listening. "
        "Use Dry speech.wav at low volume for the isolated reference.\n\n"
    )
    (folder/"Listener disclosure.txt").write_bytes(notice.encode()+job.transcript)
    return mix, speech
