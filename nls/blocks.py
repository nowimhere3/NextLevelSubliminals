"""Bounded stereo float spools for deterministic analysis and mixing passes."""

import numpy as np

from .music import Room, play
from .pitch import RATE
from .progress import report

BLOCK = 262144
FRAME_BYTES = 8


def read(stream, frames):
    data = np.fromfile(stream, dtype="<f4", count=2*frames)
    if len(data) != frames*2:
        raise ValueError("Truncated stereo spool")
    return data.reshape(frames, 2)


def chunks(path):
    count, extra = divmod(path.stat().st_size, FRAME_BYTES)
    if extra or not count:
        raise ValueError("Invalid float spool")
    with path.open("rb") as stream:
        while count:
            report()
            size = min(count, BLOCK)
            yield read(stream, size)
            count -= size


def energy(block):
    return np.sum(np.square(block, dtype=float), axis=0)


def channel_scale(total, frames, preserve_pan=False):
    if preserve_pan:
        total = np.full(2, total.mean())
    if not np.isfinite(total).all() or np.min(total) <= 0:
        raise ValueError("Missing or non-finite bus")
    return np.sqrt(frames / total)


def width(block, amount):
    # Two stereo columns only. Avoid the general strided reduction on overnight passes.
    mid = ((block[:, 0] + block[:, 1]) * .5)[:, None]
    return mid + (block-mid)*amount


def music_bus(stage, job):
    spec = job.config
    duration = spec["duration_s"]
    room = spec["room"]
    players = [play(score, spec["tuning"], duration, spec["seed"]+i, BLOCK)
               for i, score in enumerate(spec["scores"])]
    hall = Room(room["seconds"], room.get("seed", spec["seed"]), BLOCK)
    dry_path, wet_path = stage/"dry.f32", stage/"wet.f32"
    dry_power = wet_power = 0.
    with dry_path.open("xb") as dry_file, wet_path.open("xb") as wet_file:
        for group in zip(*players, strict=True):
            report("Playing the score", dry_file.tell()//FRAME_BYTES, duration*RATE)
            dry = sum(group)
            wet = hall.process(dry)
            dry_power += energy(dry).sum()
            wet_power += energy(wet).sum()
            dry.tofile(dry_file)
            wet.tofile(wet_file)
    if min(dry_power, wet_power) <= 0:
        raise ValueError("Music has no energy")
    send = room["wet"]*np.sqrt(dry_power/wet_power)
    report("Blending room reflections")
    total = np.zeros(2)
    path = stage/"music.f32"
    with path.open("xb") as stream:
        for dry, wet in zip(chunks(dry_path), chunks(wet_path), strict=True):
            block = width(dry+wet*float(send), room["width"])
            total += energy(block)
            block.tofile(stream)
    dry_path.unlink()
    wet_path.unlink()
    explicit_pan = any("pan" in settings for score in spec["scores"]
                       for settings in score.get("instruments", {}).values())
    return path, channel_scale(total, duration*RATE, preserve_pan=explicit_pan)
