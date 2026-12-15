"""Translate constrained studio controls to the engine's schema 2 contract."""
from functools import lru_cache
import io
import json
import os
import re
import secrets
import shutil
import tempfile
import wave
from pathlib import Path

import numpy as np

from nls import longform, voices
from nls.audio import active_samples, rms
from nls.job import ROOT, digest, local_path, read_file, read_json, read_voice
from nls.media import Media
from nls.pitch import CHAKRAS, SOLFEGGIO, hz, number
from nls.present import MODES, whisperize
from nls.scene import load_layer, load_scene
from nls.speech import check_timing, layer_seed, plan_speech, prepare

FACTORY = ("root", "sacral", "solar-plexus", "heart", "throat", "third-eye", "crown",
           "hybrid", "hybrid-pair")
BUSES = ("resonance", "instrument", "nature", "frequency", "speech", "noise")
SOURCES = ("snow", "stream", "wind", "droplets")
REPEAT = dict(loop=True, lineGap=.5, passGap=2, order="sequential")
LAYER = ("script", "more", "voice", "mode", "gain", "pan", "loop", "lineGap", "passGap",
         "order", "start", "mute", "solo")
AUDITION = "This is a short preview of the selected voice."
# Takes beyond this many are built by the first preview or render, not to fill a readout.
AUTO_SYNTHESIS = 40


def speech_defaults(voice):
    return dict(voice=voice, speechMode="masked", pan=0, more=[], layers=[], voiceMute=False, voiceSolo=False)


def upgrade(s):
    """Bring older saved settings forward without changing how they sound.

    Speech saved before repetition controls stays a single pass, and speech saved
    before voice selection stays with Flite or its own approved recordings.
    """
    if not isinstance(s, dict):
        return s
    if "evolve" not in s:
        s = s | {"evolve": True}
    if not REPEAT.keys() & s.keys():
        s = s | REPEAT | {"loop": not s.get("script")}
    if "voice" not in s and "speechMode" not in s:
        voice = voices.default_voice()
        if s.get("script"):
            try:
                recorded = approved_script(s["script"])[2]["provider"] == "recording"
            except (OSError, ValueError, KeyError):
                recorded = False
            voice = "recording" if recorded else "flite"
        s = s | speech_defaults(voice)
    return s


def folder(section, key=None):
    path = local_path(ROOT, "private/studio/" + section)
    if key is not None:
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{24}", key):
            raise ValueError("Unknown identifier")
        path = local_path(path, key)
    return path


def store(path, obj):
    with path.open("x", encoding="utf8") as handle:
        json.dump(obj, handle, ensure_ascii=False, allow_nan=False, indent=2)


def factory(key):
    if key not in FACTORY:
        raise ValueError("Unknown factory preset")
    return read_json(local_path(ROOT, f"presets/{key}.json"))


def defaults(key):
    cfg = factory(key)
    score = cfg["scores"][0]
    pair = key == "hybrid-pair"
    assets = {row["asset"] for row in cfg["nature"]}
    return dict(base=key, title="Returning" if key.startswith("hybrid") else cfg["name"].split(" - ")[-1], duration=60, format="wav",
                seed=cfg["seed"], stems=True, evolve=True, a4=432, octave=score["octave"], temperament="equal",
                exact=None, pad="original", strike="original", warmth=1, wet=cfg["room"]["wet"],
                nature=[x for x in SOURCES if x in assets], levels=dict.fromkeys(SOURCES, 0),
                mode="binaural" if pair else "off", carrier=171.43931361256554 if pair else 180,
                beat=6, sweep=pair, endBeat=4, endCarrier=171.43931361256554 if pair else 180,
                start=8 if pair else 0, hold=9 if pair else 0, ramp=22 if pair else 10,
                stop=52 if pair else None, noise="off", script=None, speechStart=5, **REPEAT,
                **speech_defaults(voices.default_voice()),
                gain=dict(zip(BUSES, (0, 0, 0, -24 if pair else -30, 0, -24))),
                mute=[], solo=[])


