"""Validation of self-contained background recipes with optional private speech."""

from dataclasses import dataclass

from .job import Job, ROOT, PRIVATE, destination_for, read_voice, local_path, digest
from .music import validate_score
from .nature import validate_layers
from .pitch import Frequency, number, keys, validate_tuning
from .speech import TIMING, check_timing


@dataclass(frozen=True)
class Scene(Job):
    assets: dict


def load_scene(config, output=None, duration=None):
    keys(config, "schema name output duration_s seed format tuning scores room nature nature_lu "
                 "frequencies stems music_gain_db nature_gain_db master_gain_db content",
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
    for field, low, high in (("duration_s", 2, 43200), ("seed", 0, 2**32-1)):
        if type(config[field]) is not int:
            raise ValueError(f"Expected an integer {field}")
        number(config[field], low, high, field)
    length = config["duration_s"]
    if "master_gain_db" in config:
        number(config["master_gain_db"], -60, 36, "Master gain")
    if type(config.setdefault("stems", False)) is not bool:
        raise ValueError("stems must be boolean")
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
    transcript, lines, recordings = b"", [], []
    if config.get("content") is not None:
        content = config["content"]
        keys(content, "folder transcript approved_sha256 voice trim_db " + " ".join(TIMING),
             "folder transcript approved_sha256 voice")
        check_timing(content, length)
        number(content.get("trim_db", 0), -24, 12, "Speech trim")
        folder = local_path(ROOT, content["folder"])
        if not folder.is_relative_to(PRIVATE):
            raise ValueError("Speech must reside in private/")
        transcript, lines, recordings = read_voice(content, folder, 2000)
        if digest(transcript) != content["approved_sha256"]:
            raise ValueError("Approved transcript hash mismatch")
    return Scene(config, transcript, lines, recordings, destination, assets)
