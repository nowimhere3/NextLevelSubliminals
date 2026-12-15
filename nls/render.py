"""Render one verified, self-contained local review folder."""

import json
import os
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import VERSION
from .audio import amplitude, check_master, check_mix, layers
from .job import PILOT as P
from .job import digest
from .media import Media, file_hash
from .progress import report


def write_json(folder, name, obj):
    text = json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)
    (folder / name).write_text(text + "\n", encoding="utf-8")


def master(media, full):
    measured = media.meter(full)
    desired = P.lufs - measured["lufs_i"]
    gain_db = min(desired, P.ceiling - measured["dbtp"])
    for attempt in range(3):
        samples = full * amplitude(gain_db)
        media.write_wav("Master.wav", samples)
        decoded = media.read_wav("Master.wav", samples)
        levels = media.meter(decoded)
        if levels["dbtp"] <= P.ceiling:
            qa = check_master(decoded, levels, gain_db < desired)
            return decoded, {"premix": measured, "gain_db": gain_db, "master": qa,
                             "peak_retries": attempt}
        (media.folder / "Master.wav").unlink()
        gain_db -= levels["dbtp"] - P.ceiling + 0.05
    raise ValueError("Could not satisfy true-peak ceiling")


def produce(job, stage):
    media = Media(stage, not job.recordings)
    dry, bed, voice, schedule = layers(media, job)
    full, muted = media.mix(bed, voice)
    decoded_master, qa = master(media, full)
    gain = amplitude(qa["gain_db"])
    target = P.ratio_db + job.config["speech_trim_db"] - job.config["bed_trim_db"]
    qa["mix"] = check_mix(full, muted, voice, bed, gain, schedule, target)
    qa["stems"] = {}
    difference = decoded_master.astype(float)
    for name, samples in (("Dry speech.wav", dry), ("Masked speech.wav", voice * gain),
                          ("Background.wav", muted * gain)):
        media.write_wav(name, samples)
        decoded = media.read_wav(name, samples)
        if not np.any(decoded):
            raise ValueError(f"Empty stem: {name}")
        if decoded.ndim == 2:
            difference -= decoded
        qa["stems"][name] = {"frames": len(decoded), "peak": float(np.max(np.abs(decoded)))}
    # Rounding the master and each isolated stem can leave a few 24-bit steps.
    qa["decoded_stem_sum_max_error"] = float(np.max(np.abs(difference)))
    if qa["decoded_stem_sum_max_error"] > 3 * 2**-23:
        raise ValueError("Decoded stems do not reconstruct the master")

    (stage / "Transcript.txt").write_bytes(job.transcript)
    source = "offline Flite SLT" if not job.recordings else "imported voice recordings"
    disclosure = (
        "Internal listening copy | 60 seconds\n\n"
        f"This recording contains speech from {source} mixed under stereo pink noise. "
        "Each line plays once near the start. The background continues to the end. "
        "The words may be audible. Review Transcript.txt before listening.\n\n"
        "Start at low volume. Use Dry speech.wav to review the words. "
        "Avoid increasing playback volume to find the quiet layer. "
        "No listening outcome is promised.\n\nTranscript\n\n"
    )
    (stage / "Listener disclosure.txt").write_bytes(
        disclosure.encode() + job.transcript.decode("utf-8-sig").encode())
    write_json(stage, "Job.json", {"job": job.config, "preset": asdict(P),
                                  "seeds": [job.config["seed"], job.config["seed"] + 1],
                                  "schedule": schedule})
    qa["technical_result"] = "pass"
    qa["listening_review"] = "pending"
    write_json(stage, "Verification.json", qa)
    write_json(stage, "Provenance.json", {
        "engine": VERSION, "tools": media.tools, "use": "internal",
        "engine_files": {p.name: file_hash(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
        "lines": [{"line_id": i, "line_sha256": digest(line.encode()),
                   "original": f"take-{i:03}.wav"} for i, line in enumerate(job.lines, 1)],
        "sha256": {p.name: file_hash(p) for p in sorted(stage.iterdir())},
    })
    return qa


def render(job, long=None):
    """Render a job. Long recordings are produced resumably; long forces either way."""
    if job.config["schema"] == 2:
        from . import longform
        if long is None:
            long = (job.config["duration_s"] >= longform.LONG_SECONDS
                    or (longform.workspace(job.destination)/longform.STATE).is_file())
        if long:
            return longform.render(job)
    destination = job.destination
    parent = destination.parent
    parent.mkdir(exist_ok=True)
    if destination.exists():
        raise FileExistsError(destination)
    required = 256_000_000 + sum(map(len, job.recordings))
    producer = produce
    if job.config["schema"] == 2:
        from .production import produce_scene
        producer = produce_scene
        tracks = max(5, len(job.config["nature"])+2)
        if job.config["stems"]:
            tracks += 6
        if job.lines:
            tracks += 4+3*len(job.layers)
        required += tracks*job.config["duration_s"]*48000*8
    if shutil.disk_usage(parent).free < required:
        raise ValueError("Insufficient disk space for staged render")
    stage = Path(tempfile.mkdtemp(prefix=".pending-", dir=parent))
    try:
        qa = producer(job, stage)
        report("Finalizing")
        # Windows rename fails if a concurrent job has already claimed this name.
        os.rename(stage, destination)
        return qa
    finally:
        if stage.exists():
            shutil.rmtree(stage)
