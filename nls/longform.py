"""Long-form production: resumable, with bounded memory and disk.

The sound is made by the same functions as the standard engine. Only the order of
work differs. Audio is built in segments of about five minutes, and each finished
segment is committed to renders/.work/<name>/ with its checksum. Speech and the
final mix are composed on demand and never stored. Nothing reaches renders/<name>/
until every deliverable has been decoded and checked.
"""

import gzip
import hashlib
import json
import math
import multiprocessing
import os
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from concurrent.futures.process import BrokenProcessPool
from itertools import islice
from pathlib import Path

import numpy as np

from .audio import amplitude
from .blocks import BLOCK, channel_scale, energy, width
from .job import ROOT, local_path
from .media import Media, file_hash, find_tool
from .music import Room, play
from .nature import NatureSource, NoisePipe
from .pitch import Frequency, RATE
from .production import (Inspector, bed_block, check_levels, loudness, loudness_filter)
from .progress import observer, report
from .render import write_json
from .speech import (FRAME_BYTES, Speech, plan_layers, program_level, raw_input, summarize,
                     write_transcripts)
from .voices import CATALOG

LONG_SECONDS = 1800
MAXIMUM_SECONDS = 8*3600
SEGMENT_BLOCKS = 55                        # about five minutes
SEGMENT = SEGMENT_BLOCKS*BLOCK
STATE = "State.json"
MARGIN = 1_000_000_000
# Seconds of work per second of audio on a 12-thread desktop, used only to weigh progress.
COST = {"takes": .002, "synthesis": .1, "balance": .035, "bed": .016, "measure": .005, "export": .009}
CHANGED = {"config": "the recipe or settings", "engine": "the audio engine code", "tools": "FFmpeg",
           "numpy": "NumPy", "nature": "a field recording", "speech": "an approved script or recording"}


class Lock:
    """An operating-system file lock, released automatically if the process dies."""

    def __init__(self, folder):
        self.path = folder/"lock"

    def __enter__(self):
        self.handle = self.path.open("a+b")
        try:
            self.handle.seek(0)
            if sys.platform == "win32":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.handle.close()
            raise ValueError("This recording is already being rendered by another process") from None
        return self

    def __exit__(self, *error):
        self.handle.close()


def locked(folder):
    try:
        with Lock(folder):
            return False
    except ValueError:
        return True


def commit(path, blocks):
    """Write float samples durably under a temporary name, then move into place."""
    partial = path.with_name(f"{path.name}.{os.getpid()}.partial")
    hasher = hashlib.sha256()
    with partial.open("wb") as handle:
        for block in blocks:
            report()
            data = block.astype("<f4", copy=False).tobytes()
            handle.write(data)
            hasher.update(data)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(partial, path)
    return hasher.hexdigest()


def save_json(path, item):
    partial = path.with_name(path.name+".partial")
    with partial.open("w", encoding="utf-8") as handle:
        json.dump(item, handle, allow_nan=False, ensure_ascii=False)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(partial, path)


def verified(path, expected):
    return expected is not None and path.is_file() and file_hash(path) == expected


def span(k, frames):
    """(first frame, frame count) of one segment."""
    return k*SEGMENT, min(SEGMENT, frames-k*SEGMENT)


def stored_blocks(path, count):
    """Read one committed segment in engine-sized blocks."""
    if path.stat().st_size != count*FRAME_BYTES:
        raise ValueError(f"Damaged work file: {path.name}")
    with path.open("rb") as handle:
        while count:
            size = min(BLOCK, count)
            yield np.fromfile(handle, "<f4", count=2*size).reshape(size, 2)
            count -= size


class Bed:
    """The committed background, readable from any frame."""

    def __init__(self, folder, frames):
        self.folder, self.frames = folder, frames

    def path(self, k):
        return self.folder/f"{k:05}.f32"

    def read(self, first, count):
        out = np.empty((count, 2), "<f4")
        done = 0
        while done < count:
            k, offset = divmod(first+done, SEGMENT)
            take = min(count-done, SEGMENT-offset)
            piece = np.fromfile(self.path(k), "<f4", count=2*take, offset=offset*FRAME_BYTES)
            out[done:done+take] = piece.reshape(take, 2)
            done += take
        return out

    def blocks(self):
        for first in range(0, self.frames, BLOCK):
            report()
            yield self.read(first, min(BLOCK, self.frames-first))


# ----- synthesis workers -------------------------------------------------------

def _guard_orphan():
    """A worker whose renderer has died stops instead of writing into a resumed render."""
    parent = multiprocessing.parent_process()

    def watch():
        parent.join()
        os._exit(1)
    threading.Thread(target=watch, daemon=True).start()


