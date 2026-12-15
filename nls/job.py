"""Job dispatch, version 1 validation and the private local input boundary."""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path

from . import voices

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private"
RENDERS = ROOT / "renders"


@dataclass(frozen=True)
class Pilot:
    name: str = "masked-pink-v1"
    rate: int = 48000
    seconds: int = 60
    margin: int = 2400
    gap: int = 24000
    window: int = 960
    active_floor_db: float = -40
    noise_amplitude: float = 0.28
    highpass_hz: int = 100
    ratio_db: float = -24
    lufs: float = -23
    ceiling: float = -1

    @property
    def frames(self):
        return self.rate * self.seconds


PILOT = Pilot()


@dataclass(frozen=True)
class Job:
    config: dict
    transcript: bytes
    lines: list[str]
    recordings: list[bytes]
    destination: Path


def digest(data):
    return hashlib.sha256(data).hexdigest()


def local_path(base, name):
    if not isinstance(name, str) or not name or ":" in name:
        raise ValueError("Expected a local relative path")
    path = Path(name)
    if path.anchor or ".." in path.parts or not path.parts:
        raise ValueError("Absolute paths and parent traversal are forbidden")
    current = base
    for part in path.parts:
        # Only Windows has reserved device names, and only its path module can check them.
        if getattr(os.path, "isreserved", lambda _: False)(part):
            raise ValueError("Reserved filename")
        current = current / part
        if current.is_symlink() or current.is_junction():
            raise ValueError("Linked input or destination is forbidden")
    return current


def read_file(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing or oversized input: {path.name}")
    return path.read_bytes()


def unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def read_json(path):
    return json.loads(read_file(path, 256_000).decode("utf-8-sig"),
                      object_pairs_hook=unique_fields)


def fields(obj, names):
    if not isinstance(obj, dict) or set(obj) != set(names.split()):
        raise ValueError(f"Expected exactly these fields: {names}")


def approved_recordings(voice, lines, folder):
    fields(voice, "provider takes whispered" if "whispered" in voice else "provider takes")
    if "whispered" in voice and type(voice["whispered"]) is not bool:
        raise ValueError("whispered must be boolean")
    takes = voice["takes"]
    if not isinstance(takes, list) or len(takes) != len(lines):
        raise ValueError("One approved WAV is required per line")
    rights = read_json(local_path(folder, "rights.json"))
    if not isinstance(rights, dict):
        raise ValueError("Invalid rights ledger")
    recordings = []
    for i, (take, line) in enumerate(zip(takes, lines), 1):
        fields(take, "line_id file rights_id")
        key = take["rights_id"]
        if type(take["line_id"]) is not int or take["line_id"] != i:
            raise ValueError(f"Recording order mismatch at line {i}")
        if not isinstance(key, str) or not key or key not in rights:
            raise ValueError(f"Missing approval for line {i}")
        path = local_path(folder, take["file"])
        data = read_file(path, 64_000_000)
        approval = rights[key]
        if (path.suffix.lower() != ".wav" or not isinstance(approval, dict)
                or approval.get("internal_use") is not True
                or approval.get("sha256") != digest(data)
                or approval.get("line_sha256") != digest(line.encode())):
            raise ValueError(f"Unapproved recording or text at line {i}")
        recordings.append(data)
        if sum(map(len, recordings)) > 128_000_000:
            raise ValueError("Recordings exceed the pilot input budget")
    return recordings


def load_job(filename, output=None, duration=None):
    path = local_path(ROOT, filename)
    if not (path.is_relative_to(PRIVATE) or path.is_relative_to(ROOT / "presets")):
        raise ValueError("Place jobs under private/ or presets/")
    config = read_json(path)
    if isinstance(config, dict) and config.get("schema") == 2:
        from .scene import load_scene
        return load_scene(config, output, duration)
    if not path.is_relative_to(PRIVATE) or duration is not None:
        raise ValueError("Schema 1 uses private/ and a fixed duration")
    fields(config, "schema job_id preset duration_s transcript voice seed "
                   "speech_trim_db bed_trim_db output")
    if (type(config["schema"]) is not int or config["schema"] != 1
            or config["preset"] != PILOT.name or config["duration_s"] != PILOT.seconds):
        raise ValueError("Unsupported schema, preset or duration")
    if not isinstance(config["job_id"], str) or not config["job_id"].strip():
        raise ValueError("Missing job ID")
    if type(config["seed"]) is not int or not 0 <= config["seed"] < 2**32 - 1:
        raise ValueError("Invalid stereo noise seed")
    for name in ("speech_trim_db", "bed_trim_db"):
        value = config[name]
        if type(value) not in (int, float) or not -24 <= value <= 24:
            raise ValueError(f"{name} must be between -24 and +24 dB")

    transcript, lines, recordings = read_voice(config, path.parent, 120)
    if output is not None:
        config["output"] = output
    return Job(config, transcript, lines, recordings, destination_for(config["output"]))


def read_voice(config, folder, limit):
    transcript = read_file(local_path(folder, config["transcript"]), 64_000)
    lines = [s.strip() for s in transcript.decode("utf-8-sig").splitlines() if s.strip()]
    if not lines or len(lines) > limit:
        raise ValueError(f"Expected 1 to {limit} nonblank phrases")
    voice = config["voice"]
    if not isinstance(voice, dict):
        raise ValueError("Missing voice source")
    if voice.get("provider") == "recording":
        recordings = approved_recordings(voice, lines, folder)
    elif voice.get("provider") == "neural":
        fields(voice, "provider voice")
        voices.require(voice["voice"])
        voices.check_text(lines, voice["voice"])
        recordings = []
    else:
        if voice != {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"}:
            raise ValueError("Unsupported or unauthorized voice")
        for i, line in enumerate(lines, 1):
            if (not line.isascii() or not line.isprintable() or len(line) > 2000
                    or not any(c.isalpha() for c in line)
                    or any(not c.isalpha() and c not in " .,!?'-" for c in line)):
                raise ValueError(f"Use plain English or an approved recording for line {i}")
        recordings = []

    return transcript, lines, recordings


def destination_for(output):
    folder = local_path(ROOT, "renders")
    destination = local_path(folder, output)
    if destination.parent != RENDERS or destination.exists():
        raise ValueError("Choose a new single folder name under renders/")
    return destination
