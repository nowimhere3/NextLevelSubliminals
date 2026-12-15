"""Validation of self-contained background recipes with optional private speech."""

from dataclasses import dataclass, field

from .job import Job, ROOT, PRIVATE, destination_for, read_voice, local_path, digest
from .music import validate_score
from .nature import validate_layers
from .pitch import Frequency, number, keys, validate_tuning
from .present import MODES
from .speech import TIMING, Layer, check_timing

LAYER_FIELDS = "folder transcript approved_sha256 voice more name slot mode pan trim_db " + " ".join(TIMING)
MAX_VOICES, MAX_SCRIPTS, MAX_LINES = 4, 16, 2000


@dataclass(frozen=True)
class Scene(Job):
    assets: dict
    layers: list = field(default_factory=list)


def load_layer(spec, length):
    """Validate one voice and every approved script it reads."""
    keys(spec, LAYER_FIELDS, "folder transcript approved_sha256 voice")
    check_timing(spec, length)
    mode = spec.get("mode", "masked")
    if mode not in MODES:
        raise ValueError("Unknown speech mode")
    if "slot" in spec and spec["slot"] not in range(MAX_VOICES):
        raise ValueError("Unknown voice slot")
    number(spec.get("trim_db", 0), -24, 12, "Speech trim")
    number(spec.get("pan", 0), -1, 1, "Stereo position")
    if "name" in spec and (not isinstance(spec["name"], str) or not spec["name"].isprintable()
                           or not 0 < len(spec["name"]) <= 80):
        raise ValueError("Use a voice name of 1 to 80 characters")
    more = spec.get("more", [])
    if not isinstance(more, list) or len(more) >= MAX_SCRIPTS:
        raise ValueError(f"Combine up to {MAX_SCRIPTS} scripts in one voice")
    for extra in more:
        keys(extra, "folder transcript approved_sha256 voice", "folder transcript approved_sha256")
    items, sources = [], []
    for source in (spec, *more):
        voice = source.get("voice", spec["voice"])
        if not isinstance(voice, dict):
            raise ValueError("Missing voice source")
        if voice.get("provider") == "recording" and "voice" not in source:
            raise ValueError("Each recorded script needs its own takes")
        folder = local_path(ROOT, source["folder"])
        if not folder.is_relative_to(PRIVATE):
            raise ValueError("Speech must reside in private/")
        transcript, lines, recordings = read_voice(
            dict(voice=voice, transcript=source["transcript"]), folder, MAX_LINES)
        if digest(transcript) != source["approved_sha256"]:
            raise ValueError("Approved transcript hash mismatch")
        if mode == "whisper" and (voice.get("provider") != "recording" or voice.get("whispered") is not True):
            raise ValueError("True whisper needs recordings declared as genuinely whispered. "
                             "No installed synthetic voice can whisper.")
        items.extend((line, voice, recordings[i] if recordings else None) for i, line in enumerate(lines))
        sources.append((transcript, len(lines)))
    if len(items) > MAX_LINES:
        raise ValueError(f"One voice reads up to {MAX_LINES} lines")
    return Layer(spec, items, sources)


def load_scene(config, output=None, duration=None):
    keys(config, "schema name output duration_s seed format tuning scores room nature nature_lu "
                 "frequencies stems music_gain_db nature_gain_db master_gain_db content layers nature_evolve",
         "schema name output duration_s seed format scores")
    if output is not None:
        config["output"] = output
    if duration is not None:
        config["duration_s"] = duration
    destination = destination_for(config["output"])
    if type(config["schema"]) is not int or config["schema"] != 2:
        raise ValueError("Expected schema 2")
    if config["format"] not in ("wav", "flac"):
        raise ValueError("Use wav or flac")
    if not isinstance(config["name"], str) or not config["name"].strip():
        raise ValueError("Missing scene name")
    for field, low, high in (("duration_s", 2, 28800), ("seed", 0, 2**32-1)):
        if type(config[field]) is not int:
            raise ValueError(f"Expected an integer {field}")
        number(config[field], low, high, field)
    length = config["duration_s"]
    if "master_gain_db" in config:
        number(config["master_gain_db"], -60, 36, "Master gain")
    if type(config.setdefault("stems", False)) is not bool:
        raise ValueError("stems must be boolean")
    if type(config.get("nature_evolve", False)) is not bool:
        raise ValueError("nature_evolve must be boolean")
    for field, default in (("nature_lu", -8), ("music_gain_db", 0), ("nature_gain_db", 0)):
        number(config.setdefault(field, default), -96, 12, field)
    tuning = config.setdefault("tuning", {})
    validate_tuning(tuning)
    tuning.setdefault("a4_hz", 432)
    tuning.setdefault("temperament", "equal")
    room = config.setdefault("room", {"seconds": 5, "width": 1, "wet": .35})
    keys(room, "seconds width wet seed", "seconds width wet")
    if "seed" in room:
        if type(room["seed"]) is not int:
            raise ValueError("Expected an integer room seed")
        number(room["seed"], 0, 2**32-1, "Room seed")
    number(room["seconds"], .3, 12, "Room tail")
    number(room["width"], 0, 2, "Width")
    number(room["wet"], 0, 1, "Room mix")
    scores = config["scores"]
    frequencies = config.setdefault("frequencies", [])
    for array in (scores, frequencies):
        if not isinstance(array, list) or len(array) > 16:
            raise ValueError("Expected a list of up to 16 layers")
    for score in scores:
        validate_score(score, tuning, length)
    for layer in frequencies:
        Frequency(layer, length)
    assets = validate_layers(config.setdefault("nature", []))
    if not scores and not frequencies and not config["nature"]:
        raise ValueError("Select at least one sound source")
    layers = []
    others = config.get("layers", [])
    if not isinstance(others, list) or len(others) >= MAX_VOICES:
        raise ValueError(f"Use up to {MAX_VOICES} voices")
    if config.get("content") is not None:
        layers = [load_layer(spec, length) for spec in (config["content"], *others)]
    elif others:
        raise ValueError("Additional voices need a main voice in content")
    # The flat fields describe the first voice for planning output and disk estimates.
    lines = [line for line, _, _ in layers[0].items] if layers else []
    transcript = layers[0].sources[0][0] if layers else b""
    recordings = [take for layer in layers for _, _, take in layer.items if take]
    return Scene(config, transcript, lines, recordings, destination, assets, layers)
