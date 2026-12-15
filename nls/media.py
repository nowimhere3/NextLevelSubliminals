"""Local FFmpeg transport. Only fixed graphs and generated filenames reach FFmpeg."""

import hashlib
import json
import math
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager, suppress
from functools import lru_cache
from pathlib import Path

import numpy as np

from .job import PILOT as P
from .progress import report

TOOLS = {
    "ffmpeg": "589e50b766d251afdf181dd664d40bd94407e200b019989fd7468c7d118a28d0",
    "ffprobe": "02264dfa4f56baaa31e443ece8aa16d397f6b008200e7fd184d22b9009e75fd3",
}


def file_hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def find_tool(name):
    """Locate ffmpeg or ffprobe. Returns (path, sha256).

    NLS_FFMPEG or NLS_FFPROBE names a specific binary; otherwise PATH is searched.
    Windows keeps the exact tested builds. Elsewhere there is no single build to
    pin, so the binary's digest is recorded and its filters are checked instead.
    """
    path = os.environ.get("NLS_"+name.upper()) or shutil.which(name)
    if not path or not Path(path).is_file():
        raise ValueError(f"Missing or unverified {name} executable. "
                         f"Install FFmpeg or set NLS_{name.upper()} to its path")
    path = str(Path(path).resolve())
    if not os.access(path, os.X_OK):
        raise ValueError(f"{name} is not executable")
    found = _digest(path, Path(path).stat().st_mtime_ns)
    if sys.platform == "win32" and found != TOOLS[name]:
        raise ValueError(f"Missing or unverified {name} executable")
    return path, found


@lru_cache(maxsize=8)
def _digest(path, modified):
    return file_hash(Path(path))


def execute(command, folder, data=None, timeout=90):
    result = subprocess.run(command, cwd=folder, input=data, capture_output=True, timeout=timeout)
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace")[-1000:])
    return result


class Sink:
    def __init__(self, process):
        self.process, self.log = process, b""

    def write(self, block):
        report()
        self.process.stdin.write(block.astype("<f4", copy=False).tobytes())


def raw_input(channels, filename="pipe:0"):
    return ["-f", "f32le", "-ar", str(P.rate), "-ac", str(channels), "-i", filename]


def wav_input(name):
    return ["-protocol_whitelist", "file", "-f", "wav", "-i", name]


