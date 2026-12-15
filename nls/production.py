"""Schema 2 streaming graph. All temporary PCM is interleaved stereo float32."""

from contextlib import ExitStack
import hashlib
import json
import math
import re
import time
from pathlib import Path

import numpy as np

from .audio import amplitude
from .blocks import BLOCK, FRAME_BYTES, chunks, energy, music_bus, read
from .media import Media, file_hash, raw_input
from .nature import nature_bus
from .pitch import Frequency, RATE, ease
from .render import write_json
from .voices import CATALOG
from .progress import report as checkpoint


def meter(media, path, scale=None):
    graph = "ebur128=peak=true:framelog=verbose"
    if scale is not None:
        graph = f"pan=stereo|c0={scale[0]:.12f}*c0|c1={scale[1]:.12f}*c1," + graph
    result = media.ff(*raw_input(2, path.name), "-af", graph, "-f", "null", "-", log="info")
    summary = result.stderr.decode(errors="replace").split("Summary:")[-1]
    values = re.findall(r"(?:\bI:|Peak:)\s+([+-]?\d+(?:\.\d+)?)", summary)
    if len(values) != 2:
        raise ValueError("Could not measure loudness and peak")
    integrated, peak = map(float, values)
    if integrated <= -69 or not math.isfinite(peak):
        raise ValueError("Unmeasurable signal")
    return {"lufs_i": integrated, "dbtp": peak}


def bus_scales(media, config, buses):
    scales = {}
    for name, (path, balance) in buses.items():
        level = meter(media, path, balance)["lufs_i"]
        relative = config["nature_lu"] if name == "nature" and "music" in buses else 0
        trim = config[name+"_gain_db"]
        scales[name] = balance*amplitude(-24 + relative + trim - level)
    return scales


def background(media, job, qa):
    config = job.config
    duration = config["duration_s"]
    frames = duration*RATE
    buses = {}
    if config["scores"]:
        buses["music"] = music_bus(media.folder, job)
    if config["nature"]:
        buses["nature"], qa["loops"] = nature_bus(media, job)
    checkpoint("Matching layer levels")
    scales = bus_scales(media, config, buses)
    frequencies = [Frequency(spec, duration) for spec in config["frequencies"]]
    qa["bus_scales"] = {k: v.tolist() for k, v in scales.items()}
    qa["frequencies"] = config["frequencies"]
    stems = {}
    bed = media.folder/"background.f32"
    with ExitStack() as stack:
        inputs = {k: stack.enter_context(path.open("rb")) for k, (path, _) in buses.items()}
        output = stack.enter_context(bed.open("xb"))
        if config["stems"]:
            for name in list(buses) + (["frequency"] if frequencies else []):
                file = media.folder/(name+"-stem.f32")
                stems[name] = stack.enter_context(file.open("xb"))
        for start in range(0, frames, BLOCK):
            checkpoint("Mixing the background", start, frames)
            count = min(BLOCK, frames-start)
            t = np.arange(start, start+count)/RATE
            fade = ease(t/min(3.2, duration/3))*ease((duration-t)/min(5.1, duration/3))
            layers = {}
            for name, stream in inputs.items():
                layers[name] = read(stream, count)*scales[name]
            if frequencies:
                layers["frequency"] = sum(f.samples(t) for f in frequencies)*amplitude(-24)
            total = np.zeros((count, 2), "f")
            for name, layer in layers.items():
                samples = (layer*fade[:, None]).astype("<f4")
                if name in stems:
                    samples.tofile(stems[name])
                total += samples
            if not np.isfinite(total).all():
                raise ValueError("Invalid background samples")
            total.tofile(output)
    for path, _ in buses.values():
        path.unlink()
    return bed, {name: media.folder/(name+"-stem.f32") for name in stems}


