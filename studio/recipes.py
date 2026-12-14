"""Translate constrained studio controls to the engine's schema 2 contract."""
from functools import lru_cache
import json
import re
import secrets
import shutil
import tempfile
from pathlib import Path

from nls.job import ROOT, digest, local_path, read_file, read_json, read_voice
from nls.media import Media
from nls.pitch import CHAKRAS, SOLFEGGIO, hz, number
from nls.scene import load_scene
from nls.speech import check_timing, plan_speech, takes

FACTORY = ("root", "sacral", "solar-plexus", "heart", "throat", "third-eye", "crown",
           "hybrid", "hybrid-pair")
BUSES = ("resonance", "instrument", "nature", "frequency", "speech", "noise")
SOURCES = ("snow", "stream", "wind", "droplets")
FLITE = {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"}
REPEAT = dict(loop=True, lineGap=.5, passGap=2, order="sequential")


def upgrade(s):
    """Settings saved before repetition controls keep a single pass if they include speech."""
    if isinstance(s, dict) and not REPEAT.keys() & s.keys():
        return s | REPEAT | {"loop": not s.get("script")}
    return s


def timing(s):
    return dict(start_s=s["speechStart"], line_gap_s=s["lineGap"], loop=s["loop"],
                pass_gap_s=s["passGap"], order=s["order"])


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
                seed=cfg["seed"], stems=True, a4=432, octave=score["octave"], temperament="equal",
                exact=None, pad="original", strike="original", warmth=1, wet=cfg["room"]["wet"],
                nature=[x for x in SOURCES if x in assets], levels=dict.fromkeys(SOURCES, 0),
                mode="binaural" if pair else "off", carrier=171.43931361256554 if pair else 180,
                beat=6, sweep=pair, endBeat=4, endCarrier=171.43931361256554 if pair else 180,
                start=8 if pair else 0, hold=9 if pair else 0, ramp=22 if pair else 10,
                stop=52 if pair else None, noise="off", script=None, speechStart=5, **REPEAT,
                gain=dict(zip(BUSES, (0, 0, 0, -24 if pair else -30, 0, -24))),
                mute=[], solo=[])


def catalog():
    return {"factory": {key: defaults(key) for key in FACTORY}, "notes": CHAKRAS,
            "solfeggio": SOLFEGGIO, "saved": saved()}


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


def compile_job(s, output, preview=None):
    s = upgrade(s)
    cfg = factory(s["base"])
    if set(s) != set(defaults(s["base"])):
        raise ValueError("Incomplete studio settings")
    for field, allowed in (("mute", BUSES), ("solo", BUSES), ("nature", SOURCES)):
        values = s[field]
        if not isinstance(values, list) or len(values) != len(set(values)) or set(values)-set(allowed):
            raise ValueError("Unknown audio layer")
    if type(s["duration"]) is not int or type(s["sweep"]) is not bool:
        raise ValueError("Use whole seconds and a valid transition setting")
    full = number(s["duration"], 2, 1800, "Duration in seconds")
    duration = min(full, choose(preview, (10, 15, 30, 60))) if preview is not None else full
    cfg.update(name=title(s["title"]), output=output, duration_s=duration, seed=s["seed"],
               stems=True if preview else s["stems"], format="wav" if preview else s["format"])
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
    if s["script"] and active("speech"):
        asset = folder("scripts", s["script"])
        approval = read_json(local_path(asset, "approved.json"))
        cfg["content"] = dict(folder=asset.relative_to(ROOT).as_posix(), transcript="script.txt",
                              approved_sha256=approval["hash"], voice=approval["voice"],
                              trim_db=gains["speech"], **timing(s))
    if not (cfg["nature"] or cfg["scores"] or cfg["frequencies"]):
        raise ValueError("Enable a background layer. Use Dry speech after rendering for speech alone.")
    return load_scene(cfg)


def approve(text, takes=None):
    if not isinstance(text, str) or not text.strip() or len(text.encode()) > 64000:
        raise ValueError("Supply a nonempty UTF-8 script up to 64,000 bytes")
    key = secrets.token_hex(12)
    path = folder("scripts", key)
    path.mkdir(parents=True)
    try:
        data = text.encode()
        (path/"script.txt").write_bytes(data)
        voice = FLITE
        if takes:
            lines = [line.strip() for line in text.removeprefix("\ufeff").splitlines() if line.strip()]
            if len(takes) != len(lines):
                raise ValueError("Choose one PCM WAV per nonblank line in script order")
            voice = {"provider": "recording", "takes": []}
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
        store(path/"approved.json", {"hash": digest(data), "voice": voice})
    except BaseException:
        shutil.rmtree(path)
        raise
    return {"id": key, "hash": digest(data)}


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


@lru_cache(maxsize=8)
def measured(path, approved):
    """Take lengths of one immutable approved script, generated exactly as a render would."""
    _, lines, recordings = read_voice(
        {"voice": json.loads(approved), "transcript": "script.txt"}, Path(path), 2000)
    with tempfile.TemporaryDirectory(prefix=".measure-", dir=ROOT/"private") as scratch:
        media = Media(Path(scratch), not recordings)
        return tuple(length for _, _, length in takes(media, lines, recordings))


def outlook(s):
    """The schedule that a full render of these settings would use."""
    s = upgrade(s)
    duration = number(s["duration"], 2, 1800, "Duration in seconds")
    content = timing(s)
    check_timing(content, duration)
    if not s["script"]:
        raise ValueError("Approve the script to calculate the schedule")
    path, _, voice = approved_script(s["script"])
    lengths = measured(str(path), json.dumps(voice, sort_keys=True))
    rows, summary = plan_speech(lengths, duration, content, s["seed"])
    return dict(summary, lines=len(lengths), first_s=rows[0]["start"]/48000,
                last_s=rows[-1]["end_exclusive"]/48000)
