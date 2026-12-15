"""Voices, presentation modes, collections and layered speech. Neutral test text only.

Tests that need the neural voices are skipped until tts/setup.py has been run.
"""

import io
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from nls import voices
from nls.job import ROOT, digest
from nls.pitch import RATE
from nls.present import pan_gains, voiced_fraction, whisperize
from nls.render import render
from nls.speech import layer_seed
from studio import library, recipes

FIRST = "The window is open today.\nA blue cup sits on the table.\n"
SECOND = "The clock shows the time.\nA small boat rests near the shore.\n"
ONES = ("one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen twenty").split()
THINGS = "lamp chair window table garden river cloud bridge stone paper".split()
# Two hundred distinct neutral entries with the numbers spelled out.
FIXTURE = "".join(f"Test entry {number} mentions a {thing}.\n" for thing in THINGS for number in ONES)


def tone(seconds, pitch=140):
    t = np.arange(round(seconds*RATE))/RATE
    wave_ = sum(np.sin(2*np.pi*pitch*n*t)/n for n in range(1, 12))
    return (wave_*np.hanning(len(t))*.2).astype("<f4")


def take(seconds, pitch=140):
    output = io.BytesIO()
    with wave.open(output, "wb") as handle:
        handle.setparams((1, 2, RATE, 0, "NONE", ""))
        handle.writeframes((tone(seconds, pitch)*32767).astype("<i2").tobytes())
    return output.getvalue()


class Presentation(unittest.TestCase):
    def test_whisper_style_keeps_timing_and_removes_pitch(self):
        voice = tone(1.2)
        first = whisperize(voice, 3)
        self.assertEqual(len(first), len(voice))
        np.testing.assert_array_equal(first, whisperize(voice, 3))
        self.assertGreater(voiced_fraction(voice), .8)
        self.assertLess(voiced_fraction(first), .2)
        self.assertLessEqual(np.abs(first).max(), .981)

    def test_centre_is_unchanged_and_power_is_constant(self):
        self.assertEqual(pan_gains(0), (1., 1.))
        for pan in (-1, -.4, .7, 1):
            left, right = pan_gains(pan)
            self.assertAlmostEqual(left**2+right**2, 2)
        self.assertGreater(pan_gains(.5)[1], pan_gains(.5)[0])

    def test_text_a_voice_would_change_is_refused(self):
        curly = "I’m here; the “door” is open."
        voices.check_text([curly], "piper-cori")
        with self.assertRaisesRegex(ValueError, "line 1"):
            voices.check_text([curly], "flite")
        with self.assertRaisesRegex(ValueError, "spell out numbers"):
            voices.check_text(["There are 3 cups."], "piper-cori")
        with self.assertRaisesRegex(ValueError, "longer than 300"):
            voices.check_text(["word "*70], "piper-cori")