def encode(media, path, output, gain, frames):
    checkpoint("Encoding " + output.stem)
    if output.suffix == ".flac":
        codec = ["-c:a", "flac", "-sample_fmt", "s32", "-bits_per_raw_sample", "24"]
    else:
        codec = ["-c:a", "pcm_s24le", "-rf64", "auto"]
    media.ff(*raw_input(2, path.name), "-af", f"volume={gain:.14f}:precision=double",
             *codec, output.name)
    checkpoint("Checking " + output.stem)
    media.ff("-protocol_whitelist", "file", "-i", output.name,
             "-f", "f32le", "decoded.f32")
    decoded = media.folder/"decoded.f32"
    if decoded.stat().st_size != frames*FRAME_BYTES:
        raise ValueError(f"Wrong number of frames in {output.name}")
    info = json.loads(media.ffprobe(output.name))["streams"][0]
    bits = int(info.get("bits_per_raw_sample", 0) or info.get("bits_per_sample", 0))
    if (bits != 24 or int(info["sample_rate"]) != RATE or info["channels"] != 2
            or info["codec_name"] != ("flac" if output.suffix == ".flac" else "pcm_s24le")):
        raise ValueError("Wrong export format")
    powers = np.zeros(2)
    cross = 0.
    peak = error = 0.
    pcm = hashlib.sha256()
    for data, source in zip(chunks(decoded), chunks(path), strict=True):
        if not np.isfinite(data).all():
            raise ValueError("Non-finite samples")
        peak = max(peak, float(np.max(np.abs(data))))
        error = max(error, float(np.max(np.abs(data-source.astype(float)*gain))))
        powers += energy(data)
        cross += np.sum(data[:, 0]*data[:, 1], dtype=float)
        packed = (data*2**23).astype("<i4").view("u1").reshape(-1, 4)
        pcm.update(packed[:, :3].tobytes())
    # A hard-panned isolated stem can legitimately contain an empty channel.
    silent = max(powers) <= 0 or (output.stem == "Master" and min(powers) <= 0)
    if peak >= 1-2**-23 or error > 2**-22 or silent:
        raise ValueError(f"Clipping, silence or PCM mismatch in {output.name}: {peak}, {error}")
    mono = (powers.sum()+2*cross)/(2*powers.sum())
    report = {"frames": frames, "channels": 2, "rate": RATE, "bits": bits,
              "pcm_sha256": pcm.hexdigest(), "peak_dbfs": 20*math.log10(peak),
              "max_decode_error": error, "full_scale_samples": 0,
              "lr_correlation": cross/math.sqrt(powers.prod()) if min(powers) > 0 else None,
              "mono_loss_db": 10*math.log10(max(1e-15, mono))}
    if output.stem == "Master":
        report.update(meter(media, decoded))
    decoded.unlink()
    return report


def produce_scene(job, stage):
    started = time.monotonic()
    config = job.config
    needs_flite = any(voice["provider"] == "flite" for layer in job.layers for _, voice, _ in layer.items)
    media = Media(stage, needs_flite, max(90, config["duration_s"]//5))
    qa = {"listening_review": "pending"}
    frames = config["duration_s"]*RATE
    bed, stems = background(media, job, qa)
    checkpoint("Measuring loudness and peak")
    reference = meter(media, bed)
    mix = bed
    if job.lines:
        checkpoint("Calibrating speech")
        from .speech import place_speech
        mix, speech, voices = place_speech(media, job, bed, qa)
        stems.update(voices, speech=speech)
    levels = meter(media, mix) if mix != bed else reference
    qa["pre_master"] = levels
    gain_db = min(-24-levels["lufs_i"], -3.2-levels["dbtp"])
    # A matched audition can request the same master gain as the control.
    if "master_gain_db" in config:
        gain_db = config["master_gain_db"]
    gain = amplitude(gain_db)
    qa["gain_db"] = gain_db
    if job.lines and qa["speech"]["residual"]*gain > 1e-6:
        raise ValueError("Speech residual exceeds tolerance")
    master = stage/("Master."+config["format"])
    qa["master"] = encode(media, mix, master, gain, frames)
    measured = qa["master"]
    if measured["dbtp"] > -3 or measured["mono_loss_db"] < -9:
        raise ValueError("Master exceeds peak or mono loss limits")
    if abs(measured["lufs_i"]+24) > .5 and measured["dbtp"] < -3.5:
        raise ValueError("Unexpected mastering level")
    qa["stems"] = {}
    for name, path in stems.items():
        qa["stems"][name] = encode(media, path, stage/(name.title()+".wav"), gain, frames)
    for path in stage.glob("*.f32"):
        path.unlink()
    qa["elapsed_s"] = round(time.monotonic()-started, 3)
    qa["technical_result"] = "pass"
    write_json(stage, "Job.json", config)
    write_json(stage, "Verification.json", qa)
    write_json(stage, "Provenance.json", {
        "engine": "2.0", "tools": media.tools, "use": "internal listening",
        "nature": job.assets, "added_speech": bool(job.lines),
        "voices": [{"voice": name, "engine": "sherpa-onnx", "license":
                    CATALOG["models"][CATALOG["voices"][name]["model"]]["license"]}
                   for name in sorted({v["voice"] for x in job.layers for _, v, _ in x.items
                                       if v["provider"] == "neural"})],
        "source_sha256": {p.name: file_hash(p) for p in sorted(Path(__file__).parent.glob("*.py"))},
        "sha256": {p.name: file_hash(p) for p in sorted(stage.iterdir())},
    })
    return qa