def catalog():
    return {"factory": {key: defaults(key) for key in FACTORY}, "notes": CHAKRAS,
            "solfeggio": SOLFEGGIO, "saved": saved(), "voices": voices.listing(),
            "collections": collections()}


def resolve(state):
    key = state["base"]
    score = factory(key)["scores"][0]
    tuning = {"a4_hz": number(state["a4"], 300, 600, "A4 tuning"),
              "temperament": state["temperament"]}
    octave = state["octave"]
    if type(octave) is not int or not 0 <= octave <= 8:
        raise ValueError("Invalid octave")
    chakra = score["chakra"]
    if state["exact"] is not None:
        fixed = number(state["exact"], 30, 8000, "Tonic") * 2**(4-octave)
        tuning["root_hz"] = {chakra: fixed}
    return tuning, hz(chakra, octave, 0, tuning)


def choose(value, options):
    if value not in options:
        raise ValueError("Unsupported selection")
    return value


def title(text):
    if not isinstance(text, str) or not text.strip() or not text.isprintable() or len(text) > 80:
        raise ValueError("Enter a name of 1 to 80 characters")
    return text.strip()


def frequency(s, duration, full):
    mode = choose(s["mode"], ("sine", "solfeggio", "binaural", "monaural", "isochronic"))
    start = number(s["start"], 0, full-.1, "Frequency start")
    stop = full if s["stop"] is None else number(s["stop"], start+.1, full, "Frequency end")
    length = min(stop, duration)-start
    if length < .1:
        return []
    def curve(initial, final):
        if not s["sweep"]:
            return initial
        hold = number(s["hold"], 0, stop-start, "Hold")
        ramp = number(s["ramp"], .01, stop-start-hold, "Ramp")
        points = [[0, initial]]
        if length > hold:
            if hold:
                points.append([hold, initial])
            elapsed = min(ramp, length-hold)
            points.append([min(length, hold+ramp), initial+(final-initial)*elapsed/ramp])
        return points
    layer = {"type": "sine" if mode == "solfeggio" else mode, "start_s": start,
             "end_s": min(stop, duration), "gain_db": s["gain"]["frequency"],
             "fade_s": min(duration, 9 if s["base"] == "hybrid-pair" else 4)}
    if mode == "solfeggio":
        layer["solfeggio_hz"] = s["carrier"]
    else:
        layer["carrier_hz"] = curve(s["carrier"], s["endCarrier"])
    if layer["type"] != "sine":
        layer["difference_hz"] = curve(s["beat"], s["endBeat"])
    return [layer]


def primary(s):
    """The main voice in the same shape as an additional one."""
    return dict(script=s["script"], more=s["more"], voice=s["voice"], mode=s["speechMode"],
                gain=s["gain"]["speech"], pan=s["pan"], loop=s["loop"], lineGap=s["lineGap"],
                passGap=s["passGap"], order=s["order"], start=s["speechStart"],
                mute=s["voiceMute"], solo=s["voiceSolo"])


def speaking(s):
    """Voices that will be heard, after per-voice mute and solo, each with its own position."""
    if s["speechMode"] not in (*MODES, "background"):
        raise ValueError("Unknown speech mode")
    if not isinstance(s["layers"], list) or len(s["layers"]) > 3:
        raise ValueError("Use up to four voices")
    if s["speechMode"] == "background":
        return []
    rows = [primary(s) | {"slot": 0}] if s["script"] else []
    for slot, extra in enumerate(s["layers"], 1):
        if not isinstance(extra, dict) or set(extra) != set(LAYER):
            raise ValueError("Incomplete voice settings")
        if extra["mode"] not in MODES:
            raise ValueError("Unknown speech mode")
        if not extra["script"]:
            raise ValueError("Choose an approved script for each additional voice")
        rows.append(extra | {"slot": slot})
    if any(row["solo"] for row in rows):
        rows = [row for row in rows if row["solo"]]
    return [row for row in rows if not row["mute"]]


