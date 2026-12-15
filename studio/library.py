"""Serve only known deliverables in completed, immediate render folders."""
import json
from functools import lru_cache
import re
import shutil
import subprocess
import threading
from pathlib import Path

import numpy as np

from nls.job import ROOT, digest, local_path
from nls.media import TOOLS, file_hash
from nls.speech import TIMING

TRACKS = ("Master.wav", "Master.flac", "Music.wav", "Nature.wav", "Frequency.wav",
          "Speech.wav", "Background.wav", "Masked speech.wav", "Dry speech.wav", "Treated speech.wav",
          *(f"{kind} {n}.wav" for n in (1, 2, 3, 4) for kind in ("Voice", "Dry speech", "Treated speech")))


def identifier(name):
    return digest(name.encode())[:24]


def read(folder, name):
    path = local_path(folder, name)
    # A looped schedule records every occurrence, so verification can be large.
    if path.stat().st_size > 64_000_000:
        raise ValueError("Oversized render metadata")
    return json.loads(path.read_bytes())


def folders():
    root = local_path(ROOT, "renders")
    if root.exists():
        for path in root.iterdir():
            if (not path.name.startswith(".") and not path.is_symlink()
                    and not path.is_junction() and path.is_dir()):
                yield path


def record(folder):
    qa = read(folder, "Verification.json")
    job = read(folder, "Job.json")
    cfg = job.get("job", job)
    manifest = read(folder, "Provenance.json")
    tracks = [k for k in TRACKS if k in manifest["sha256"] and local_path(folder, k).is_file()]
    if not tracks or not tracks[0].startswith("Master."):
        raise ValueError("Missing master")
    m = qa["master"]
    name = folder.name
    return dict(id=identifier(name), folder=name, title=cfg.get("name", name),
                seconds=m["frames"]/m["rate"], hz=m["rate"], lufs=m["lufs_i"], peak=m["dbtp"],
                time=(folder/"Verification.json").stat().st_mtime, tracks=tracks,
                passed=qa["technical_result"] == "pass", speech=bool(cfg.get("content") or cfg.get("voice")),
                preview=name.startswith("Preview-"),
                chakra=next((score["chakra"] for score in cfg.get("scores", [])), None))


def listing():
    entries = []
    for path in folders():
        try:
            entries.append(record(path))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return sorted(entries, key=lambda item: item["time"], reverse=True)


def lookup(key):
    for path in folders():
        if identifier(path.name) == key:
            return path, record(path)
    raise ValueError("Unknown render")


def audio(key, track):
    path, item = lookup(key)
    if track not in item["tracks"]:
        raise ValueError("Unknown track")
    return local_path(path, track)


def details(key):
    path, info = lookup(key)
    job = read(path, "Job.json")
    cfg = job.get("job", job)
    def public(voice):
        """Settings of one voice without private folder names or take records."""
        item = {k: voice[k] for k in (*TIMING, "mode", "pan", "trim_db", "approved_sha256") if k in voice}
        item["provider"] = voice["voice"]["provider"]
        if item["provider"] == "neural":
            item["voice"] = voice["voice"]["voice"]
        if voice.get("more"):
            item["combined_sha256"] = [x["approved_sha256"] for x in voice["more"]]
        return item

    if cfg.get("content"):
        cfg["content"] = public(cfg["content"])
    if cfg.get("layers"):
        cfg["layers"] = [public(x) for x in cfg["layers"]]
    notice = ""
    if info["speech"]:
        notice = local_path(path, "Listener disclosure.txt").read_text(encoding="utf-8-sig")
    return dict(recipe=cfg, disclosure=notice)


def byte_range(header, size):
    if header is None:
        return 0, size-1
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", header)
    if not match or not any(match.groups()):
        raise ValueError("Invalid range")
    a, b = match.groups()
    start = int(a) if a else max(0, size-int(b))
    end = min(int(b), size-1) if a and b else size-1
    if not 0 <= start <= end < size:
        raise ValueError("Range outside file")
    return start, end


wave_slots = threading.BoundedSemaphore(2)


@lru_cache(maxsize=64)
def waveform(path, modified, size):
    """Reduce the actual decode to peaks. Never cache private PCM in the web tree."""
    binary = shutil.which("ffmpeg")
    if not binary or file_hash(Path(binary)) != TOOLS["ffmpeg"]:
        raise ValueError("Unverified waveform decoder")
    cmd = [binary, "-nostdin", "-v", "error", "-protocol_whitelist", "file",
           "-f", path.suffix[1:], "-i", str(path), "-ac", "2", "-ar", "48000", "-f", "f32le", "-"]
    peaks = []
    span = 512
    with wave_slots, subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        while data := proc.stdout.read(8*span*512):
            x = np.abs(np.frombuffer(data, "<f4"))
            peaks.extend(np.maximum.reduceat(x, np.arange(0, len(x), 2*span)))
            if len(peaks) >= 4096:
                peaks = list(np.maximum.reduceat(peaks, np.arange(0, len(peaks), 2)))
                span *= 2
        if proc.wait() or not peaks:
            raise ValueError("Unable to analyze audio")
    return np.maximum.reduceat(peaks, np.linspace(0, len(peaks), min(len(peaks), 850),
                                                 endpoint=False, dtype=int)).astype(float).tolist()
