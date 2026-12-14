"""Signals, local schema 2 delivery and rejection paths."""

import copy
import json
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from nls.blocks import BLOCK
from nls.job import ROOT, digest
from nls.music import Room, play
from nls.nature import droplets, overlap
from nls.pitch import RATE, Frequency, hz
from nls.render import render
from nls.scene import load_scene
from nls.speech import masking


def peak(x):
    spectrum = np.abs(np.fft.rfft(x*np.hanning(len(x))))
    return np.argmax(spectrum)*RATE/len(x)


class Signals(unittest.TestCase):
    def test_quiet_windows_and_one_sided_masking(self):
        n = 960
        bed = np.tile(np.sin(2*np.pi*1000*np.arange(n)/RATE), 20)
        voice = bed*10**(-24/20)
        stereo = np.column_stack((bed, bed))
        active = np.ones(len(bed), bool)
        plain = masking(voice, stereo, active, 150, -24)
        self.assertFalse(plain["bands_hz"]["500-2000"]["review"])
        self.assertEqual(plain["quiet_bed_frames"], [])
        stereo[4*n:7*n, 1] *= .01
        gap = masking(voice, stereo, active, 150, -24)
        self.assertTrue(gap["bands_hz"]["500-2000"]["review"])
        self.assertEqual(gap["quiet_bed_frames"], [150+i*n for i in range(4, 7)])

    def test_chakra_mapping_and_tuning(self):
        notes = ["Root", "Sacral", "Solar Plexus", "Heart", "Throat", "Third Eye", "Crown"]
        expected = [256.869, 288.325, 323.634, 342.879, 384.868, 432, 484.904]
        for name, freq in zip(notes, expected):
            self.assertAlmostEqual(hz(name, 4, 0, {}), freq, delta=.0006)
            self.assertAlmostEqual(hz(name, 3, 12, {"a4_hz": 440}), freq*440/432, delta=.0006)
        self.assertEqual(hz("Root", 4, 0, {"mapping": {"Root": "A"}, "a4_hz": 442}), 442)
        self.assertEqual(hz("Heart", 4, 7, {"root_hz": {"Heart": 300}, "temperament": "just"}), 450)

    def test_frequency_modes(self):
        seconds = np.arange(2*RATE)/RATE
        layer = {"carrier_hz": 220, "difference_hz": 8}
        pair = Frequency(dict(layer, type="binaural"), 2).samples(seconds)
        self.assertEqual([peak(c) for c in pair.T], [216, 224])
        mono = Frequency(dict(layer, type="monaural"), 2).samples(seconds)
        np.testing.assert_allclose(mono[:, 0], pair.mean(axis=1), atol=1e-12)
        np.testing.assert_array_equal(mono[:, 0], mono[:, 1])
        pulse = Frequency(dict(layer, type="isochronic"), 2).samples(seconds)
        self.assertLess(abs(pulse[::RATE//8]).max(), 1e-8)
        self.assertEqual(peak(pulse[:, 1]), 220)
        pure = Frequency({"type": "sine", "solfeggio_hz": 528}, 2).samples(seconds)
        self.assertEqual(peak(pure[:, 0]), 528)

    def test_ramp_and_block_continuity(self):
        spec = {"type": "binaural", "carrier_hz": [[0, 200], [4, 204], [8, 204]],
                "difference_hz": [[0, 12], [2, 12], [6, 4], [8, 4]], "fade_s": .1}
        oscillator = Frequency(spec, 8)
        t = np.arange(8*RATE)/RATE
        whole = oscillator.samples(t)
        pieces = np.concatenate([oscillator.samples(s) for s in np.array_split(t, 29)])
        np.testing.assert_array_equal(whole, pieces)
        for midpoint, expected in [(1, (195, 207)), (3, (198, 208)), (7, (202, 206))]:
            window = whole[int((midpoint-.5)*RATE):int((midpoint+.5)*RATE)]
            self.assertEqual([peak(c) for c in window.T], list(expected))
        self.assertLess(np.max(np.abs(np.diff(whole, axis=0))), .001)

    def test_room_and_voice_state(self):
        score = {"chakra": "Root", "octave": 3, "pads": [["pad", 0, -1, .5, .3, 4, 1]],
                 "strikes": [["bronze", 12, .2, .3, -.3]]}
        def generate(block):
            room = Room(.43, 31, block)
            return np.concatenate([x+room.process(x) for x in play(score, {}, 3, 25, block)])
        audio = generate(8192)
        np.testing.assert_allclose(audio, generate(BLOCK), atol=2e-6)
        score["instruments"] = {"pad": {"gain_db": -6}, "bronze": {"gain_db": -6}}
        np.testing.assert_allclose(generate(8192), audio*10**(-6/20), atol=2e-6)

    def test_loop_and_event_state(self):
        rng = np.random.default_rng(32)
        a, b = rng.normal(size=(2, 96000, 2))
        same, corr = overlap(a, a)
        self.assertAlmostEqual(corr, 1)
        np.testing.assert_allclose(a, same, atol=1e-6)
        mix, _ = overlap(a, b)
        self.assertAlmostEqual(np.std(mix), 1, delta=.01)
        np.testing.assert_allclose(mix[[0, -1]], [a[0], b[-1]], atol=1e-6)
        with self.assertRaises(ValueError):
            overlap(a, -a)
        parts = np.concatenate([droplets(i, 12000, 8, {}) for i in range(0, 2*RATE, 12000)])
        np.testing.assert_array_equal(parts, droplets(0, 2*RATE, 8, {}))


class Delivery(unittest.TestCase):
    def setUp(self):
        (ROOT/"private").mkdir(exist_ok=True)
        scratch = tempfile.TemporaryDirectory(dir=ROOT/"private")
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        def destination(name):
            return self.folder/name
        replace = patch("nls.scene.destination_for", side_effect=destination)
        replace.start()
        self.addCleanup(replace.stop)
        # An invented, temporary PCM source keeps tests independent of private field recordings.
        assets = self.folder/"private"/"nature"
        assets.mkdir(parents=True)
        fixture = assets/"field.wav"
        samples = np.random.default_rng(4).normal(0, 500, (2*RATE, 2))
        with wave.open(str(fixture), "wb") as handle:
            handle.setparams((2, 2, RATE, 0, "NONE", ""))
            handle.writeframes(samples.astype("<i2").tobytes())
        ledger = {"field": {"file": fixture.name, "sha256": digest(fixture.read_bytes()),
                            "internal_use": True}}
        (assets/"assets.json").write_text(json.dumps(ledger))
        location = patch("nls.nature.ROOT", self.folder)
        location.start()
        self.addCleanup(location.stop)
        self.recipe = {"schema": 2, "name": "test", "duration_s": 6, "output": "test",
                       "format": "flac", "seed": 6, "scores": [], "stems": True,
                       "nature": [{"asset": "field", "length_s": 2, "overlap_s": .4},
                                  {"asset": "droplets"}],
                       "frequencies": [{"type": "binaural", "carrier_hz": 183, "difference_hz": 6}]}

    def test_loop_delivery_and_determinism(self):
        first = render(load_scene(copy.deepcopy(self.recipe)))
        second = render(load_scene(copy.deepcopy(self.recipe), "again"))
        self.assertEqual(first["master"]["pcm_sha256"], second["master"]["pcm_sha256"])
        self.assertEqual(first["loops"][0]["advance_frames"], 76800)
        self.assertEqual(first["master"]["frames"], 6*RATE)
        self.assertTrue((self.folder/"test"/"Master.flac").exists())
        self.assertEqual(set(first["stems"]), {"frequency", "nature"})
        changed = render(load_scene(dict(self.recipe, seed=7), "changed"))
        self.assertNotEqual(first["master"]["pcm_sha256"], changed["master"]["pcm_sha256"])

    def test_single_field_pan_survives_bus_calibration(self):
        job = load_scene(self.recipe | {"nature": [{"asset": "field", "pan": -.6}]})
        render(job)
        with wave.open(str(self.folder/"test"/"Nature.wav"), "rb") as handle:
            pcm = np.frombuffer(handle.readframes(handle.getnframes()), "u1").reshape(-1, 3)
            signed = (pcm.astype("i4") @ np.array([1, 256, 65536])) ^ 0x800000
            channels = (signed-0x800000).reshape(-1, 2).astype(float)
            left, right = np.std(channels, axis=0)
            self.assertAlmostEqual(left/right, 2, delta=.001)

    def test_asset_changed_after_approval(self):
        (self.folder/"private"/"nature"/"field.wav").write_bytes(b"invalidated")
        with self.assertRaisesRegex(ValueError, "recording mismatch"):
            load_scene(self.recipe)

    def test_rejection_and_failure_cleanup(self):
        for bad in ({"nature": [{"asset": "unknown"}]}, {"duration_s": 0},
                    {"frequencies": [{"type": "sine", "carrier_hz": 18000}]},
                    {"format": "mp3"}, {"scores": [{}]}, {"seed": -1}):
            with self.assertRaises(ValueError):
                load_scene(self.recipe | bad)
        with patch("nls.production.encode", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                render(load_scene(self.recipe))
        self.assertEqual(list(self.folder.iterdir()), [self.folder/"private"])

    def test_import_and_transcript_approval(self):
        # A nonverbal PCM test signal exercises the import path without a private script.
        folder = self.folder/"private"
        raw = b"\xef\xbb\xbfFixture.\r\n"
        (folder/"input.txt").write_bytes(raw)
        with wave.open(str(folder/"sample.wav"), "wb") as handle:
            handle.setparams((1, 2, RATE, 0, "NONE", ""))
            handle.writeframes((8000*np.sin(2*np.pi*440*np.arange(RATE)/RATE)).astype("<i2").tobytes())
        take = (folder/"sample.wav").read_bytes()
        rights = {"qa": {"internal_use": True, "sha256": digest(take),
                         "line_sha256": digest(b"Fixture.")}}
        (folder/"rights.json").write_text(json.dumps(rights))
        content = {"folder": folder.relative_to(ROOT).as_posix(), "transcript": "input.txt",
                   "approved_sha256": digest(raw), "start_s": 2.25,
                   "voice": {"provider": "recording", "takes": [
                       {"line_id": 1, "file": "sample.wav", "rights_id": "qa"}]}}
        result = render(load_scene(self.recipe | {"content": content}))
        self.assertLessEqual(result["speech"]["residual"], 1e-6)
        row = result["speech"]["schedule"][0]
        self.assertEqual((row["start"], row["end_exclusive"]), (108000, 156000))
        self.assertAlmostEqual(row["pooled_db"], -24, delta=.25)
        self.assertEqual((self.folder/"test"/"take-001.wav").read_bytes(), take)
        self.assertEqual((self.folder/"test"/"Transcript.txt").read_bytes(), raw)
        with self.assertRaisesRegex(ValueError, "transcript hash"):
            load_scene(self.recipe | {"content": dict(content, approved_sha256="wrong")})

    def test_independent_layers_and_journey(self):
        score = json.loads((ROOT/"presets/heart.json").read_text())["scores"][0]
        scores = [dict(score, end_s=5, fade_s=2), dict(score, start_s=2, chakra="Root")]
        job = load_scene(self.recipe | {"scores": scores, "nature": [{"asset": "pink"}]})
        first = render(job)
        quieter = render(load_scene(dict(job.config, nature_gain_db=-6), "other"))
        def difference(result):
            p = result["stems"]
            return p["nature"]["peak_dbfs"]-p["music"]["peak_dbfs"]
        self.assertAlmostEqual(difference(first)-difference(quieter), 6, delta=.01)