def contents(s):
    """Engine content for each audible voice. A slot is recorded only when it has moved."""
    result = []
    for index, row in enumerate(speaking(s)):
        item = content(row)
        if row["slot"] != index:
            item["slot"] = row["slot"]
        result.append(item)
    return result


def approved_source(key):
    """The scene loader checks these bytes against the recorded approval."""
    path = folder("scripts", key)
    approval = read_json(local_path(path, "approved.json"))
    return dict(folder=path.relative_to(ROOT).as_posix(), transcript="script.txt",
                approved_sha256=approval["hash"]), approval["voice"]


def content(row):
    """Translate one studio voice into the engine's content contract."""
    if not isinstance(row["more"], list) or len(row["more"]) != len(set(row["more"])):
        raise ValueError("Choose each combined collection once")
    source, approval = approved_source(row["script"])
    recorded = row["voice"] == "recording"

    def recording(stored):
        if stored["provider"] != "recording":
            raise ValueError("Recorded speech needs a script approved with recordings")
        return stored

    if recorded:
        voice = recording(approval)
    elif row["voice"] == "flite":
        voice = voices.FLITE
    else:
        voices.require(row["voice"])
        voice = {"provider": "neural", "voice": row["voice"]}
    result = dict(source, voice=voice, mode=row["mode"], pan=number(row["pan"], -1, 1, "Stereo position"),
                  trim_db=number(row["gain"], -24, 12, "Speech level"), start_s=row["start"],
                  line_gap_s=row["lineGap"], loop=row["loop"], pass_gap_s=row["passGap"],
                  order=row["order"])
    more = []
    for key in row["more"]:
        extra, stored = approved_source(key)
        more.append(dict(extra, voice=recording(stored)) if recorded else extra)
    if more:
        result["more"] = more
    return result