class Studio(unittest.TestCase):
    def setUp(self):
        (ROOT/"private").mkdir(exist_ok=True)
        temp = tempfile.TemporaryDirectory(dir=ROOT/"private")
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        for target, effect in (
                ("studio.recipes.folder", lambda section, key=None: self.path/section/(key or "")),
                ("nls.scene.destination_for", lambda name: self.path/name)):
            patcher = patch(target, side_effect=effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.s = recipes.defaults("heart")
        self.s.update(nature=[], duration=40, voice="flite")
        self.s["script"] = recipes.approve(FIRST)["id"]

    def layer(self, script, **change):
        return dict(dict(script=script, more=[], voice="flite", mode="audible", gain=0, pan=0,
                         loop=True, lineGap=.5, passGap=2, order="sequential", start=5.5,
                         mute=False, solo=False), **change)

    def test_long_fixture_is_scheduled_exactly_and_repeatably(self):
        self.assertEqual(len(FIXTURE.splitlines()), 200)
        self.s.update(script=recipes.approve(FIXTURE)["id"], duration=1800, lineGap=.25, passGap=1,
                      order="shuffled")
        job = recipes.compile_job(self.s, "long")
        self.assertEqual(job.lines, FIXTURE.splitlines())
        self.assertEqual(job.transcript, FIXTURE.encode())
        shown = recipes.outlook(self.s)
        self.assertEqual(shown, recipes.outlook(self.s))
        self.assertGreaterEqual(shown["passes"], 2)
        self.assertEqual(shown["occurrences"], 200*shown["passes"])
        self.assertLessEqual(shown["last_s"], 1800-5.1)

    def test_collections_keep_exact_text_and_combine_in_order(self):
        draft = recipes.save_collection("Evening", text=SECOND)
        self.assertEqual(recipes.load_collection(draft["id"])["script"], None)
        self.assertEqual(draft["collections"][0]["lines"], 2)
        second = recipes.approve(SECOND)["id"]
        saved = recipes.save_collection("Evening", script=second)
        self.assertEqual(saved["id"], draft["id"])
        self.assertEqual(len(saved["collections"]), 1)
        loaded = recipes.load_collection(saved["id"])
        self.assertEqual((loaded["script"], loaded["text"]), (second, SECOND))
        self.s["more"] = [second]
        job = recipes.compile_job(self.s, "combined")
        self.assertEqual(job.lines, (FIRST+SECOND).splitlines())
        self.assertEqual([x[0] for x in job.layers[0].sources], [FIRST.encode(), SECOND.encode()])
        self.s["more"] = [second, second]
        with self.assertRaisesRegex(ValueError, "once"):
            recipes.compile_job(self.s, "twice")

    def test_changed_collection_text_is_rejected(self):
        second = recipes.approve(SECOND)["id"]
        (self.path/"scripts"/second/"script.txt").write_bytes(b"Something else.")
        self.s["more"] = [second]
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            recipes.compile_job(self.s, "changed")

    def test_older_settings_keep_their_flite_voice(self):
        added = recipes.speech_defaults("flite")
        old = {k: v for k, v in self.s.items() if k not in added}
        new = recipes.upgrade(old)
        self.assertEqual((new["voice"], new["speechMode"], new["layers"]), ("flite", "masked", []))
        content = recipes.compile_job(old, "old").config["content"]
        self.assertEqual((content["voice"]["provider"], content["mode"], content["pan"]), ("flite", "masked", 0))

    def test_background_only_mute_and_solo(self):
        self.assertNotIn("content", recipes.compile_job(self.s | {"speechMode": "background"}, "a").config)
        self.s["layers"] = [self.layer(self.s["script"], gain=-2)]
        both = recipes.compile_job(self.s, "b")
        self.assertEqual(len(both.layers), 2)
        only = recipes.compile_job(self.s | {"voiceMute": True}, "c")
        self.assertEqual([x.mode for x in only.layers], ["audible"])
        # Muting the voice ahead of it must not reshuffle this one.
        self.assertEqual((layer_seed(7, only.layers[0].spec, 0), layer_seed(7, both.layers[1].spec, 1)),
                         ("7/1", "7/1"))
        main = recipes.compile_job(self.s | {"voiceSolo": True}, "d")
        self.assertEqual([x.mode for x in main.layers], ["masked"])
        self.s["layers"][0]["mute"] = True
        self.assertEqual(len(recipes.compile_job(self.s, "e").layers), 1)
        self.assertNotIn("content", recipes.compile_job(self.s | {"mute": ["speech"]}, "f").config)
        with self.assertRaisesRegex(ValueError, "up to four"):
            recipes.compile_job(self.s | {"layers": [self.layer(self.s["script"])]*4}, "g")

    def test_true_whisper_needs_takes_declared_as_whispered(self):
        with self.assertRaisesRegex(ValueError, "declared as genuinely whispered"):
            recipes.compile_job(self.s | {"speechMode": "whisper"}, "synthetic")
        with self.assertRaisesRegex(ValueError, "Only recordings"):
            recipes.approve(FIRST, whispered=True)
        recordings = [take(1), take(1.1)]
        for declared in (False, True):
            key = recipes.approve(FIRST, recordings, declared)["id"]
            settings = self.s | {"script": key, "voice": "recording", "speechMode": "whisper"}
            if declared:
                self.assertEqual(recipes.compile_job(settings, "yes").layers[0].mode, "whisper")
            else:
                with self.assertRaisesRegex(ValueError, "genuinely whispered"):
                    recipes.compile_job(settings, "no")

    def test_layered_render_stays_under_the_loudest_voice(self):
        second = recipes.approve(SECOND)["id"]
        self.s["layers"] = [self.layer(second, mode="whisper-style", pan=-.6),
                            self.layer(second, mode="audible", gain=-3, pan=.6, start=6)]
        folder = self.path/"layered"
        qa = render(recipes.compile_job(self.s, "layered"))
        speech = qa["speech"]
        rows = speech["schedule"]
        self.assertEqual([x["level_db"] for x in speech["layers"]], [-24, 3, 3])
        self.assertIn("not a genuine whisper",
                      (folder/"Listener disclosure.txt").read_text(encoding="utf-8"))
        for name in ("Voice 1.wav", "Voice 2.wav", "Voice 3.wav", "Speech.wav",
                     "Dry speech.wav", "Treated speech 2.wav"):
            self.assertTrue((folder/name).is_file(), name)
        self.assertEqual((folder/"Transcript 1.1.txt").read_bytes(), FIRST.encode())
        self.assertEqual((folder/"Transcript 2.1.txt").read_bytes(), SECOND.encode())
        self.assertIn(SECOND.encode().rstrip(), (folder/"Transcript.txt").read_bytes())
        overlapped = 0
        for row in rows:
            near = [x for x in rows if x["start"] < row["end_exclusive"]
                    and row["start"] < x["end_exclusive"]]
            overlapped += len({x["layer"] for x in near}) > 1
            # What each voice measured alone, before any overlap reduction.
            alone = max(x["pooled_db"]-x["overlap_trim_db"] for x in near)
            self.assertLessEqual(row["combined_db"], alone+.11)
            if len(near) == 1:
                self.assertAlmostEqual(row["pooled_db"], row["target_db"], delta=.25)
        self.assertGreater(overlapped, 0)
        panned = [x for x in rows if x["layer"] == 3][0]
        self.assertGreater(panned["lr_db"][1]-panned["lr_db"][0], 3)
        with patch("studio.library.lookup", return_value=(folder, {"speech": True})):
            details = library.details("x")
        self.assertNotIn("folder", str(details["recipe"]))

    def test_audition_is_a_short_wav(self):
        for mode in ("masked", "whisper-style"):
            with wave.open(io.BytesIO(recipes.audition("flite", mode)), "rb") as handle:
                seconds = handle.getnframes()/handle.getframerate()
            self.assertTrue(.5 < seconds < 8, seconds)


@unittest.skipUnless(voices.installed("piper-cori") and voices.installed("kokoro-af_heart"),
                     "neural voices are not installed")
class Neural(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT/"private")
        self.addCleanup(temp.cleanup)
        patcher = patch("nls.voices.CACHE", Path(temp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_verified_takes_are_cached_and_reused(self):
        requests = [("piper-cori", "The window is open today."),
                    ("kokoro-af_heart", "The window is open today.")]
        first = voices.synthesize(requests+requests)
        self.assertEqual(set(first), set(requests))
        with patch("nls.voices._run_worker", side_effect=AssertionError("synthesized again")):
            self.assertEqual(voices.synthesize(requests), first)
        path = voices.CACHE/(voices.cache_key(*requests[0])+".wav")
        path.write_bytes(b"damaged")
        self.assertIsNone(voices.cached(*requests[0]))
        # Piper runs without noise, so a damaged take is rebuilt byte for byte.
        self.assertEqual(voices.synthesize(requests[:1])[requests[0]], first[requests[0]])


if __name__ == "__main__":
    unittest.main()