def dry_segment(scores, tuning, duration, seed, first, count, path):
    """Dry score audio for one segment, identical to an uninterrupted performance."""
    players = [play(score, tuning, duration, seed+i, BLOCK, resume=first)
               for i, score in enumerate(scores)]
    groups = islice(zip(*players, strict=True), math.ceil(count/BLOCK))
    return commit(Path(path), (sum(group) for group in groups))


def worker_count():
    requested = os.environ.get("NLS_WORKERS", "")
    if requested.isdigit() and int(requested):
        return min(int(requested), 16)
    return max(1, min(4, (os.cpu_count() or 2)//2))


# ----- disk ---------------------------------------------------------------------

def estimate(duration, fmt, stems, scores, nature, frequencies, voices):
    """Display an expected FLAC size, but reserve enough for uncompressed audio."""
    frames = duration*RATE
    each = frames*6*(.75 if fmt == "flac" else 1)
    outputs = 1
    if stems:
        outputs += bool(scores)+bool(nature)+bool(frequencies)
        outputs += (voices+1 if voices > 1 else voices)
    working = frames*FRAME_BYTES*(2 if stems and scores else 1) + SEGMENT*FRAME_BYTES*2
    output = int(each*outputs)
    reserve = int(frames*6*outputs*(1.02 if fmt == "flac" else 1))
    return {"output": output, "working": int(working), "required": int(reserve+working+MARGIN)}


def job_estimate(job):
    cfg = job.config
    size = estimate(cfg["duration_s"], cfg["format"], cfg["stems"], cfg["scores"], cfg["nature"],
                    cfg["frequencies"], len(job.layers))
    # Each distinct field perspective is decoded once, even if it repeats for hours.
    seconds = {}
    for key, source in job.assets.items():
        path = local_path(ROOT/"private"/"nature", source["file"])
        info = subprocess.check_output([find_tool("ffprobe")[0], "-v", "error", "-protocol_whitelist",
                                        "file", "-show_entries", "format=duration", "-of", "json",
                                        str(path)], timeout=30)
        seconds[key] = float(json.loads(info)["format"].get("duration", cfg["duration_s"]))
    extra = sum(min(cfg["duration_s"], row.get("length_s", cfg["duration_s"]),
                    max(0, seconds[row["asset"]]-row.get("offset_s", 0))+1)
                for row in cfg["nature"] if row["asset"] in seconds)
    scratch = math.ceil(extra)*RATE*FRAME_BYTES + sum(map(len, job.recordings))
    size["working"] += scratch
    size["required"] += scratch
    return size


def gigabytes(value):
    return f"{value/1e9:.1f} GB"


def check_space(folder, need, have=0):
    free = shutil.disk_usage(folder).free
    if free+have < need["required"]:
        raise ValueError(
            f"Not enough disk space. This recording needs about {gigabytes(need['required'])} "
            f"free ({gigabytes(need['output'])} of finished audio and {gigabytes(need['working'])} "
            f"while rendering); {gigabytes(free)} is available. Free some space, choose FLAC, "
            "turn off stems or shorten the recording.")


# ----- the render ---------------------------------------------------------------

def fingerprint(job, media):
    """Everything that must be unchanged for saved work to still be valid."""
    def sha(item):
        return hashlib.sha256(json.dumps(item, sort_keys=True).encode()).hexdigest()
    return {
        "config": sha(job.config),
        "engine": sha([file_hash(p) for p in sorted(Path(__file__).parent.glob("*.py"))]),
        "tools": {k: v["sha256"] for k, v in media.tools.items() if isinstance(v, dict)},
        "numpy": np.__version__,
        "nature": {name: entry["sha256"] for name, entry in job.assets.items()},
        "speech": sha([[line, voice, hashlib.sha256(take).hexdigest() if take else None]
                       for layer in job.layers for line, voice, take in layer.items]),
    }


def workspace(destination):
    return local_path(destination.parent, ".work/"+destination.name)


class Production:
    def __init__(self, job, work):
        self.job, self.work, self.cfg = job, work, job.config
        self.duration = job.config["duration_s"]
        self.frames = self.duration*RATE
        self.segments = math.ceil(self.frames/SEGMENT)
        self.workers = worker_count()
        self.needs_flite = any(v["provider"] == "flite" for x in job.layers for _, v, _ in x.items)
        self.parent = observer.get()
        self.stage, self.done, self.weight = "Checking local tools", 0., 0.
        self.reached = 0

    # progress ---------------------------------------------------------------

    def phase(self, stage, cost):
        """Start a stage. Its weight is its share of the whole render."""
        self.done += self.weight
        self.stage, self.weight = stage, cost*self.duration/self.total
        self.tick(0)

    def overall(self, fraction):
        self.reached = max(self.reached, int(10000*min(.999, self.done+self.weight*fraction)))
        return self.reached

    def tick(self, fraction):
        value = self.overall(fraction)
        if self.parent is not None:
            self.parent(self.stage, value, 10000)

    def observe(self, stage=None, done=0, total=0):
        """Inner engine checkpoints become positions within the current stage."""
        value = self.overall(done/total if total else 0) if stage else 0
        if self.parent is None:
            return
        if stage is None:
            self.parent(None, 0, 0)
        else:
            self.parent(stage, value, 10000)

    def save(self):
        self.state.update(updated=time.time(), stage=self.stage, progress=self.reached/10000)
        self.state["seconds"][-1] = round(time.monotonic()-self.started, 1)
        save_json(self.work/STATE, self.state)

    # setup ------------------------------------------------------------------

    def open(self):
        self.started = time.monotonic()
        need = job_estimate(self.job)
        self.media = Media(self.work, self.needs_flite, max(900, self.duration))
        identity = fingerprint(self.job, self.media)
        path = self.work/STATE
        if path.is_file():
            self.state = json.loads(path.read_text(encoding="utf-8"))
            changed = [CHANGED[k] for k in CHANGED if self.state["fingerprint"].get(k) != identity[k]]
            if changed:
                raise ValueError(f"Cannot resume because {', '.join(changed)} changed since this "
                                 "render began. Discard the saved work and start again.")
            self.reached = int(self.state.get("progress", 0)*10000)
            have = sum(p.stat().st_size for p in self.work.rglob("*") if p.is_file())
        else:
            self.state = {"version": 1, "name": self.job.destination.name, "title": self.cfg["name"],
                          "duration_s": self.duration, "created": time.time(), "config": self.cfg,
                          "fingerprint": identity, "seconds": [], "dry": {}, "bed": {},
                          "deliverables": {}, "progress": 0}
            have = 0
        check_space(self.work, need, have)
        self.state["seconds"].append(0)
        outputs = 1
        if self.cfg["stems"]:
            voices = len(self.job.layers)
            outputs += bool(self.cfg["scores"])+bool(self.cfg["nature"])+bool(self.cfg["frequencies"])
            outputs += voices+1 if voices > 1 else voices
        self.cost = {"takes": COST["takes"],
                     "synthesis": COST["synthesis"]/self.workers if self.cfg["scores"] else 0,
                     "balance": COST["balance"], "bed": COST["bed"], "speech": .003*len(self.job.layers),
                     "measure": COST["measure"], "export": COST["export"]*outputs}
        self.total = sum(self.cost.values())*self.duration
        self.save()

    def room_left(self):
        if shutil.disk_usage(self.work).free < 3*SEGMENT*FRAME_BYTES:
            raise ValueError("The disk is nearly full. Completed work is saved. Free some space and resume.")

    # speech takes -----------------------------------------------------------

    def takes(self):
        self.phase("Preparing speech takes", self.cost["takes"])
        self.plans, self.references = [], []
        if not self.job.layers:
            return
        folder = self.work/"takes"
        record = folder/"plans.json"
        if not verified(record, self.state.get("takes")):
            shutil.rmtree(folder, ignore_errors=True)
            folder.mkdir()
            media = Media(folder, self.needs_flite, self.media.timeout)
            plans, references = plan_layers(media, self.job)
            for name, raw in references:
                media.ff(*raw_input(1, raw.name), "-c:a", "pcm_s24le", "-rf64", "auto", name+".wav")
                raw.unlink()
            save_json(record, {
                "references": [name+".wav" for name, _ in references],
                "plans": [{"files": [p.name for p in files], "rows": rows, "repetition": repetition}
                          for files, rows, repetition in plans],
                "sha256": {p.name: file_hash(p) for p in sorted(folder.iterdir())
                           if p.suffix in (".f32", ".wav")}})
            self.state["takes"] = file_hash(record)
            self.save()
        stored = json.loads(record.read_text(encoding="utf-8"))
        for name, expected in stored["sha256"].items():
            if not verified(folder/name, expected):
                raise ValueError("A saved speech take is damaged. Discard the saved work and start again.")
        self.references = [folder/name for name in stored["references"]]
        self.plans = [([folder/name for name in p["files"]], p["rows"], p["repetition"])
                      for p in stored["plans"]]

    # score synthesis --------------------------------------------------------

    def dry_path(self, k):
        return self.work/"dry"/f"{k:05}.f32"

    def bed_done(self, k):
        return verified(self.bed.path(k), self.state["bed"].get(str(k), {}).get("sha256"))

    def synthesis(self):
        self.phase("Playing the score", self.cost["synthesis"])
        (self.work/"dry").mkdir(exist_ok=True)
        (self.work/"bed").mkdir(exist_ok=True)
        self.bed = Bed(self.work/"bed", self.frames)
        if not self.cfg["scores"]:
            return
        pending = []
        for k in range(self.segments):
            report()
            # Once its background is committed, a segment's score is only needed for stems.
            if not self.cfg["stems"] and self.state.get("balance") and self.bed_done(k):
                continue
            if not verified(self.dry_path(k), self.state["dry"].get(str(k))):
                pending.append(k)
        done = self.segments-len(pending)
        arguments = (self.cfg["scores"], self.cfg["tuning"], self.duration, self.cfg["seed"])

        def finished(k, sha):
            nonlocal done
            done += 1
            self.state["dry"][str(k)] = sha
            self.save()
            self.tick(done/self.segments)

        self.tick(done/self.segments)
        if len(pending) < 2 or self.workers < 2:
            for k in pending:
                self.room_left()
                report()
                finished(k, dry_segment(*arguments, *span(k, self.frames), str(self.dry_path(k))))
            return
        pool = ProcessPoolExecutor(min(self.workers, len(pending)), initializer=_guard_orphan,
                                   mp_context=multiprocessing.get_context("spawn"))
        clean = False
        try:
            waiting, running = list(pending), {}
            while waiting or running:
                while waiting and len(running) < self.workers:
                    k = waiting.pop(0)
                    running[pool.submit(dry_segment, *arguments, *span(k, self.frames),
                                        str(self.dry_path(k)))] = k
                ready, _ = wait(running, timeout=.5, return_when=FIRST_COMPLETED)
                for future in ready:
                    finished(running.pop(future), future.result())
                report()
                self.room_left()
            clean = True
        except BrokenProcessPool:
            raise ValueError("A synthesis worker stopped unexpectedly. Completed segments are "
                             "saved; resume to continue.") from None
        finally:
            if not clean:
                for process in list((pool._processes or {}).values()):
                    process.kill()
            pool.shutdown(wait=True, cancel_futures=True)

    # bus balance ------------------------------------------------------------

    def room(self):
        spec = self.cfg["room"]
        return Room(spec["seconds"], spec.get("seed", self.cfg["seed"]), BLOCK)

    def music(self, k, hall, send):
        """The score with its room, one block at a time. hall carries the reverb tail."""
        for dry in stored_blocks(self.dry_path(k), span(k, self.frames)[1]):
            report()
            wet = hall.process(dry)
            yield width(dry+wet*float(send), self.cfg["room"]["width"])

    def nature_source(self):
        folder = self.work/"nature"
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir()
        return NatureSource(Media(folder, False, self.media.timeout), self.job, noise=NoisePipe)

    def blocks(self):
        for first in range(0, self.frames, BLOCK):
            report()
            yield first, min(BLOCK, self.frames-first)

    def balance(self):
        self.phase("Matching layer levels", self.cost["balance"])
        self.nature = self.nature_source() if self.cfg["nature"] else None
        if self.state.get("balance"):
            return
        result = {"send": 0., "scales": {}, "loops": []}
        raw = {}
        if self.cfg["scores"]:
            hall = self.room()
            dry_power = wet_power = 0.
            for k in range(self.segments):
                self.tick(.2*k/self.segments)
                for dry in stored_blocks(self.dry_path(k), span(k, self.frames)[1]):
                    report()
                    dry_power += energy(dry).sum()
                    wet_power += energy(hall.process(dry)).sum()
            if min(dry_power, wet_power) <= 0:
                raise ValueError("Music has no energy")
            result["send"] = float(self.cfg["room"]["wet"]*np.sqrt(dry_power/wet_power))
            hall, total = self.room(), np.zeros(2)
            for k in range(self.segments):
                self.tick(.2+.2*k/self.segments)
                for block in self.music(k, hall, result["send"]):
                    total += energy(block)
            panned = any("pan" in settings for score in self.cfg["scores"]
                         for settings in score.get("instruments", {}).values())
            raw["music"] = channel_scale(total, self.frames, preserve_pan=panned)
        if self.nature:
            total = np.zeros(2)
            for first, count in self.blocks():
                total += energy(self.nature.block(first, count))
                self.tick(.4+.3*first/self.frames)
            raw["nature"] = channel_scale(total, self.frames, preserve_pan=self.nature.fixed_pan)
            result["loops"] = self.nature.joins()

        for name, balance in raw.items():
            graph = loudness_filter(balance)
            with self.media.feed("-af", graph, "-f", "null", "-", log="info") as sink:
                if name == "music":
                    hall = self.room()
                    for k in range(self.segments):
                        self.tick(.7+.15*k/self.segments)
                        for block in self.music(k, hall, result["send"]):
                            sink.write(block)
                else:
                    for first, count in self.blocks():
                        sink.write(self.nature.block(first, count))
                        self.tick(.85+.15*first/self.frames)
            level = loudness(sink.log)["lufs_i"]
            relative = self.cfg["nature_lu"] if name == "nature" and "music" in raw else 0
            scale = balance*amplitude(-24+relative+self.cfg[name+"_gain_db"]-level)
            result["scales"][name] = scale.tolist()
        self.state["balance"] = result
        self.save()

    # background -------------------------------------------------------------

    def bed_blocks(self, k, hall):
        """Faded bed and isolated layers for one segment."""
        first, count = span(k, self.frames)
        balance = self.state["balance"]
        scales = {name: np.array(value) for name, value in balance["scales"].items()}
        frequencies = [Frequency(spec, self.duration) for spec in self.cfg["frequencies"]]
        music = self.music(k, hall, balance["send"]) if self.cfg["scores"] else None
        for start in range(first, first+count, BLOCK):
            report()
            size = min(BLOCK, first+count-start)
            inputs = {}
            if music is not None:
                inputs["music"] = next(music)
            if self.nature:
                inputs["nature"] = self.nature.block(start, size)
            total, layers = bed_block(inputs, scales, frequencies, start, size, self.duration)
            yield total, layers

    def tail_path(self, k):
        return self.work/"bed"/f"tail-{k:05}.npy"

    def hall_at(self, k):
        """A room carrying the reverb left over from everything before segment k."""
        hall = self.room() if self.cfg["scores"] else None
        if hall is not None and k:
            record = self.state["bed"][str(k-1)]
            if not verified(self.tail_path(k), record["tail"]):
                raise ValueError("A saved reverb tail is damaged. Discard the saved work and start again.")
            hall.tail = np.load(self.tail_path(k))
        return hall

    def background(self):
        self.phase("Mixing the background", self.cost["bed"])
        for k in range(self.segments):
            self.tick(k/self.segments)
            if not self.bed_done(k):
                self.room_left()
                if self.cfg["scores"] and not verified(self.dry_path(k), self.state["dry"].get(str(k))):
                    raise ValueError("A saved score segment is missing. Discard the saved work and start again.")
                hall = self.hall_at(k)
                sha = commit(self.bed.path(k), (total for total, _ in self.bed_blocks(k, hall)))
                tail = None
                if hall is not None:
                    np.save(self.tail_path(k+1), hall.tail)
                    tail = file_hash(self.tail_path(k+1))
                self.state["bed"][str(k)] = {"sha256": sha, "tail": tail}
                self.save()
                self.tick((k+1)/self.segments)
            if not self.cfg["stems"]:
                self.dry_path(k).unlink(missing_ok=True)

    # speech -----------------------------------------------------------------

    def speech(self):
        self.phase("Calibrating speech", self.cost["speech"])
        self.placed, self.summaries, self.speech_report = None, [], None
        if not self.job.layers:
            return
        layers = self.job.layers
        section = lambda spot: self.bed.read(spot["start"], spot["end_exclusive"]-spot["start"])
        spots_path, table = self.work/"spots.json", self.work/"Schedule.jsonl.gz"
        record = self.state.get("speech")
        if record and verified(spots_path, record["spots"]) and verified(table, record["table"]):
            spots = json.loads(spots_path.read_text(encoding="utf-8"))
            for spot in spots:
                spot["take"] = self.work/"takes"/spot["take"]
                spot["pan"] = tuple(spot["pan"])
            self.placed = Speech.restore(layers, spots, section)
        else:
            program = None
            if any(x.mode != "masked" for x in layers):
                program = program_level(self.bed.blocks(), self.duration)
            self.placed = Speech(layers, self.plans, section, program)
            stats = [dict(occurrences=0, masked_error_db=0., combined_db=[None, None],
                          pooled_db=[None, None], review_windows=0, quiet_frames=0) for _ in layers]
            with table.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as packed:
                for i in range(len(self.placed.spots)):
                    report("Measuring speech", i, len(self.placed.spots))
                    row = self.placed.row(i)
                    packed.write((json.dumps(row, allow_nan=False)+"\n").encode())
                    item = stats[row["layer"]-1]
                    item["occurrences"] += 1
                    for key in ("combined_db", "pooled_db"):
                        low, high = item[key]
                        item[key] = [row[key] if low is None else min(low, row[key]),
                                     row[key] if high is None else max(high, row[key])]
                    if row["mode"] == "masked":
                        error = abs(row["pooled_db"]-row["overlap_trim_db"]-row["target_db"])
                        item["masked_error_db"] = max(item["masked_error_db"], error)
                    item["review_windows"] += sum(b["review"] for b in row["bands_hz"].values())
                    item["quiet_frames"] += len(row["quiet_bed_frames"])
            save_json(spots_path, [dict(s, take=s["take"].name) for s in self.placed.spots])
            self.state["speech"] = {"spots": file_hash(spots_path), "table": file_hash(table),
                                    "stats": stats}
            self.save()
        overlap = [min(s["overlap_trim_db"] for s in self.placed.spots if s["layer"] == k+1)
                   for k in range(len(layers))]
        self.summaries = summarize(self.job, self.plans, self.placed, overlap)
        for summary, stats in zip(self.summaries, self.state["speech"]["stats"]):
            summary.update(stats)
        self.speech_report = {
            "target_db": layers[0].level_db, "repetition": self.plans[0][2], "layers": self.summaries,
            "max_combined_db": max(x["combined_db"][1] for x in self.summaries),
            "occurrences": len(self.placed.spots), "schedule_file": table.name, "review_required": True}

    # outputs ----------------------------------------------------------------

    def voices(self, first, count):
        return [self.placed.block(k+1, first, count) for k in range(len(self.job.layers))]

    def signal(self, name):
        """Blocks of one deliverable, composed from committed work."""
        if name in ("Master", "speech") or name.startswith("voice "):
            for first, count in self.blocks():
                if name == "Master":
                    block = self.bed.read(first, count)
                    if self.placed:
                        block = block+sum(self.voices(first, count))
                    yield block
                elif name == "speech":
                    yield sum(self.voices(first, count))
                else:
                    yield self.placed.block(int(name.split()[1]), first, count)
        else:
            for k in range(self.segments):
                for _, layers in self.bed_blocks(k, self.hall_at(k)):
                    yield layers[name]

    def measure(self):
        self.phase("Measuring loudness and peak", self.cost["measure"])
        if "levels" not in self.state:
            with self.media.feed("-af", loudness_filter(), "-f", "null", "-", log="info") as sink:
                for i, block in enumerate(self.signal("Master")):
                    sink.write(block)
                    self.tick(i*BLOCK/self.frames)
            self.state["levels"] = loudness(sink.log)
            self.save()
        levels = self.state["levels"]
        gain_db = min(-24-levels["lufs_i"], -3.2-levels["dbtp"])
        self.gain_db = self.cfg.get("master_gain_db", gain_db)

    def names(self):
        """Deliverables in the order they are written."""
        extension = "."+self.cfg["format"]
        result = [("Master", "Master"+extension)]
        if not self.cfg["stems"]:
            return result
        buses = [name for name, key in (("music", "scores"), ("nature", "nature"),
                                        ("frequency", "frequencies")) if self.cfg[key]]
        if self.job.layers:
            if len(self.job.layers) > 1:
                buses += [f"voice {k+1}" for k in range(len(self.job.layers))]
            buses.append("speech")
        return result+[(name, name.title()+extension) for name in buses]

    def export(self):
        out = self.work/"out"
        out.mkdir(exist_ok=True)
        media = Media(out, self.needs_flite, self.media.timeout)
        gain = amplitude(self.gain_db)
        names = self.names()
        self.phase("Exporting", self.cost["export"])
        for index, (name, filename) in enumerate(names):
            path = out/filename
            record = self.state["deliverables"].get(filename)
            if record and verified(path, record["sha256"]):
                continue
            path.unlink(missing_ok=True)
            self.room_left()
            stage = "Encoding "+path.stem
            if path.suffix == ".flac":
                codec = ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]
            else:
                codec = ["-c:a", "pcm_s24le", "-rf64", "auto"]
            with media.feed("-af", f"volume={gain:.14f}:precision=double", *codec, filename) as sink:
                for i, block in enumerate(self.signal(name)):
                    sink.write(block)
                    report(stage, index*2*self.frames+i*BLOCK, 2*len(names)*self.frames)
            record = {"report": self.check(media, path, name, gain, index, len(names))}
            record["sha256"] = file_hash(path)
            self.state["deliverables"][filename] = record
            self.save()

    def check(self, media, path, name, gain, index, count):
        """Decode the finished file and compare every frame with what it should hold."""
        info = json.loads(media.ffprobe(path.name))["streams"][0]
        bits = int(info.get("bits_per_raw_sample", 0) or info.get("bits_per_sample", 0))
        if (bits != 24 or int(info["sample_rate"]) != RATE or info["channels"] != 2
                or info["codec_name"] != ("flac" if path.suffix == ".flac" else "pcm_s24le")):
            raise ValueError("Wrong export format")
        seen = Inspector()
        continuity = Continuity(self.duration) if name == "Master" else None
        stage = "Checking "+path.stem
        source = self.signal(name)
        for data, expected in zip(media.drain(path.name, BLOCK), source, strict=True):
            seen.add(data, expected.astype(float)*gain)
            if continuity:
                continuity.add(data)
            report(stage, index*2*self.frames+self.frames+seen.frames, 2*count*self.frames)
        result = seen.report(path.name, name == "Master", self.frames, bits)
        if name == "Master":
            measured = media.ff("-protocol_whitelist", "file", "-i", path.name, "-af", loudness_filter(),
                                "-f", "null", "-", log="info")
            result.update(loudness(measured.stderr))
            check_levels(result)
            facts = continuity.report()
            if facts["silent_seconds"] and (self.cfg["scores"] or self.cfg["nature"]):
                raise ValueError("The recording contains unexpected silence")
            save_json(path.parent/"Waveform.json", {path.name: facts.pop("waveform")})
            result["continuity"] = facts
        return result

    def publish(self):
        out = self.work/"out"
        self.phase("Finalizing", 0)
        master = self.state["deliverables"]["Master."+self.cfg["format"]]["report"]
        continuity = master.pop("continuity", None)
        if continuity is None:
            continuity = self.state["continuity"]
        self.state["continuity"] = continuity
        qa = {"listening_review": "pending", "loops": self.state["balance"]["loops"],
              "bus_scales": self.state["balance"]["scales"], "frequencies": self.cfg["frequencies"],
              "pre_master": self.state["levels"], "gain_db": self.gain_db, "master": master,
              "stems": {name: self.state["deliverables"][filename]["report"]
                        for name, filename in self.names()[1:]},
              "continuity": continuity}
        if self.speech_report:
            qa["speech"] = self.speech_report
            shutil.copyfile(self.work/"Schedule.jsonl.gz", out/"Schedule.jsonl.gz")
            for reference in self.references:
                shutil.copyfile(reference, out/reference.name)
            write_transcripts(out, self.job, self.summaries)
        self.save()
        qa["elapsed_s"] = round(sum(self.state["seconds"]), 1)
        qa["long_form"] = {"segments": self.segments, "segment_frames": SEGMENT,
                           "sessions": len(self.state["seconds"]),
                           "session_seconds": self.state["seconds"], "workers": self.workers}
        qa["technical_result"] = "pass"
        write_json(out, "Job.json", self.cfg)
        write_json(out, "Verification.json", qa)
        files = [p for p in sorted(out.iterdir()) if p.name != "Provenance.json"]
        write_json(out, "Provenance.json", {
            "engine": "2.0 long-form", "tools": self.media.tools, "use": "internal listening",
            "nature": self.job.assets, "added_speech": bool(self.job.lines),
            "voices": [{"voice": name, "engine": "sherpa-onnx", "license":
                        CATALOG["models"][CATALOG["voices"][name]["model"]]["license"]}
                       for name in sorted({v["voice"] for x in self.job.layers for _, v, _ in x.items
                                           if v["provider"] == "neural"})],
            "source_sha256": {p.name: file_hash(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
            "sha256": {p.name: file_hash(p) for p in files}})
        report("Finalizing")
        os.rename(out, self.job.destination)
        return qa

    def run(self):
        token = observer.set(self.observe)
        try:
            self.open()
            self.takes()
            self.synthesis()
            self.balance()
            self.background()
            self.speech()
            self.measure()
            self.export()
            return self.publish()
        finally:
            if getattr(self, "nature", None):
                self.nature.close()
            observer.reset(token)


class Continuity:
    """Evidence about joins, silence and level over time, gathered while verifying."""

    def __init__(self, duration):
        self.frames = duration*RATE
        self.position = 0
        self.last = None
        self.second = np.zeros((0, 2), "<f4")
        self.silent, self.quietest = [], 0.
        self.minutes, self.energy, self.samples = [], 0., 0
        self.steps = []
        self.peaks = []
        self.column = max(1, self.frames//850)
        self.partial = 0., 0

    def add(self, data):
        start = self.position
        joined = data if self.last is None else np.concatenate((self.last, data))
        offset = start-(0 if self.last is None else len(self.last))
        # Sample-to-sample jumps at segment joins, against the loudest jump just around them.
        for boundary in range((start//SEGMENT)*SEGMENT, start+len(data), SEGMENT):
            at = boundary-offset
            if boundary and 4800 <= at < len(joined)-4800 and boundary >= start-4800:
                if any(x["frame"] == boundary for x in self.steps):
                    continue
                jumps = np.abs(np.diff(joined[at-4800:at+4800], axis=0)).max(axis=1)
                nearby = np.delete(jumps, 4799)
                self.steps.append({"frame": boundary, "step": float(jumps[4799]),
                                   "local_p999": float(np.percentile(nearby, 99.9))})
        self.last = data[-9600:].copy()
        self.position += len(data)
        buffered = np.concatenate((self.second, data))
        whole = len(buffered)//RATE
        for i in range(whole):
            piece = buffered[i*RATE:(i+1)*RATE]
            index = (self.position-len(buffered))//RATE+i
            # The intentional opening and closing fades are not counted.
            if 4 <= index < self.frames//RATE-6:
                peak = float(np.max(np.abs(piece)))
                if peak < 1e-4:
                    self.silent.append(index)
                level = 10*math.log10(max(float(np.mean(np.square(piece, dtype=float))), 1e-20))
                self.quietest = min(self.quietest, level)
            self.energy += float(np.sum(np.square(piece, dtype=float)))
            self.samples += piece.size
            if self.samples >= 60*RATE*2:
                self.minutes.append(round(10*math.log10(max(self.energy/self.samples, 1e-20)), 2))
                self.energy, self.samples = 0., 0
        self.second = buffered[whole*RATE:]
        flat = np.maximum(np.abs(data[:, 0]), np.abs(data[:, 1]))
        value, count = self.partial
        while len(flat):
            take = min(self.column-count, len(flat))
            value = max(value, float(flat[:take].max()))
            count += take
            flat = flat[take:]
            if count == self.column:
                self.peaks.append(value)
                value, count = 0., 0
        self.partial = value, count

    def report(self):
        worst = max((x["step"]/max(x["local_p999"], 1e-9) for x in self.steps), default=0)
        return {"joins_checked": len(self.steps), "worst_join_step_ratio": round(worst, 3),
                "silent_seconds": self.silent[:20], "quietest_second_dbfs": round(self.quietest, 2),
                "minute_rms_dbfs": self.minutes, "waveform": self.peaks[:850]}


def render(job):
    """Render, or continue the saved render with the same name."""
    destination = job.destination
    if destination.exists():
        raise FileExistsError(destination)
    work = workspace(destination)
    destination.parent.mkdir(exist_ok=True)
    fresh = not (work/STATE).is_file()
    if fresh:
        check_space(destination.parent, job_estimate(job))
    work.mkdir(parents=True, exist_ok=True)
    with Lock(work):
        if destination.exists():
            raise FileExistsError(destination)
        qa = Production(job, work).run()
    shutil.rmtree(work, ignore_errors=True)
    return qa


def saved(renders):
    """Unfinished renders under a renders folder, newest first."""
    result = []
    for path in local_path(renders, ".work").glob("*/"+STATE):
        try:
            local_path(renders, path.relative_to(renders).as_posix())
            state = json.loads(path.read_text(encoding="utf-8"))
            work = path.parent
            if (renders/work.name).exists():
                # Listing never deletes a workspace, even after a publication collision.
                continue
            result.append({"name": work.name, "title": state["title"], "duration_s": state["duration_s"],
                           "progress": state.get("progress", 0), "stage": state.get("stage", ""),
                           "updated": state["updated"], "running": locked(work),
                           "bytes": sum(p.stat().st_size for p in work.rglob("*") if p.is_file())})
        except (OSError, ValueError, KeyError):
            continue
    return sorted(result, key=lambda x: x["updated"], reverse=True)


def saved_work(renders, name):
    if not isinstance(name, str) or Path(name).name != name or name in ("", ".", ".."):
        raise ValueError("Unknown saved render")
    work = workspace(renders/name)
    if not local_path(work, STATE).is_file():
        raise ValueError("Unknown saved render")
    return work


def saved_job(renders, name):
    """Rebuild a saved render's job. Scripts, recordings and assets are validated again."""
    from .scene import load_scene
    state = json.loads((saved_work(renders, name)/STATE).read_text(encoding="utf-8"))
    if state.get("name") != name or state["config"].get("output") != name:
        raise ValueError("Saved destination mismatch")
    return load_scene(state["config"])


def discard(renders, name):
    work = saved_work(renders, name)
    if locked(work):
        raise ValueError("That recording is being rendered now")
    shutil.rmtree(work)