def compile_job(s, output, preview=None):
    s = upgrade(s)
    cfg = factory(s["base"])
    if set(s) != set(defaults(s["base"])):
        raise ValueError("Incomplete studio settings")
    for field, allowed in (("mute", BUSES), ("solo", BUSES), ("nature", SOURCES)):
        values = s[field]
        if not isinstance(values, list) or len(values) != len(set(values)) or set(values)-set(allowed):
            raise ValueError("Unknown audio layer")
    if type(s["evolve"]) is not bool:
        raise ValueError("Field recording variation is on or off")
    if type(s["voiceMute"]) is not bool or type(s["voiceSolo"]) is not bool:
        raise ValueError("Voice mute and solo are on or off")
    if type(s["duration"]) is not int or type(s["sweep"]) is not bool:
        raise ValueError("Use whole seconds and a valid transition setting")
    full = number(s["duration"], 2, longform.MAXIMUM_SECONDS, "Duration in seconds")
    duration = min(full, choose(preview, (10, 15, 30, 60))) if preview is not None else full
    cfg.update(name=title(s["title"]), output=output, duration_s=duration, seed=s["seed"],
               stems=True if preview else s["stems"], format="wav" if preview else s["format"])
    # Only long recordings vary their looped recordings; shorter renders sound as before.
    if s["evolve"] and full >= longform.LONG_SECONDS:
        cfg["nature_evolve"] = True
    cfg["tuning"], _ = resolve(s)
    cfg["room"]["wet"] = s["wet"]
    gains = s["gain"]
    for bus in BUSES:
        low, high = {"frequency": (-60, -12), "speech": (-24, 12)}.get(bus, (-48, 12))
        number(gains[bus], low, high, bus)
    def active(bus):
        return bus not in s["mute"] and (not s["solo"] or bus in s["solo"])
    score = cfg["scores"][0]
    score["octave"] = s["octave"]
    music = []
    for bus, rows, selected, options in (
            ("resonance", "pads", s["pad"], ("original", "pad", "drone", "sine")),
            ("instrument", "strikes", s["strike"], ("original", "bronze", "felt", "glass", "chime", "bell"))):
        choose(selected, options)
        if not active(bus):
            score[rows] = []
            continue
        music.append(gains[bus])
        for row in score[rows]:
            if selected != "original":
                row[0] = selected
            if rows == "pads":
                row[6] = min(2, row[6]*number(s["warmth"], 0, 2, "Harmonics"))
    if music:
        cfg["music_gain_db"] = max(music)
        for bus, rows in (("resonance", "pads"), ("instrument", "strikes")):
            for row in score[rows]:
                score.setdefault("instruments", {})[row[0]] = {"gain_db": gains[bus]-max(music)}
    else:
        cfg["scores"] = []
    field = active("nature") and bool(s["nature"])
    noise = active("noise") and s["noise"] != "off"
    original = cfg["nature"]
    layers = []
    if field:
        layers = [item for item in original if item["asset"] in s["nature"]]
        for name in s["nature"]:
            if not any(item["asset"] == name for item in layers):
                layers.append({"asset": name, "gain_db": -30 if name == "droplets" else -6})
        for item in layers:
            trim = number(s["levels"][item["asset"]], -36, 6, "Source level")
            item["gain_db"] = item.get("gain_db", 0) + trim
    if field or noise:
        ref = max(gains[k] for k, enabled in (("nature", field), ("noise", noise)) if enabled)
        cfg["nature_gain_db"] = ref
        for item in layers:
            item["gain_db"] += gains["nature"]-ref
        if noise:
            layers.append({"asset": choose(s["noise"], ("white", "pink", "brown")),
                           "gain_db": gains["noise"]-ref})
    cfg["nature"] = layers
    cfg["frequencies"] = (frequency(s, duration, full)
                          if active("frequency") and s["mode"] != "off" else [])
    if active("speech"):
        layers = contents(s)
        if layers:
            cfg["content"] = layers[0]
        if layers[1:]:
            cfg["layers"] = layers[1:]
    if not (cfg["nature"] or cfg["scores"] or cfg["frequencies"]):
        raise ValueError("Enable a background layer. Use Dry speech after rendering for speech alone.")
    return load_scene(cfg)


def approve(text, takes=None, whispered=False):
    """Bind the exact text. Synthetic voices are chosen later without changing it."""
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > 64000:
        raise ValueError("Supply a nonempty UTF-8 script up to 64,000 bytes")
    if type(whispered) is not bool or (whispered and not takes):
        raise ValueError("Only recordings can be declared as whispered")
    lines = [line.strip() for line in text.removeprefix("\ufeff").splitlines() if line.strip()]
    if not 0 < len(lines) <= 2000:
        raise ValueError("Expected 1 to 2000 nonblank phrases")
    key = secrets.token_hex(12)
    path = folder("scripts", key)
    path.mkdir(parents=True)
    try:
        data = text.encode()
        (path/"script.txt").write_bytes(data)
        voice = voices.FLITE
        if takes:
            if len(takes) != len(lines):
                raise ValueError("Choose one PCM WAV per nonblank line in script order")
            voice = {"provider": "recording", "takes": []}
            if whispered:
                voice["whispered"] = True
            rights = {}
            for i, (line, item) in enumerate(zip(lines, takes), 1):
                name = f"take-{i:03}.wav"
                if item[:4] != b"RIFF" or item[8:12] != b"WAVE":
                    raise ValueError(f"Invalid WAV for line {i}")
                (path/name).write_bytes(item)
                voice["takes"].append(dict(line_id=i, file=name, rights_id=str(i)))
                rights[str(i)] = dict(internal_use=True, sha256=digest(item), line_sha256=digest(line.encode()))
            store(path/"rights.json", rights)
            read_voice({"voice": voice, "transcript": "script.txt"}, path, 2000)
        else:
            voices.check_text(lines, "script")
        store(path/"approved.json", {"hash": digest(data), "voice": voice})
    except BaseException:
        shutil.rmtree(path)
        raise
    return {"id": key, "hash": digest(data)}


