"""Offline voices: what is installed, what text each accepts, and a verified take cache.

Neural synthesis runs in the isolated environment made by tts/setup.py. Flite
stays inside FFmpeg and needs none of this.
"""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from .progress import report

ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT/"tts"/"catalog.json").read_text(encoding="utf-8"))
HOME = ROOT/"private"/"tts"
CACHE = HOME/"cache"
FLITE = {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"}
PREFERRED = "kokoro-af_heart"
NEURAL_LINE_LIMIT = 300
# Plain English. Digits and symbols are read differently by each voice, so spell them out.
PUNCTUATION = " .,!?'-;:\"‘’“”–—"


def check_text(lines, voice):
    """Reject text a voice would alter or drop. Approved wording is never rewritten."""
    basic = voice == "flite"
    limit = 2000 if voice in ("flite", "script") else NEURAL_LINE_LIMIT
    allowed = " .,!?'-" if basic else PUNCTUATION
    for i, line in enumerate(lines, 1):
        if len(line) > limit:
            raise ValueError(f"Line {i} is longer than {limit} characters for this voice")
        if (not any(c.isalpha() for c in line)
                or any(not (c.isascii() and c.isalpha()) and c not in allowed for c in line)):
            raise ValueError(f"Use plain English with basic punctuation and spell out numbers: line {i}")


def environment_python():
    return HOME/"venv"/("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def runtime_ready():
    pin = CATALOG["packages"][0].split("==")[1]
    pattern = ("Lib/site-packages" if sys.platform == "win32" else "lib/python*/site-packages")
    return environment_python().is_file() and any(
        (HOME/"venv").glob(f"{pattern}/sherpa_onnx-{pin}.dist-info"))


def installed(voice):
    if voice == "flite":
        return True
    spec = CATALOG["voices"].get(voice)
    return bool(spec) and runtime_ready() and (HOME/"models"/spec["model"]/"installed.json").is_file()


def require(voice):
    if voice not in CATALOG["voices"]:
        raise ValueError("Unknown voice")
    if not installed(voice):
        raise ValueError(f"Voice {voice} is not installed. Run: python -B tts/setup.py")


def default_voice():
    return PREFERRED if installed(PREFERRED) else "flite"


def describe(voice):
    if voice == "flite":
        return "Flite SLT (synthetic)"
    if voice == "recording":
        return "Approved recordings"
    spec = CATALOG["voices"][voice]
    engine = CATALOG["models"][spec["model"]]["engine"].title()
    return f"{engine} {spec['label']} (synthetic)"


def listing():
    rows = []
    for key, spec in CATALOG["voices"].items():
        model = CATALOG["models"][spec["model"]]
        rows.append({"id": key, "label": spec["label"], "engine": model["engine"],
                     "installed": installed(key), "license": model["license"]})
    rows.append({"id": "flite", "label": "Flite SLT · legacy", "engine": "flite", "installed": True,
                 "license": "CMU permissive terms"})
    return rows


@lru_cache(maxsize=16)
def _digest(path, modified, size):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def model_record(name):
    """Confirm the installed files still match what setup verified."""
    folder = HOME/"models"/name
    record = json.loads((folder/"installed.json").read_text(encoding="utf-8"))
    if record.get("archive_sha256") != CATALOG["models"][name]["sha256"]:
        raise ValueError(f"Voice model {name} differs from the catalog. Run tts/setup.py")
    for item, expected in record["files"].items():
        stat = (folder/item).stat()
        if _digest(str(folder/item), stat.st_mtime_ns, stat.st_size) != expected:
            raise ValueError(f"Voice model file changed after installation: {name}/{item}")
    return record


def cache_key(voice, text):
    spec = CATALOG["voices"][voice]
    record = json.loads((HOME/"models"/spec["model"]/"installed.json").read_text(encoding="utf-8"))
    identity = [voice, spec, record["files"], CATALOG["packages"], text]
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def cached(voice, text):
    """Return verified take bytes, or None."""
    path = CACHE/(cache_key(voice, text)+".wav")
    stamp = path.with_suffix(".sha256")
    if not path.is_file() or not stamp.is_file():
        return None
    data = path.read_bytes()
    return data if hashlib.sha256(data).hexdigest() == stamp.read_text() else None


def synthesize(requests):
    """requests are (voice, text) pairs. Each unique take is generated once, then reused.

    Kokoro output is not bit-repeatable between syntheses, so the cached take is
    what keeps later renders and schedules identical.
    """
    takes, missing = {}, []
    for key in dict.fromkeys(requests):
        require(key[0])
        data = cached(*key)
        if data is None:
            missing.append(key)
        else:
            takes[key] = data
    if missing:
        for name in {CATALOG["voices"][voice]["model"] for voice, _ in missing}:
            model_record(name)
        CACHE.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".synth-", dir=HOME) as scratch:
            _run_worker(missing, Path(scratch))
            for i, key in enumerate(missing):
                data = (Path(scratch)/f"{i}.wav").read_bytes()
                path = CACHE/(cache_key(*key)+".wav")
                partial = Path(scratch)/"partial"
                partial.write_bytes(data)
                os.replace(partial, path)
                partial.write_text(hashlib.sha256(data).hexdigest())
                os.replace(partial, path.with_suffix(".sha256"))
                takes[key] = data
    return takes


def _run_worker(missing, scratch):
    jobs = []
    for i, (voice, text) in enumerate(missing):
        spec = CATALOG["voices"][voice]
        jobs.append({"spec": dict(spec, engine=CATALOG["models"][spec["model"]]["engine"]),
                     "text": text, "out": str(scratch/f"{i}.wav")})
    request = scratch/"request.json"
    request.write_text(json.dumps({"models": str(HOME/"models"), "threads": 4, "jobs": jobs}),
                       encoding="utf-8")
    log = scratch/"worker.log"
    with log.open("wb") as errors:
        process = subprocess.Popen(
            [str(environment_python()), "-I", str(ROOT/"tts"/"worker.py"), str(request)],
            stdout=subprocess.PIPE, stderr=errors, cwd=scratch)
        try:
            done = 0
            report("Synthesizing neural takes", done, len(jobs))
            for line in process.stdout:
                if line.startswith(b"{"):
                    done += 1
                    report("Synthesizing neural takes", done, len(jobs))
            code = process.wait()
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            process.stdout.close()
    messages = log.read_text(errors="replace")
    # Refuse the batch if the engine reports dropping any part of the text.
    if code or done != len(jobs) or "skip" in messages.lower() or "oov" in messages.lower():
        raise ValueError("Neural synthesis failed: " + messages.strip()[-300:])
