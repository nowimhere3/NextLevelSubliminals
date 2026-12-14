"""Single-pass speech placement against a frozen, time-aligned background."""

import numpy as np

from .audio import active_samples, amplitude, relative_db, rms
from .blocks import FRAME_BYTES, chunks, read
from .job import PILOT, digest
from .media import raw_input
from .pitch import RATE

BANDS = [(250, 500), (500, 2000), (2000, 6000)]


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
    start = round(content.get("start_s", 5)*RATE)
    folder = media.folder
    speech = folder/"speech.f32"
    rows = []
    with bed.open("rb") as reference, speech.open("xb") as stem, (folder/"solo.f32").open("xb") as solo:
        stem.truncate(frames*FRAME_BYTES)
        for i, line in enumerate(job.lines, 1):
            take = job.recordings[i-1] if job.recordings else None
            dry, filtered = media.phrase(i, line, take)
            end = start+len(filtered)
            if end > frames-round(min(5.1, job.config["duration_s"]/3)*RATE):
                raise ValueError(f"Line {i} would enter the closing fade or exceed the scene")
            if start < round(min(3.2, job.config["duration_s"]/3)*RATE):
                raise ValueError("Speech would enter the opening fade")
            reference.seek(start*FRAME_BYTES)
            section = read(reference, len(filtered))
            active = active_samples(filtered)
            ratio = relative_db(rms(filtered[active]), rms(section[active]))
            trim = target-ratio
            voice = filtered*amplitude(trim)
            achieved = relative_db(rms(voice[active]), rms(section[active]))
            if abs(achieved-target) > .25:
                raise ValueError(f"Line {i} failed calibration")
            row = {"line_id": i, "line_sha256": digest(line.encode()), "start": start,
                   "end_exclusive": end, "active_frames": int(active.sum()),
                   "trim_db": trim, "pooled_db": achieved,
                   "lr_db": [relative_db(rms(voice[active]), rms(c[active])) for c in section.T]}
            row.update(masking(voice, section, active, start, target))
            rows.append(row)
            stem.seek(start*FRAME_BYTES)
            np.column_stack((voice, voice)).astype("<f4").tofile(stem)
            if i > 1:
                np.zeros(PILOT.gap, "<f4").tofile(solo)
            dry.tofile(solo)
            start = end + PILOT.gap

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
    qa["speech"] = {"target_db": target, "residual": error, "schedule": rows,
                    "review_required": True}
    (folder/"Transcript.txt").write_bytes(job.transcript)
    notice = (
        f"Internal audition of {job.config['name']}\n"
        "This track includes quiet speech, once per line, under the soundscape. "
        "Words can be audible. Review the exact text below before listening. "
        "Use Dry speech.wav at low volume for the isolated reference.\n\n"
    )
    (folder/"Listener disclosure.txt").write_bytes(notice.encode()+job.transcript)
    return mix, speech