def collection_entries():
    path = folder("collections")
    if not path.exists():
        return []
    rows = []
    for entry in sorted(path.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            folder("collections", entry.stem)
            item = read_json(local_path(path, entry.name))
            rows.append((entry.stem, item["name"], item))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return rows


def collections():
    """Named scripts. An approved one points at an immutable approved revision."""
    rows = []
    for key, name, item in collection_entries():
        try:
            if item["script"]:
                _, data, voice = approved_script(item["script"])
                text = data.decode("utf-8-sig")
            else:
                text, voice = item["text"], voices.FLITE
        except (OSError, ValueError, KeyError):
            continue
        rows.append({"id": key, "name": name, "script": item["script"],
                     "lines": sum(bool(x.strip()) for x in text.splitlines()),
                     "recording": voice["provider"] == "recording"})
    return rows


def save_collection(name, script=None, text=None):
    name = title(name)
    if script:
        approved_script(script)
        item = {"name": name, "script": script}
    else:
        if not isinstance(text, str) or not text.strip() or len(text.encode()) > 64000:
            raise ValueError("Write or import a script before saving it")
        item = {"name": name, "script": None, "text": text}
    key = next((k for k, existing, _ in collection_entries() if existing == name), secrets.token_hex(12))
    path = folder("collections")
    path.mkdir(parents=True, exist_ok=True)
    partial = path/(key+".partial")
    partial.unlink(missing_ok=True)
    store(partial, item)
    os.replace(partial, path/(key+".json"))
    return {"id": key, "collections": collections()}


def load_collection(key):
    entry = folder("collections", key)
    item = read_json(local_path(entry.parent, entry.name+".json"))
    if item["script"]:
        _, data, voice = approved_script(item["script"])
        return {"name": item["name"], "script": item["script"], "text": data.decode(),
                "recording": voice["provider"] == "recording"}
    return {"name": item["name"], "script": None, "text": item["text"], "recording": False}


def saved():
    path = folder("recipes")
    if not path.exists():
        return []
    rows = []
    for entry in sorted(path.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            item = load_saved(entry.stem)
            rows.append({"id": entry.stem, "title": item["title"], "base": item["base"]})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return rows


def load_saved(key):
    entry = folder("recipes", key)
    return upgrade(read_json(local_path(entry.parent, entry.name + ".json"))["settings"])


def save(settings):
    settings = upgrade(settings)
    key = secrets.token_hex(12)
    job = compile_job(settings, "Studio-" + key)
    directory = folder("recipes")
    directory.mkdir(parents=True, exist_ok=True)
    store(directory/(key+".json"), dict(settings=settings, job=job.config))
    return {"id": key, "saved": saved()}


def approved_script(key):
    path = folder("scripts", key)
    approval = read_json(local_path(path, "approved.json"))
    data = read_file(local_path(path, "script.txt"), 64000)
    if digest(data) != approval["hash"]:
        raise ValueError("Script no longer matches approval")
    return path, data, approval["voice"]


def scratch_folder():
    return tempfile.TemporaryDirectory(prefix=".measure-", dir=ROOT/"private")


@lru_cache(maxsize=8)
def measured(sources, duration):
    """Take lengths for approved voices, generated exactly as a render would.

    Keyed on what is spoken and by whom, so timing changes reuse the measurement.
    """
    layers = [load_layer(spec, duration) for spec in json.loads(sources)]
    needs_flite = any(v["provider"] == "flite" for x in layers for _, v, _ in x.items)
    with scratch_folder() as scratch:
        media = Media(Path(scratch), needs_flite)
        return tuple(tuple(length for _, _, length in rows) for rows in prepare(media, layers))


def outlook(s):
    """The schedule that a full render of these settings would use."""
    s = upgrade(s)
    duration = number(s["duration"], 2, longform.MAXIMUM_SECONDS, "Duration in seconds")
    if not speaking(s):
        check_timing(dict(start_s=s["speechStart"], line_gap_s=s["lineGap"], loop=s["loop"],
                          pass_gap_s=s["passGap"], order=s["order"]), duration)
        raise ValueError("No voice is set to speak" if s["script"] or s["layers"]
                         else "Approve the script to calculate the schedule")
    specs = contents(s)
    layers = [load_layer(spec, duration) for spec in specs]
    wanted = {(v["voice"], line) for x in layers for line, v, _ in x.items if v["provider"] == "neural"}
    waiting = sum(voices.cached(*item) is None for item in wanted)
    if waiting > AUTO_SYNTHESIS:
        return {"pending": waiting, "lines": len(layers[0].items)}
    spoken = [{k: spec[k] for k in ("folder", "transcript", "approved_sha256", "voice", "mode", "more")
               if k in spec} for spec in specs]
    lengths = measured(json.dumps(spoken, sort_keys=True), duration)
    plans = [plan_speech(list(x), duration, spec, layer_seed(s["seed"], spec, k))
             for k, (x, spec) in enumerate(zip(lengths, specs))]
    spots = [spot for found, _ in plans for spot in found]
    return dict(plans[0][1], lines=len(layers[0].items), voices=len(plans),
                occurrences=len(spots), first_s=min(x["start"] for x in spots)/48000,
                last_s=max(x["end_exclusive"] for x in spots)/48000)


def storage(s):
    """Expected size of a render and the space it needs, from the controls alone."""
    s = upgrade(s)
    duration = number(s["duration"], 2, longform.MAXIMUM_SECONDS, "Duration in seconds")
    if s["format"] not in ("wav", "flac") or type(s["stems"]) is not bool:
        raise ValueError("Choose a format and whether to include stems")

    def active(bus):
        return bus not in s["mute"] and (not s["solo"] or bus in s["solo"])
    speaking_voices = len(speaking(s)) if active("speech") else 0
    size = longform.estimate(
        duration, s["format"], s["stems"], active("resonance") or active("instrument"),
        (active("nature") and s["nature"]) or (active("noise") and s["noise"] != "off"),
        active("frequency") and s["mode"] != "off", speaking_voices)
    long = duration >= longform.LONG_SECONDS
    if long:
        # Include the specific decoded field windows and imported takes in the
        # estimate, using the same validator and free-space budget as rendering.
        job = compile_job(s, "Estimate-" + secrets.token_hex(8))
        size = longform.job_estimate(job)
    free = shutil.disk_usage(ROOT).free
    return {"output": size["output"], "required": size["required"] if long else size["output"],
            "free": free, "long": long,
            "rf64": s["format"] == "wav" and duration*288000 > 4_000_000_000}


def audition(voice, mode="masked", script=None):
    """A short, comfortably levelled sample of one voice, as WAV bytes."""
    with scratch_folder() as scratch:
        media = Media(Path(scratch), voice == "flite")
        data = None
        if voice == "recording":
            path, _, stored = approved_script(script)
            if stored["provider"] != "recording":
                raise ValueError("This script has no recordings")
            data = read_file(local_path(path, stored["takes"][0]["file"]), 64_000_000)
        elif voice != "flite":
            voices.require(voice)
            data = voices.synthesize([(voice, AUDITION)])[voice, AUDITION]
        _, samples = media.phrase(1, AUDITION, data)
    if mode == "whisper-style":
        samples = whisperize(samples, 1)
    active = active_samples(samples)
    samples = samples*min(.1/rms(samples[active]), .9/float(np.abs(samples).max()))
    output = io.BytesIO()
    with wave.open(output, "wb") as handle:
        handle.setparams((1, 2, 48000, 0, "NONE", ""))
        handle.writeframes((samples*32767).astype("<i2").tobytes())
    return output.getvalue()
