"""Run with python -m unittest discover -s tests -v on the pinned Windows stack."""

import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from nls.audio import active_samples, check_master, check_mix
from nls.job import PILOT as P
from nls.job import PRIVATE, digest, load_job
from nls.render import render


def wav_bytes(samples):
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((1, 2, 8000, 0, "NONE", ""))
        wav.writeframes(samples.astype("<i2").tobytes())
    return output.getvalue()


class PilotTests(unittest.TestCase):
    def setUp(self):
        PRIVATE.mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=PRIVATE)
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.script = self.folder / "input.txt"
        self.script.write_bytes(b"\xef\xbb\xbfOne.\r\n\r\nTwo.\r\n")
        self.job = {
            "schema": 1, "job_id": "qa", "preset": "masked-pink-v1",
            "duration_s": 60, "transcript": self.script.name,
            "voice": {"provider": "flite", "voice": "slt", "rights_id": "flite-slt-internal"},
            "seed": 4009, "speech_trim_db": 0, "bed_trim_db": 0, "output": "fixture",
        }
        # Never touch real deliveries. Point the loader and staging at the test folder.
        output_patch = patch("nls.job.RENDERS", self.folder / "renders")
        output_patch.start()
        self.addCleanup(output_patch.stop)
        root_patch = patch("nls.job.ROOT", self.folder)
        root_patch.start()
        self.addCleanup(root_patch.stop)

    def load(self, **changes):
        path = self.folder / "job.json"
        path.write_text(json.dumps(self.job | changes), encoding="utf-8")
        return load_job(path.name)

    def recorded(self, data, text="One."):
        self.script.write_text(text, encoding="utf-8")
        (self.folder / "source.wav").write_bytes(data)
        rights = {"test": {"internal_use": True, "sha256": digest(data),
                           "line_sha256": digest(text.encode())}}
        (self.folder / "rights.json").write_text(json.dumps(rights))
        self.job["voice"] = {"provider": "recording", "takes": [
            {"line_id": 1, "file": "source.wav", "rights_id": "test"}]}

    def test_repeat_and_reimport(self):
        first = self.load()
        qa = render(first)
        second = self.load(output="repeat")
        repeat = render(second)
        self.assertEqual(qa["master"]["pcm_sha256"], repeat["master"]["pcm_sha256"])
        schedules = [json.loads((j.destination / "Job.json").read_bytes())["schedule"]
                     for j in (first, second)]
        self.assertEqual(*schedules)
        one, two = schedules[0]
        self.assertEqual(one["start"], 2400)
        self.assertEqual(two["start"] - one["end_exclusive"], 24000)
        self.assertEqual((first.destination / "Transcript.txt").read_bytes(), self.script.read_bytes())
        with wave.open(str(first.destination / "Master.wav")) as wav:
            self.assertEqual((wav.getnframes(), wav.getnchannels(), wav.getsampwidth(),
                              wav.getframerate()), (2880000, 2, 3, 48000))
            self.assertEqual(digest(wav.readframes(wav.getnframes())), qa["master"]["pcm_sha256"])
        for check in qa["mix"]["lines"]:
            self.assertAlmostEqual(check["pooled_db"], -24, delta=0.25)
        with self.assertRaises(ValueError):
            self.load()
        with self.assertRaises(FileExistsError):
            render(first)
        data = (first.destination / "take-001.wav").read_bytes()
        self.recorded(data)
        imported = self.load(output="imported", speech_trim_db=2, bed_trim_db=-1)
        result = render(imported)
        self.assertAlmostEqual(result["mix"]["lines"][0]["pooled_db"], -21, delta=0.25)
        self.assertEqual((imported.destination / "take-001.wav").read_bytes(), data)
        self.assertEqual((self.folder / "source.wav").read_bytes(), data)

    def test_invalid_jobs(self):
        for override in ({"filter": "x"}, {"schema": 2}, {"duration_s": 61}, {"seed": -1},
                         {"output": "../outside"}, {"transcript": "https://example.com"},
                         {"preset": "silent"}, {"voice": {}}, {"speech_trim_db": float("nan")}):
            with self.subTest(override=override), self.assertRaises(ValueError):
                self.load(**override)
        for bad in (b" \n", b"\xff", b"123", b"One\x00"):
            self.script.write_bytes(bad)
            with self.assertRaises(ValueError):
                self.load()

    def test_unapproved_or_changed_inputs(self):
        self.recorded(wav_bytes(np.arange(8000)))
        self.script.write_text("Café.", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Unapproved"):
            self.load()
        self.recorded(wav_bytes(np.arange(8000)), "Café.")
        self.assertEqual(self.load().lines, ["Café."])
        self.script.write_text("Changed.")
        with self.assertRaisesRegex(ValueError, "Unapproved"):
            self.load()
        self.script.write_text("Café.", encoding="utf-8")
        (self.folder / "source.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "Unapproved"):
            self.load()
        self.job["voice"]["takes"][0]["rights_id"] = "unknown"
        with self.assertRaisesRegex(ValueError, "Missing approval"):
            self.load()

    def test_silent_and_overlong(self):
        for data, error in [(np.zeros(8000), "Silent"), (np.ones(480000), "60.100000")]:
            self.recorded(wav_bytes(data))
            job = self.load()
            with self.assertRaisesRegex(ValueError, error):
                render(job)
            self.assertEqual(list(job.destination.parent.iterdir()), [])

    def test_low_disk_and_interruption(self):
        job = self.load()
        with patch("nls.render.shutil.disk_usage", return_value=SimpleNamespace(free=0)):
            with self.assertRaisesRegex(ValueError, "disk"):
                render(job)
        with patch("nls.render.master", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                render(job)
        self.assertEqual(list(job.destination.parent.iterdir()), [])

    def test_missing_tool_and_peak_constraints(self):
        job = self.load()
        with patch("nls.media.shutil.which", return_value=None):
            with self.assertRaisesRegex(ValueError, "unverified"):
                render(job)
        self.assertEqual(list(job.destination.parent.iterdir()), [])
        data = np.zeros((P.frames, 2), dtype="f4")
        data[2400:4800] = [0.1, 0.2]
        with self.assertRaisesRegex(ValueError, "true-peak"):
            check_master(data, {"dbtp": -0.9, "lufs_i": -23}, False)
        levels = {"dbtp": -1, "lufs_i": -25}
        with self.assertRaisesRegex(ValueError, "loudness"):
            check_master(data, levels, False)
        self.assertEqual(check_master(data, levels, True)["loudness_shortfall_lu"], 2)

    def test_missing_line_and_swapped_channels(self):
        bed = np.zeros((12000, 2), dtype="f4")
        bed[3000:9000] = [0.1, 0.2]
        voice = np.zeros_like(bed)
        voice[3000:4000] = 0.01
        voice[6000:7000] = 0.02
        full = bed + voice
        missing = full.copy()
        missing[6000:7000] = bed[6000:7000]
        with self.assertRaisesRegex(ValueError, "residual"):
            check_mix(missing, bed, voice, bed, 1, [], -24)
        with self.assertRaisesRegex(ValueError, "routing"):
            check_mix(full[:, ::-1], bed[:, ::-1], voice, bed, 1, [], -24)
        schedule = [{"line_id": 1, "start": 3000, "end_exclusive": 4000}]
        check_mix(full, bed, voice, bed, 1, schedule, -24)
        with self.assertRaisesRegex(ValueError, "ratio"):
            check_mix(full, bed, voice, bed, 1, schedule, -22)

    def test_partial_window_and_invalid_master(self):
        signal = np.zeros(P.window + 1)
        signal[-1] = 0.1
        self.assertEqual(active_samples(signal).sum(), 1)
        data = np.zeros((P.frames, 2), dtype="f4")
        levels = {"lufs_i": -23, "dbtp": -3}
        with self.assertRaisesRegex(ValueError, "channel"):
            check_master(data, levels, False)
        data[5000, 0] = 1
        with self.assertRaisesRegex(ValueError, "Clipping"):
            check_master(data, levels, False)
        data[5000, 0] = np.nan
        with self.assertRaisesRegex(ValueError, "Invalid"):
            check_master(data, levels, False)
