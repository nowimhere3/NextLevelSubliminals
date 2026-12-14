"""Frame scheduling, RMS calibration and independent signal checks."""

import math

import numpy as np

from .job import PILOT as P
from .job import digest


def amplitude(db):
    return 10 ** (db / 20)


def rms(x):
    return math.sqrt(float(np.mean(np.square(x, dtype=np.float64))))


def relative_db(signal, reference):
    if not (signal > 0 and reference > 0):
        raise ValueError("Missing speech or background energy")
    return 20 * math.log10(signal / reference)


def active_samples(voice):
    starts = np.arange(0, len(voice), P.window)
    counts = np.diff(np.append(starts, len(voice)))
    powers = np.add.reduceat(np.square(voice, dtype=np.float64), starts) / counts
    if not np.isfinite(powers).all() or powers.max() <= 0:
        raise ValueError("Silent or invalid speech")
    return np.repeat(powers >= powers.max() * amplitude(P.active_floor_db)**2, counts)


def plan(media, job):
    phrases = []
    start = P.margin
    for i, line in enumerate(job.lines, 1):
        recording = job.recordings[i-1] if job.recordings else None
        dry, processed = media.phrase(i, line, recording)
        end = start + len(processed)
        if end > P.frames - P.margin:
            required = (end + P.margin) / P.rate
            raise ValueError(f"Line {i} requires {required:.6f} seconds through this line")
        if len(dry) != len(processed):
            raise ValueError("Processing changed phrase length")
        phrases.append((slice(start, end), dry, processed))
        start = end + P.gap
    return phrases


def layers(media, job):
    phrases = plan(media, job)
    seed = job.config["seed"]
    bed = np.column_stack((media.pink(seed), media.pink(seed + 1)))
    dry = np.zeros(phrases[-1][0].stop + P.margin, dtype="<f4")
    voice = np.zeros_like(bed)
    schedule = []
    for i, (span, take, processed) in enumerate(phrases, 1):
        active = active_samples(processed)
        before = relative_db(rms(processed[active]), rms(bed[span][active]))
        correction = P.ratio_db - before
        dry[span] = take
        voice[span] = processed[:, None] * amplitude(correction)
        schedule.append({"line_id": i, "start": span.start, "end_exclusive": span.stop,
                         "active_frames": int(active.sum()), "raw_ratio_db": before,
                         "calibration_db": correction})
    # Manual trims follow calibration so neither fader cancels the other.
    voice *= amplitude(job.config["speech_trim_db"])
    bed *= amplitude(job.config["bed_trim_db"])
    return dry, bed, voice, schedule


def check_mix(full, muted, voice, bed, gain, schedule, target):
    # The contract keeps every phrase entirely inside the unfaded interval.
    ramp = np.arange(P.margin, dtype=float) / P.margin
    expected_bed = bed.copy()
    expected_bed[:P.margin] *= ramp[:, None]
    expected_bed[-P.margin:] *= (1-ramp[:, None])
    bed_error = float(np.max(np.abs(muted - expected_bed))) * gain
    if not bed_error <= 1e-6:
        raise ValueError("Background routing or fade mismatch")
    residual = (full.astype(float) - muted) * gain
    error = float(np.max(np.abs(residual - voice.astype(float)*gain)))
    if not error <= 1e-6:
        raise ValueError("Voice residual mismatch")
    checks = []
    for row in schedule:
        span = slice(row["start"], row["end_exclusive"])
        active = active_samples(voice[span, 0])
        speech = residual[span][active]
        background = muted[span][active] * gain
        pooled = relative_db(rms(speech), rms(background))
        if abs(pooled - target) > 0.25:
            raise ValueError(f"Speech ratio outside tolerance at line {row['line_id']}")
        ears = [relative_db(rms(speech[:, c]), rms(background[:, c])) for c in (0, 1)]
        # Flag active windows where either ear's bed falls 12 dB below its phrase RMS.
        quiet = []
        for offset in range(0, len(active), P.window):
            if active[offset]:
                chunk = muted[span][offset:offset+P.window]
                if any(rms(chunk[:, c])*gain < rms(background[:, c])*amplitude(-12)
                       for c in (0, 1)):
                    quiet.append(span.start + offset)
        checks.append({"line_id": row["line_id"], "pooled_db": pooled, "lr_db": ears,
                       "quiet_bed_frames": quiet})
    return {"residual_max": error, "bed_max_error": bed_error, "target_db": target,
            "lines": checks}


def check_master(samples, levels, constrained):
    if samples.shape != (P.frames, 2) or not np.isfinite(samples).all():
        raise ValueError("Invalid master shape or samples")
    if not all(map(math.isfinite, levels.values())):
        raise ValueError("Invalid loudness or peak")
    clips = int(np.count_nonzero((samples <= -1) | (samples >= 1 - 2**-23)))
    if clips or levels["dbtp"] > P.ceiling:
        raise ValueError("Clipping or true-peak violation")
    delta = levels["lufs_i"] - P.lufs
    if delta > 0.5 or (delta < -0.5 and not constrained):
        raise ValueError("Integrated loudness outside tolerance")
    if np.any(np.max(np.abs(samples[[0, -1]]), axis=1) > 0.001):
        raise ValueError("Unexpected fade endpoints")
    channel_rms = [rms(x) for x in samples.T]
    if min(channel_rms) == 0 or np.array_equal(*samples.T):
        raise ValueError("Missing or duplicated stereo channel")
    # 24-bit PCM is exactly representable as float32. Hash the original packed bytes.
    integers = (samples * 2**23).astype("<i4")
    packed = integers.view("u1").reshape(-1, 4)[:, :3].tobytes()
    return {**levels, "frames": len(samples), "rate": P.rate, "channels": 2,
            "codec": "pcm_s24le", "duration_s": len(samples)/P.rate,
            "pcm_sha256": digest(packed), "finite": True, "full_scale_samples": clips,
            "sample_peak_dbfs": relative_db(float(np.max(np.abs(samples))), 1),
            "channel_rms": channel_rms, "correlation": float(np.corrcoef(samples.T)[0, 1]),
            "peak_constrained": constrained, "loudness_shortfall_lu": max(0, -delta)}