class Media:
    def __init__(self, folder, needs_flite, timeout=90):
        self.timeout = timeout
        self.folder = folder
        self.tools = {"python": platform.python_version(), "numpy": np.__version__}
        self.paths = {}
        for name in TOOLS:
            path, found = find_tool(name)
            self.paths[name] = path
            version = execute([path, "-version"], folder).stdout.decode().splitlines()[0]
            self.tools[name] = {"version": version, "sha256": found}
        filters = self.ff("-filters").stdout.decode().splitlines()
        available = {row.split()[1] for row in filters if len(row.split()) >= 2}
        required = {"amix", "afade", "highpass", "lowpass", "aresample", "volume",
                    "anoisesrc", "loudnorm", "ebur128", "pan", "join"}
        if needs_flite:
            required.add("flite")
        if required - available:
            raise ValueError(f"Unavailable filters: {sorted(required - available)}")

    def ff(self, *args, data=None, log="error"):
        report()
        return execute([self.paths["ffmpeg"], "-nostdin", "-hide_banner", "-v", log,
                        "-nostats", "-xerror", "-n", *args], self.folder, data, self.timeout)

    @contextmanager
    def feed(self, *args, log="error"):
        """Stream stereo float samples into FFmpeg. Yields a sink with write(block) and log."""
        report()
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(
                [self.paths["ffmpeg"], "-hide_banner", "-v", log, "-nostats", "-xerror", "-n",
                 *raw_input(2), *args], cwd=self.folder, stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL, stderr=errors)
            sink = Sink(process)
            try:
                try:
                    yield sink
                    process.stdin.close()
                except BrokenPipeError:
                    pass   # FFmpeg stopped reading. Its own message below says why.
                code = process.wait(timeout=self.timeout)
                errors.seek(0)
                sink.log = errors.read()
                if code:
                    raise ValueError(sink.log.decode(errors="replace")[-1000:])
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                with suppress(OSError):
                    process.stdin.close()

    def generate(self, args):
        """Start a source that writes float samples to its standard output."""
        report()
        return subprocess.Popen([self.paths["ffmpeg"], "-nostdin", "-v", "error", "-xerror", *args],
                                cwd=self.folder, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def drain(self, path, frames):
        """Decode a finished file as stereo float blocks without writing it out again."""
        with tempfile.TemporaryFile() as errors:
            process = subprocess.Popen(
                [self.paths["ffmpeg"], "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist",
                 "file,pipe", "-i", str(path), "-f", "f32le", "-"], cwd=self.folder,
                stdout=subprocess.PIPE, stderr=errors)
            try:
                while data := process.stdout.read(frames*8):
                    if len(data) % 8:
                        raise ValueError("Truncated decode")
                    yield np.frombuffer(data, "<f4").reshape(-1, 2)
                if process.wait(timeout=self.timeout):
                    errors.seek(0)
                    raise ValueError(errors.read().decode(errors="replace")[-1000:])
            finally:
                if process.poll() is None:
                    process.kill()
                    process.wait()
                process.stdout.close()

    def ffprobe(self, name):
        return execute([self.paths["ffprobe"], "-v", "error", "-show_streams",
                        "-of", "json", "-protocol_whitelist", "file", name], self.folder).stdout

    def probe(self, name):
        result = execute([self.paths["ffprobe"], "-v", "error", "-show_streams",
                          "-of", "json", *wav_input(name)], self.folder)
        streams = json.loads(result.stdout)["streams"]
        if len(streams) != 1 or streams[0]["codec_type"] != "audio":
            raise ValueError(f"Expected one WAV audio stream in {name}")
        return streams[0]

    def phrase(self, index, line, recording):
        name = f"take-{index:03}.wav"
        if recording is None:
            textfile = self.folder / "line.txt"
            textfile.write_bytes(line.encode())
            self.ff("-f", "lavfi", "-i", "flite=textfile=line.txt:voice=slt",
                    "-c:a", "pcm_s16le", name)
            textfile.unlink()
        else:
            (self.folder / name).write_bytes(recording)
        info = self.probe(name)
        if (not info["codec_name"].startswith("pcm_") or info["channels"] not in (1, 2)
                or not 8000 <= int(info["sample_rate"]) <= 192000):
            raise ValueError(f"Invalid PCM recording at line {index}")
        dry = self.ff(*wav_input(name), "-ac", "1", "-ar", str(P.rate),
                      "-f", "f32le", "-").stdout
        values = np.frombuffer(dry, "<f4")
        if not values.size or not np.isfinite(values).all() or np.max(np.abs(values)) > 1:
            raise ValueError(f"Invalid audio at line {index}")
        processed = self.ff(*raw_input(1), "-af", f"highpass=f={P.highpass_hz}",
                            "-f", "f32le", "-", data=dry).stdout
        return values, np.frombuffer(processed, "<f4")

    def pink(self, seed):
        source = f"anoisesrc=c=pink:r={P.rate}:d={P.seconds}:a={P.noise_amplitude}:seed={seed}"
        result = self.ff("-f", "lavfi", "-i", source, "-f", "f32le", "-")
        return np.frombuffer(result.stdout, "<f4").reshape(P.frames)

    def mix(self, bed, voice):
        # Run the muted control through the same graph, including timing and fades.
        bed.tofile(self.folder / "bed.f32")
        voice.tofile(self.folder / "voice.f32")
        mixes = []
        for level in (1, 0):
            graph = (f"[1:a]volume={level}[speech];"
                     "[0:a][speech]amix=inputs=2:normalize=0:duration=first,"
                     f"afade=t=in:ss=0:ns={P.margin},"
                     f"afade=t=out:ss={P.frames-P.margin}:ns={P.margin}")
            result = self.ff(*raw_input(2, "bed.f32"), *raw_input(2, "voice.f32"),
                             "-filter_complex", graph, "-f", "f32le", "-")
            mixes.append(np.frombuffer(result.stdout, "<f4").reshape(P.frames, 2))
        for name in ("bed.f32", "voice.f32"):
            (self.folder / name).unlink()
        return mixes

    def meter(self, stereo):
        result = self.ff(*raw_input(2), "-af", "loudnorm=print_format=json",
                         "-f", "null", "-", data=stereo.tobytes(), log="info")
        log = result.stderr.decode(errors="replace")
        report = json.JSONDecoder().raw_decode(log[log.rindex("{"):])[0]
        levels = {"lufs_i": float(report["input_i"]), "dbtp": float(report["input_tp"])}
        if not all(map(math.isfinite, levels.values())):
            raise ValueError("Unmeasurable mix")
        return levels

    def write_wav(self, name, samples):
        channels = 1 if samples.ndim == 1 else samples.shape[1]
        self.ff(*raw_input(channels), "-c:a", "pcm_s24le", name,
                data=samples.astype("<f4", copy=False).tobytes())

    def read_wav(self, name, expected):
        info = self.probe(name)
        channels = 1 if expected.ndim == 1 else expected.shape[1]
        if (info["codec_name"] != "pcm_s24le" or int(info["sample_rate"]) != P.rate
                or info["channels"] != channels):
            raise ValueError(f"Format mismatch in {name}")
        data = self.ff(*wav_input(name), "-f", "f32le", "-").stdout
        decoded = np.frombuffer(data, "<f4")
        if decoded.size != expected.size or not np.isfinite(decoded).all():
            raise ValueError(f"Invalid samples or length in {name}")
        decoded = decoded.reshape(expected.shape)
        error = float(np.max(np.abs(decoded - expected)))
        if not math.isfinite(error) or error > 2 ** -23:
            raise ValueError(f"Unexpected PCM or clipping in {name}")
        return decoded
