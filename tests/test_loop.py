"""Affirmation repetition: placement, delivery, approval and older recipes."""

import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from nls.job import ROOT, digest
from nls.media import Media
from nls.pitch import RATE
from nls.render import render
from nls.speech import plan_speech
from studio import recipes

LINES = ["This is demonstration line one.", "The window is open today.",
         "A blue cup sits on the table.", "The clock shows the time.",
         "This is demonstration line five."]


class Placement(unittest.TestCase):
    lengths = [RATE, 2*RATE, RATE//2]

    def plan(self, duration=60, **content):
        return plan_speech(self.lengths, duration, dict(loop=True, **content), 7)

    def test_complete_passes_and_gaps(self):
        rows, info = self.plan(line_gap_s=1, pass_gap_s=3)
        # 5.5 s per pass from 5 s, repeating every 8.5 s, must end by 54.9 s.
        self.assertEqual((info["passes"], info["occurrences"], info["interval_s"]), (6, 18, 8.5))
        self.assertEqual([r["line_id"] for r in rows], [1, 2, 3]*6)
        for row in rows:
            self.assertEqual(row["end_exclusive"]-row["start"], self.lengths[row["line_id"]-1])
        gaps = [b["start"]-a["end_exclusive"] for a, b in zip(rows, rows[1:])]
        self.assertEqual(gaps, ([RATE, RATE, 3*RATE]*6)[:-1])
        self.assertLessEqual(rows[-1]["end_exclusive"], round(54.9*RATE))

    def test_last_pass_may_end_exactly_at_the_limit(self):
        lengths = [round(.9*RATE)]
        rows, info = plan_speech(lengths, 60, dict(loop=True, start_s=54, pass_gap_s=0), 1)
        self.assertEqual((info["passes"], rows[-1]["end_exclusive"]), (1, round(54.9*RATE)))
        with self.assertRaisesRegex(ValueError, "One complete pass"):
            plan_speech([lengths[0]+1], 60, dict(loop=True, start_s=54), 1)

    def test_shuffle_is_deterministic(self):
        rows, info = self.plan(600, order="shuffled")
        self.assertEqual(rows, self.plan(600, order="shuffled")[0])
        self.assertNotEqual(rows, plan_speech(self.lengths, 600,
                                              dict(loop=True, order="shuffled"), 8)[0])
        turns = [tuple(r["line_id"] for r in rows[i:i+3]) for i in range(0, len(rows), 3)]
        self.assertEqual({tuple(sorted(t)) for t in turns}, {(1, 2, 3)})
        self.assertGreater(len(set(turns)), 1)
        self.assertEqual(info["passes"], self.plan(600)[1]["passes"])

    def test_single_pass_is_the_default(self):
        rows, info = plan_speech(self.lengths, 600, {}, 7)
        self.assertEqual((info["passes"], info["interval_s"]), (1, None))
        self.assertEqual([r["start"] for r in rows],
                         [5*RATE, round(6.5*RATE), 9*RATE])

    def test_invalid_timing(self):
        for bad in ({"line_gap_s": -1}, {"pass_gap_s": 601}, {"order": "random"},
                    {"loop": 1}, {"line_gap_s": None}, {"start_s": 0}):
            with self.assertRaises(ValueError):
                plan_speech(self.lengths, 60, bad, 1)
        with self.assertRaisesRegex(ValueError, "Line 2"):
            plan_speech([RATE, 60*RATE], 60, {}, 1)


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
        self.s.update(nature=[], duration=40)
        self.text = "\n".join(LINES)+"\n"
        self.s["script"] = recipes.approve(self.text)["id"]
        self.asset = self.path/"scripts"/self.s["script"]

    def approved(self):
        return {p.name: p.read_bytes() for p in self.asset.iterdir()}

    def test_new_jobs_loop_and_settings_never_touch_approval(self):
        self.assertTrue(recipes.defaults("root")["loop"])
        before = self.approved()
        first = recipes.compile_job(self.s, "a")
        self.assertIs(first.config["content"]["loop"], True)
        changed = dict(self.s, loop=False, lineGap=2, passGap=9, order="shuffled")
        second = recipes.compile_job(changed, "b")
        self.assertEqual(second.config["content"]["approved_sha256"], digest(self.text.encode()))
        self.assertEqual(first.transcript, second.transcript)
        recipes.outlook(changed)
        self.assertEqual(self.approved(), before)

    def test_older_saved_settings_keep_one_pass(self):
        old = {k: v for k, v in self.s.items() if k not in recipes.REPEAT}
        self.assertIs(recipes.compile_job(old, "a").config["content"]["loop"], False)
        self.assertIs(recipes.upgrade(dict(old, script=None))["loop"], True)
        key = recipes.save(old)["id"]
        self.assertIs(recipes.load_saved(key)["loop"], False)

    def test_looped_render_reuses_takes_and_places_whole_phrases(self):
        calls = []
        original = Media.phrase
        def counted(media, index, line, recording):
            calls.append(line)
            return original(media, index, line, recording)
        with patch.object(Media, "phrase", counted):
            qa = render(recipes.compile_job(self.s, "looped"))
        speech = qa["speech"]
        rows, repeat = speech["schedule"], speech["repetition"]
        self.assertEqual(calls, LINES)
        self.assertGreater(repeat["passes"], 1)
        self.assertEqual(len(rows), 5*repeat["passes"])
        self.assertEqual(qa["master"]["frames"], 40*RATE)
        self.assertEqual(qa["stems"]["speech"]["frames"], 40*RATE)
        shown = recipes.outlook(self.s)
        self.assertEqual((shown["passes"], shown["occurrences"]), (repeat["passes"], len(rows)))
        self.assertEqual((self.path/"looped"/"Transcript.txt").read_bytes(), self.text.encode())

        with wave.open(str(self.path/"looped"/"Speech.wav"), "rb") as handle:
            pcm = np.frombuffer(handle.readframes(handle.getnframes()), "u1").reshape(-1, 3)
        signed = (pcm.astype("i4") @ np.array([1, 256, 65536])) ^ 0x800000
        left = (signed-0x800000).reshape(-1, 2)[:, 0].astype(float)
        covered = np.zeros(len(left), bool)
        takes = {}
        for row in rows:
            span = slice(row["start"], row["end_exclusive"])
            self.assertFalse(covered[span].any())
            covered[span] = True
            placed = left[span]
            reference = takes.setdefault(row["line_id"], placed)
            self.assertEqual(len(placed), len(reference))
            self.assertGreater(np.corrcoef(placed, reference)[0, 1], .999)
            self.assertAlmostEqual(row["pooled_db"], -24, delta=.25)
        self.assertEqual(np.abs(left[~covered]).max(), 0)


if __name__ == "__main__":
    unittest.main()
